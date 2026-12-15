"""Key names <-> Windows virtual-key codes, and parsing/validating a dictation hotkey.

A hotkey is text like  alt_r  |  f9  |  caps_lock  |  ctrl+shift+space .
Keys are written with '+' between them. Modifiers: ctrl, shift, alt, win (any side) or
ctrl_l ctrl_r shift_l shift_r alt_l alt_r win_l win_r (one specific side).
"""

MODS = {"ctrl": {162, 163}, "shift": {160, 161}, "alt": {164, 165}, "win": {91, 92},
        "ctrl_l": {162}, "ctrl_r": {163}, "shift_l": {160}, "shift_r": {161},
        "alt_l": {164}, "alt_r": {165}, "win_l": {91}, "win_r": {92}}
MOD_VKS = {160, 161, 162, 163, 164, 165, 91, 92}
_MOD_ORDER = ["ctrl", "shift", "alt", "win"]

NAMED = {"space": 32, "tab": 9, "enter": 13, "esc": 27, "backspace": 8, "caps_lock": 20,
         "scroll_lock": 145, "pause": 19, "insert": 45, "delete": 46, "home": 36, "end": 35,
         "page_up": 33, "page_down": 34, "menu": 93, "num_lock": 144, "print_screen": 44,
         "left": 37, "up": 38, "right": 39, "down": 40,
         ";": 186, "=": 187, ",": 188, "-": 189, ".": 190, "/": 191, "`": 192,
         "[": 219, "\\": 220, "]": 221, "'": 222,
         "num_multiply": 106, "num_add": 107, "num_subtract": 109, "num_decimal": 110, "num_divide": 111}


def _build():
    k = {n: {v} for n, v in NAMED.items()}
    for i in range(1, 25):
        k[f"f{i}"] = {111 + i}
    for c in "abcdefghijklmnopqrstuvwxyz":
        k[c] = {ord(c.upper())}
    for d in "0123456789":
        k[d] = {ord(d)}
        k[f"num{d}"] = {96 + int(d)}
    k.update({n: set(v) for n, v in MODS.items()})
    return k


KEYS = _build()
VK_NAME = {}
for _n, _v in KEYS.items():
    if len(_v) == 1:
        VK_NAME.setdefault(next(iter(_v)), _n)

_DISP = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "win": "Win", "ctrl_l": "Left Ctrl",
         "ctrl_r": "Right Ctrl", "shift_l": "Left Shift", "shift_r": "Right Shift", "alt_l": "Left Alt",
         "alt_r": "Right Alt", "win_l": "Left Win", "win_r": "Right Win"}

# Combos that would hijack common shortcuts (compared with left/right stripped)
_BLOCKED = {frozenset(s.split("+")) for s in (
    "ctrl+c ctrl+v ctrl+x ctrl+z ctrl+y ctrl+a ctrl+s ctrl+w ctrl+t ctrl+n ctrl+f ctrl+p ctrl+shift+esc "
    "alt+f4 alt+tab alt+esc win+l win+d win+e win+r win+tab ctrl+alt+delete").split()}
_SINGLE_OK = {"alt_r", "ctrl_r", "caps_lock", "scroll_lock", "pause", "insert", "menu", "print_screen", "num_lock"}


def _norm(tok: str) -> str:
    return tok.split("_")[0] if tok in MODS else tok


def display_token(t: str) -> str:
    if t in _DISP:
        return _DISP[t]
    return t.upper() if len(t) == 1 else t.replace("_", " ").title()


def display(spec: str) -> str:
    return " + ".join(display_token(t) for t in spec.split("+") if t)


def spec_from_vks(vks) -> str:
    """Turn the set of keys held together into hotkey text (e.g. {163,32} -> 'ctrl+space')."""
    vks = set(vks)
    if not vks:
        raise ValueError("No key detected.")
    if len(vks) == 1:
        v = next(iter(vks))
        if v not in VK_NAME:
            raise ValueError("That key isn't supported. Try another one.")
        return VK_NAME[v]
    toks = [m for m in _MOD_ORDER if vks & MODS[m]]
    for v in sorted(vks - MOD_VKS):
        if v not in VK_NAME:
            raise ValueError("One of those keys isn't supported. Try another combination.")
        toks.append(VK_NAME[v])
    return "+".join(toks)


def display_vks(vks) -> str:
    try:
        return display(spec_from_vks(vks))
    except ValueError:
        return "…"


class Chord:
    """A validated hotkey. Raises ValueError with a friendly message if it isn't usable."""

    def __init__(self, spec: str):
        toks = [t.strip().lower() for t in spec.replace(" ", "").split("+") if t.strip()]
        if not toks:
            raise ValueError("No key given.")
        for t in toks:
            if t not in KEYS:
                raise ValueError(f"I don't know the key '{t}'. Use names like alt_r, f9, caps_lock, ctrl+shift+space.")
        if len(set(toks)) != len(toks):
            raise ValueError("The same key is listed twice.")
        if len(toks) > 4:
            raise ValueError("Use at most 4 keys together.")
        is_mod = [t in MODS for t in toks]
        has_fkey = any(t.startswith("f") and t[1:].isdigit() for t in toks)

        if len(toks) == 1:
            t = toks[0]
            if t not in _SINGLE_OK and not has_fkey:
                if t in MODS:
                    raise ValueError("A lone Left/any Ctrl, Shift, Alt or Win key would break your normal shortcuts. "
                                     "Choose Right Alt or Right Ctrl, or press a combination like Ctrl+Shift+Space.")
                raise ValueError("A single typing key can't be used (you couldn't type it any more). "
                                 "Use a function key (F1-F24) or a combination like Ctrl+Shift+Space.")
        else:
            if not any(is_mod) and not has_fkey:
                raise ValueError("Combinations need at least one of Ctrl, Shift, Alt or Win (or an F-key).")
            if "win" in {_norm(t) for t in toks} and not has_fkey:
                raise ValueError("Windows uses most Win+key combinations (screenshots, Start menu, snapping...). "
                                 "Choose a combination without the Win key.")
            if frozenset(_norm(t) for t in toks) in _BLOCKED:
                raise ValueError("That combination is used by Windows or most apps (copy, close window...). "
                                 "Pick a different one.")

        self.tokens = toks
        self.spec = "+".join(toks)
        self.label = display(self.spec)
        self.groups = [frozenset(KEYS[t]) for t in toks]
        self.vks = set().union(*self.groups)
        self.has_mod = any(is_mod)
        non_mod = [g for t, g in zip(toks, self.groups) if t not in MODS]
        if non_mod:
            self.suppress_vks = set().union(*non_mod)       # swallow the non-modifier key of a combo
        elif len(toks) == 1:
            self.suppress_vks = set(self.groups[0])          # a lone key (Right Alt...) is swallowed
        else:
            self.suppress_vks = set()                        # modifier-only combos can't be swallowed
