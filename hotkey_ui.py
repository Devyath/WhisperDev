"""'Change dictation key' window. Opens from the tray menu.

It records the REAL keys you press (through the same keyboard hook the tool uses), so Right Alt, Caps Lock,
F-keys and combinations like Ctrl+Shift+Space all work. While it is open, key presses are captured and not
sent to other programs. Use the mouse buttons to save or cancel.
"""
import threading
import time
import tkinter as tk

import keys

TIMEOUT = 120          # window closes (and key capture stops) after this many seconds


class Capture:
    """Receives every key event from the hook; remembers the biggest set of keys held together."""

    def __init__(self):
        self.lock = threading.Lock()
        self.down, self.peak, self.done = set(), set(), False
        self.started = time.time()

    def __call__(self, vk: int, down: bool):          # called from the keyboard-hook thread
        with self.lock:
            if down:
                if not self.down:                      # a fresh attempt starts when nothing was held
                    self.peak, self.done = set(), False
                self.down.add(vk)
                self.peak.add(vk)
            else:
                self.down.discard(vk)
                if not self.down and self.peak:
                    self.done = True

    def snapshot(self):
        with self.lock:
            return set(self.peak), self.done

    def clear(self):
        with self.lock:
            self.down, self.peak, self.done = set(), set(), False


def open_dialog(app, script=None):
    """Open the window (once). `script(root, ui)` is for automated tests only."""
    if app.dialog_open:
        return
    app.dialog_open = True
    threading.Thread(target=_run, args=(app, script), daemon=True).start()


def _run(app, script):
    root = None
    try:
        root = tk.Tk()
        root.title("Change dictation key")
        root.resizable(False, False)
        root.attributes("-topmost", True)
        cap = Capture()
        app.capture = cap
        ui = {"candidate": None, "closing": False}

        tk.Label(root, text=f"Current key:  {app.chord.label}", font=("Segoe UI", 10)).pack(padx=26, pady=(18, 2))
        tk.Label(root, text="Press the key or key combination you want to use,\nthen let go of it.",
                 font=("Segoe UI", 11)).pack(padx=26, pady=6)
        big = tk.Label(root, text="Waiting for a key…", font=("Segoe UI", 20, "bold"), width=20,
                       relief="groove", pady=12)
        big.pack(padx=26, pady=8)
        status = tk.Label(root, text="Tip: Right Alt, Caps Lock, an F-key, or e.g. Ctrl+Shift+Space.",
                          font=("Segoe UI", 9), wraplength=360, justify="center", fg="#555")
        status.pack(padx=26, pady=(0, 10))
        row = tk.Frame(root)
        row.pack(padx=26, pady=(0, 18))

        def close():
            if ui["closing"]:
                return
            ui["closing"] = True
            app.capture = None
            root.destroy()

        def save():
            if not ui["candidate"]:
                return
            ok, msg = app.apply_hotkey(ui["candidate"])
            status.config(text=msg, fg="#1a7f37" if ok else "#c0392b")
            if ok:
                save_btn.config(state="disabled")
                root.after(1100, close)

        def reset_default():
            ok, msg = app.apply_hotkey("alt_r")
            status.config(text=msg, fg="#1a7f37" if ok else "#c0392b")
            if ok:
                root.after(1100, close)

        def retry():
            cap.clear()
            ui["candidate"] = None
            big.config(text="Waiting for a key…")
            status.config(text="Press the key or combination you want.", fg="#555")
            save_btn.config(state="disabled")

        save_btn = tk.Button(row, text="Save", width=10, state="disabled", command=save)
        save_btn.grid(row=0, column=0, padx=4)
        tk.Button(row, text="Try again", width=10, command=retry).grid(row=0, column=1, padx=4)
        tk.Button(row, text="Use Right Alt", width=12, command=reset_default).grid(row=0, column=2, padx=4)
        tk.Button(row, text="Cancel", width=10, command=close).grid(row=0, column=3, padx=4)
        root.protocol("WM_DELETE_WINDOW", close)

        def poll():
            if ui["closing"]:
                return
            peak, done = cap.snapshot()
            if peak:
                big.config(text=keys.display_vks(peak))
            if done and ui["candidate"] is None and peak:
                try:
                    ch = keys.Chord(keys.spec_from_vks(peak))
                    ui["candidate"] = ch.spec
                    status.config(text=f"Detected: {ch.label}.  Click Save to use it.", fg="#1a7f37")
                    save_btn.config(state="normal")
                except ValueError as e:
                    status.config(text=f"{e}  Press another key or combination.", fg="#c0392b")
                    cap.clear()
                    ui["rejected_at"] = time.time()
            if time.time() - cap.started > TIMEOUT:
                close()
                return
            root.after(50, poll)

        poll()
        if script:
            root.after(300, lambda: script(root, {"cap": cap, "big": big, "status": status, "save": save_btn,
                                                  "ui": ui, "close": close, "save_fn": save}))
        root.mainloop()
    finally:
        app.capture = None
        try:
            root.destroy()
        except Exception:
            pass
        # Tk objects must be freed by the thread that created them, or Python aborts with
        # "Tcl_AsyncDelete: async handler deleted by the wrong thread". Drop every reference and
        # collect here, in this thread, before it ends.
        root = ui = big = status = save_btn = row = cap = None
        import gc
        gc.collect()
        app.dialog_open = False
