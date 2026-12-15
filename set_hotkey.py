"""Change the dictation key from the command line.

  python set_hotkey.py                    asks you to type the new key
  python set_hotkey.py f9                 sets it directly
  python set_hotkey.py ctrl+shift+space   combinations use '+'
  python set_hotkey.py --list             shows the key names you can use

The running tool picks the change up within ~2 seconds (no restart needed).
For a press-the-key window instead, right-click the tray icon -> "Dictation key".
"""
import sys

import keys
import settings


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] in ("--list", "-l"):
        print("Modifiers :", "ctrl shift alt win   (or ctrl_l ctrl_r shift_l shift_r alt_l alt_r win_l win_r)")
        print("Function  : f1 .. f24")
        print("Others    :", " ".join(sorted(n for n in keys.NAMED)))
        print("Letters/digits: a-z, 0-9")
        print("Examples  : alt_r   f9   caps_lock   ctrl+shift+space   ctrl+alt+d")
        return 0
    current = keys.Chord(settings.hotkey_spec())
    print(f"Current dictation key: {current.label}   ({current.spec})")
    spec = args[0] if args else input("New key or combination (e.g. f9, caps_lock, ctrl+shift+space), "
                                      "Enter to keep: ").strip()
    if not spec:
        print("Unchanged.")
        return 0
    try:
        chord = keys.Chord(spec)
    except ValueError as e:
        print("Not changed:", e)
        return 1
    data = settings.load()
    data["hotkey"] = chord.spec
    settings.save(data)
    print(f"Saved: dictation key is now {chord.label}. The running tool applies it within ~2 seconds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
