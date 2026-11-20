"""Interfata EMMA Deck in browser: poza aparatului, click pe un control, apesi pe aparat -> se salveaza.

Ruleaza motorul (MIDI -> Lightroom) in acelasi proces, deci orice atribuire merge pe loc.
Doar pe 127.0.0.1.
"""
import json
import re
import threading
from pathlib import Path
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import profile as prof
from .engine import Engine, MidiRunner, key_of, raw_value
from .keys import press, validate
from .learn import detect_encoding
from .lr_client import LightroomClient

VERSION = "1.2.0"
COLORS = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"]

# (id, eticheta, tip, x, y, actiune implicita) - coordonate preluate din poza aparatului
CONTROLS = (
    [("Undo", "Undo", "button", 139, 250, "keys:ctrl+z"), ("Redo", "Redo", "button", 139, 276, "keys:ctrl+shift+z"),
     ("L1", "L1", "button", 140, 303, "none"), ("L2", "L2", "button", 140, 323, "none"), ("L3", "L3", "button", 140, 341, "none"),
     ("CustomMode", "Custom Mode", "button", 202, 250, "none"), ("ClickShift", "Clr/BW", "button", 244, 250, "keys:v"), ("Col", "Col", "button", 140, 367, "none"),
     ("Hue", "Hue", "button", 280, 250, "mode:hue"), ("Sat", "Sat", "button", 280, 276, "mode:sat"),
     ("Lum", "Lum", "button", 280, 302, "mode:lum")]
    + [("P%d" % (i + 1), "P%d %s" % (i + 1, c), "fader", 319 + 32 * i, 290, "hsl:" + c) for i, c in enumerate(COLORS)]
    + [("BeforeAfter", "Before/After", "button", 598, 250, "keys:\\"), ("ScreenMode", "Screen Mode", "button", 634, 250, "none"),
       ("Export", "Export", "button", 669, 250, "keys:ctrl+shift+e"),
       ("Temperature", "Temperature", "knob", 609, 294, "slider:Temperature"), ("Tint", "Tint", "knob", 662, 294, "slider:Tint"),
       ("Contrast", "Contrast", "knob", 335, 365, "slider:Contrast"), ("Clarity", "Clarity", "knob", 390, 365, "slider:Clarity"),
       ("Shadows", "Shadows", "knob", 473, 365, "slider:Shadows"), ("Highlights", "Highlights", "knob", 528, 365, "slider:Highlights"),
       ("Vibrance", "Vibrance", "knob", 582, 348, "slider:Vibrance"), ("Saturation", "Saturation", "knob", 636, 348, "slider:Saturation"),
       ("Exposure", "Exposure", "knob", 363, 420, "slider:Exposure"), ("Blacks", "Blacks", "knob", 446, 420, "slider:Blacks"),
       ("Whites", "Whites", "knob", 504, 420, "slider:Whites"),
       ("D1", "D1", "knob", 279, 337, "none"), ("D2", "D2", "knob", 552, 420, "none"),
       ("Dial", "Control Dial", "knob", 211, 322, "dial"), ("DialPress", "Dial ●", "button", 211, 357, "crop:toggle"),
       ("C3", "C3", "button", 416, 347, "none"), ("C4", "C4", "button", 447, 347, "none")]
    + [("Star%d" % i, "Stea %d" % i, "button", x, 393, "lr:rate:%d" % i) for i, x in zip(range(1, 6), (140, 175, 209, 245, 280))]
    + [("Copy", "Copy", "button", 140, 428, "keys:ctrl+shift+c"), ("Paste", "Paste", "button", 175, 428, "keys:ctrl+shift+v"),
       ("Fn", "Fn", "button", 209, 428, "none"), ("C1", "C1", "button", 245, 428, "none"), ("C2", "C2", "button", 280, 428, "none"),
       ("C5", "C5", "button", 598, 393, "none"), ("C6", "C6", "button", 669, 393, "none"),
       ("Up", "Sus", "button", 633, 393, "arrow:up"), ("Left", "Stanga", "button", 597, 420, "arrow:left"),
       ("Down", "Jos", "button", 633, 420, "arrow:down"), ("Right", "Dreapta", "button", 669, 420, "arrow:right")]
)
BY_ID = {c[0]: c for c in CONTROLS}
OLD_IDS = dict([("HSL_" + c, "P%d" % (i + 1)) for i, c in enumerate(COLORS)] + [("Prev", "Left"), ("Next", "Right")])

PARAMS = ["CropAngle", "Temperature", "Tint", "Exposure", "Contrast", "Highlights", "Shadows", "Whites", "Blacks",
          "Texture", "Clarity", "Dehaze", "Vibrance", "Saturation",
          "Sharpness", "SharpenRadius", "SharpenDetail", "SharpenEdgeMasking",
          "LuminanceSmoothing", "LuminanceNoiseReductionDetail", "LuminanceNoiseReductionContrast",
          "ColorNoiseReduction", "ColorNoiseReductionDetail", "ColorNoiseReductionSmoothness",
          "GrainAmount", "GrainSize", "GrainFrequency", "PostCropVignetteAmount",
          "ColorGradeBlending", "ColorGradeGlobalHue", "ColorGradeGlobalSat", "ColorGradeGlobalLum",
          "ColorGradeMidtoneHue", "ColorGradeMidtoneSat", "ColorGradeMidtoneLum",
          "ColorGradeShadowLum", "ColorGradeHighlightLum",
          "SplitToningShadowHue", "SplitToningShadowSaturation", "SplitToningHighlightHue",
          "SplitToningHighlightSaturation", "SplitToningBalance"]
CHOICES_TURN = ([("Nimic", "none"), ("CROP ZOOM: cat de mult strang cropul (rotesti)", "cropzoom"), ("DIAL: foto urmatoare/precedenta + rotesc crop (cu buton Crop)", "dial")] + [("Lightroom: " + p, "slider:" + p) for p in PARAMS]
                + [("Culoare (HSL): " + c, "hsl:" + c) for c in COLORS] + [("Foto urmatoare / precedenta", "nav")])
CHOICES_PRESS = ([("Nimic", "none"), ("Mod HSL: Hue", "mode:hue"), ("Mod HSL: Sat", "mode:sat"), ("Mod HSL: Lum", "mode:lum"),
                  ("Foto precedenta", "lr:prev"), ("Foto urmatoare", "lr:next"),
                  ("Sageata SUS (muta cropul)", "arrow:up"), ("Sageata JOS (muta cropul)", "arrow:down"),
                  ("Sageata STANGA (poza / muta cropul)", "arrow:left"), ("Sageata DREAPTA (poza / muta cropul)", "arrow:right"), ("Flag: Pick", "lr:flag:pick"),
                  ("Flag: Reject", "lr:flag:reject"), ("Fara flag", "lr:flag:none")]
                 + [("Rating %d stele" % i, "lr:rate:%d" % i) for i in range(0, 6)]
                 + [("Eticheta rosie", "lr:label:red"), ("Eticheta galbena", "lr:label:yellow"),
                    ("Eticheta verde", "lr:label:green"), ("Eticheta albastra", "lr:label:blue")]
                 + [("Reseteaza: " + p, "reset:" + p) for p in PARAMS]
                 + [("Tasta: Undo (Ctrl+Z)", "keys:ctrl+z"), ("Tasta: Redo (Ctrl+Shift+Z)", "keys:ctrl+shift+z"),
                    ("Tasta: Before/After (\\)", "keys:\\"), ("Tasta: Copy setari", "keys:ctrl+shift+c"),
                    ("Tasta: Paste setari", "keys:ctrl+shift+v"), ("Tasta: Export", "keys:ctrl+shift+e"),
                    ("CROP: porneste (dialul roteste cropul)", "crop:on"), ("CROP: opreste (dialul schimba pozele)", "crop:off"),
                    ("CROP: comuta pornit/oprit", "crop:toggle"), ("Tasta: Enter", "keys:enter"), ("Tasta: Delete", "keys:delete"), ("Tasta: Backspace", "keys:backspace"),
                    ("Tasta: Esc", "keys:esc"), ("Crop (R)", "keys:r"), ("Zoom (Z)", "keys:z"),
                    ("Develop (D)", "keys:d"), ("Library (G)", "keys:g"),
                    ("Color / Alb-negru (V)", "keys:v"), ("Screen Mode (F)", "keys:f"), ("Edit in Photoshop", "keys:ctrl+e"),
                    ("Import foto", "keys:ctrl+shift+i"), ("Reset toate setarile", "keys:ctrl+shift+r"),
                    ("Zoom 1:1 / Fit (Z)", "keys:z"),
                    ("Auto Settings: Tone", "keys:ctrl+u"), ("Auto Settings: White Balance", "keys:ctrl+shift+u"),
                    ("Enhanced Details", "keys:ctrl+alt+i"), ("Arata clipping (J)", "keys:j"),
                    ("Selecteaza tot", "keys:ctrl+a"), ("Paste din precedenta", "keys:ctrl+alt+v"),
                    ("Copy toate setarile", "keys:ctrl+shift+c")])
CHOICES_TURN += [("Zoom +/- (taste + / -)", "keys2:plus|minus"), ("Sageti dreapta / stanga", "keys2:right|left"),
                 ("Sageti sus / jos", "keys2:up|down")]


ALIASES = {"crop": "crop:toggle", "decupare": "crop:toggle", "zoom": "keys:z", "sterge": "keys:delete",
           "undo": "keys:ctrl+z", "redo": "keys:ctrl+shift+z", "intro": "keys:enter", "inapoi": "keys:backspace"}


def spec_to_action(spec):
    p = spec.split(":", 2)
    t = p[0]
    if t == "none":
        return {"type": "none"}
    if t == "slider":
        return {"type": "slider", "param": p[1]}
    if t == "hsl":
        return {"type": "hsl", "color": p[1]}
    if t == "nav":
        return {"type": "nav"}
    if t == "arrow":
        return {"type": "arrow", "dir": p[1]}
    if t == "dial":
        return {"type": "dial"}
    if t == "cropzoom":
        return {"type": "cropzoom"}
    if t == "crop":
        return {"type": "crop", "value": p[1]}
    if t == "mode":
        return {"type": "mode", "value": p[1]}
    if t == "reset":
        return {"type": "reset", "param": p[1]}
    if t == "lr":
        a = {"type": "lr", "cmd": p[1]}
        if len(p) > 2:
            a["arg"] = p[2]
        return a
    if t == "keys":
        combo = spec[5:].strip().lower()
        if combo in ALIASES:
            return spec_to_action(ALIASES[combo])
        validate(combo)
        return {"type": "keys", "combo": combo}
    if t == "keys2":
        cw, _, ccw = spec[6:].strip().lower().partition("|")
        validate(cw); validate(ccw or cw)
        return {"type": "keys2", "cw": cw, "ccw": ccw or cw}
    raise ValueError("actiune necunoscuta: %s" % spec)


def action_to_spec(a):
    t = a.get("type")
    if t == "slider":
        return "slider:" + a["param"]
    if t == "hsl":
        return "hsl:" + a["color"]
    if t == "mode":
        return "mode:" + a["value"]
    if t == "reset":
        return "reset:" + a["param"]
    if t == "lr":
        return "lr:%s:%s" % (a["cmd"], a["arg"]) if a.get("arg") else "lr:" + a["cmd"]
    if t == "keys":
        return "keys:" + a["combo"]
    if t == "crop":
        return "crop:" + a.get("value", "toggle")
    if t == "arrow":
        return "arrow:" + a["dir"]
    if t == "keys2":
        return "keys2:%s|%s" % (a["cw"], a["ccw"])
    return t if t in ("nav", "dial", "cropzoom") else "none"


class App:
    def __init__(self, profile_path=None, log=print, start_io=True):
        self.path, self.log = profile_path, log
        self.lock = threading.RLock()
        self.profile = prof.load(profile_path)
        self.custom = self.profile.setdefault("custom", [])
        for b in self.profile["bindings"]:           # profile vechi -> ids noi
            b["id"] = OLD_IDS.get(b["id"], b["id"])
            if b["id"] in ("Left", "Right", "Up", "Down") and b["action"].get("type") in ("none", "lr"):
                b["action"] = spec_to_action("arrow:" + b["id"].lower())   # sagetile muta cropul cand esti in crop
            try:                                     # repara actiuni gresite salvate (ex. tasta 'crop')
                b["action"] = spec_to_action(action_to_spec(b["action"]))
            except ValueError:
                b["action"] = {"type": "none"}
        self.profile["bindings"] = [b for b in self.profile["bindings"] if b["id"] in BY_ID or self.kind_of(b["id"])]
        self.lr = LightroomClient(self.profile["lr_port"], log=log)
        self.engine = Engine(self.profile, self.lr, press, log)
        self.last_event, self.flash, self.learn, self.result = None, {}, None, None
        self.runner = MidiRunner(self.profile["device_match"], self.on_msg, log)
        if start_io:
            self.lr.start()
            threading.Thread(target=self.runner.run, daemon=True).start()

    def kind_of(self, cid):
        if cid in BY_ID:
            return BY_ID[cid][2]
        c = next((c for c in self.custom if c["id"] == cid), None)
        return c["kind"] if c else None

    # ---------- MIDI ----------
    def on_msg(self, msg):
        k = key_of(msg)
        if k is None:
            return
        v = raw_value(msg)
        with self.lock:
            self.last_event = {"key": k, "val": v, "t": time.time()}
            if self.learn:
                self._learn_event(msg, k, v)
                return
            b = self.engine.binds.get(k)
            if b:
                self.flash[b["id"]] = time.time()
        self.engine.handle(msg)

    def _learn_event(self, msg, k, v):
        kind = self.learn["quick"]["kind"] if self.learn.get("quick") else self.kind_of(self.learn["id"])
        if self.learn["key"] is None:
            if kind == "button" and (msg.type == "note_off" or v == 0 or msg.type == "pitchwheel"):
                return
            if kind != "button" and msg.type in ("note_on", "note_off"):
                return
            self.learn["key"], self.learn["vals"] = k, [v]
            threading.Timer(0.7, self.finalize_learn).start()
        elif k == self.learn["key"]:
            self.learn["vals"].append(v)

    def finalize_learn(self):
        with self.lock:
            L = self.learn
            if not L or not L["key"]:
                return
            if L.get("quick"):
                return self._finalize_quick(L)
            cid, key, vals = L["id"], L["key"], L["vals"]
            kind = self.kind_of(cid)
            if kind == "button":
                enc = "button"
            elif key.startswith("pitch"):
                enc = "abs"
            elif kind == "fader":
                enc = "twos" if all(x <= 8 or x >= 120 for x in vals) else "abs"
            else:
                enc = detect_encoding(vals)
                enc = "twos" if enc == "abs" else enc   # un knob nu e absolut
            moved = [b["id"] for b in self.profile["bindings"] if b["key"] == key and b["id"] != cid]
            old = next((b for b in self.profile["bindings"] if b["id"] == cid), None)
            action = old["action"] if old else spec_to_action(BY_ID[cid][5] if cid in BY_ID else "none")
            self.profile["bindings"] = [b for b in self.profile["bindings"] if b["key"] != key and b["id"] != cid]
            self.profile["bindings"].append({"id": cid, "key": key, "enc": enc, "action": action})
            self._save()
            self.result = {"id": cid, "key": key, "enc": enc, "t": time.time(), "moved_from": moved}
            self.learn = None

    def _finalize_quick(self, L):
        q, key, vals = L["quick"], L["key"], L["vals"]
        action = spec_to_action(q["spec"])
        b = next((b for b in self.profile["bindings"] if b["key"] == key), None)
        if b:                                   # semnalul exista deja: doar ii schimb actiunea
            b["action"], cid = action, b["id"]
        else:
            n = 1
            while any(c["id"] == "X%d" % n for c in self.custom):
                n += 1
            cid = "X%d" % n
            label = q["label"] or q["text"]
            self.custom.append({"id": cid, "label": label[:24], "kind": q["kind"]})
            enc = "button" if q["kind"] == "button" else ("abs" if key.startswith("pitch") else "twos")
            self.profile["bindings"].append({"id": cid, "key": key, "enc": enc, "action": action})
        self._save()
        self.result = {"id": cid, "key": key, "enc": "quick", "t": time.time(), "moved_from": [], "quick": q["text"]}
        self.learn = None

    def start_quick(self, spec, label, kind, text):
        spec_to_action(spec)                    # valideaza
        if kind not in ("button", "knob"):
            raise ValueError("alege buton sau cursor rotativ")
        with self.lock:
            self.learn = {"id": "quick", "quick": {"spec": spec, "label": (label or "").strip(), "kind": kind, "text": text or spec},
                          "key": None, "vals": []}
            self.result = None

    def _save(self):
        prof.save(self.profile, self.path)
        self.engine.reload(self.profile)

    # ---------- comenzi din UI ----------
    def start_learn(self, cid):
        with self.lock:
            if not self.kind_of(cid):
                raise ValueError("control necunoscut")
            self.learn, self.result = {"id": cid, "key": None, "vals": []}, None

    def cancel_learn(self):
        with self.lock:
            self.learn = None

    def set_action(self, cid, spec):
        action = spec_to_action(spec)
        with self.lock:
            b = next((b for b in self.profile["bindings"] if b["id"] == cid), None)
            if not b:
                raise ValueError("controlul nu e invatat inca")
            b["action"] = action
            self._save()

    def add_custom(self, label, kind):
        label = (label or "").strip()[:24]
        if not label or kind not in ("button", "knob"):
            raise ValueError("pune un nume si alege buton sau cursor rotativ")
        with self.lock:
            n = 1
            while any(c["id"] == "X%d" % n for c in self.custom):
                n += 1
            self.custom.append({"id": "X%d" % n, "label": label, "kind": kind})
            prof.save(self.profile, self.path)
            return "X%d" % n

    def place_custom(self, cid, x, y):
        with self.lock:
            c = next((c for c in self.custom if c["id"] == cid), None)
            if not c:
                raise ValueError("control necunoscut")
            if x is None or y is None:
                c.pop("x", None); c.pop("y", None)
            else:
                c["x"], c["y"] = round(max(100, min(710, float(x))), 1), round(max(212, min(458, float(y))), 1)
            prof.save(self.profile, self.path)

    def _pdir(self):
        d = (Path(self.path).parent if self.path else prof.config_dir()) / "profiles"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _pname(name):
        n = re.sub(r"[^\w\- ]", "", name or "").strip()[:40]
        if not n:
            raise ValueError("scrie un nume pentru profil")
        return n

    def list_profiles(self):
        return sorted(p.stem for p in self._pdir().glob("*.json"))

    def save_profile(self, name):
        n = self._pname(name)
        with self.lock:
            data = {"bindings": self.profile["bindings"], "custom": self.custom}
            (self._pdir() / (n + ".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return n

    def load_profile(self, name):
        f = self._pdir() / (self._pname(name) + ".json")
        if not f.exists():
            raise ValueError("profil inexistent")
        data = json.loads(f.read_text(encoding="utf-8"))
        with self.lock:
            self.profile["bindings"] = data.get("bindings", [])
            self.custom[:] = data.get("custom", [])
            self.engine.dial = "nav"
            self._save()

    def remove_custom(self, cid):
        with self.lock:
            self.custom[:] = [c for c in self.custom if c["id"] != cid]
            self.profile["bindings"] = [b for b in self.profile["bindings"] if b["id"] != cid]
            self._save()

    def set_speed(self, cid, mult):
        mult = max(0.1, min(10.0, float(mult)))
        with self.lock:
            b = next((b for b in self.profile["bindings"] if b["id"] == cid), None)
            if not b:
                raise ValueError("controlul nu e invatat inca")
            if mult == 1.0:
                b.pop("sens", None)
            else:
                b["sens"] = round(0.004 * mult, 6)
            self._save()

    def set_theme(self, hue):
        with self.lock:
            self.profile["hue"] = int(max(0, min(360, float(hue))))
            prof.save(self.profile, self.path)

    def set_crop_fit(self, v):
        v = max(0.0, min(2.0, float(v)))
        with self.lock:
            self.profile["crop_fit"] = round(v, 2)
            self._save()

    def clear(self, cid):
        with self.lock:
            self.profile["bindings"] = [b for b in self.profile["bindings"] if b["id"] != cid]
            self._save()

    def state(self):
        with self.lock:
            now = time.time()
            return {
                "bindings": {b["id"]: {"key": b["key"], "enc": b["enc"], "spec": action_to_spec(b["action"]),
                                  "speed": round(b.get("sens", 0.004) / 0.004, 2)}
                             for b in self.profile["bindings"]},
                "custom": list(self.custom),
                "profiles": self.list_profiles(),
                "dial": self.engine.dial,
                "crop_fit": self.profile.get("crop_fit", 1.0),
                "hue": self.profile.get("hue", 265),
                "version": VERSION,
                "learn": self.learn["id"] if self.learn else None,
                "result": self.result,
                "last": self.last_event,
                "flash": [i for i, t in self.flash.items() if now - t < 0.4],
                "now": now,
                "mode": self.engine.mode,
                "lr": self.lr.connected,
            }

    def controls_json(self):
        return {"controls": [{"id": c[0], "label": c[1], "kind": c[2], "x": c[3], "y": c[4], "default": c[5]} for c in CONTROLS],
                "turn": CHOICES_TURN, "press": CHOICES_PRESS}


class Handler(BaseHTTPRequestHandler):
    app = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self._send(200, PAGE, "text/html")
        elif self.path == "/api/controls":
            self._send(200, json.dumps(self.app.controls_json()))
        elif self.path == "/api/state":
            self._send(200, json.dumps(self.app.state()))
        else:
            self._send(404, "{}")

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin and not (origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost")):
            return self._send(403, '{"error":"origin"}')
        try:
            n = int(self.headers.get("Content-Length", 0))
            d = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/learn":
                self.app.start_learn(d["id"])
            elif self.path == "/api/quick":
                self.app.start_quick(d["spec"], d.get("label"), d["kind"], d.get("text"))
            elif self.path == "/api/cancel":
                self.app.cancel_learn()
            elif self.path == "/api/action":
                self.app.set_action(d["id"], d["spec"])
            elif self.path == "/api/add":
                return self._send(200, json.dumps({"ok": True, "id": self.app.add_custom(d.get("label"), d.get("kind"))}))
            elif self.path == "/api/place":
                self.app.place_custom(d["id"], d.get("x"), d.get("y"))
            elif self.path == "/api/profile_save":
                return self._send(200, json.dumps({"ok": True, "name": self.app.save_profile(d["name"])}))
            elif self.path == "/api/profile_load":
                self.app.load_profile(d["name"])
            elif self.path == "/api/remove":
                self.app.remove_custom(d["id"])
            elif self.path == "/api/theme":
                self.app.set_theme(d["hue"])
            elif self.path == "/api/cropfit":
                self.app.set_crop_fit(d["value"])
            elif self.path == "/api/speed":
                self.app.set_speed(d["id"], d["mult"])
            elif self.path == "/api/clear":
                self.app.clear(d["id"])
            else:
                return self._send(404, "{}")
            self._send(200, '{"ok":true}')
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}))


def open_window(url, log=print):
    """Deschide ca fereastra de aplicatie (fara bara de adresa), complet local; cade pe browser normal."""
    import os, subprocess, sys
    if sys.platform.startswith("win"):
        cands = []
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                          os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")]
        for exe in cands:
            if os.path.exists(exe):
                try:
                    subprocess.Popen([exe, "--app=" + url, "--window-size=1320,820", "--no-first-run",
                                      "--user-data-dir=" + str(prof.config_dir() / "ui-window")])
                    return
                except Exception as e:
                    log("fereastra: %r" % e)
    webbrowser.open(url)


def serve(port=8765, profile_path=None, open_browser=True, log=print):
    app = App(profile_path, log)
    Handler.app = app
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:%d/" % port
    log("EMMA Deck: deschide %s (Ctrl+C = oprire)" % url)
    if open_browser:
        threading.Timer(0.8, lambda: open_window(url, log)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.runner.stop()
        app.lr.stop()
        srv.server_close()


PAGE = r"""<!doctype html><html lang="ro"><meta charset="utf-8"><title>EMMA Deck</title>
<style>
:root{--h:265;--bg:hsl(calc(var(--h) + 14),48%,5%);--panel:hsl(calc(var(--h) + 15),45%,10%);--line:hsl(calc(var(--h) + 14),43%,19%);--txt:hsl(calc(var(--h) + -4),72%,94%);--dim:hsl(var(--h),21%,56%);--ok:hsl(calc(var(--h) + -3),66%,50%);--acc:hsl(calc(var(--h) + -5),76%,80%);--bad:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(1200px 500px at 15% -10%,hsl(calc(var(--h) + 9),61%,15%) 0%,transparent 60%),radial-gradient(900px 500px at 100% 0%,hsl(calc(var(--h) + 14),66%,13%) 0%,transparent 55%),var(--bg);color:var(--txt);font:14px system-ui,Segoe UI,sans-serif}
header{display:flex;gap:18px;align-items:center;padding:10px 18px;border-bottom:1px solid var(--line)}
header b,.pill{white-space:nowrap}header b{font-size:17px;letter-spacing:.3px}.logo{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,hsl(calc(var(--h) + -4),77%,64%),hsl(calc(var(--h) + 17),91%,36%));display:grid;place-items:center;color:hsl(calc(var(--h) + 5),87%,9%);font-weight:900;box-shadow:0 0 14px hsla(var(--h),66%,50%,.45)}.pill{padding:3px 10px;border-radius:99px;background:var(--panel);border:1px solid var(--line);color:var(--dim)}
.pill.on{color:var(--ok);border-color:var(--ok)}main{display:grid;grid-template-columns:1fr 340px;gap:16px;padding:16px}
.dev{background:linear-gradient(180deg,hsl(calc(var(--h) + 14),47%,11%),hsl(calc(var(--h) + 16),49%,8%));border:1px solid var(--line);border-radius:18px;padding:12px;box-shadow:0 10px 40px rgba(0,0,0,.35)}
svg{width:100%;height:auto;display:block}.c{cursor:pointer}.c .sh{fill:hsl(calc(var(--h) + 14),43%,12%);stroke:hsl(calc(var(--h) + 12),34%,28%);stroke-width:1.5;transition:.15s}
.c.on .sh{fill:hsl(calc(var(--h) + 5),66%,14%);stroke:var(--ok);filter:drop-shadow(0 0 2.5px hsla(var(--h),66%,50%,.55))}.c:hover .sh{stroke:#fff}.c.sel .sh{stroke:#fff;stroke-width:2.6;filter:drop-shadow(0 0 4px #fff)}
.c.flash .sh{fill:hsl(calc(var(--h) + -4),77%,64%)}.c text{fill:hsl(var(--h),49%,87%);font-size:7.5px;text-anchor:middle;pointer-events:none}
.panel{background:linear-gradient(180deg,hsl(calc(var(--h) + 14),47%,11%),hsl(calc(var(--h) + 16),48%,9%));border:1px solid var(--line);border-radius:18px;padding:16px;align-self:start;box-shadow:0 10px 40px rgba(0,0,0,.3)}
h2{margin:0 0 4px;font-size:18px}.dim{color:var(--dim)}button,select,input{font:inherit;color:var(--txt);background:hsl(calc(var(--h) + 14),43%,12%);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
button{cursor:pointer}button.pri{background:linear-gradient(135deg,hsl(calc(var(--h) + -3),66%,50%),hsl(calc(var(--h) + 5),84%,35%));color:hsl(calc(var(--h) + 5),87%,9%);border:0;font-weight:700;width:100%;padding:12px;box-shadow:0 4px 18px hsla(var(--h),66%,50%,.28)}
button.pri.wait{background:linear-gradient(135deg,hsl(calc(var(--h) + -7),84%,78%),hsl(calc(var(--h) + -4),77%,64%));animation:p 1s infinite}@keyframes p{50%{opacity:.55}}
select,input{width:100%;margin-top:6px}.row{margin-top:14px}.ok{color:var(--ok)}.bad{color:var(--bad)}
.cust{margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}.cust .chips{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
.chip{padding:7px 12px;border-radius:9px;background:hsl(calc(var(--h) + 14),43%,12%);border:1px solid hsl(calc(var(--h) + 12),34%,28%);cursor:grab}.chip.on{background:hsl(calc(var(--h) + 5),66%,14%);border-color:var(--ok)}
.chip.sel{border-color:var(--acc);border-width:2px}.chip.flash{background:var(--ok);color:#111}.cust .add{display:flex;gap:8px}.cust .add input{margin:0;flex:1}.cust .add select{margin:0;width:auto}
footer{padding:0 18px 18px;color:var(--dim)}code{background:hsl(calc(var(--h) + 14),43%,12%);padding:1px 6px;border-radius:5px}

.body{fill:hsl(var(--h),52%,6%);stroke:hsl(var(--h),40%,20%)}.sw{width:18px;height:18px;border-radius:50%;border:2px solid transparent;cursor:pointer;padding:0}.sw.on{border-color:#fff}</style>
<header><div class="logo">E</div><b>EMMA Deck</b><span class="pill" id="ver"></span><span class="pill" id="pl">Lightroom</span><span class="pill" id="pm">Mod HSL: Hue</span>
<span class="dim" id="last">Misca ceva pe aparat...</span>
<span style="margin-left:auto;display:flex;gap:6px;align-items:center"><span id="sws" style="display:flex;gap:5px;margin-right:10px"></span><span class="dim">Profil:</span>
<select id="pf" style="width:150px;margin:0"></select><button id="pl2">Incarca</button>
<input id="pn" placeholder="nume profil nou" style="width:140px;margin:0"><button id="ps">Salveaza</button></span></header>
<main><div class="dev"><svg id="svg" viewBox="100 212 610 246"></svg>
<div class="cust"><b>Butoanele tale in plus</b> <span class="dim">— trage-le cu mouse-ul pe poza aparatului, unde vrei</span>
<div class="chips" id="chips"></div>
<div class="add"><input id="cn" placeholder="Nume, ex: Crop"><select id="ck"><option value="button">buton</option><option value="knob">cursor rotativ</option></select><button id="ca">+ Adauga</button></div></div></div>
<div><div class="panel" id="quick"></div>
<div class="panel" style="margin-top:16px"><b>Crop: zoom automat la rotire</b>
<div class="dim" style="margin:4px 0 8px">Cand rotesti cropul, cadrul se strange singur ca sa nu apara colturi negre. <span id="cfv"></span></div>
<input type="range" id="cf" min="0" max="2" step="0.05" value="1" style="padding:0"><div class="dim">0 = oprit · 1 = exact cat trebuie · 2 = mai mult zoom</div></div><div class="panel" id="panel" style="margin-top:16px"><h2>Alege un control</h2><p class="dim">Click pe un buton sau cursor din poza aparatului. Verde = deja atribuit.</p></div></div></main>
<footer id="foot"></footer>
<script>
let C=[],TURN=[],PRESS=[],sel=null,S=null,SVGNS="http://www.w3.org/2000/svg";
const $=id=>document.getElementById(id);
async function post(u,d){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d||{})});return r.json()}
function el(n,a,p){const e=document.createElementNS(SVGNS,n);for(const k in a)e.setAttribute(k,a[k]);p&&p.appendChild(e);return e}
function draw(){const s=$("svg");el("rect",{x:104,y:216,width:602,height:238,rx:26,class:"body"},s);
 for(const c of C){const g=el("g",{class:"c","data-id":c.id},s);let sh;
  if(c.kind=="fader"){sh=el("rect",{x:c.x-7,y:c.y-32,width:14,height:64,rx:5},g);}
  else if(c.kind=="knob"){sh=el("circle",{cx:c.x,cy:c.y,r:c.id=="Dial"?24:11},g);}
  else{sh=el("rect",{x:c.x-12,y:c.y-7,width:24,height:14,rx:4},g);}
  sh.setAttribute("class","sh");
  const t=el("text",{x:c.x,y:c.kind=="fader"?c.y-36:(c.kind=="knob"?c.y+(c.id=="Dial"?3:2.5):c.y+2.7)},g);
  t.textContent=c.kind=="fader"?c.id:(c.label.length>9?c.label.slice(0,8):c.label);
  g.onclick=()=>{sel=c.id;panel()};}
}
function ctl(id){return C.find(c=>c.id==id)||(S&&S.custom.map(x=>({id:x.id,label:x.label,kind:x.kind,x:x.x,custom:1})).find(c=>c.id==id))}
function svgPt(ev){const s=$("svg"),p=s.createSVGPoint();p.x=ev.clientX;p.y=ev.clientY;return p.matrixTransform(s.getScreenCTM().inverse())}
function drawCustom(){const s=$("svg");s.querySelectorAll(".cx").forEach(n=>n.remove());
 for(const c of S.custom){if(c.x==null)continue;const g=el("g",{class:"c cx","data-id":c.id},s);
  const sh=c.kind=="knob"?el("circle",{cx:c.x,cy:c.y,r:11},g):el("rect",{x:c.x-14,y:c.y-7,width:28,height:14,rx:4},g);sh.setAttribute("class","sh");sh.setAttribute("stroke-dasharray","3 2");
  const t=el("text",{x:c.x,y:c.y+2.7},g);t.textContent=c.label.length>9?c.label.slice(0,8):c.label;
  g.onpointerdown=ev=>{ev.preventDefault();g.setPointerCapture(ev.pointerId);const st=svgPt(ev);let moved=false;
   g.onpointermove=e2=>{const p=svgPt(e2);if(Math.abs(p.x-st.x)+Math.abs(p.y-st.y)>3)moved=true;if(moved){sh.setAttribute(c.kind=="knob"?"cx":"x",p.x-(c.kind=="knob"?0:14));sh.setAttribute(c.kind=="knob"?"cy":"y",p.y-(c.kind=="knob"?0:7));t.setAttribute("x",p.x);t.setAttribute("y",p.y+2.7);g._p=p}};
   g.onpointerup=async()=>{g.onpointermove=g.onpointerup=null;if(moved&&g._p){await post("/api/place",{id:c.id,x:g._p.x,y:g._p.y});S.custom.find(z=>z.id==c.id).x=g._p.x}else{sel=c.id;lastPanelKey="";panel()}poll()}}}}
function chips(){const h=$("chips");if(!S)return;const k=JSON.stringify(S.custom);if(h.dataset.k!=k){h.dataset.k=k;h.innerHTML="";drawCustom();
 for(const c of S.custom){if(c.x!=null)continue;const d=document.createElement("div");d.draggable=true;d.ondragstart=e=>{e.dataTransfer.setData("text/plain",c.id)};d.className="chip";d.dataset.id=c.id;d.textContent=c.label+(c.kind=="knob"?" ⟳":"");d.onclick=()=>{sel=c.id;lastPanelKey="";panel()};h.appendChild(d)}}
 for(const d of h.children){const id=d.dataset.id;d.className="chip"+(S.bindings[id]?" on":"")+(id==sel?" sel":"")+(S.flash.includes(id)?" flash":"")}}
function panel(){if(!sel||!S)return;const c=ctl(sel),b=S.bindings[sel],P=$("panel");
 const learning=S.learn==sel,r=S.result&&S.result.id==sel&&Date.now()/1000-S.result.t<8?S.result:null;
 const opts=(c.kind=="button"?PRESS:TURN).map(o=>`<option value="${o[1]}" ${b&&b.spec==o[1]?"selected":""}>${o[0]}</option>`).join("");
 const custom=b&&(b.spec.startsWith("keys:")||b.spec.startsWith("keys2:"))&&!PRESS.concat(TURN).some(o=>o[1]==b.spec)?`<option value="${b.spec}" selected>${b.spec}</option>`:"";
 const how=c.kind=="button"?"APASA butonul":"ROTESTE butonul / misca cursorul";
 P.innerHTML=`<h2>${c.label}</h2><div class="dim">${b?`Atribuit: <code>${b.key}</code> · ${b.enc}`:"Neatribuit"}</div>
 <div class="row"><button class="pri ${learning?"wait":""}" id="bl">${learning?"Acum "+how.toLowerCase()+" pe aparat… (click = anuleaza)":"1 · Invata de pe aparat"}</button>
 ${r?`<div class="ok" style="margin-top:8px">Salvat ✓ ${r.key} (${r.enc})${r.moved_from.length?` · mutat de la ${r.moved_from.join(", ")}`:""}</div>`:""}</div>
 <div class="row"><div class="dim">2 · Ce face în Lightroom</div><select id="sa" ${b?"":"disabled"}>${custom}${opts}</select>
 ${b&&c.kind=="button"?`<input id="kc" placeholder="sau tasta proprie, ex: ctrl+alt+z sau enter">`:""}
 ${b&&c.kind=="knob"?`<input id="kc2" placeholder="sau taste proprii: dreapta|stanga, ex: plus|minus">`:""}</div>
 ${b&&c.kind=="knob"&&b.enc!="abs"?`<div class="row"><div class="dim">Viteza rotirii: <b id="sv">${b.speed}×</b></div><input type="range" id="sp" min="-1" max="1" step="0.05" value="${Math.log10(b.speed)}" style="padding:0"></div>`:""}
 <div class="row"><button id="bc" ${b?"":"disabled"}>Sterge atribuirea</button>${c.custom?` <button id="br">Sterge butonul din lista</button>`:""}${c.custom&&c.x!=null?` <button id="bu">Scoate de pe poza</button>`:""}</div>
 <p class="dim" style="margin-top:14px">Dupa ce ai atribuit, controlul merge imediat în Lightroom. Testeaza-l pe loc.</p>`;
 $("bl").onclick=()=>learning?post("/api/cancel").then(poll):post("/api/learn",{id:sel}).then(poll);
 $("sa").onchange=e=>post("/api/action",{id:sel,spec:e.target.value}).then(poll);
 const kc=$("kc");if(kc)kc.onchange=e=>{if(e.target.value.trim())post("/api/action",{id:sel,spec:"keys:"+e.target.value.trim().toLowerCase()}).then(poll)};
 const k2=$("kc2");if(k2)k2.onchange=e=>{if(e.target.value.trim())post("/api/action",{id:sel,spec:"keys2:"+e.target.value.trim().toLowerCase()}).then(poll)};
 const sp=$("sp");if(sp){sp.oninput=e=>{$("sv").textContent=Math.pow(10,e.target.value).toFixed(2)+"×"};sp.onchange=e=>post("/api/speed",{id:sel,mult:Math.pow(10,e.target.value)}).then(poll)}
 const bu=$("bu");if(bu)bu.onclick=()=>post("/api/place",{id:sel,x:null,y:null}).then(poll);
 const br=$("br");if(br)br.onclick=()=>{post("/api/remove",{id:sel}).then(()=>{sel=null;$("panel").innerHTML="<h2>Alege un control</h2>";lastPanelKey="";poll()})};
 $("bc").onclick=()=>post("/api/clear",{id:sel}).then(poll);}
function quick(){const q=$("quick");if(q.dataset.init&&document.activeElement&&q.contains(document.activeElement)&&!(S&&S.learn!="quick"&&q.dataset.l=="1")&&0)return;
 const L=S&&S.learn=="quick",r=S&&S.result&&S.result.quick&&Date.now()/1000-S.result.t<10?S.result:null,tag=(L?"1":"0")+(r?r.t:"");
 if(q.dataset.tag==tag&&q.dataset.init)return;q.dataset.init=1;q.dataset.tag=tag;
 const kind=(q.dataset.kind||"button");
 q.innerHTML=`<h2>Metoda rapida</h2><div class="dim">Scrii ce vrei, apoi apesi pe aparat. Gata.</div>
 <div class="row"><div class="dim">1 · Ce vrei sa faca</div><select id="qk"><option value="button" ${kind=="button"?"selected":""}>Un BUTON (apas)</option><option value="knob" ${kind=="knob"?"selected":""}>Un CURSOR ROTATIV (rotesc)</option></select>
 <select id="qa">${(kind=="button"?PRESS:TURN).map(o=>`<option value="${o[1]}">${o[0]}</option>`).join("")}</select>
 <input id="qt" placeholder="sau scrie tu tasta: enter, delete, r, ctrl+alt+z${kind=="knob"?"  (rotativ: plus|minus)":""}"></div>
 <div class="row"><div class="dim">2 · Nume (optional)</div><input id="qn" placeholder="ex: Crop"></div>
 <div class="row"><button class="pri ${L?"wait":""}" id="qb">${L?"Acum apasa/roteste pe aparat... (click = anuleaza)":"3 · Atribuie → apoi apasa pe aparat"}</button>
 ${r?`<div class="ok" style="margin-top:8px">Salvat ✓ ${r.quick} pe ${r.key}</div>`:""}</div>`;
 $("qk").onchange=e=>{q.dataset.kind=e.target.value;q.dataset.tag="";quick()};
 $("qb").onclick=async()=>{if(L){await post("/api/cancel");return poll()}
  const t=$("qt").value.trim().toLowerCase(),k=$("qk").value;
  const spec=t?(k=="knob"?"keys2:"+t:"keys:"+t):$("qa").value,txt=t||$("qa").selectedOptions[0].textContent;
  const lab=$("qn").value.trim()||(t?t:"")||$("qa").selectedOptions[0].textContent;
  const x=await post("/api/quick",{spec,kind:k,label:lab,text:txt});if(x.error)alert(x.error);poll()}}
const HUES=[["Violet",265],["Turcoaz",175],["Albastru",215],["Roz",330],["Portocaliu",28],["Verde",140]];
function applyHue(h){document.documentElement.style.setProperty("--h",h);const w=$("sws");if(!w.children.length){HUES.forEach(([n,v])=>{const b=document.createElement("button");b.className="sw";b.title=n;b.dataset.h=v;b.style.background=`hsl(${v},70%,55%)`;b.onclick=()=>post("/api/theme",{hue:v}).then(poll);w.appendChild(b)})}
 for(const b of w.children)b.className="sw"+(b.dataset.h==h?" on":"")}
let lastPanelKey="";
async function poll(){try{S=await (await fetch("/api/state")).json()}catch(e){$("pl").textContent="aplicatia nu raspunde";return}
 $("pl").className="pill "+(S.lr?"on":"");$("pl").textContent="Lightroom: "+(S.lr?"conectat":"neconectat");
 applyHue(S.hue);$("ver").textContent="v"+S.version;$("pm").textContent="Mod HSL: "+S.mode+" · Dial: "+(S.dial=="crop"?"CROP":"poze");
 const pf=$("pf"),pk=JSON.stringify(S.profiles);if(pf.dataset.k!=pk){pf.dataset.k=pk;pf.innerHTML=S.profiles.length?S.profiles.map(n=>`<option>${n}</option>`).join(""):"<option value=''>(niciunul salvat)</option>"}
 if(S.last&&S.now-S.last.t<4){const known=Object.entries(S.bindings).find(([k,v])=>v.key==S.last.key);
  $("last").innerHTML=`Ultimul semnal: <code>${S.last.key}</code> = ${S.last.val} ${known?"→ "+known[0]:"<span class='bad'>(neatribuit)</span>"}`;}
 chips();quick();{const cf=$("cf");if(document.activeElement!==cf){cf.value=S.crop_fit;$("cfv").textContent=S.crop_fit+"×"}}for(const g of document.querySelectorAll("#svg .c")){const id=g.dataset.id;
  g.setAttribute("class","c"+(S.bindings[id]?" on":"")+(id==sel?" sel":"")+(S.flash.includes(id)?" flash":""));}
 const key=JSON.stringify([sel,S.learn,S.result&&S.result.t,S.bindings[sel],S.custom.length]);
 if(key!=lastPanelKey&&!(document.activeElement&&(document.activeElement.tagName=="SELECT"||document.activeElement.id=="sp"))){lastPanelKey=key;panel()}
 $("foot").textContent=`${Object.keys(S.bindings).length} controale atribuite din ${C.length}. Se salveaza automat.`;}
{const sv=$("svg");sv.ondragover=e=>e.preventDefault();sv.ondrop=async e=>{e.preventDefault();const id=e.dataTransfer.getData("text/plain"),p=svgPt(e);if(id){await post("/api/place",{id,x:p.x,y:p.y});poll()}}}
{const cf=$("cf");cf.oninput=e=>{$("cfv").textContent=e.target.value+"×"};cf.onchange=e=>post("/api/cropfit",{value:e.target.value}).then(poll)}
$("ps").onclick=async()=>{const r=await post("/api/profile_save",{name:$("pn").value});if(r.error)return alert(r.error);$("pn").value="";alert("Profil salvat: "+r.name);poll()};
$("pl2").onclick=async()=>{const n=$("pf").value;if(!n)return;if(!confirm("Incarc profilul '"+n+"'? Inlocuieste atribuirile curente (cele curente se pierd daca nu le-ai salvat intr-un profil)."))return;const r=await post("/api/profile_load",{name:n});if(r.error)alert(r.error);sel=null;lastPanelKey="";poll()};
$("ca").onclick=async()=>{const r=await post("/api/add",{label:$("cn").value,kind:$("ck").value});if(r.id){$("cn").value="";sel=r.id;await poll();lastPanelKey="";panel()}else alert(r.error)};
(async()=>{const j=await (await fetch("/api/controls")).json();C=j.controls;TURN=j.turn;PRESS=j.press;draw();poll();setInterval(poll,250)})();
</script></html>"""
