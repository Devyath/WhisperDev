"""Tests for when the AI cleanup model is needed and when it gets downloaded (Ollama is always mocked)."""
import importlib
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cleanup_model as cm  # noqa: E402
import config  # noqa: E402


# ---------- skip rule ----------
def test_saved_level_wins_over_default(monkeypatch):
    monkeypatch.setattr(config, "CLEANUP_LEVEL", "full")
    assert cm.effective_level({"cleanup": "light"}) == "light"
    assert not cm.needs_cleanup_model({"cleanup": "light"})
    assert not cm.needs_cleanup_model({"cleanup": "off"})


def test_default_is_used_when_nothing_saved(monkeypatch):
    monkeypatch.setattr(config, "CLEANUP_LEVEL", "light")
    assert cm.effective_level({}) == "light"
    monkeypatch.setattr(config, "CLEANUP_LEVEL", "full")
    assert cm.needs_cleanup_model({}) and cm.needs_cleanup_model({"cleanup": ""})


def test_unknown_level_counts_as_full():
    assert cm.effective_level({"cleanup": "banana"}) == "full"


# ---------- exact model names ----------
def test_bare_name_means_latest():
    assert cm.tagged("qwen") == "qwen:latest"
    assert cm.has_model(["qwen:latest"], "qwen")
    assert cm.has_model(["qwen"], "qwen:latest")


def test_different_tag_is_not_present():
    assert not cm.has_model(["qwen3.5:4b"], "qwen3.5")
    assert not cm.has_model(["qwen3.5:4b-q8"], "qwen3.5:4b")
    assert not cm.has_model(["qwen3.5:8b"], "qwen3.5:4b")
    assert cm.has_model(["a:1", "qwen3.5:4b"], "qwen3.5:4b")


# ---------- download decision ----------
class Rig:
    def __init__(self, have=None, up=True, installed=True, pull_error=None, notify_error=False):
        self.said, self.pulled = [], []

        def list_fn():
            if not up:
                raise ConnectionError("no ollama")
            return have or []

        def pull_fn(name):
            self.pulled.append(name)
            if pull_error:
                raise pull_error

        def notify(msg):
            self.said.append(msg)
            if notify_error:
                raise RuntimeError("tray gone")

        self.f = cm.ModelFetcher("qwen3.5:4b", notify, list_fn, pull_fn, lambda: installed)


def test_present_model_does_nothing_visible():
    r = Rig(have=["qwen3.5:4b"])
    assert r.f.run() == "present"
    assert r.said == [] and r.pulled == []


def test_missing_model_is_downloaded_with_notices():
    r = Rig(have=["other:1b"])
    assert r.f.run() == "downloaded"
    assert r.pulled == ["qwen3.5:4b"]
    assert "3.3 GB" in r.said[0] and "keeps working" in r.said[0]
    assert "ready" in r.said[-1] and not r.f.pulling


def test_unknown_model_does_not_claim_a_size():
    r = Rig(have=[])
    r.f.model = "mine:7b"
    r.f.run()
    assert "GB" not in r.said[0]


def test_failed_download_says_so_and_clears_flag():
    r = Rig(have=[], pull_error=RuntimeError("offline"))
    assert r.f.run() == "failed"
    assert "Could not download" in r.said[-1] and not r.f.pulling


def test_ollama_down_installed_says_open_it():
    r = Rig(up=False, installed=True)
    assert r.f.run() == "unreachable"
    assert "Open the Ollama app" in r.said[0] and r.pulled == []


def test_ollama_not_installed_points_to_install_bat():
    r = Rig(up=False, installed=False)
    r.f.run()
    assert "Install.bat" in r.said[0] and r.pulled == []


def test_broken_notifications_never_raise():
    r = Rig(have=[], notify_error=True)
    assert r.f.run() == "downloaded"


def test_never_two_pulls_at_once():
    started, release = threading.Event(), threading.Event()
    r = Rig(have=[])

    def slow_pull(name):
        r.pulled.append(name)
        started.set()
        release.wait(5)

    r.f._pull = slow_pull
    t = threading.Thread(target=r.f.run)
    t.start()
    assert started.wait(5) and r.f.pulling
    assert r.f.run() == "busy"
    release.set()
    t.join(5)
    assert r.pulled == ["qwen3.5:4b"] and not r.f.pulling


# ---------- setup_models.py uses the same rule ----------
def _setup(monkeypatch, user, have, model="qwen3.5:4b"):
    monkeypatch.setattr(os, "environ", os.environ.copy())      # setup_models sets HF_* variables at import
    sm = importlib.import_module("setup_models")
    monkeypatch.setattr(sm.settings, "load", lambda: user)
    monkeypatch.setattr(sm.config, "CLEANUP_MODEL", model)
    monkeypatch.setattr(sm, "whisper_present", lambda: True)
    calls = []
    monkeypatch.setattr(sm, "ollama_models", lambda: calls.append(1) or have)
    monkeypatch.setattr(sm.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("pulled")))
    monkeypatch.setattr(sys, "argv", ["setup_models.py", "--check"])
    return sm, calls


def test_setup_models_skips_unused_model(monkeypatch, capsys):
    sm, calls = _setup(monkeypatch, {"cleanup": "light"}, [])
    assert sm.main() == 0 and calls == []
    assert "not needed" in capsys.readouterr().out


def test_setup_models_check_full_missing_and_present(monkeypatch):
    sm, _ = _setup(monkeypatch, {"cleanup": "full"}, [])
    assert sm.main() == 1
    sm, _ = _setup(monkeypatch, {"cleanup": "full"}, ["qwen3.5:4b"])
    assert sm.main() == 0


def test_setup_models_other_tag_is_not_present(monkeypatch):
    sm, _ = _setup(monkeypatch, {"cleanup": "full"}, ["qwen3.5:8b"])
    assert sm.main() == 1
    sm, _ = _setup(monkeypatch, {"cleanup": "full"}, ["qwen3.5:4b"], model="qwen3.5")
    assert sm.main() == 1
