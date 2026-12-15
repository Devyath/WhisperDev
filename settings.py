"""Tiny settings file (settings.json) that overrides config.py for things you change while using the tool.
The running tool re-reads it every ~2 seconds, so edits (or the Change-key window) apply immediately."""
import json
import os

import config

PATH = config.DATA_DIR.parent / "settings.json"


def load() -> dict:
    try:
        return json.loads(PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def save(d: dict):
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    os.replace(tmp, PATH)


def mtime() -> float:
    try:
        return PATH.stat().st_mtime
    except OSError:
        return 0.0


def hotkey_spec() -> str:
    return str(load().get("hotkey") or config.HOTKEY)
