"""What Fiona can perceive: whether you're at the computer, your calendar,
the weather. All network traffic goes through Qt so nothing blocks her."""

import ctypes
import hashlib
import json
import os
import socket
import struct
import sys
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QCursor
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest, QSslSocket

from .store import IS_LINUX, IS_MAC, IS_WIN


# --------------------------------------------------------------------------
# Network
# --------------------------------------------------------------------------

def use_native_tls():
    """Windows' own TLS (Schannel) rather than whatever OpenSSL DLLs get bundled:
    a mismatched pair from the build machine crashed her on her first HTTPS request
    in 2.1.0. Has to happen before anything uses TLS."""
    if IS_WIN and "schannel" in QSslSocket.availableBackends():
        QSslSocket.setActiveBackend("schannel")


class Net(QObject):
    def __init__(self):
        super().__init__()
        use_native_tls()
        self.nam = QNetworkAccessManager(self)

    def _request(self, url, headers, timeout_ms):
        req = QNetworkRequest(QUrl(url))
        req.setTransferTimeout(timeout_ms)
        req.setRawHeader(b"User-Agent", b"Fiona-desktop-cat/2")
        for k, v in (headers or {}).items():
            req.setRawHeader(k.encode(), v.encode())
        return req

    def get(self, url, callback, headers=None, timeout_ms=20000):
        reply = self.nam.get(self._request(url, headers, timeout_ms))
        reply.finished.connect(lambda: self._done(reply, callback))

    def post_json(self, url, body, callback, headers=None, timeout_ms=60000):
        h = dict(headers or {})
        h["Content-Type"] = "application/json"
        reply = self.nam.post(self._request(url, h, timeout_ms), json.dumps(body).encode())
        reply.finished.connect(lambda: self._done(reply, callback))

    def download(self, url, path, callback, timeout_ms=60000):
        """Streams url to path, hashing as it goes.
        callback(sha256 hex, bytes written, status, error)."""
        reply = self.nam.get(self._request(url, None, timeout_ms))
        state = {"f": None, "hash": hashlib.sha256(), "size": 0}
        try:
            state["f"] = open(path, "wb")
        except OSError as e:
            reply.abort()
            reply.deleteLater()
            callback("", 0, 0, str(e))
            return

        def chunk():
            data = bytes(reply.readAll())
            if data:
                state["f"].write(data)
                state["hash"].update(data)
                state["size"] += len(data)

        def finished():
            try:
                chunk()
            except OSError as e:
                reply.setProperty("write_error", str(e))
            state["f"].close()
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
            err = reply.property("write_error") or (
                None if reply.error() == QNetworkReply.NoError else reply.errorString())
            reply.deleteLater()
            try:
                callback(state["hash"].hexdigest(), state["size"], int(status), err)
            except Exception:
                sys.excepthook(*sys.exc_info())

        reply.readyRead.connect(chunk)
        reply.finished.connect(finished)

    @staticmethod
    def _done(reply, callback):
        data = bytes(reply.readAll())
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        err = None if reply.error() == QNetworkReply.NoError else reply.errorString()
        reply.deleteLater()
        try:
            callback(data, int(status), err)
        except Exception:               # a bad response must never take her down
            sys.excepthook(*sys.exc_info())


# --------------------------------------------------------------------------
# Are you there?
# --------------------------------------------------------------------------

class WaylandIdle:
    """Idle time from the compositor, through ext-idle-notify-v1 (KDE Plasma, Sway,
    Hyprland...). Wayland won't say how long you've been idle, only when you stop
    and start, so this keeps track in between.

    It's five small messages, so it talks to the socket directly: pywayland crashed
    the interpreter, and Qt has no API for this."""
    AFTER = 1000                    # ms without input before the compositor says so
    REGISTRY, SYNC, SEAT, NOTIFIER, NOTIFICATION = range(2, 7)     # our object ids

    def __init__(self):
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ["WAYLAND_DISPLAY"])
        self.since = None           # when input stopped, or None while you're active
        self.buffer = b""
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.sock.settimeout(1)
            self.sock.connect(path)
            self._subscribe()
            self.sock.setblocking(False)
        except Exception:
            self.sock.close()
            raise

    def _send(self, obj, opcode, body):
        self.sock.sendall(struct.pack("=II", obj, (8 + len(body)) << 16 | opcode) + body)

    def _events(self):
        """The complete messages received so far, as (object, opcode, body)."""
        while len(self.buffer) >= 8:
            obj, word = struct.unpack_from("=II", self.buffer)
            size = word >> 16
            if size < 8:
                raise OSError("bad Wayland message")
            if len(self.buffer) < size:
                return
            body, self.buffer = self.buffer[8:size], self.buffer[size:]
            if obj == 1 and word & 0xFFFF == 0:
                raise OSError("Wayland protocol error")
            yield obj, word & 0xFFFF, body

    def _receive(self):
        data = self.sock.recv(65536)
        if not data:
            raise OSError("the compositor hung up")
        self.buffer += data

    def _subscribe(self):
        self._send(1, 1, struct.pack("=I", self.REGISTRY))      # wl_display.get_registry
        self._send(1, 0, struct.pack("=I", self.SYNC))          # answered after the last global
        found = {}
        listed = False
        while not listed:
            self._receive()
            for obj, opcode, body in self._events():
                if obj == self.REGISTRY and opcode == 0:
                    name, length = struct.unpack_from("=II", body)
                    interface = body[8:8 + length - 1]
                    found.setdefault(interface, (name, struct.unpack("=I", body[-4:])[0]))
                elif obj == self.SYNC:
                    listed = True
        version = min(found[b"ext_idle_notifier_v1"][1], 2)     # KeyError: not supported here
        for interface, ver, new_id in ((b"wl_seat", 1, self.SEAT),
                                       (b"ext_idle_notifier_v1", version, self.NOTIFIER)):
            text = interface + b"\0"
            self._send(self.REGISTRY, 0, struct.pack("=II", found[interface][0], len(text))
                       + text.ljust((len(text) + 3) // 4 * 4, b"\0") + struct.pack("=II", ver, new_id))
        # Version 2 can ignore idle inhibitors, so a film playing doesn't count as you
        self._send(self.NOTIFIER, version, struct.pack("=III", self.NOTIFICATION, self.AFTER, self.SEAT))

    def seconds(self):
        try:
            while True:
                self._receive()
        except BlockingIOError:
            pass
        for obj, opcode, _ in self._events():
            if obj == self.NOTIFICATION:                        # 0 is idled, 1 is resumed
                self.since = time.monotonic() - self.AFTER / 1000 if opcode == 0 else None
        return 0.0 if self.since is None else time.monotonic() - self.since


class IdleWatcher:
    """Seconds since the last keyboard or mouse input, system-wide."""

    def __init__(self):
        self._fn = None
        self._last_pos = None
        self._last_move = time.monotonic()
        for setup in (self._setup_win, self._setup_mac, self._setup_gnome,
                      self._setup_kde, self._setup_wayland, self._setup_xss):
            try:
                if setup():
                    break
            except Exception:
                continue
        self.method = getattr(self._fn, "__name__", "cursor")

    def seconds(self):
        if self._fn:
            try:
                return self._fn()
            except Exception:
                self._fn = None
        # Fallback: time since the cursor last moved
        pos = QCursor.pos()
        if pos != self._last_pos:
            self._last_pos = pos
            self._last_move = time.monotonic()
        return time.monotonic() - self._last_move

    def _setup_win(self):
        if not IS_WIN:
            return False

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        kernel32.GetTickCount.restype = ctypes.c_uint

        def win_idle():
            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(lii)
            user32.GetLastInputInfo(ctypes.byref(lii))
            return ((kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000
        win_idle()
        self._fn = win_idle
        return True

    def _setup_mac(self):
        if not IS_MAC:
            return False
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        f = cg.CGEventSourceSecondsSinceLastEventType
        f.restype = ctypes.c_double
        f.argtypes = [ctypes.c_int32, ctypes.c_uint32]

        def mac_idle():
            return f(1, 0xFFFFFFFF)        # HID system state, any input event
        mac_idle()
        self._fn = mac_idle
        return True

    def _dbus(self, service, path, iface, method, scale):
        from PySide6.QtDBus import QDBusConnection, QDBusInterface
        bus = QDBusInterface(service, path, iface, QDBusConnection.sessionBus())
        if not bus.isValid():
            return False

        def dbus_idle():
            args = bus.call(method).arguments()
            if not args:
                raise RuntimeError("no idle time")
            return float(args[0]) * scale
        dbus_idle()
        self._fn = dbus_idle
        return True

    def _setup_gnome(self):
        return IS_LINUX and self._dbus("org.gnome.Mutter.IdleMonitor",
                                       "/org/gnome/Mutter/IdleMonitor/Core",
                                       "org.gnome.Mutter.IdleMonitor", "GetIdletime", 0.001)

    def _setup_kde(self):
        return IS_LINUX and self._dbus("org.freedesktop.ScreenSaver", "/ScreenSaver",
                                       "org.freedesktop.ScreenSaver", "GetSessionIdleTime", 0.001)

    def _setup_wayland(self):
        # KDE's D-Bus call says NotSupported on Wayland
        if not (IS_LINUX and os.environ.get("WAYLAND_DISPLAY")):
            return False
        watch = WaylandIdle()

        def wayland_idle():
            return watch.seconds()
        wayland_idle()
        self._fn = wayland_idle
        return True

    def _setup_xss(self):
        if not IS_LINUX:
            return False

        class Info(ctypes.Structure):
            _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                        ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong),
                        ("eventMask", ctypes.c_ulong)]
        x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
        xss = ctypes.cdll.LoadLibrary("libXss.so.1")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(Info)
        xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Info)]
        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return False
        xss.XScreenSaverQueryExtension.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int),
                                                   ctypes.POINTER(ctypes.c_int)]
        if not xss.XScreenSaverQueryExtension(dpy, ctypes.byref(ctypes.c_int()),
                                              ctypes.byref(ctypes.c_int())):
            x11.XCloseDisplay(dpy)      # XWayland hasn't got it, and the idle time would always be 0
            return False
        root = x11.XDefaultRootWindow(dpy)
        info = xss.XScreenSaverAllocInfo()

        def xss_idle():
            xss.XScreenSaverQueryInfo(dpy, root, info)
            return info.contents.idle / 1000
        xss_idle()
        self._fn = xss_idle
        return True


# --------------------------------------------------------------------------
# Weather (Open-Meteo, no key needed)
# --------------------------------------------------------------------------

WEATHER_WORDS = [
    ((0,), "clear"), ((1, 2), "some cloud"), ((3,), "grey"), ((45, 48), "foggy"),
    ((51, 53, 55, 56, 57), "drizzly"), ((61, 63, 65, 66, 67), "rain"),
    ((71, 73, 75, 77, 85, 86), "snow"), ((80, 81, 82), "showers"), ((95, 96, 99), "thunder"),
]


class Weather:
    def __init__(self, net):
        self.net = net
        self.place = ""
        self.coords = None
        self.today = None            # (date, sentence)

    def set_place(self, place):
        if place != self.place:
            self.place, self.coords, self.today = place, None, None

    def summary(self):
        if self.today and self.today[0] == date.today():
            return self.today[1]
        return None

    def refresh(self, done=None):
        if not self.place:
            return
        if self.coords is None:
            url = ("https://geocoding-api.open-meteo.com/v1/search?count=1&format=json&name="
                   + quote(self.place))

            def got_place(data, status, err):
                try:
                    r = json.loads(data)["results"][0]
                    self.coords = (r["latitude"], r["longitude"])
                    self.refresh(done)
                except Exception:
                    pass
            self.net.get(url, got_place)
            return
        lat, lon = self.coords
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
               "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
               "precipitation_probability_max&timezone=auto&forecast_days=1")

        def got(data, status, err):
            try:
                d = json.loads(data)["daily"]
                code = d["weather_code"][0]
                lo, hi = round(d["temperature_2m_min"][0]), round(d["temperature_2m_max"][0])
                rain = d["precipitation_probability_max"][0] or 0
                word = next((w for codes, w in WEATHER_WORDS if code in codes), "")
                s = f"{lo} to {hi}°, {word}." if lo != hi else f"{hi}°, {word}."
                if word == "snow":
                    s += " Snow. Stay in with me."
                elif rain >= 60:
                    s += " Take a coat."
                elif hi >= 26:
                    s += " Warm one. I'll be on the cool tiles."
                elif hi <= 3:
                    s += " Cold. Radiator weather."
                self.today = (date.today(), s)
                if done:
                    done(s)
            except Exception:
                pass
        self.net.get(url, got)


# --------------------------------------------------------------------------
# Calendar (iCal / .ics links, e.g. Google's "secret address in iCal format")
# --------------------------------------------------------------------------

class Calendar(QObject):
    parsed = Signal(object, object)          # url, list of events

    def __init__(self, net):
        super().__init__()
        self.net = net
        self.by_url = {}
        self.events = []                      # [(start, end, title, all_day)]
        self.error = None
        self.parsed.connect(self._store)

    def refresh(self, urls):
        urls = [u.strip().replace("webcal://", "https://", 1) for u in urls if u.strip()]
        for u in list(self.by_url):
            if u not in urls:
                del self.by_url[u]
        for u in urls:
            self.net.get(u, lambda data, status, err, u=u: self._fetched(u, data, status, err),
                         timeout_ms=30000)
        if not urls:
            self._rebuild()

    def _fetched(self, url, data, status, err):
        if err or status >= 400 or not data:
            self.error = err or f"HTTP {status}"
            return
        # Big calendars take a moment to expand, so do it off the UI thread
        threading.Thread(target=self._parse, args=(url, data), daemon=True).start()

    def _parse(self, url, data):
        try:
            import icalendar
            import recurring_ical_events
        except ImportError:
            self.error = "calendar support isn't installed"
            return
        try:
            cal = icalendar.Calendar.from_ical(data)
            now = datetime.now()
            out = []
            for ev in recurring_ical_events.of(cal).between(now - timedelta(days=1),
                                                             now + timedelta(days=2)):
                if str(ev.get("STATUS", "")).upper() == "CANCELLED":
                    continue
                start = ev.get("DTSTART").dt
                end = ev.get("DTEND").dt if ev.get("DTEND") else start
                title = str(ev.get("SUMMARY", "Something"))
                all_day = not isinstance(start, datetime)
                if all_day:
                    start = datetime.combine(start, datetime.min.time())
                    end = datetime.combine(end, datetime.min.time())
                else:
                    if start.tzinfo:
                        start = start.astimezone().replace(tzinfo=None)
                    if isinstance(end, datetime) and end.tzinfo:
                        end = end.astimezone().replace(tzinfo=None)
                out.append((start, end, title, all_day))
            self.error = None
            self.parsed.emit(url, out)
        except Exception as e:
            self.error = f"couldn't read the calendar: {e}"

    def _store(self, url, events):
        self.by_url[url] = events
        self._rebuild()

    def _rebuild(self):
        evs = [e for lst in self.by_url.values() for e in lst]
        self.events = sorted(set(evs), key=lambda e: e[0])

    def today_all_day(self):
        today = date.today()
        return [t for s, e, t, ad in self.events if ad and s.date() <= today < max(e.date(), s.date() + timedelta(days=1))]

    def upcoming(self, within_minutes=24 * 60):
        now = datetime.now()
        limit = now + timedelta(minutes=within_minutes)
        return [(s, t) for s, e, t, ad in self.events if not ad and now - timedelta(minutes=1) <= s <= limit]
