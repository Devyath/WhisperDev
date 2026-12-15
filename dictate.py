"""Local voice dictation (Wispr-Flow style). Everything runs on this PC.

  <HOTKEY> (config.py)  hold = push-to-talk | double-tap = hands-free, tap again = stop
Pipeline: record -> Whisper (GPU) -> rules + Qwen cleanup via Ollama (in pieces) -> paste at cursor.
If cleanup fails for any reason the raw transcript is pasted instead - spoken words are never thrown away.
The last dictation (cleaned and raw) is kept in memory only, and can be copied from the tray menu.
Run:  python dictate.py          (tray icon; right-click for options / quit)
Log (timings/errors only, never your words): data/dictation.log
"""
import ctypes
import glob
import logging
import logging.handlers
import os
import queue
import sys
import threading
import time
import winsound

# DPI awareness must be set before ANY window exists (tray menu included). If it is set later (the overlay
# used to do it after the tray icon was created), the tray menu is drawn and hit-tested in different
# coordinate spaces and its items can't be clicked.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import config

# Keep every Hugging Face download inside the project folder
os.environ["HF_HOME"] = str(config.WHISPER_DIR / "hf")
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
if not config.ALLOW_MODEL_DOWNLOAD:
    os.environ["HF_HUB_OFFLINE"] = "1"      # never contact Hugging Face; use the cached model only

# Make the pip-installed CUDA libraries visible to CTranslate2 (Windows)
for _d in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
    os.add_dll_directory(_d)
    os.environ["PATH"] = _d + os.pathsep + os.environ["PATH"]

import numpy as np
import ollama
import pyperclip
import sounddevice as sd
from pynput import keyboard

import art
import cleanup_model
import history
import hotkey_ui
import keys
import settings
from cleanup import LLM_OPTS, full_cleanup
from hotkey import HotkeyDriver, HotkeyFSM

SAMPLE_RATE = 16000

log = logging.getLogger("dictate")
log.setLevel(logging.INFO)
_fh = logging.handlers.RotatingFileHandler(config.DATA_DIR / "dictation.log", maxBytes=200_000,
                                           backupCount=1, encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
log.addHandler(_fh)
if sys.stdout:                         # console only when launched with a window
    log.addHandler(logging.StreamHandler(sys.stdout))


def single_instance():
    """Refuse to run twice (two copies = every dictation pasted twice)."""
    h = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\LocalDictationTool")
    if ctypes.windll.kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
        return None
    return h


def load_dictionary() -> list[str]:
    try:
        lines = config.DICTIONARY_FILE.read_text(encoding="utf-8").splitlines()
        return [w.strip() for w in lines if w.strip() and not w.startswith("#")]
    except FileNotFoundError:
        return []


class Whisper:
    """Loads on demand (or when pre-warmed), unloads after idle time to free VRAM."""

    def __init__(self):
        self.model, self.device = None, "?"
        self.cpu_only = False                    # set when the GPU turns out to be unusable on this PC
        self.last_used = time.monotonic()
        self.lock = threading.Lock()
        threading.Thread(target=self._watch, daemon=True).start()

    def _load(self):
        from faster_whisper import WhisperModel
        t = time.time()
        try:
            if self.cpu_only:
                raise RuntimeError("GPU libraries missing")
            self.model = WhisperModel(config.WHISPER_MODEL, device="cuda", compute_type="float16",
                                      download_root=str(config.WHISPER_DIR))
            self.device = "cuda"
        except Exception as e:
            log.info(f"[whisper] GPU load failed ({e}); falling back to CPU int8 (SLOW)")
            self.model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8",
                                      download_root=str(config.WHISPER_DIR))
            self.device = "cpu"
        log.info(f"[whisper] loaded on {self.device} in {time.time() - t:.1f}s")

    def ensure_loaded(self):
        with self.lock:
            if self.model is None:
                self._load()
            self.last_used = time.monotonic()

    def transcribe(self, audio: np.ndarray, words: list[str]) -> str:
        with self.lock:
            if self.model is None:
                self._load()
            self.last_used = time.monotonic()
            try:
                text, info = self._run(audio, words)
            except Exception as e:
                if self.device != "cuda":
                    raise
                # The model can load on the GPU and only fail here (CUDA libraries missing, out of memory).
                # Redo this recording on the CPU so the words are not lost.
                log.info(f"[whisper] GPU failed ({e}); retrying on the CPU")
                missing_libs = "library" in str(e).lower()
                self.model, self.cpu_only = None, True
                self._load()
                text, info = self._run(audio, words)
                if not missing_libs:             # e.g. out of memory: try the GPU again next time
                    self.model, self.cpu_only = None, False
            self.last_used = time.monotonic()
            kept = getattr(info, "duration_after_vad", None)
            if kept is not None:                 # how much of the recording was treated as speech
                log.info(f"[whisper] speech found in {kept:.0f}s of {len(audio) / SAMPLE_RATE:.0f}s")
            return text

    def _run(self, audio: np.ndarray, words: list[str]):
        prompt = ("Vocabulary: " + ", ".join(words) + ".") if words else None
        segs, info = self.model.transcribe(
            audio, language="en", beam_size=config.WHISPER_BEAM, vad_filter=True,
            vad_parameters={"threshold": config.WHISPER_VAD_THRESHOLD, "min_silence_duration_ms": 700,
                            "speech_pad_ms": 400},
            condition_on_previous_text=False, initial_prompt=prompt)
        return " ".join(s.text.strip() for s in segs).strip(), info      # the work happens while joining

    def _watch(self):
        while True:
            time.sleep(15)
            with self.lock:
                if self.model and time.monotonic() - self.last_used > config.WHISPER_IDLE_UNLOAD:
                    self.model = None
                    log.info("[whisper] idle, unloaded from VRAM")


_CLEANUP_OPTS = LLM_OPTS                 # identical to the real calls, so Ollama never reloads the model
LEVELS = {"off": "Off (exactly as spoken)", "light": "Light (repeats, um/uh, lists - instant)",
          "full": "Full (AI: corrections, grammar)"}


def prewarm_llm():
    """Load the cleanup model into VRAM without generating anything."""
    try:
        t = time.time()
        ollama.generate(model=config.CLEANUP_MODEL, prompt="", keep_alive=config.DICTATION_KEEP_ALIVE,
                        options=_CLEANUP_OPTS)
        log.info(f"[llm] warm ({time.time() - t:.1f}s)")
    except Exception as e:
        log.info(f"[llm] prewarm failed: {e}")


_u32, _k32 = ctypes.windll.user32, ctypes.windll.kernel32
_k32.GlobalAlloc.restype, _k32.GlobalAlloc.argtypes = ctypes.c_void_p, [ctypes.c_uint, ctypes.c_size_t]
_k32.GlobalLock.restype, _k32.GlobalLock.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
_k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
_u32.GetAsyncKeyState.restype, _u32.GetAsyncKeyState.argtypes = ctypes.c_short, [ctypes.c_int]
_u32.OpenClipboard.argtypes = [ctypes.c_void_p]
_u32.SetClipboardData.restype, _u32.SetClipboardData.argtypes = ctypes.c_void_p, [ctypes.c_uint, ctypes.c_void_p]
_u32.RegisterClipboardFormatW.restype, _u32.RegisterClipboardFormatW.argtypes = ctypes.c_uint, [ctypes.c_wchar_p]


def private_copy(text: str):
    """Copy text to the clipboard and tell Windows NOT to keep it in Clipboard History (Win+V) or
    upload it to the cloud clipboard. (The same flags password managers use.)"""
    def put(fmt: int, data: bytes):
        h = _k32.GlobalAlloc(0x0002, len(data))                    # GMEM_MOVEABLE
        ctypes.memmove(_k32.GlobalLock(h), data, len(data))
        _k32.GlobalUnlock(h)
        _u32.SetClipboardData(fmt, h)

    for _ in range(25):                                            # clipboard may be briefly busy
        if _u32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        raise OSError("clipboard busy")
    try:
        _u32.EmptyClipboard()
        put(13, text.encode("utf-16-le") + b"\0\0")                # CF_UNICODETEXT
        for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            put(_u32.RegisterClipboardFormatW(name), b"\0\0\0\0")  # DWORD 0 = no
        put(_u32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0\0\0\0")
    finally:
        _u32.CloseClipboard()


def paste(text: str):
    """Put text on the clipboard, press Ctrl+V, then restore the old clipboard."""
    try:
        old = pyperclip.paste()
    except Exception:
        old = None
    try:
        private_copy(text)
    except Exception as e:
        log.info(f"[clipboard] private copy failed ({e}); using normal copy")
        pyperclip.copy(text)
    time.sleep(0.05)
    kb = keyboard.Controller()
    with kb.pressed(keyboard.Key.ctrl):
        kb.press("v")
        kb.release("v")
    time.sleep(0.25)
    if old is not None:
        try:
            private_copy(old)          # restore without creating a duplicate history entry
        except Exception:
            pyperclip.copy(old)


class Recorder:
    def __init__(self):
        self.stream, self.frames, self.level = None, [], 0.0

    def _on_audio(self, data, *_):
        self.frames.append(data.copy())
        self.level = float(np.sqrt(np.mean(data ** 2)))      # loudness, drives the overlay bars

    def start(self):
        self.frames, self.level = [], 0.0
        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                     callback=self._on_audio)
        self.stream.start()

    def stop(self) -> np.ndarray:
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        return np.concatenate(self.frames).flatten() if self.frames else np.zeros(0, np.float32)


class App:
    def __init__(self):
        self.rec, self.whisper = Recorder(), Whisper()
        lvl = str(settings.load().get("cleanup") or config.CLEANUP_LEVEL)
        self.level = lvl if lvl in LEVELS else "full"
        self.last_text, self.last_raw = "", ""             # memory only; gone when the tool closes
        self.busy = threading.Lock()
        self.fetcher = cleanup_model.ModelFetcher(config.CLEANUP_MODEL, self._notify)
        self.fsm = HotkeyFSM(self.on_start, self.on_stop, self.on_discard, self.on_handsfree,
                             config.HOLD_THRESHOLD, config.DOUBLE_TAP_WINDOW)
        self.driver = HotkeyDriver(self.fsm, on_error=lambda e: log.info(f"[error] hotkey handler: {e}"))
        self.icon, self.listener, self.overlay = None, None, None
        self.stopped = threading.Event()
        self.t_stop = 0.0
        # Hotkey: settings.json (set via the tray window / set_hotkey.py) overrides config.HOTKEY
        try:
            self.chord = keys.Chord(settings.hotkey_spec())
        except ValueError as e:
            log.info(f"[settings] bad hotkey '{settings.hotkey_spec()}' ({e}); using Right Alt")
            self.chord = keys.Chord("alt_r")
        self.pressed, self.chord_active, self.suppressed = set(), False, set()
        self.capture, self.dialog_open = None, False       # capture: set while the Change-key window is open
        self._key_is_down = lambda vk: bool(_u32.GetAsyncKeyState(vk) & 0x8000)

    # --- hotkey callbacks (run on the hotkey worker thread) ---
    def on_start(self):
        t = time.time()
        try:
            self.rec.start()                         # start capturing first: every ms counts
            log.info(f"[gesture] recording started (mic open {1000 * (time.time() - t):.0f} ms)")
        except Exception as e:
            log.info(f"[mic] cannot start recording: {e}")
        self.set_icon("recording")
        threading.Thread(target=self._prewarm, daemon=True).start()

    def _prewarm(self):
        # Load both models at the same time, while the user is still speaking
        if self.level == "full" and not self.fetcher.pulling:
            threading.Thread(target=prewarm_llm, daemon=True).start()
        self.whisper.ensure_loaded()

    def on_handsfree(self):
        log.info("[gesture] hands-free ON")
        self.set_icon("handsfree")
        if config.SOUND_CUE:
            threading.Thread(target=lambda: winsound.Beep(1000, 70), daemon=True).start()

    def on_discard(self):
        log.info("[gesture] short tap, recording discarded")
        self.rec.stop()
        self.set_icon("idle")

    def on_stop(self):
        self.t_stop = time.time()
        audio = self.rec.stop()
        log.info(f"[gesture] recording stopped ({len(audio) / SAMPLE_RATE:.1f}s of audio)")
        self.set_icon("working")
        threading.Thread(target=self.process, args=(audio,), daemon=True).start()

    # --- pipeline ---
    def process(self, audio: np.ndarray):
        with self.busy:
            try:
                secs = len(audio) / SAMPLE_RATE
                if secs < config.MIN_AUDIO_SECONDS:
                    return
                words = load_dictionary()
                t0 = time.time()
                raw = self.whisper.transcribe(audio, words)
                t1 = time.time()
                if not raw:
                    log.info(f"[skip] {secs:.1f}s of audio, no speech detected")
                    return
                self.last_raw = raw
                level = "light" if self.level == "full" and self.fetcher.pulling else self.level   # model still downloading
                try:
                    text = full_cleanup(raw, words, level=level, progress=self._progress)
                except Exception as e:               # never lose a dictation to a cleanup bug
                    log.info(f"[cleanup] crashed ({e}); pasting the raw transcript")
                    text = raw
                t2 = time.time()
                if not text:
                    log.info("[skip] everything was scratched")
                    return
                self.last_text = text
                paste(text)
                history.add(text)                    # only does anything if KEEP_HISTORY_HOURS > 0
                log.info(f"[done] audio {secs:.1f}s | whisper {t1 - t0:.1f}s ({self.whisper.device}) | "
                         f"cleanup {t2 - t1:.1f}s ({level}) | words {len(raw.split())} -> {len(text.split())} | "
                         f"key-release->pasted {time.time() - self.t_stop:.1f}s")
                if sys.stdout:
                    print(f"  raw : {raw}\n  text: {text}")
            except Exception as e:
                log.info(f"[error] {e}")
            finally:
                self.set_icon("idle")

    def _progress(self, done: int, total: int):
        if self.overlay:
            self.overlay.set_progress(f"{done + 1}/{total}")

    # --- tray actions ---
    def set_level(self, level: str):
        self.level = level
        data = settings.load()
        data["cleanup"] = level
        settings.save(data)
        log.info(f"[settings] cleanup level is now {level}")
        if level == "full":
            self.fetcher.start()                 # background: fetch the AI model if it is missing

    def _notify(self, msg: str):
        try:
            if self.icon:
                self.icon.notify(msg, "Local Dictation")
        except Exception as e:
            log.info(f"[notify] failed: {e}")

    def copy_last(self, raw: bool):
        """Put the last dictation on the clipboard (kept out of Clipboard History), to paste with Ctrl+V."""
        text = self.last_raw if raw else self.last_text
        if not text:
            return
        try:
            private_copy(text)
        except Exception:
            pyperclip.copy(text)

    def _pill_moved(self, x: int, y: int):
        data = settings.load()
        data["pill_pos"] = [x, y]
        settings.save(data)

    def reset_pill(self):
        data = settings.load()
        data.pop("pill_pos", None)
        settings.save(data)
        if self.overlay:
            self.overlay.reset_position()

    # --- keyboard ---
    def _filter(self, msg, data):
        """Windows keyboard hook: every key event passes through here before any app sees it.
        Tracks the keys held, fires press/release when the hotkey (a key or combination) becomes
        complete/incomplete, and swallows the hotkey itself so it doesn't also trigger things in apps."""
        down, up = msg in (0x100, 0x104), msg in (0x101, 0x105)
        if not (down or up) or (data.flags & 0x10):      # not a key event, or injected (our own Ctrl+V)
            return True
        vk = data.vkCode
        if self.capture is not None:                      # the Change-key window is open
            self.capture(vk, down)
            self.listener.suppress_event()
        ch = self.chord
        for k in list(self.pressed):                      # forget keys whose release we missed (can't get stuck)
            if k != vk and not self._key_is_down(k):
                self.pressed.discard(k)
        self.pressed.add(vk) if down else self.pressed.discard(vk)
        active = all(g & self.pressed for g in ch.groups)
        if active and not self.chord_active:
            self.chord_active = True
            self.driver.feed("press")                     # stamped here, when Windows delivered it
        elif not active and self.chord_active:
            self.chord_active = False
            self.driver.feed("release")
        elif (down and vk not in ch.vks and vk not in keys.MOD_VKS and ch.has_mod
              and self.fsm.state in (self.fsm.HOLDING, self.fsm.WAIT2)):
            self.driver.feed("other")                     # e.g. Alt+Tab: it's a shortcut, not dictation
        if config.HOTKEY_SUPPRESS and vk in ch.suppress_vks:
            if down and (active or vk in self.suppressed):
                self.suppressed.add(vk)
                self.listener.suppress_event()
            if up and vk in self.suppressed:
                self.suppressed.discard(vk)
                self.listener.suppress_event()
        return True

    def apply_hotkey(self, spec: str, persist: bool = True):
        """Switch to a new dictation key/combination immediately. Returns (ok, message)."""
        try:
            ch = keys.Chord(spec)
        except ValueError as e:
            return False, str(e)
        self.chord = ch
        self.pressed, self.chord_active, self.suppressed = set(), False, set()
        self.driver.feed("reset")
        if persist:
            data = settings.load()
            data["hotkey"] = ch.spec
            settings.save(data)
        if self.icon:
            self.icon.title = f"Local dictation ({ch.label})"
            self.icon.update_menu()
        log.info(f"[settings] dictation key is now {ch.label}")
        return True, f"Saved. Dictation key is now {ch.label}."

    def _background_chores(self):
        """Every 2 s: pick up edits to settings.json; every ~10 min: delete old saved history."""
        last, n = settings.mtime(), 0
        while not self.stopped.is_set():
            time.sleep(2)
            n += 1
            m = settings.mtime()
            if m != last:
                last = m
                spec = settings.hotkey_spec()
                if spec != self.chord.spec:
                    ok, msg = self.apply_hotkey(spec, persist=False)
                    if not ok:
                        log.info(f"[settings] ignoring hotkey '{spec}': {msg}")
            if n % 300 == 0:
                try:
                    history.purge()
                except Exception as e:
                    log.info(f"[history] purge failed: {e}")

    def set_icon(self, state):
        if self.overlay:
            self.overlay.set_state(state)
        if self.icon:
            self.icon.icon = art.tray_image(state)

    def quit(self):
        self.capture = None                  # never leave the keyboard captured if quitting with the window open
        self.listener.stop()
        self.icon.stop()
        if self.overlay:
            self.overlay.stop()
        self.stopped.set()

    def run(self):
        import pystray
        img = art.tray_image("idle")
        menu = pystray.Menu(
            pystray.MenuItem(lambda it: f"Dictation key: {self.chord.label}  (change…)",
                             lambda i, it: hotkey_ui.open_dialog(self)),
            pystray.MenuItem("Cleanup", pystray.Menu(*[
                pystray.MenuItem(label, (lambda lv: lambda i, it: self.set_level(lv))(lv), radio=True,
                                 checked=(lambda lv: lambda it: self.level == lv)(lv))
                for lv, label in LEVELS.items()])),
            pystray.MenuItem("Copy last dictation", lambda i, it: self.copy_last(False),
                             enabled=lambda it: bool(self.last_text)),
            pystray.MenuItem("Copy last dictation, uncleaned", lambda i, it: self.copy_last(True),
                             enabled=lambda it: bool(self.last_raw)),
            pystray.MenuItem("Move pill back to bottom centre", lambda i, it: self.reset_pill()),
            pystray.MenuItem("Quit", lambda i, it: self.quit()))
        self.icon = pystray.Icon("dictate", img, f"Local dictation ({self.chord.label})", menu)
        self.listener = keyboard.Listener(win32_event_filter=self._filter)
        self.listener.start()
        self.icon.run_detached()
        try:
            history.purge()                              # start-up: drop expired (or all, if history is off)
        except Exception as e:
            log.info(f"[history] purge failed: {e}")
        threading.Thread(target=self._background_chores, daemon=True).start()
        log.info(f"Ready. {self.chord.label}: hold = push-to-talk, double-tap = hands-free (tap to stop).")
        if config.OVERLAY:
            try:
                from overlay import Overlay
                self.overlay = Overlay(lambda: self.rec.level, config.OVERLAY_SHOW_IDLE,
                                       on_click=lambda: self.driver.feed("click"),
                                       pos=settings.load().get("pill_pos"), on_move=self._pill_moved)
            except Exception as e:             # never let a graphics problem break dictation
                log.info(f"[overlay] disabled: {e}")
                self.overlay = None
        if self.overlay:
            self.overlay.run()                 # window message loop needs the main thread; returns on quit
        else:
            self.stopped.wait()


if __name__ == "__main__":
    _mutex = single_instance()
    if _mutex is None:
        log.info("Dictation is already running - not starting a second copy.")
        sys.exit(0)
    App().run()
