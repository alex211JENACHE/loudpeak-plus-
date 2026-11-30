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

VERSION = "1.3.0"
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
                 + [("Undo: anuleaza ultima miscare", "undo")]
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
    if t == "undo":
        return {"type": "undo"}
    if t in ("recipe", "scene"):
        if len(p) < 2 or not p[1]:
            raise ValueError("lipseste numele")
        return {"type": t, "name": spec.split(":", 1)[1]}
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
    if t in ("recipe", "scene"):
        return "%s:%s" % (t, a["name"])
    return t if t in ("nav", "dial", "cropzoom", "undo") else "none"


class App:
    def __init__(self, profile_path=None, log=print, start_io=True):
        self.path, self.log = profile_path, log
        self.lock = threading.RLock()
        self.profile = prof.load(profile_path)
        self.custom = self.profile.setdefault("custom", [])
        self.recipes = self.profile.setdefault("recipes", {})
        self.scene = self.profile.get("scene")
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
        self.engine.on_scene = self._scene_from_device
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

    def _save(self, snap=True):
        prof.save(self.profile, self.path)
        self.engine.reload(self.profile)
        if snap and self.scene:                  # scena activa se salveaza singura la fiecare schimbare
            self._write_scene(self.scene)

    def _write_scene(self, n):
        data = {"bindings": self.profile["bindings"], "custom": self.custom}
        (self._pdir() / (n + ".json")).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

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
            self._save()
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
            self._save()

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
            self._write_scene(n)
            self.scene = n
            self.profile["scene"] = n
            prof.save(self.profile, self.path)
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
            self._save(snap=False)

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

    # ---------- retete / scene / undo ----------
    HSL_PARAMS = [pre + c for pre in ("HueAdjustment", "SaturationAdjustment", "LuminanceAdjustment") for c in COLORS]

    def save_recipe(self, name, items, strength=1.0):
        n = self._pname(name)
        ok = set(PARAMS) | set(self.HSL_PARAMS)
        clean = []
        for i in items or []:
            if i.get("param") not in ok:
                raise ValueError("parametru necunoscut: %s" % i.get("param"))
            amt = max(-0.5, min(0.5, float(i.get("amt", 0))))
            if amt:
                clean.append({"param": i["param"], "amt": round(amt, 4)})
        if not clean:
            raise ValueError("adauga cel putin un slider cu valoare diferita de 0")
        with self.lock:
            self.recipes[n] = {"items": clean, "strength": round(max(0.0, min(2.0, float(strength))), 2)}
            self._save()
        return n

    def delete_recipe(self, name):
        with self.lock:
            self.recipes.pop(name, None)
            self.profile["bindings"] = [b for b in self.profile["bindings"]
                                        if not (b["action"].get("type") == "recipe" and b["action"].get("name") == name)]
            self._save()

    def apply_recipe(self, name):
        if not self.engine.apply_recipe(name):
            raise ValueError("reteta inexistenta")

    def undo(self):
        if not self.engine.undo():
            raise ValueError("nimic de anulat")

    def load_scene(self, name):
        self.load_profile(name)
        with self.lock:
            self.scene = self._pname(name)
            self.profile["scene"] = self.scene
            prof.save(self.profile, self.path)

    def _scene_from_device(self, name):
        try:
            self.load_scene(name)
            self.log("scena: %s" % name)
        except Exception as e:
            self.log("scena '%s': %s" % (name, e))

    def delete_profile(self, name):
        f = self._pdir() / (self._pname(name) + ".json")
        if f.exists():
            f.unlink()
        with self.lock:
            if self.scene == name:
                self.scene = None
                self.profile.pop("scene", None)
                prof.save(self.profile, self.path)

    def state(self):
        with self.lock:
            now = time.time()
            return {
                "bindings": {b["id"]: {"key": b["key"], "enc": b["enc"], "spec": action_to_spec(b["action"]),
                                  "speed": round(b.get("sens", 0.004) / 0.004, 2)}
                             for b in self.profile["bindings"]},
                "custom": list(self.custom),
                "profiles": self.list_profiles(),
                "scene": self.scene,
                "recipes": self.recipes,
                "moves": self.engine.recent_moves(),
                "params": PARAMS + self.HSL_PARAMS,
                "dial": self.engine.dial,
                "crop_fit": self.profile.get("crop_fit", 1.0),
                "hue": self.profile.get("hue", 28),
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
        with self.lock:
            dyn = ([("Reteta: " + n, "recipe:" + n) for n in sorted(self.recipes)]
                   + [("Scena: " + n, "scene:" + n) for n in self.list_profiles()])
        return {"controls": [{"id": c[0], "label": c[1], "kind": c[2], "x": c[3], "y": c[4], "default": c[5]} for c in CONTROLS],
                "turn": CHOICES_TURN, "press": CHOICES_PRESS + dyn}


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
            elif self.path == "/api/recipe_save":
                return self._send(200, json.dumps({"ok": True, "name": self.app.save_recipe(d["name"], d.get("items"), d.get("strength", 1.0))}))
            elif self.path == "/api/recipe_delete":
                self.app.delete_recipe(d["name"])
            elif self.path == "/api/recipe_apply":
                self.app.apply_recipe(d["name"])
            elif self.path == "/api/undo":
                self.app.undo()
            elif self.path == "/api/scene_load":
                self.app.load_scene(d["name"])
            elif self.path == "/api/profile_delete":
                self.app.delete_profile(d["name"])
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


PAGE = (Path(__file__).parent / "ui.html").read_text(encoding="utf-8")
