"""Runs one multi-display scenario in its own process and prints the result as JSON.

Qt reads the offscreen platform's screen layout once, when the application
starts, so each layout needs a fresh process. tests/test_displays.py calls this.

    python tests/screens_runner.py <layout> <scenario>

Two things the offscreen platform can't fake, so these layouts work around them:
- availableGeometry() is always the whole screen, so there are no taskbars.
  The heights below are the work areas.
- It reports logical and native pixels as the same thing (as macOS does).
  "mapping": "windows" patches in the native mapping Windows uses, so a layout
  copied from a real Windows machine behaves as it does there.
Offscreen makes the screen whose name sorts first the primary, hence 1-, 2-.
"""

import json
import os
import random
import sys
import tempfile
from pathlib import Path

LAYOUTS = {
    # Measured on the laptop where she got stuck: 13-inch laptop panel at 125%,
    # an LG on its left at 100%. Logical floors 1155 and 1458, which are only
    # 14 native pixels apart.
    "laptop_lg_left": {"mapping": "windows", "screens": [
        {"name": "1-laptop", "x": 0, "y": 0, "width": 1805, "height": 1155, "dpr": 1.25},
        {"name": "2-lg", "x": -1920, "y": 426, "width": 1920, "height": 1032, "dpr": 1.0},
    ]},
    # The same laptop with the LG on its right instead: a 451 px logical gap.
    "laptop_lg_right": {"mapping": "windows", "screens": [
        {"name": "1-laptop", "x": 0, "y": 0, "width": 1805, "height": 1155, "dpr": 1.25},
        {"name": "2-lg", "x": 2256, "y": 400, "width": 1920, "height": 1032, "dpr": 1.0},
    ]},
    # Same scale, bottoms level: she should just walk across.
    "level": {"mapping": "mac", "screens": [
        {"name": "1-main", "x": 0, "y": 0, "width": 1440, "height": 900, "dpr": 2.0},
        {"name": "2-side", "x": 1440, "y": -180, "width": 1920, "height": 1080, "dpr": 1.0},
    ]},
    # Second display sits higher: its floor is above hers, so she has to hop up.
    "raised": {"mapping": "mac", "screens": [
        {"name": "1-main", "x": 0, "y": 0, "width": 1440, "height": 900, "dpr": 1.0},
        {"name": "2-side", "x": 1440, "y": -400, "width": 1280, "height": 800, "dpr": 1.0},
    ]},
    # Stacked: an external above the laptop, nothing beside either.
    "stacked": {"mapping": "mac", "screens": [
        {"name": "1-laptop", "x": 0, "y": 0, "width": 1512, "height": 945, "dpr": 2.0},
        {"name": "2-above", "x": -200, "y": -1080, "width": 1920, "height": 1080, "dpr": 1.0},
    ]},
    # Three in a row.
    "three": {"mapping": "mac", "screens": [
        {"name": "1-middle", "x": 0, "y": 0, "width": 1920, "height": 1080, "dpr": 1.0},
        {"name": "2-left", "x": -1920, "y": 0, "width": 1920, "height": 1080, "dpr": 1.0},
        {"name": "3-right", "x": 1920, "y": 0, "width": 1920, "height": 1080, "dpr": 1.0},
    ]},
    "single": {"mapping": "windows", "screens": [
        {"name": "1-only", "x": 0, "y": 0, "width": 1805, "height": 1155, "dpr": 1.25},
    ]},
}


def boot(layout):
    spec = LAYOUTS[layout]
    tmp = Path(tempfile.mkdtemp(prefix="fiona-test-"))
    cfg = tmp / "screens.json"
    cfg.write_text(json.dumps({"screens": [dict(s, logicalDpi=96, logicalBaseDpi=96)
                                           for s in spec["screens"]]}))
    # Qt splits the platform string on ":", so a Windows drive letter would break it
    os.chdir(tmp)
    os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={cfg.name}"
    for var in ("APPDATA", "XDG_CONFIG_HOME", "HOME"):
        os.environ[var] = str(tmp)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    (Path(os.environ["APPDATA"]) / ("Fiona" if sys.platform == "win32" else "fiona")).mkdir(exist_ok=True)

    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    import fiona.cat as cat_mod
    if hasattr(cat_mod, "_factor"):
        if spec["mapping"] == "windows":
            cat_mod._factor = lambda s: s.devicePixelRatio()
        else:
            cat_mod._factor = lambda s: 1.0
    cat = cat_mod.Fiona(app)
    cat.rng = random.Random(4)
    cat.cfg["wanders_off"] = False        # so she can't get home by vanishing and coming back
    cat.sound.purr = lambda: None
    cat.second = lambda: None             # the day scheduler isn't under test here
    cat.start()
    cat.bubble = None
    cat.queue.clear()
    return app, cat


def screen_name_at(cat, app):
    """Which screen her feet are over, by the cat's own idea if it has one."""
    scr = getattr(cat, "scr", None)
    if scr is not None:
        return scr.name()
    from PySide6.QtCore import QPoint
    fx = cat.x + cat.width() / 2
    fy = cat.y + cat.height() - cat.u - 2
    s = app.screenAt(QPoint(int(fx), int(fy)))
    return s.name() if s else None


def feet(cat):
    return cat.x + cat.width() / 2, cat.y + cat.height() - cat.u


def run_ticks(cat, app, n, stop=None):
    trace = []
    for _ in range(n):
        cat.tick()
        fx, fy = feet(cat)
        trace.append((cat.state, round(fx), round(fy), screen_name_at(cat, app)))
        if stop and stop(cat):
            break
    return trace


def summary(trace):
    states = []
    for st, fx, fy, scr in trace:
        if not states or states[-1][0] != st or states[-1][3] != scr:
            states.append((st, fx, fy, scr))
    return states


def drop_on(cat, app, name, fx):
    """Pick her up and let go with her feet at fx, 300 px above that screen's floor."""
    from PySide6.QtCore import QPointF
    scr = next(s for s in app.screens() if s.name() == name)
    g = scr.availableGeometry()
    cat.set_state("held")
    cat.x = fx - cat.width() / 2
    cat.y = g.y() + g.height() - 300 - cat.height()
    cat.move(round(cat.x), round(cat.y))
    cat.press_global = cat.geometry().center()
    cat.press_origin = QPointF(cat.x, cat.y)
    cat.dragging = True

    class Release:
        def button(self):
            from PySide6.QtCore import Qt
            return Qt.LeftButton

        def position(self):
            return QPointF(10, 10)
    cat.mouseReleaseEvent(Release())


# ---------------------------------------------------------------- scenarios

def wander_off_left(app, cat):
    """What happened on the real machine: she sets off for a nap past the left
    edge of the laptop, where the LG is."""
    g = app.primaryScreen().availableGeometry()
    cat.x = g.x() + 60 - cat.width() / 2
    cat.leave()
    trace = run_ticks(cat, app, 6000, stop=lambda c: c.state == "away")
    return {"states": summary(trace), "final": cat.state}


def roams_back(app, cat):
    """Dropped on the second display, she must find her own way back to the first."""
    second = sorted(s.name() for s in app.screens())[1]
    first = sorted(s.name() for s in app.screens())[0]
    sg = next(s for s in app.screens() if s.name() == second).availableGeometry()
    drop_on(cat, app, second, sg.x() + sg.width() / 2)
    trace = run_ticks(cat, app, 60000,
                      stop=lambda c: screen_name_at(c, app) == first and c.state != "walk")
    on = [t[3] for t in trace]
    return {"landed_on": on[40] if len(on) > 40 else None, "reached": on[-1],
            "states": summary(trace)[:30], "ticks": len(trace)}


def walk_across(app, cat):
    """Send her to the other display and record each crossing."""
    other = next(s for s in app.screens() if s is not app.primaryScreen())
    g = other.availableGeometry()
    cat.walk_to(g.x() + g.width() / 2 - cat.width() / 2, screen=other)
    trace = run_ticks(cat, app, 4000, stop=lambda c: c.state != "walk" and c.state not in ("fall", "hop")
                      and getattr(c, "dest", None) is None)
    fx, fy = feet(cat)
    return {"states": summary(trace), "final": [cat.state, round(fx), round(fy), cat.scr.name()],
            "floor": g.y() + g.height(), "max_jump": max_step(trace)}


def max_step(trace):
    """Largest one-tick move in native pixels: should stay small on a walk crossing."""
    return max((abs(a[1] - b[1]) for a, b in zip(trace, trace[1:]) if a[3] == b[3]), default=0)


def come_in_where_you_are(app, cat):
    cat.vanish()
    other = next(s for s in app.screens() if s is not app.primaryScreen())
    g = other.availableGeometry()
    import fiona.cat as cat_mod
    from PySide6.QtCore import QPoint
    cat_mod.QCursor = type("C", (), {"pos": staticmethod(lambda: QPoint(g.center().x(), g.bottom() - 50))})
    cat.come_in()
    trace = run_ticks(cat, app, 2000, stop=lambda c: not c.entering)
    return {"screen": cat.scr.name(), "states": summary(trace)}


def unplugged(app, cat):
    """Her display goes away while she's on it."""
    other = next(s for s in app.screens() if s is not app.primaryScreen())
    g = other.availableGeometry()
    drop_on(cat, app, other.name(), g.x() + g.width() / 2)
    run_ticks(cat, app, 200)
    real_screens = app.screens
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.screens = staticmethod(lambda: [s for s in real_screens() if s is not other])
    cat.screen_gone(other)
    trace = run_ticks(cat, app, 300)
    fx, fy = feet(cat)
    pg = app.primaryScreen().availableGeometry()
    return {"screen": cat.scr.name(), "feet": [round(fx), round(fy)],
            "primary": [pg.x(), pg.y(), pg.width(), pg.height()], "states": summary(trace)}


def single_trace(app, cat):
    """A long run on one display, for comparing with the code before the change."""
    import fiona.cat as cat_mod
    from datetime import datetime
    clock = {"t": 1000.0}
    cat_mod.time.monotonic = lambda: clock["t"]

    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 6, 10, 11, 0)
    cat_mod.datetime = Fixed
    trace = []
    for i in range(20000):
        clock["t"] += 0.1
        cat.tick()
        if cat.state == "away":
            cat.come_in()
        trace.append((cat.state, round(cat.x, 2), round(cat.y, 2)))
    return {"trace": trace}


def single_trace_busy(app, cat):
    """Several seeds with wandering off, being carried and dropped, and petting."""
    import fiona.cat as cat_mod
    from datetime import datetime
    clock = {"t": 1000.0}
    cat_mod.time.monotonic = lambda: clock["t"]

    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 6, 10, 11, 0)
    cat_mod.datetime = Fixed
    cat.cfg["wanders_off"] = True
    cat.set_state = _short(cat.set_state)
    g = app.primaryScreen().availableGeometry()
    trace = []
    for seed in range(6):
        cat.rng = random.Random(seed)
        for i in range(6000):
            clock["t"] += 0.1
            if i == 3000:
                drop_on(cat, app, app.primaryScreen().name(), g.x() + g.width() * 0.8)
            if i % 700 == 350:
                cat.pet("ears")
            cat.tick()
            if cat.state == "away" and i % 50 == 0:
                cat.come_in()
            trace.append((cat.state, round(cat.x, 2), round(cat.y, 2)))
    return {"trace": trace}


def _short(set_state):
    """Caps naps so a short run sees plenty of state changes."""
    def wrapped(name, ticks=None):
        set_state(name, ticks)
        cat = set_state.__self__
        cat.left = min(cat.left, 120)
    return wrapped


if __name__ == "__main__":
    layout, scenario = sys.argv[1], sys.argv[2]
    app, cat = boot(layout)
    result = globals()[scenario](app, cat)
    print("RESULT " + json.dumps(result))
