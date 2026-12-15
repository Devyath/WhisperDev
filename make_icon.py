"""Regenerate dictation.ico:  python make_icon.py"""
from pathlib import Path
import art
art.write_ico(Path(__file__).parent / "dictation.ico")
print("wrote dictation.ico")
