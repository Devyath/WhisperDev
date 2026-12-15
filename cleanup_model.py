"""Rules for the optional AI cleanup model (Ollama). No heavy imports, so the installer helper, the tray app
and the tests can all use it. Nothing here ever sees or logs dictated text."""
import logging
import os
import shutil
import threading
from pathlib import Path

import config

log = logging.getLogger("dictate")

LEVELS = ("off", "light", "full")
KNOWN_SIZES = {"qwen3.5:4b": "3.3 GB"}       # only quoted when the configured model is one we know


def effective_level(user: dict) -> str:
    """settings.json 'cleanup' wins, otherwise config.CLEANUP_LEVEL. Unknown values count as 'full' (as in the app)."""
    lvl = str((user or {}).get("cleanup") or config.CLEANUP_LEVEL)
    return lvl if lvl in LEVELS else "full"


def needs_cleanup_model(user: dict) -> bool:
    """Ollama and the cleanup model are only used by the 'full' level."""
    return effective_level(user) == "full"


def tagged(name: str) -> str:
    """A bare model name means ':latest' in Ollama."""
    name = str(name).strip()
    return name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"


def has_model(have, wanted: str) -> bool:
    """Exact match including the tag: 'qwen3.5' is NOT satisfied by 'qwen3.5:4b'."""
    w = tagged(wanted)
    return any(tagged(m) == w for m in have)


def list_models() -> list[str]:
    import ollama
    return [m.model for m in ollama.list().models]


def pull_model(name: str):
    import ollama
    ollama.pull(name)


def ollama_installed() -> bool:
    if shutil.which("ollama"):
        return True
    local = os.environ.get("LOCALAPPDATA")
    return bool(local) and (Path(local) / "Programs" / "Ollama" / "ollama.exe").exists()


class ModelFetcher:
    """Checks for the cleanup model in the background and downloads it if Ollama is up but the model is missing.
    Only one check/download runs at a time. `pulling` is True while a download is running."""

    def __init__(self, model, notify, list_fn=list_models, pull_fn=pull_model, installed_fn=ollama_installed):
        self.model, self.notify = model, notify
        self._list, self._pull, self._installed = list_fn, pull_fn, installed_fn
        self._busy = threading.Lock()
        self.pulling = False

    def _say(self, msg: str):
        try:
            self.notify(msg)
        except Exception:
            log.info("[model] could not show a notification")

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self) -> str:
        """Returns 'present', 'downloaded', 'failed', 'unreachable' or 'busy' (another run is going)."""
        if not self._busy.acquire(blocking=False):
            return "busy"
        try:
            try:
                have = self._list()
            except Exception:
                if self._installed():
                    self._say("Full cleanup needs Ollama. Open the Ollama app; until then only the Light rules apply.")
                else:
                    self._say("Full cleanup needs Ollama, which is not installed. Double-click Install.bat to add it.")
                return "unreachable"
            if has_model(have, self.model):
                return "present"
            size = KNOWN_SIZES.get(str(self.model))
            self.pulling = True
            self._say(f"Downloading the AI cleanup model{f' (about {size})' if size else ''}. "
                      "Dictation keeps working meanwhile.")
            try:
                self._pull(self.model)
            except Exception as e:
                log.info(f"[model] download failed: {e}")
                self.pulling = False
                self._say("Could not download the AI cleanup model. Check your internet, then choose Full again.")
                return "failed"
            self.pulling = False
            self._say("The AI cleanup model is ready.")
            return "downloaded"
        finally:
            self.pulling = False
            self._busy.release()
