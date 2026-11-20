"""Intrare MIDI fara dependente native.

Windows: winmm prin ctypes (nu e nevoie de compilator, merge pe orice versiune de Python).
Linux/macOS: mido + python-rtmidi.
Interfata: get_input_names(), open_input(name, callback) -> obiect cu close().
"""
import sys

IS_WIN = sys.platform.startswith("win")


def parse_packed(p1):
    """Mesaj MIDI impachetat de winmm (status | d1<<8 | d2<<16) -> bytes, sau None pentru mesaje de sistem."""
    status = p1 & 0xFF
    if status < 0x80 or status >= 0xF0:   # ignoram realtime/sysex (ex. active sensing inunda portul)
        return None
    d1, d2 = (p1 >> 8) & 0x7F, (p1 >> 16) & 0x7F
    kind = status & 0xF0
    return [status, d1] if kind in (0xC0, 0xD0) else [status, d1, d2]


if IS_WIN:
    import ctypes
    from ctypes import c_uint, c_uint32, c_ushort, c_void_p, c_wchar, c_size_t, POINTER, Structure

    _winmm = ctypes.WinDLL("winmm")
    _MIDIPROC = ctypes.WINFUNCTYPE(None, c_void_p, c_uint, c_size_t, c_size_t, c_size_t)
    _CALLBACK_FUNCTION = 0x00030000
    _MIM_DATA = 0x3C3
    _MMSYSERR_ALLOCATED = 4

    class _CAPS(Structure):
        _fields_ = [("wMid", c_ushort), ("wPid", c_ushort), ("vDriverVersion", c_uint),
                    ("szPname", c_wchar * 32), ("dwSupport", c_uint32)]

    _winmm.midiInGetNumDevs.restype = c_uint
    _winmm.midiInGetDevCapsW.argtypes = [c_size_t, POINTER(_CAPS), c_uint]
    _winmm.midiInOpen.argtypes = [POINTER(c_void_p), c_uint, c_void_p, c_size_t, c_uint32]
    for _f in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
        getattr(_winmm, _f).argtypes = [c_void_p]

    def get_input_names():
        out = []
        for i in range(_winmm.midiInGetNumDevs()):
            caps = _CAPS()
            if _winmm.midiInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                out.append(caps.szPname)
        return out

    class _Port:
        def __init__(self, name, callback):
            import mido
            names = get_input_names()
            if name not in names:
                raise OSError("dispozitiv MIDI inexistent: %s" % name)
            self._h = c_void_p()
            self._cb = callback

            def proc(hnd, msg, inst, p1, p2):
                if msg != _MIM_DATA:
                    return
                data = parse_packed(p1)
                if data:
                    try:
                        self._cb(mido.Message.from_bytes(data))
                    except Exception:
                        pass   # un mesaj ciudat nu are voie sa strice thread-ul Windows

            self._proc = _MIDIPROC(proc)   # referinta pastrata, altfel GC o sterge si programul crapa
            rc = _winmm.midiInOpen(ctypes.byref(self._h), names.index(name),
                                   ctypes.cast(self._proc, c_void_p), 0, _CALLBACK_FUNCTION)
            if rc == _MMSYSERR_ALLOCATED:
                raise OSError("portul e folosit de alt program - inchide programul Loupedeck")
            if rc != 0:
                raise OSError("midiInOpen a esuat, cod %d" % rc)
            _winmm.midiInStart(self._h)

        def close(self):
            if self._h:
                _winmm.midiInStop(self._h)
                _winmm.midiInReset(self._h)
                _winmm.midiInClose(self._h)
                self._h = None

    def open_input(name, callback):
        return _Port(name, callback)

else:
    def get_input_names():
        import mido
        return mido.get_input_names()

    def open_input(name, callback):
        import mido
        return mido.open_input(name, callback=callback)
