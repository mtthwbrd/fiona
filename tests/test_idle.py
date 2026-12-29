"""Idle detection on Linux. A small fake compositor speaks just enough of the
Wayland wire protocol, over a real socket, to say when you stop and start."""

import socket
import struct
import sys
import threading
from types import SimpleNamespace

import pytest

from fiona import senses

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux only")


def text(s):
    b = s.encode() + b"\0"
    return struct.pack("=I", len(b)) + b.ljust((len(b) + 3) // 4 * 4, b"\0")


def event(obj, opcode, body=b""):
    return struct.pack("=II", obj, (8 + len(body)) << 16 | opcode) + body


class Compositor:
    def __init__(self, path, notifier_version):
        self.version = notifier_version
        self.requests = []
        self.subscribed = threading.Event()
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(path))
        self.server.listen(1)
        threading.Thread(target=self.serve, daemon=True).start()

    def recv(self, n):
        data = b""
        while len(data) < n:
            chunk = self.conn.recv(n - len(data))
            if not chunk:
                raise EOFError
            data += chunk
        return data

    def serve(self):
        try:
            self.conn, _ = self.server.accept()
            notifiers = set()
            while True:
                obj, word = struct.unpack("=II", self.recv(8))
                op, body = word & 0xFFFF, self.recv((word >> 16) - 8)
                if (obj, op) == (1, 1):                     # get_registry
                    reg, = struct.unpack("=I", body)
                    globs = [(7, "wl_seat", 9)]
                    if self.version:
                        globs.append((8, "ext_idle_notifier_v1", self.version))
                    for name, iface, ver in globs:
                        self.conn.sendall(event(reg, 0, struct.pack("=I", name) + text(iface)
                                                + struct.pack("=I", ver)))
                elif (obj, op) == (1, 0):                   # sync
                    self.conn.sendall(event(struct.unpack("=I", body)[0], 0, bytes(4)))
                elif obj in notifiers:
                    self.notification, self.timeout, _ = struct.unpack("=III", body)
                    self.requests.append(op)
                    self.subscribed.set()
                elif op == 0:                               # registry.bind
                    name, new_id = struct.unpack("=I", body[:4])[0], struct.unpack("=I", body[-4:])[0]
                    if name == 8:
                        notifiers.add(new_id)
        except (EOFError, OSError):
            pass

    def idled(self):
        assert self.subscribed.wait(2)
        self.conn.sendall(event(self.notification, 0))

    def resumed(self):
        self.conn.sendall(event(self.notification, 1))


@pytest.fixture
def mono(monkeypatch):
    m = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(senses, "time", SimpleNamespace(monotonic=lambda: m.now))
    return m


@pytest.fixture
def desktop(tmp_path, monkeypatch, mono):
    """A Wayland desktop with neither GNOME's nor KDE's idle time on D-Bus."""
    monkeypatch.setattr(senses.IdleWatcher, "_dbus", lambda *a: False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-test")
    made = []

    def make(notifier_version=2):
        made.append(Compositor(tmp_path / "wayland-test", notifier_version))
        return made[-1]
    yield make
    for c in made:
        c.server.close()


def test_wayland_idle_time_grows_until_you_come_back(desktop, mono):
    comp = desktop()
    w = senses.IdleWatcher()
    assert w.method == "wayland_idle"
    assert w.seconds() == 0
    comp.idled()
    assert w.seconds() == pytest.approx(comp.timeout / 1000)
    mono.now += 300
    assert w.seconds() == pytest.approx(300 + comp.timeout / 1000)
    comp.resumed()
    assert w.seconds() == 0


@pytest.mark.parametrize("version, request_op", [(1, 1), (2, 2)])
def test_wayland_asks_for_real_input_where_it_can(desktop, version, request_op):
    """Version 2 can ignore idle inhibitors, so a film doesn't count as you being there."""
    comp = desktop(version)
    assert senses.IdleWatcher().method == "wayland_idle"
    assert comp.subscribed.wait(2)
    assert comp.requests == [request_op]


def fake_xlibs(monkeypatch, has_extension):
    info = SimpleNamespace(contents=SimpleNamespace(idle=4000))

    class Fn:
        def __init__(self, result):
            self.result = result

        def __call__(self, *a):
            return self.result
    x11 = SimpleNamespace(XOpenDisplay=Fn(1), XDefaultRootWindow=Fn(2), XCloseDisplay=Fn(0))
    xss = SimpleNamespace(XScreenSaverQueryExtension=Fn(has_extension),
                          XScreenSaverAllocInfo=Fn(info), XScreenSaverQueryInfo=Fn(has_extension))
    libs = {"libX11.so.6": x11, "libXss.so.1": xss}
    monkeypatch.setattr(senses.ctypes, "cdll", SimpleNamespace(LoadLibrary=libs.__getitem__))


def test_no_notifier_and_no_xscreensaver_means_watching_the_cursor(qapp, desktop, monkeypatch):
    """XWayland has no MIT-SCREEN-SAVER, and without it the idle time is always 0."""
    desktop(notifier_version=None)
    fake_xlibs(monkeypatch, has_extension=0)
    assert senses.IdleWatcher().method == "cursor"


def test_xscreensaver_is_used_where_it_exists(monkeypatch, mono):
    monkeypatch.setattr(senses.IdleWatcher, "_dbus", lambda *a: False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    fake_xlibs(monkeypatch, has_extension=1)
    w = senses.IdleWatcher()
    assert (w.method, w.seconds()) == ("xss_idle", 4)


def test_losing_the_compositor_does_not_break_her(qapp, desktop):
    comp = desktop()
    w = senses.IdleWatcher()
    assert comp.subscribed.wait(2)
    comp.conn.shutdown(socket.SHUT_RDWR)
    assert w.seconds() == 0                    # falls back to the cursor, which just "moved"
    assert w._fn is None
