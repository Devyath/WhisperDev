"""Smooth, pixel-snapped logo drawing shared by the .ico file and the tray icon.

Each size is drawn separately (bars snapped to whole pixels, fewer bars on tiny sizes) at 4-8x
resolution and then downsampled, so edges are anti-aliased and small sizes stay crisp.
"""
import io
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BRAND = ((128, 96, 255), (38, 22, 128))            # violet -> deep indigo
STATES = {
    "idle": ((96, 96, 108), (52, 52, 62)),
    "recording": ((255, 96, 84), (196, 36, 28)),
    "handsfree": ((64, 160, 255), (10, 92, 214)),
    "working": ((255, 196, 64), (224, 140, 0)),
}


def _squircle_mask(S: int, margin: int, power: float = 5.0) -> np.ndarray:
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    c, r = (S - 1) / 2, S / 2 - margin
    return ((np.abs((x - c) / r) ** power + np.abs((y - c) / r) ** power) <= 1.0).astype(np.float32)


def _gradient(S: int, c0, c1) -> np.ndarray:
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    t = (x * 0.35 + y * 0.9) / (S * 1.25)
    c0, c1 = np.array(c0, np.float32), np.array(c1, np.float32)
    return c0 + (c1 - c0) * t[..., None]


def render_tile(size: int, palette=BRAND, bars: int | None = None) -> Image.Image:
    """Rounded 'squircle' tile with a white sound-wave, drawn crisp at exactly `size` px."""
    if bars is None:
        bars = 5 if size <= 32 else 7
    ss = 8 if size <= 64 else 4
    S = size * ss
    margin = max(1, round(size * 0.035)) * ss

    rgb = _gradient(S, *palette)
    # soft top light (subtle, per Windows icon guidance) clipped to the tile
    top = np.clip(1 - np.mgrid[0:S, 0:S][0].astype(np.float32) / (S * 0.5), 0, 1) ** 1.5 * 0.16
    rgb = rgb + (255 - rgb) * top[..., None]
    alpha = _squircle_mask(S, margin) * 255
    tile = Image.fromarray(np.dstack([rgb.clip(0, 255), alpha]).astype(np.uint8), "RGBA")

    # pixel-snapped bar geometry (in output pixels)
    w = max(2, round(size * 0.075))
    gap = max(1, round(size * 0.05))
    total = bars * w + (bars - 1) * gap
    x0 = (size - total) // 2
    prof = {5: [0.30, 0.62, 1.0, 0.62, 0.30],
            7: [0.22, 0.46, 0.76, 1.0, 0.76, 0.46, 0.22]}[bars]
    maxh = size * 0.54
    cy = size / 2
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    for i, p in enumerate(prof):
        h = max(w, round(maxh * p / 2) * 2)
        bx = x0 + i * (w + gap)
        md.rounded_rectangle((bx * ss, (cy - h / 2) * ss, (bx + w) * ss - 1, (cy + h / 2) * ss - 1),
                             radius=w * ss / 2, fill=255)
    # soft shadow under the bars for definition, then the white bars with a gentle vertical tint
    shadow = Image.new("RGBA", (S, S), (12, 6, 48, 0))
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(max(1, size * 0.02) * ss)).point(lambda v: int(v * 0.45)))
    shadow = shadow.transform((S, S), Image.AFFINE, (1, 0, 0, 0, 1, -max(1, round(size * 0.02)) * ss))
    tile = Image.alpha_composite(tile, shadow)
    g = np.linspace(0, 1, S, dtype=np.float32)[:, None, None]
    tint = (np.array([255, 255, 255], np.float32) * (1 - g) + np.array([218, 210, 255], np.float32) * g)
    tint = np.broadcast_to(tint, (S, S, 3))
    barimg = Image.fromarray(np.dstack([tint, np.zeros((S, S, 1), np.float32)]).astype(np.uint8), "RGBA")
    barimg.putalpha(mask)
    tile = Image.alpha_composite(tile, barimg)
    return tile.resize((size, size), Image.LANCZOS)


def tray_size() -> int:
    try:
        import ctypes
        return max(16, ctypes.windll.user32.GetSystemMetrics(49))   # SM_CXSMICON
    except Exception:
        return 16


_tray_cache: dict = {}


def tray_image(state: str) -> Image.Image:
    if state not in _tray_cache:
        _tray_cache[state] = render_tile(tray_size(), STATES[state], bars=5)
    return _tray_cache[state]


def write_ico(path, sizes=(16, 20, 24, 32, 40, 48, 64, 128, 256)):
    """Write a multi-resolution .ico with a separately drawn, PNG-compressed frame per size."""
    frames = []
    for s in sizes:
        buf = io.BytesIO()
        render_tile(s, BRAND).save(buf, "PNG")
        frames.append((s, buf.getvalue()))
    out = io.BytesIO()
    out.write(struct.pack("<HHH", 0, 1, len(frames)))
    offset = 6 + 16 * len(frames)
    for s, data in frames:
        out.write(struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    for _, data in frames:
        out.write(data)
    with open(path, "wb") as f:
        f.write(out.getvalue())
