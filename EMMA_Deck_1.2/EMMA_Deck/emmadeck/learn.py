"""Mod de invatare: apesi/rotesti fiecare control o data, aplicatia isi noteaza codurile."""
import queue
import threading
import time

from . import midi_io
from .engine import key_of, raw_value

# (id, text de aratat, tip, actiune)
KNOBS = [
    ("Temperature", "Temperature", "slider"), ("Tint", "Tint", "slider"),
    ("Vibrance", "Vibrance", "slider"), ("Saturation", "Saturation", "slider"),
    ("Contrast", "Contrast", "slider"), ("Clarity", "Clarity", "slider"),
    ("Shadows", "Shadows", "slider"), ("Highlights", "Highlights", "slider"),
    ("Exposure", "Exposure", "slider"), ("Blacks", "Blacks", "slider"),
    ("Whites", "Whites", "slider"),
]
COLORS = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"]
BUTTONS = [
    ("Hue", "butonul HUE", {"type": "mode", "value": "hue"}),
    ("Sat", "butonul SAT", {"type": "mode", "value": "sat"}),
    ("Lum", "butonul LUM", {"type": "mode", "value": "lum"}),
    ("Undo", "butonul UNDO", {"type": "keys", "combo": "ctrl+z"}),
    ("Redo", "butonul REDO", {"type": "keys", "combo": "ctrl+shift+z"}),
    ("BeforeAfter", "butonul BEFORE/AFTER", {"type": "keys", "combo": "\\"}),
    ("Copy", "butonul COPY", {"type": "keys", "combo": "ctrl+shift+c"}),
    ("Paste", "butonul PASTE", {"type": "keys", "combo": "ctrl+shift+v"}),
    ("Export", "butonul EXPORT", {"type": "keys", "combo": "ctrl+shift+e"}),
    ("Prev", "sageata STANGA", {"type": "lr", "cmd": "prev"}),
    ("Next", "sageata DREAPTA", {"type": "lr", "cmd": "next"}),
] + [("Star%d" % i, "butonul de stea %d (randul Star Rating, de la stanga)" % i,
      {"type": "lr", "cmd": "rate", "arg": str(i)}) for i in range(1, 6)]


def _collect(q, first, window):
    """Aduna toate valorile aceluiasi control cateva zeci de ms dupa primul mesaj."""
    vals = [raw_value(first)]
    k = key_of(first)
    end = time.time() + window
    while time.time() < end:
        try:
            m = q.get(timeout=0.05)
        except queue.Empty:
            continue
        if key_of(m) == k:
            vals.append(raw_value(m))
    return vals


def detect_encoding(vals):
    """twos: valori doar langa 0 si 127; offset: doar langa 64; altfel absolut."""
    if all(v <= 8 or v >= 120 for v in vals):
        return "twos"
    if all(56 <= v <= 72 for v in vals):
        return "offset"
    return "abs"


def run(port_name, profile, log=print, save=None):
    q = queue.Queue()
    typed = queue.Queue()

    def stdin_reader():
        while True:
            try:
                typed.put(input().strip().lower())
            except EOFError:
                return

    threading.Thread(target=stdin_reader, daemon=True).start()
    port = midi_io.open_input(port_name, q.put)
    binds = list(profile.get("bindings", []))
    used = {b["key"]: b["id"] for b in binds}
    have = {b["id"] for b in binds}

    def drain():
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                return

    def wait(kind_text, want_button):
        drain()
        while not typed.empty():
            typed.get_nowait()   # Enter-uri apasate din greseala inainte nu mai conteaza
        print("\n>> %s   (s + Enter = sari peste, q + Enter = gata)" % kind_text)
        while True:
            try:
                t = typed.get_nowait()
                if t == "q":
                    return "quit", None
                if t == "s":
                    return "skip", None
                continue
            except queue.Empty:
                pass
            try:
                m = q.get(timeout=0.05)
            except queue.Empty:
                continue
            if key_of(m) is None or m.type == "note_off":
                continue
            if want_button and raw_value(m) == 0:
                continue
            return "ok", m

    def add(id_, msg, enc, action, sens=None):
        k = key_of(msg)
        if k in used:
            print("   ! Atentie: %s e deja folosit de '%s'. Il suprascriu." % (k, used[k]))
            binds[:] = [b for b in binds if b["key"] != k]
        used[k] = id_
        b = {"id": id_, "key": k, "enc": enc, "action": action}
        if sens:
            b["sens"] = sens
        binds.append(b)
        print("   OK: %s -> %s (%s)" % (id_, k, enc))
        profile["bindings"] = binds
        if save:
            save(profile)   # salvat dupa fiecare pas: nu pierzi nimic daca inchizi fereastra

    done = False
    for id_, label, _ in KNOBS:
        if id_ in have:
            continue
        st, m = wait("ROTESTE de cateva ori butonul %s (dreapta, apoi stanga)" % label, False)
        if st == "quit":
            done = True
            break
        if st == "skip":
            continue
        enc = detect_encoding(_collect(q, m, 1.2))
        add(id_, m, enc, {"type": "slider", "param": id_})
    if not done:
        for c in COLORS:
            if "HSL_" + c in have:
                continue
            st, m = wait("MISCA sliderul culorii %s (P%d) in sus si in jos" % (c, COLORS.index(c) + 1), False)
            if st == "quit":
                done = True
                break
            if st == "skip":
                continue
            enc = detect_encoding(_collect(q, m, 1.2))
            add("HSL_" + c, m, enc, {"type": "hsl", "color": c})
    if not done:
        for id_, label, action in BUTTONS:
            if id_ in have:
                continue
            st, m = wait("APASA %s" % label, True)
            if st == "quit":
                break
            if st == "skip":
                continue
            add(id_, m, "button", action)
    port.close()
    profile["bindings"] = binds
    return profile
