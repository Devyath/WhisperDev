"""Central settings. Tweak here to trade capability against resource use."""
from pathlib import Path

MODEL = "qwen3.5:4b"               # ~3.3 GB, fits fully in 8 GB VRAM
THINK = False                      # thinking mode off: faster for simple tasks
NUM_CTX = 8192                     # keep identical across programs sharing one Ollama model so it is not reloaded
KEEP_ALIVE = "2m"                  # unload model from VRAM 2 min after last use
MAX_TOOL_ROUNDS = 6                # safety cap on tool-call loops

HOME = Path.home()
# The agent may only touch files inside these folders. Add more as you like.
ALLOWED_ROOTS = [HOME / "Downloads", HOME / "Documents", HOME / "Desktop"]

# Where the undo log lives
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# ---- Voice dictation (dictate.py) ----
WHISPER_MODEL = "large-v3-turbo"           # ~1.6 GB; use "small.en" for less VRAM
WHISPER_DIR = Path(__file__).parent / "whisper-models"   # model cache lives inside the project folder
ALLOW_MODEL_DOWNLOAD = False               # False = fully offline. Set True only to download a NEW Whisper
                                           # model (e.g. after changing WHISPER_MODEL), then set it back.
KEEP_HISTORY_HOURS = 0                     # 0 = save NOTHING (default). e.g. 24 or 72 keeps a text list of what
                                           # was typed in data/history.txt and auto-deletes entries older than this
SOUND_CUE = False                        # beep when hands-free recording starts (off = silent)
OVERLAY = True                           # floating status pill near the bottom of the screen
OVERLAY_SHOW_IDLE = True                   # tiny grey pill when idle (False = hidden when idle)
HOTKEY = "alt_r"                            # any pynput Key name: f1..f24, caps_lock, insert,
                                           # scroll_lock, pause, menu, alt_r, ctrl_r ...
HOTKEY_SUPPRESS = True                     # stop the key reaching other apps (e.g. F9 in Excel)
WHISPER_IDLE_UNLOAD = 600                  # seconds idle before Whisper leaves VRAM
DICTATION_KEEP_ALIVE = "10m"               # how long Ollama keeps the cleanup model loaded
CLEANUP_MODEL = MODEL                      # Ollama model that edits the transcript
CLEANUP_LEVEL = "full"                     # off = raw text | light = rules only (instant) | full = rules + AI
                                           # (the tray menu changes this and remembers it in settings.json)
CLEANUP_CHUNK_WORDS = 300                  # long dictations go to the AI in pieces of about this many words
CLEANUP_NUM_CTX = 8192                     # AI context size; keep identical across programs sharing one Ollama
                                           # model so it is not reloaded when they take turns
CLEANUP_MIN_KEEP = 0.5                     # a piece that comes back with under this share of its words is
                                           # rejected and kept as spoken (stops the AI dropping text)
WHISPER_BEAM = 5                           # 1 = fastest; 5 = more accurate, a little slower
WHISPER_VAD_THRESHOLD = 0.35               # lower = keeps quieter speech (0.5 is the library default)
HOLD_THRESHOLD = 0.35                     # press longer than this = push-to-talk
DOUBLE_TAP_WINDOW = 0.50                  # 2nd tap within this = hands-free mode
MIN_AUDIO_SECONDS = 0.4                    # ignore accidental taps
DICTIONARY_FILE = Path(__file__).parent / "dictionary.txt"   # names/terms, one per line

SERVER_HOST, SERVER_PORT = "127.0.0.1", 8765   # local-only endpoint for voice tools

SYSTEM_PROMPT = (
    "You are a concise local assistant running on the user's Windows PC. "
    "Use the provided tools to act on files; never invent file names or contents. "
    "To sort a folder, call sort_folder directly (the system shows the user a preview "
    "and asks approval, so do not ask yourself). Keep answers short."
)


# ---- Per-machine overrides ----
# The installer picks models that suit your hardware and writes them to settings.json (git-ignored).
# You can also add "whisper_model", "cleanup_model", "model" or "cleanup" there by hand.
def _user_overrides() -> dict:
    import json
    try:
        return json.loads((Path(__file__).parent / "settings.json").read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


_user = _user_overrides()
MODEL = _user.get("model", MODEL)
WHISPER_MODEL = _user.get("whisper_model", WHISPER_MODEL)
CLEANUP_MODEL = _user.get("cleanup_model", MODEL)
