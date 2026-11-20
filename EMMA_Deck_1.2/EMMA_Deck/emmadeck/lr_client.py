"""Client TCP catre pluginul EMMA Deck din Lightroom Classic.

- reconectare automata (Lightroom poate fi pornit dupa aplicatie)
- coalescing: rotirile rapide se aduna si se trimit la ~15 ms, nu mesaj cu mesaj
"""
import socket
import threading
import time


class LightroomClient:
    FLUSH = 0.015

    def __init__(self, port=58321, host="localhost", log=print):
        self.host, self.port, self.log = host, port, log
        self._lock = threading.Lock()
        self._inc = {}      # param -> suma fractiilor
        self._set = {}      # param -> ultima valoare normalizata
        self._lines = []    # comenzi discrete, in ordine
        self._sock = None
        self.connected = False
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._t.start()

    def stop(self):
        self._stop.set()

    # --- API folosit de motor ---
    def inc(self, param, fraction):
        with self._lock:
            self._inc[param] = self._inc.get(param, 0.0) + fraction

    def setn(self, param, value):
        with self._lock:
            self._set[param] = max(0.0, min(1.0, value))

    def line(self, text):
        with self._lock:
            self._lines.append(text)

    # --- intern ---
    def _drain(self):
        with self._lock:
            out = []
            for p, v in self._inc.items():
                if v:
                    out.append("inc %s %.6f" % (p, v))
            for p, v in self._set.items():
                out.append("setn %s %.5f" % (p, v))
            out.extend(self._lines)
            self._inc.clear()
            self._set.clear()
            self._lines.clear()
        return out

    def _connect(self):
        try:
            s = socket.create_connection((self.host, self.port), timeout=1.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(1.0)
            self._sock = s
            self.connected = True
            self.log("Lightroom: conectat")
        except OSError:
            self._sock = None
            self.connected = False

    def _run(self):
        last_try = 0.0
        while not self._stop.is_set():
            if not self.connected:
                if time.time() - last_try > 1.5:
                    last_try = time.time()
                    self._connect()
                if not self.connected:
                    self._drain()  # nu acumulam comenzi vechi cat timp LR nu e pornit
                    time.sleep(0.05)
                    continue
            if self._peer_closed():
                self.log("Lightroom: inchis, astept sa reporneasca...")
                self._drop()
                continue
            lines = self._drain()
            if lines:
                try:
                    self._sock.sendall(("\n".join(lines) + "\n").encode("utf-8"))
                except OSError:
                    self.log("Lightroom: conexiune pierduta, reincerc...")
                    self._drop()
            time.sleep(self.FLUSH)

    def _peer_closed(self):
        """Lightroom inchis = EOF/reset pe socket; il vedem imediat, nu abia la urmatoarea trimitere."""
        try:
            self._sock.setblocking(False)
            try:
                return self._sock.recv(1) == b""
            finally:
                self._sock.setblocking(True)
                self._sock.settimeout(1.0)
        except (BlockingIOError, InterruptedError):
            return False
        except OSError:
            return True

    def _drop(self):
        try:
            self._sock.close()
        except OSError:
            pass
        self._sock, self.connected = None, False
