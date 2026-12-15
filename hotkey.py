"""Hotkey gesture logic (no OS hooks here, so it can be tested).

  hold             -> push-to-talk (records while held, stops on release)
  double-tap       -> hands-free recording starts
  tap (hands-free) -> stop recording
  click on pill    -> same as double-tap / tap-to-stop
Callbacks: start(), stop(), discard(), handsfree()

Timing uses the moment each key event ARRIVED (stamped in the OS hook), never the moment it was
processed, so a slow callback (opening the mic, updating the tray) can't turn a quick tap into a "hold".
"""
import queue
import threading
import time


class HotkeyFSM:
    IDLE, HOLDING, WAIT2, HANDSFREE, SWALLOW = "idle", "holding", "wait2", "handsfree", "swallow"

    def __init__(self, start, stop, discard, handsfree, hold=0.35, double=0.50):
        self.start, self.stop, self.discard, self.handsfree = start, stop, discard, handsfree
        self.hold, self.double = hold, double
        self.state = self.IDLE
        self.down = False
        self.ignore_release = False
        self.t_press = 0.0
        self.deadline = 0.0           # end of the double-tap window (monotonic time)

    def press(self, t):
        if self.down:                 # ignore OS key auto-repeat
            return
        self.down = True
        if self.state == self.WAIT2 and t > self.deadline:
            self.expire(t)            # second tap came too late: the first one was just a tap
        if self.state == self.IDLE:
            self.state, self.t_press = self.HOLDING, t
            self.start()
        elif self.state == self.WAIT2:
            self.state, self.ignore_release = self.HANDSFREE, True
            self.handsfree()
        elif self.state == self.HANDSFREE:
            self.state = self.SWALLOW
            self.stop()

    def release(self, t):
        self.down = False
        if self.state == self.HOLDING:
            if t - self.t_press >= self.hold:
                self.state = self.IDLE
                self.stop()
            else:                     # short tap: wait for a possible 2nd tap
                self.state, self.deadline = self.WAIT2, t + self.double
        elif self.state == self.HANDSFREE and self.ignore_release:
            self.ignore_release = False
        elif self.state == self.SWALLOW:
            self.state = self.IDLE

    def click(self):
        """Overlay pill clicked: toggle hands-free recording."""
        if self.state == self.IDLE:
            self.state, self.ignore_release = self.HANDSFREE, False
            self.start()
            self.handsfree()
        elif self.state == self.HANDSFREE:
            self.state = self.IDLE
            self.stop()

    def other_key(self):
        """Another key pressed while a modifier hotkey is down (e.g. Alt+Tab): abort."""
        if self.state in (self.HOLDING, self.WAIT2):
            self.discard()
            self.state = self.SWALLOW if self.down else self.IDLE

    def reset(self):
        """Hotkey changed: drop any recording in progress and start clean."""
        if self.state in (self.HOLDING, self.WAIT2, self.HANDSFREE):
            self.discard()
        self.state, self.down, self.ignore_release = self.IDLE, False, False

    def timeout(self, now):
        """Seconds until the double-tap window closes, or None if nothing is pending."""
        return max(0.0, self.deadline - now) if self.state == self.WAIT2 else None

    def expire(self, now):
        if self.state == self.WAIT2 and now >= self.deadline:
            self.state = self.IDLE
            self.discard()


class HotkeyDriver:
    """One worker thread that feeds time-stamped events to the FSM strictly in order."""

    def __init__(self, fsm: HotkeyFSM, on_error=None):
        self.fsm, self.q, self.on_error = fsm, queue.Queue(), on_error
        threading.Thread(target=self._loop, daemon=True).start()

    def feed(self, kind: str):
        """kind: press | release | click | other. Stamped now, i.e. when the OS delivered it."""
        self.q.put((kind, time.monotonic()))

    def _loop(self):
        while True:
            try:
                kind, t = self.q.get(timeout=self.fsm.timeout(time.monotonic()))
            except queue.Empty:
                kind, t = "expire", time.monotonic()
            try:
                if kind == "press":
                    self.fsm.press(t)
                elif kind == "release":
                    self.fsm.release(t)
                elif kind == "click":
                    self.fsm.click()
                elif kind == "other":
                    self.fsm.other_key()
                elif kind == "expire":
                    self.fsm.expire(t)
                elif kind == "reset":
                    self.fsm.reset()
            except Exception as e:                      # never let a callback kill the hotkey thread
                if self.on_error:
                    self.on_error(e)
