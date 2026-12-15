"""Tests for the rule-based cleanup (no AI model or microphone needed)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cleanup  # noqa: E402
import keys  # noqa: E402


def test_scratch_that_removes_previous_sentence():
    assert cleanup.apply_voice_edits("Send it to Bob. Scratch that. Send it to Sarah.") == "Send it to Sarah."


def test_scratch_that_in_normal_speech_is_untouched():
    assert cleanup.rule_cleanup("Scratch that itch for me") == "Scratch that itch for me"


def test_fillers_are_removed():
    assert cleanup.rule_cleanup("um so I think uh we should go") == "So I think we should go"


def test_accidental_repeats_are_removed():
    assert cleanup.rule_cleanup("the the meeting is at five") == "the meeting is at five"


def test_level_off_returns_raw_text():
    assert cleanup.full_cleanup("um hello there", [], level="off") == "um hello there"


def test_level_light_needs_no_model():
    assert cleanup.full_cleanup("um hello there", [], level="light") == "Hello there"


def test_hotkey_chord_parsing():
    chord = keys.Chord("ctrl+shift+space")
    assert chord.spec == "ctrl+shift+space"
    assert chord.label == "Ctrl + Shift + Space"
