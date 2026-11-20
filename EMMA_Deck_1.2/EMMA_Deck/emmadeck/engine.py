"""Motorul: mesaj MIDI de la Loupedeck+ -> actiune (Lightroom / taste)."""
import queue
import threading
import time

from . import midi_io

HSL_PREFIX = {"hue": "HueAdjustment", "sat": "SaturationAdjustment", "lum": "LuminanceAdjustment"}
DEFAULT_SENS = 0.004   # fractiune din intervalul parametrului per "click" de knob


def key_of(msg):
    """Identitate stabila a unui control: 'cc:0:12', 'note:0:40', 'pitch:3'."""
    t = msg.type
    if t == "control_change":
        return "cc:%d:%d" % (msg.channel, msg.control)
    if t in ("note_on", "note_off"):
        return "note:%d:%d" % (msg.channel, msg.note)
    if t == "pitchwheel":
        return "pitch:%d" % msg.channel
    if t == "program_change":
        return "pc:%d:%d" % (msg.channel, msg.program)
    return None


def raw_value(msg):
    if msg.type == "control_change":
        return msg.value
    if msg.type in ("note_on", "note_off"):
        return msg.velocity if msg.type == "note_on" else 0
    if msg.type == "pitchwheel":
        return msg.pitch
    return 0


def decode_delta(value, enc):
    """Knob relativ -> numar de click-uri cu semn."""
    if enc == "twos":      # 1 = +1, 127 = -1
        return value if value < 64 else value - 128
    if enc == "offset":    # 64 = zero
        return value - 64
    raise ValueError(enc)


class Engine:
    def __init__(self, profile, lr, keys_press, log=print):
        self.lr, self.keys_press, self.log = lr, keys_press, log
        self.mode = "hue"
        self.dial = "nav"       # "nav" = foto urmatoare/precedenta, "crop" = rotesc cropul
        self.reload(profile)

    def reload(self, profile):
        self.binds = {b["key"]: b for b in profile.get("bindings", [])}
        new = float(profile.get("crop_fit", 1.0))
        changed = getattr(self, "crop_fit", None) != new
        self.crop_fit = new
        if changed and getattr(self, "dial", "nav") == "crop":
            self.lr.line("cropcfg %.3f" % new)

    # ---- intrare ----
    def handle(self, msg):
        k = key_of(msg)
        b = self.binds.get(k)
        if not b:
            return
        try:
            self._dispatch(b, msg)
        except Exception as e:  # o actiune stricata nu trebuie sa opreasca restul
            self.log("eroare la %s: %r" % (b.get("id", k), e))

    def _dispatch(self, b, msg):
        enc = b.get("enc", "button")
        a = b["action"]
        v = raw_value(msg)
        if enc == "button":
            if v > 0:
                self._press(a)
        elif enc in ("twos", "offset"):
            d = decode_delta(v, enc)
            if d:
                self._turn(a, d, b.get("sens"))
        elif enc == "abs":
            norm = (v + 8192) / 16383.0 if msg.type == "pitchwheel" else v / 127.0
            self._level(a, norm)

    # ---- actiuni ----
    def _param(self, a):
        if a["type"] == "hsl":
            return HSL_PREFIX[self.mode] + a["color"]
        return a["param"]

    def _turn(self, a, d, sens):
        t = a["type"]
        if t in ("slider", "hsl"):
            self.lr.inc(self._param(a), d * (sens or a.get("sens") or DEFAULT_SENS))
        elif t == "nav":
            self.lr.line("next" if d > 0 else "prev")
        elif t == "dial":
            if self.dial == "crop":
                self.lr.inc("CropAngle", d * (sens or a.get("sens") or 0.003))
            else:
                self.lr.line("next" if d > 0 else "prev")
        elif t == "cropzoom":
            self.lr.inc("__cropzoom", d * (sens or a.get("sens") or DEFAULT_SENS))
        elif t == "keys2":
            self.keys_press(a["cw"] if d > 0 else a["ccw"])

    def _level(self, a, norm):
        if a["type"] in ("slider", "hsl"):
            self.lr.setn(self._param(a), norm)

    def _press(self, a):
        t = a["type"]
        if t == "arrow":                       # nu esti in crop: stanga/dreapta schimba poza
            d = a["dir"]
            if self.dial == "crop":
                self.lr.line("cropmove " + d)
            elif d in ("left", "right"):
                self.lr.line("prev" if d == "left" else "next")
            return
        if self.dial == "crop" and t == "lr" and a.get("cmd") in ("prev", "next"):
            self.lr.line("cropmove " + ("left" if a["cmd"] == "prev" else "right"))
            return
        if t == "mode":
            self.mode = a["value"]
            self.log("mod HSL: %s" % self.mode)
        elif t == "crop":
            v = a.get("value", "toggle")
            on = (self.dial != "crop") if v == "toggle" else (v == "on")
            self.dial = "crop" if on else "nav"
            self.lr.line("tool crop" if on else "tool loupe")
            if on:
                self.lr.line("cropcfg %.3f" % self.crop_fit)
            self.log("dial: %s" % ("crop" if on else "foto"))
        elif t == "reset":
            self.lr.line("reset %s" % self._param(a))
        elif t == "lr":
            arg = a.get("arg")
            self.lr.line("%s %s" % (a["cmd"], arg) if arg else a["cmd"])
        elif t == "keys":
            self.keys_press(a["combo"])
        elif t in ("slider", "hsl"):
            self.lr.line("reset %s" % self._param(a))


class MidiRunner:
    """Deschide Loupedeck+, citeste, si se reconecteaza singur daca e scos/bagat in USB."""

    def __init__(self, match, on_msg, log=print):
        self.match, self.on_msg, self.log = match.lower(), on_msg, log
        self._stop = threading.Event()
        self.q = queue.Queue()

    def stop(self):
        self._stop.set()

    def _find(self):
        for n in midi_io.get_input_names():
            if self.match in n.lower():
                return n
        return None

    def run(self):
        port, name = None, None
        while not self._stop.is_set():
            if port is None:
                name = self._find()
                if name is None:
                    time.sleep(1.0)
                    continue
                try:
                    port = midi_io.open_input(name, self.q.put)
                    self.log("MIDI: conectat la '%s'" % name)
                except Exception as e:
                    self.log("MIDI: nu pot deschide '%s' (%s)" % (name, e))
                    port = None
                    time.sleep(2.0)
                    continue
            try:
                msg = self.q.get(timeout=0.5)
                self.on_msg(msg)
            except queue.Empty:
                pass
            if port is not None and self._find() != name:
                self.log("MIDI: Loupedeck deconectat, astept sa revina...")
                try:
                    port.close()
                except Exception:
                    pass
                port = None
        if port:
            port.close()
