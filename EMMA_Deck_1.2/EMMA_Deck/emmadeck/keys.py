"""Apasari de taste simulate (pentru Premiere, Lightroom si orice alt program)."""

_controller = None
_Key = None
_NAMED = {
    "ctrl": "ctrl", "alt": "alt", "shift": "shift", "cmd": "cmd", "win": "cmd",
    "enter": "enter", "esc": "esc", "tab": "tab", "space": "space",
    "left": "left", "right": "right", "up": "up", "down": "down",
    "delete": "delete", "backspace": "backspace", "home": "home", "end": "end",
    "pageup": "page_up", "pagedown": "page_down",
}
_CHARS = {"plus": "+", "minus": "-", "equals": "="}
for _i in range(1, 13):
    _NAMED["f%d" % _i] = "f%d" % _i


def parse(combo: str):
    """'ctrl+shift+z' -> ['ctrl', 'shift', 'z'] (validare fara pynput)."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        raise ValueError("combinatie goala")
    return parts


def validate(combo: str):
    """Arunca ValueError cu mesaj clar daca o tasta nu exista (ex. 'crop' nu e o tasta)."""
    for part in parse(combo):
        if part not in _NAMED and part not in _CHARS and len(part) != 1:
            raise ValueError("tasta necunoscuta: '%s'. Foloseste de ex: enter, delete, r, z, ctrl+z, plus, minus" % part)
    return True


def _lazy():
    global _controller, _Key
    if _controller is None:
        from pynput.keyboard import Controller, Key  # import tarziu: testele ruleaza fara display
        _controller, _Key = Controller(), Key
    return _controller, _Key


def press(combo: str):
    parts = parse(combo)
    ctl, Key = _lazy()
    objs = []
    for p in parts:
        name = _NAMED.get(p)
        objs.append(getattr(Key, name) if name else _CHARS.get(p, p))
    mods, last = objs[:-1], objs[-1]
    for m in mods:
        ctl.press(m)
    try:
        ctl.press(last)
        ctl.release(last)
    finally:
        for m in reversed(mods):
            ctl.release(m)
