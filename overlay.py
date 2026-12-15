"""Floating status pill, anti-aliased (native Windows layered window, per-pixel alpha).

States:  idle (tiny grey pill, grows into a 'Click to dictate' button on hover) |
         recording (red live level bars) | handsfree (blue bars) | working (amber dots, or "2/9" progress)
Drag the pill with the mouse to park it anywhere on any monitor; a plain click still starts/stops dictation.
The window never takes focus (WS_EX_NOACTIVATE); fully transparent pixels are click-through,
so only the pill itself can be clicked. set_state()/stop() are safe from any thread.
"""
import collections
import ctypes
import logging
import math
import queue
import time
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageFilter, ImageFont

log = logging.getLogger("dictate")
user32, gdi32, kernel32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


def _sig(fn, restype, *argtypes):
    fn.restype, fn.argtypes = restype, list(argtypes)


_sig(user32.DefWindowProcW, LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_sig(user32.CreateWindowExW, wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
     wintypes.HINSTANCE, wintypes.LPVOID)
_sig(user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(user32.ShowWindow, wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_sig(user32.SetTimer, ctypes.c_size_t, wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p)
_sig(user32.GetMessageW, ctypes.c_int, ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_sig(user32.TranslateMessage, wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(wintypes.MSG))
_sig(user32.PostQuitMessage, None, ctypes.c_int)
_sig(user32.DestroyWindow, wintypes.BOOL, wintypes.HWND)
_sig(user32.GetDC, wintypes.HDC, wintypes.HWND)
_sig(user32.LoadCursorW, wintypes.HANDLE, wintypes.HINSTANCE, ctypes.c_void_p)
_sig(user32.SetCursor, wintypes.HANDLE, wintypes.HANDLE)
_sig(user32.GetCursorPos, wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
_sig(user32.UpdateLayeredWindow, wintypes.BOOL, wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
     ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF,
     ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD)
_sig(gdi32.CreateCompatibleDC, wintypes.HDC, wintypes.HDC)
_sig(gdi32.CreateDIBSection, wintypes.HBITMAP, wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
     ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD)
_sig(gdi32.SelectObject, wintypes.HANDLE, wintypes.HDC, wintypes.HANDLE)
_sig(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
_sig(user32.SetCapture, wintypes.HWND, wintypes.HWND)
_sig(user32.ReleaseCapture, wintypes.BOOL)
_sig(user32.SetWindowPos, wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, wintypes.UINT)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)

COLORS = {"recording": (255, 69, 58), "handsfree": (10, 132, 255), "working": (255, 176, 32)}
PILL_DARK, PILL_IDLE = (28, 28, 30, 245), (118, 118, 128, 235)


class Overlay:
    SS = 3                                   # supersampling for crisp edges

    def __init__(self, get_level, show_idle=True, on_click=None, pos=None, on_move=None):
        """pos: saved (x, y) of the window's top-left corner, or None for bottom-centre.
        on_move(x, y) is called once when the user finishes dragging the pill."""
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
        try:
            self.s = user32.GetDpiForSystem() / 96
        except Exception:
            self.s = 1.0
        self.get_level, self.show_idle, self.on_click = get_level, show_idle, on_click
        self.on_move, self.drag, self.dragged, self.progress = on_move, None, False, ""
        self.q = queue.Queue()
        self.state, self.hover = "idle", False
        self.hist = collections.deque([0.0] * 9, maxlen=9)
        self.w, self.h = self._target_w(), 7 * self.s
        self.t0, self.last_sig = time.time(), None
        self.W, self.H = int(190 * self.s), int(48 * self.s)
        try:
            self.font = ImageFont.truetype("segoeui.ttf", int(12.5 * self.s * self.SS))
        except Exception:
            self.font = ImageFont.load_default()

        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        r = RECT()
        user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)          # work area (excludes taskbar)
        self.default_pos = ((r.l + r.r - self.W) // 2, r.b - self.H - int(10 * self.s))
        self.win_x, self.win_y = self.default_pos
        if pos:
            try:                                                          # ignore a spot that is now off-screen
                x, y = int(pos[0]), int(pos[1])
                if (x, y) == self._clamp(x, y):
                    self.win_x, self.win_y = x, y
            except Exception:
                pass

        self._wndproc = WNDPROC(self._proc)                               # keep a reference alive
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc, wc.hInstance = self._wndproc, hinst
        wc.hCursor = user32.LoadCursorW(None, 32649)                      # IDC_HAND
        wc.lpszClassName = "LocalDictationPill"
        user32.RegisterClassW(ctypes.byref(wc))
        # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE ; popup, never takes focus
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x8 | 0x80 | 0x08000000, wc.lpszClassName, "dictation",
                                           0x80000000, self.win_x, self.win_y, self.W, self.H,
                                           None, None, hinst, None)
        if not self.hwnd:
            raise OSError("could not create overlay window")
        # 32-bit top-down bitmap the frames are drawn into
        bmi = BITMAPINFOHEADER(40, self.W, -self.H, 1, 32, 0, 0, 0, 0, 0, 0)
        self.screen_dc = user32.GetDC(None)
        self.mem_dc = gdi32.CreateCompatibleDC(self.screen_dc)
        bits = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(self.screen_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        gdi32.SelectObject(self.mem_dc, self.hbmp)
        self.bits = bits.value
        self._tick(force=True)
        user32.ShowWindow(self.hwnd, 4)                                   # SW_SHOWNOACTIVATE
        user32.SetTimer(self.hwnd, 1, 33, None)

    # ---------- public, thread-safe ----------
    def set_state(self, state):
        self.q.put(state)

    def set_progress(self, text):
        """Short text shown instead of the dots while working (e.g. '3/12'). '' = dots."""
        self.q.put(("progress", text))

    def reset_position(self):
        self.q.put(("pos", None))

    def stop(self):
        self.q.put("__quit__")

    def _clamp(self, x, y):
        """Keep the whole window inside the virtual screen (all monitors)."""
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        return (max(vx, min(x, vx + vw - self.W)), max(vy, min(y, vy + vh - self.H)))

    def run(self):
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    # ---------- window procedure ----------
    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x113:                                  # WM_TIMER
                self._tick()
                return 0
            if msg == 0x201:                                  # WM_LBUTTONDOWN -> maybe the start of a drag
                p = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(p))
                self.drag, self.dragged = (p.x, p.y, self.win_x, self.win_y), False
                user32.SetCapture(hwnd)
                return 0
            if msg == 0x200 and self.drag:                    # WM_MOUSEMOVE with the button held
                p = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(p))
                dx, dy = p.x - self.drag[0], p.y - self.drag[1]
                if not self.dragged and max(abs(dx), abs(dy)) > 4 * self.s:
                    self.dragged = True
                if self.dragged:
                    self.win_x, self.win_y = self._clamp(self.drag[2] + dx, self.drag[3] + dy)
                    self._present(self._render())
                return 0
            if msg == 0x202:                                  # WM_LBUTTONUP -> end of drag, or a click
                was_drag, had_down = self.dragged, self.drag is not None
                self.drag, self.dragged = None, False
                user32.ReleaseCapture()
                if was_drag:
                    if self.on_move:
                        self.on_move(self.win_x, self.win_y)
                elif had_down and self.on_click and self.state in ("idle", "recording", "handsfree"):
                    self.on_click()
                return 0
            if msg == 0x215:                                  # WM_CAPTURECHANGED -> drag cancelled
                self.drag, self.dragged = None, False
                return 0
            if msg == 0x21:                                   # WM_MOUSEACTIVATE -> never activate
                return 3
            if msg == 0x20 and self.state != "working":       # WM_SETCURSOR -> hand over the pill
                user32.SetCursor(user32.LoadCursorW(None, 32649))
                return 1
            if msg == 0x02:                                   # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
        except Exception as e:
            log.info(f"[overlay] {e}")
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    # ---------- state / animation ----------
    def _target_w(self):
        key = "hover" if (self.state == "idle" and self.hover) else self.state
        if key == "working" and self.progress:
            return 96 * self.s
        return {"idle": 34, "hover": 124, "recording": 96, "handsfree": 96, "working": 66}[key] * self.s

    def _cursor_over_pill(self):
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        s = self.s
        cx, cy = self.win_x + self.W / 2, self.win_y + self.H / 2
        return abs(p.x - cx) <= max(self.w / 2, 17 * s) + 8 * s and abs(p.y - cy) <= 15 * s

    def _tick(self, force=False):
        quit_now = False
        while True:
            try:
                st = self.q.get_nowait()
            except queue.Empty:
                break
            if st == "__quit__":
                quit_now = True
            elif isinstance(st, tuple):
                if st[0] == "progress":
                    self.progress = st[1] or ""
                elif st[0] == "pos":
                    self.win_x, self.win_y = self.default_pos
                    force = True
            else:
                self.state, self.t0, self.progress = st, time.time(), ""
        if quit_now:
            user32.DestroyWindow(self.hwnd)
            return
        self.ticks = getattr(self, "ticks", 0) + 1
        if self.ticks % 30 == 0:                                         # about once a second
            force = self._keep_visible() or force
        s = self.s
        self.hover = self.state == "idle" and (self.dragged or self._cursor_over_pill())
        self.w += (self._target_w() - self.w) * 0.4
        target_h = 28 * s if self.hover else (30 * s if self.state != "idle" else 7 * s)
        self.h += (target_h - self.h) * 0.4
        animated = self.state != "idle"
        if animated:
            self.hist.append(min(1.0, float(self.get_level() or 0) * 14))
        sig = (self.state, round(self.w), round(self.h), self.hover)
        if animated or force or sig != self.last_sig:                    # idle pill only redraws on change
            self.last_sig = sig
            self._present(self._render())

    def _keep_visible(self):
        """Windows can silently drop a topmost window below others (another topmost app, the taskbar or
        Start menu being raised, a full-screen app, Explorer restarting) or leave it off-screen after a
        monitor change. Re-assert it on top, and pull it back on-screen if its spot no longer exists.
        Returns True if the pill was moved and needs redrawing."""
        # HWND_TOPMOST, NOSIZE | NOMOVE | NOACTIVATE | SHOWWINDOW: never steals focus
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)
        if self.drag:
            return False
        if (self.win_x, self.win_y) != self._clamp(self.win_x, self.win_y):
            r = self._work_area()
            self.default_pos = ((r[0] + r[2] - self.W) // 2, r[3] - self.H - int(10 * self.s))
            self.win_x, self.win_y = self.default_pos
            return True
        return False

    def _work_area(self):
        class RECT(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        r = RECT()
        user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
        return r.l, r.t, r.r, r.b

    # ---------- drawing ----------
    def _shapes(self):
        """Pill, bars and dots in 1x device pixels, relative to the window."""
        s, cx, cy = self.s, self.W / 2, self.H / 2
        t = time.time() - self.t0
        pill = (cx - self.w / 2, cy - self.h / 2, cx + self.w / 2, cy + self.h / 2)
        bars, dots = [], []
        if self.state in ("recording", "handsfree"):
            for i, v in enumerate(self.hist):
                hh = (3 + 17 * v * (0.75 + 0.25 * math.sin(t * 9 + i))) * s
                x = cx + (i - 4) * 9 * s
                bars.append((x - 1.5 * s, cy - hh / 2, x + 1.5 * s, cy + hh / 2))
        elif self.state == "working" and not self.progress:
            for i in range(3):
                a = 0.5 + 0.5 * math.sin(t * 8 - i * 0.9)
                r = (3 + 2.2 * a) * s
                dots.append((cx + (i - 1) * 14 * s, cy, r))
        return pill, bars, dots

    def _render(self):
        s, SS, W, H = self.s, self.SS, self.W, self.H
        pill, bars, dots = self._shapes()
        showing = self.show_idle or self.hover or self.h > 8 * s or self.state != "idle"
        if not showing:
            return Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dark = self.state != "idle" or self.h > 12 * s
        color = COLORS.get(self.state, (235, 235, 240))

        # 1x layers: soft shadow under the pill and a glow behind the bars/dots
        base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sh).rounded_rectangle((pill[0], pill[1] + 2 * s, pill[2], pill[3] + 2 * s),
                                             radius=(pill[3] - pill[1]) / 2, fill=140)
        sh = sh.filter(ImageFilter.GaussianBlur(3.2 * s)).point(lambda v: int(v * 0.55))
        base.paste((0, 0, 0, 255), (0, 0), sh)
        if bars or dots:
            gl = Image.new("L", (W, H), 0)
            gd = ImageDraw.Draw(gl)
            for b in bars:
                gd.rounded_rectangle(b, radius=1.5 * s, fill=255)
            for x, y, r in dots:
                gd.ellipse((x - r, y - r, x + r, y + r), fill=255)
            gl = gl.filter(ImageFilter.GaussianBlur(3.5 * s)).point(lambda v: int(v * 0.6))
            glow = Image.new("RGBA", (W, H), color + (0,))
            glow.putalpha(gl)
            base = Image.alpha_composite(base, glow)

        # crisp shapes drawn at SS x, then averaged down = anti-aliased edges
        big = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        k = SS
        ph = (pill[3] - pill[1]) * k
        d.rounded_rectangle([c * k for c in pill], radius=ph / 2, fill=PILL_DARK if dark else PILL_IDLE,
                            outline=(255, 255, 255, 46) if dark else None, width=max(1, int(0.9 * k)))
        for b in bars:
            d.rounded_rectangle([c * k for c in b], radius=1.5 * s * k, fill=color + (255,))
        for x, y, r in dots:
            d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=color + (255,))
        if self.state == "idle" and self.h > 20 * s and self.w > 100 * s:
            self._hover_label(d, k)
        if self.state == "working" and self.progress and self.w > 80 * s:
            d.text((W / 2 * k, H / 2 * k), self.progress, font=self.font, fill=color + (255,), anchor="mm")
        return Image.alpha_composite(base, big.resize((W, H), Image.LANCZOS))

    def _hover_label(self, d, k):
        """Mic glyph + 'Click to dictate', centred in the expanded pill."""
        s, cx, cy = self.s, self.W / 2, self.H / 2
        u, ink = s * k, (235, 235, 240, 255)
        text = "Click to dictate"
        tw = d.textlength(text, font=self.font)
        group = 12 * u + 8 * u + tw
        mx = cx * k - group / 2 + 6 * u
        d.rounded_rectangle((mx - 3.2 * u, cy * k - 8 * u, mx + 3.2 * u, cy * k + 2.5 * u), radius=3.2 * u, fill=ink)
        d.arc((mx - 6 * u, cy * k - 5 * u, mx + 6 * u, cy * k + 6.5 * u), 0, 180, fill=ink, width=max(1, int(1.6 * u)))
        d.line((mx, cy * k + 6.5 * u, mx, cy * k + 9.5 * u), fill=ink, width=max(1, int(1.6 * u)))
        d.line((mx - 3 * u, cy * k + 9.5 * u, mx + 3 * u, cy * k + 9.5 * u), fill=ink, width=max(1, int(1.6 * u)))
        d.text((mx + 12 * u, cy * k), text, font=self.font, fill=ink, anchor="lm")

    def _present(self, img):
        import numpy as np
        arr = np.asarray(img, dtype=np.uint8)                              # RGBA, straight alpha
        a = arr[..., 3:4].astype(np.float32) / 255
        out = np.empty((self.H, self.W, 4), np.uint8)
        out[..., :3] = (arr[..., [2, 1, 0]] * a).astype(np.uint8)          # premultiplied BGR
        out[..., 3] = arr[..., 3]
        ctypes.memmove(self.bits, out.ctypes.data, out.nbytes)
        pos, size, src = wintypes.POINT(self.win_x, self.win_y), wintypes.SIZE(self.W, self.H), wintypes.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, 255, 1)                                # AC_SRC_OVER, per-pixel alpha
        user32.UpdateLayeredWindow(self.hwnd, self.screen_dc, ctypes.byref(pos), ctypes.byref(size),
                                   self.mem_dc, ctypes.byref(src), 0, ctypes.byref(blend), 2)
