"""Headless test set-up. Qt runs offscreen, her settings and memory go to a
temporary folder, and time, idle and the pointer are faked: nothing sleeps."""

import os
import random
from datetime import date, datetime, timedelta
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

WEDNESDAY = datetime(2026, 6, 10, 11, 0)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    """Never touch the real config.json, memory.json or start-up entries."""
    for var in ("APPDATA", "XDG_CONFIG_HOME", "HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(tmp_path))
    return tmp_path


class Clock:
    def __init__(self, when):
        self.now = when
        self.mono = 10_000.0

    def set(self, when):
        self.mono += max(0.0, (when - self.now).total_seconds())
        self.now = when

    def advance(self, seconds=0, minutes=0):
        delta = seconds + minutes * 60
        self.now += timedelta(seconds=delta)
        self.mono += delta


@pytest.fixture
def clock(monkeypatch):
    c = Clock(WEDNESDAY)

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return c.now

    class FakeDate(date):
        @classmethod
        def today(cls):
            return c.now.date()

    from fiona import brain, cat, senses, store
    for mod in (cat, store, senses, brain):
        monkeypatch.setattr(mod, "datetime", FakeDatetime)
        if hasattr(mod, "date"):
            monkeypatch.setattr(mod, "date", FakeDate)
    monkeypatch.setattr(cat, "time", SimpleNamespace(monotonic=lambda: c.mono))
    return c


class Pointer:
    """Stands in for QCursor so tests decide where the pointer is."""
    def __init__(self):
        self.at = QPoint(-5000, -5000)        # well away from her

    def pos(self):
        return self.at


@pytest.fixture
def pointer(monkeypatch):
    p = Pointer()
    from fiona import cat
    monkeypatch.setattr(cat, "QCursor", p)
    return p


@pytest.fixture
def cat(qapp, clock, pointer):
    from fiona.cat import Fiona
    f = Fiona(qapp)
    f.rng = random.Random(1)
    f.idle = SimpleNamespace(seconds=lambda: f._idle)
    f._idle = 0.0
    f.purrs = 0

    def purr():
        f.purrs += 1
    f.sound = SimpleNamespace(purr=purr, enabled=True, volume=0.5)
    f.start()
    f.timer.stop()                 # tests drive tick() and second() themselves
    f.bubble = None
    f.queue.clear()
    f.said = []
    real_say = f.say

    def say(text, *a, **kw):
        f.said.append(text)
        return real_say(text, *a, **kw)
    f.say = say
    yield f
    f.hide()
    f.deleteLater()


@pytest.fixture
def live(cat, clock):
    """live(n): n seconds of her day, one second() at a time."""
    def run(n):
        for _ in range(int(n)):
            clock.advance(1)
            cat.second()
    return run
