"""EMMA Deck - inlocuitor stabil pentru software-ul Loupedeck (Loupedeck+).

Comenzi:
  python -m emmadeck ports     listeaza dispozitivele MIDI
  python -m emmadeck monitor   arata ce trimite fiecare buton (diagnostic)
  python -m emmadeck learn     inveti butoanele o singura data
  python -m emmadeck ui        fereastra in browser: mapare + rulare (implicit)
  python -m emmadeck run       doar ruleaza, fara fereastra
"""
import argparse
import sys
import time

from . import midi_io
from . import profile as prof
from .engine import Engine, MidiRunner, key_of, raw_value
from .keys import press
from .lr_client import LightroomClient

VERSION = "1.2.0"


def _log(s):
    print(time.strftime("%H:%M:%S"), s, flush=True)


def _find_port(match):
    for n in midi_io.get_input_names():
        if match.lower() in n.lower():
            return n
    return None


def cmd_ports(a):
    names = midi_io.get_input_names()
    print("Intrari MIDI:" if names else "Nicio intrare MIDI gasita.")
    for n in names:
        print("  -", n)


def cmd_monitor(a):
    import queue
    p = prof.load(a.profile)
    name = _find_port(p["device_match"])
    if not name:
        print("Nu gasesc Loupedeck-ul. Verifica USB si INCHIDE programul Loupedeck. Vezi lista de mai sus.")
        return 1
    print("Ascult '%s' - apasa/roteste, Ctrl+C iesire" % name)
    q = queue.Queue()
    port = midi_io.open_input(name, q.put)
    try:
        while True:
            try:
                m = q.get(timeout=0.5)
            except queue.Empty:
                continue
            print(m, "->", key_of(m), raw_value(m))
    except KeyboardInterrupt:
        pass
    finally:
        port.close()


def cmd_learn(a):
    from . import learn
    p = prof.load(a.profile)
    name = _find_port(p["device_match"])
    if not name:
        print("Nu gasesc Loupedeck-ul. Verifica USB si INCHIDE programul Loupedeck.")
        return 1
    print("Invatare pe '%s'. Raspunde la fiecare pas." % name)
    p = learn.run(name, p, _log, save=lambda x: prof.save(x, a.profile))
    path = prof.save(p, a.profile)
    print("\nSalvat: %s (%d controale). Porneste cu: python -m emmadeck run" % (path, len(p["bindings"])))


def cmd_run(a):
    p = prof.load(a.profile)
    if not p["bindings"]:
        print("Profil gol. Ruleaza intai: python -m emmadeck learn")
        return 1
    lr = LightroomClient(p["lr_port"], log=_log)
    lr.start()
    eng = Engine(p, lr, press, _log)
    runner = MidiRunner(p["device_match"], eng.handle, _log)
    _log("EMMA Deck %s pornit (%d controale). Ctrl+C = oprire." % (VERSION, len(p["bindings"])))
    try:
        runner.run()
    except KeyboardInterrupt:
        pass
    finally:
        runner.stop()
        lr.stop()


def cmd_ui(a):
    from . import webui
    webui.serve(port=a.port, profile_path=a.profile, open_browser=not a.no_browser, log=_log)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="emmadeck")
    ap.add_argument("command", nargs="?", default="ui", choices=["ui", "run", "learn", "monitor", "ports"])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--profile", help="calea catre profile.json (implicit: in folderul de config)")
    a = ap.parse_args(argv)
    return {"ui": cmd_ui, "run": cmd_run, "learn": cmd_learn, "monitor": cmd_monitor, "ports": cmd_ports}[a.command](a) or 0


if __name__ == "__main__":
    sys.exit(main())
