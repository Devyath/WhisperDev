"""Optional short-lived dictation history (OFF by default).

Set KEEP_HISTORY_HOURS in config.py to e.g. 24 or 72 to keep a plain-text list of what was typed, in
data/history.txt, so you can recover text if a paste lands in the wrong place. Entries older than that are
deleted automatically (checked at start-up, on every new entry, and every ~10 minutes). With 0 (the default)
nothing is saved, and any leftover history file is deleted at start-up.
"""
import time

import config

PATH = config.DATA_DIR / "history.txt"
_FMT = "%Y-%m-%d %H:%M:%S"


def enabled() -> bool:
    return config.KEEP_HISTORY_HOURS > 0


def add(text: str):
    if not enabled() or not text:
        return
    purge()
    with open(PATH, "a", encoding="utf-8") as f:
        f.write(time.strftime(_FMT) + "\t" + text.replace("\r", "").replace("\n", " ⏎ ") + "\n")


def purge(now: float | None = None):
    """Delete entries older than KEEP_HISTORY_HOURS (and the whole file when history is off)."""
    if not PATH.exists():
        return
    if not enabled():
        PATH.unlink(missing_ok=True)
        return
    cutoff = (now or time.time()) - config.KEEP_HISTORY_HOURS * 3600
    keep = []
    for line in PATH.read_text(encoding="utf-8").splitlines():
        try:
            if time.mktime(time.strptime(line[:19], _FMT)) >= cutoff:
                keep.append(line)
        except ValueError:
            pass                                    # malformed line: drop it
    if keep:
        PATH.write_text("\n".join(keep) + "\n", encoding="utf-8")
    else:
        PATH.unlink(missing_ok=True)
