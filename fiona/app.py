"""Entry point: python -m fiona, or the packaged app."""

import signal
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from . import __version__, sprites
from .store import IS_WIN, config_dir


def main():
    argv = sys.argv
    if "--icon" in argv:                  # used by the build to make app icons
        app = QGuiApplication(argv)
        path = argv[argv.index("--icon") + 1]
        if not sprites.icon_image(256).save(path):
            sys.exit(f"Couldn't write {path}")
        return
    if "--preview" in argv:
        app = QGuiApplication(argv)
        i = argv.index("--preview")
        sprites.preview_sheet(argv[i + 1] if len(argv) > i + 1 else "fiona-sheet.png")
        return

    if "--selftest" in argv:              # run by CI against the packaged app
        app = QGuiApplication(argv)
        sys.exit(selftest())

    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(argv)
    app.setApplicationName("Fiona")
    app.setQuitOnLastWindowClosed(False)
    lock = QLockFile(str(config_dir() / "fiona.lock"))
    if not lock.tryLock(200):
        print("Fiona is already running.")
        return
    crash_log()
    from .cat import Fiona
    cat = Fiona(app)
    cat.start()
    code = app.exec()
    lock.unlock()
    sys.exit(code)


def crash_log():
    """Hard crashes and uncaught errors go to crash.log in her settings folder.
    The packaged app has no console, so otherwise they vanish without a trace."""
    import faulthandler
    import threading
    import traceback
    from datetime import datetime
    path = config_dir() / "crash.log"
    try:
        if path.exists() and path.stat().st_size > 256_000:
            path.unlink()
        log = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    log.write(f"--- Fiona {__version__} started {datetime.now():%Y-%m-%d %H:%M:%S}\n")
    faulthandler.enable(log)

    def excepthook(kind, value, tb):
        try:
            log.write("".join(traceback.format_exception(kind, value, tb)))
        except (OSError, ValueError):
            pass
        if sys.__stderr__:
            sys.__excepthook__(kind, value, tb)
    sys.excepthook = excepthook
    threading.excepthook = lambda a: excepthook(a.exc_type, a.exc_value, a.exc_traceback)
    crash_log.file = log           # keep the handle alive for faulthandler


def selftest():
    """Exercise everything that packaging can break. Exit code 0 means fine."""
    import tempfile
    from datetime import datetime
    failures = []
    # The windowed Windows build has no stdout, so CI reads selftest.log instead
    report = config_dir() / "selftest.log"
    report.write_text("", encoding="utf-8")

    def say(*words):
        line = " ".join(str(w) for w in words)
        if sys.stdout:
            print(line)
        with open(report, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def check(name, fn):
        try:
            fn()
            say("ok  ", name)
        except Exception as e:
            failures.append(name)
            say("FAIL", name, repr(e))

    def calendar():
        import icalendar
        import recurring_ical_events
        ics = (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1\r\n"
               b"DTSTART;TZID=Europe/London:20260101T090000\r\nDURATION:PT1H\r\n"
               b"RRULE:FREQ=DAILY\r\nSUMMARY:Test\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        cal = icalendar.Calendar.from_ical(ics)
        evs = recurring_ical_events.of(cal).between(datetime(2026, 6, 1), datetime(2026, 6, 3))
        assert len(evs) == 2, len(evs)

    def sound():
        from .sound import _make_purr
        with tempfile.TemporaryDirectory() as d:
            _make_purr(d + "/p.wav", 0.5, seconds=0.3)

    def idle():
        from .senses import IdleWatcher
        IdleWatcher().seconds()

    def network():
        # A real handshake: "TLS is available" passed in 2.1.0 while every request crashed
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtNetwork import QSslSocket
        from .senses import Net
        net = Net()
        if IS_WIN:
            assert QSslSocket.activeBackend() == "schannel", QSslSocket.activeBackend()
        assert QSslSocket.supportsSsl(), "no TLS backend"
        for attempt in range(2):            # one retry, so a network blip doesn't sink a release
            loop, got = QEventLoop(), []
            net.get("https://api.github.com/",
                    lambda data, status, err: (got.append((status, err)), loop.quit()), timeout_ms=20000)
            QTimer.singleShot(25000, loop.quit)
            loop.exec()
            if got and got[0][0]:
                return
        raise AssertionError(got or "no answer from api.github.com")

    def brain():
        from .brain import understand_locally
        assert understand_locally("remind me to test at 3", datetime(2026, 1, 1, 10), 25)[1]

    def update():
        from .update import is_newer, parse_version, pick
        release = {"tag_name": "v99.0.0", "assets": [
            {"name": n, "browser_download_url": "https://example.com/" + n, "size": 1}
            for n in ("Fiona-Setup-99.0.0.exe", "Fiona-99.0.0-mac-apple-silicon.dmg",
                      "Fiona-99.0.0-mac-intel.dmg", "Fiona-99.0.0-x86_64.AppImage", "SHA256SUMS")]}
        found = pick(release)
        assert found and is_newer(found["version"], "2.0.0"), found
        assert parse_version(__version__) is not None or __version__.startswith("dev"), __version__

    check("sprites", lambda: sprites.build_frames(3, 1.0, "christmas"))
    check("calendar", calendar)
    check("sound", sound)
    check("idle", idle)
    check("tls", network)
    check("brain", brain)
    check("update", update)
    return 1 if failures else 0
