"""Fiona herself: the window, how she behaves, and her day."""

import math
import random
import time
from collections import deque
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter,
                           QPainterPath, QPen, QPixmap, QRegion)
from PySide6.QtWidgets import (QDialog, QLabel, QLineEdit, QMenu, QSystemTrayIcon, QVBoxLayout,
                               QWidget)

from . import __version__, desktop, routine, sprites, update
from .brain import Brain, describe_due
from .senses import Calendar, IdleWatcher, Net, Weather
from .settings import SettingsDialog
from .sound import Sound
from .store import (IS_LINUX, IS_MAC, IS_WIN, Memory, day_matches, guess_first_name,
                    load_config, parse_hhmm, save_config, set_autostart)

TICK_MS = 100
BUBBLE_SPACE = 125
BUBBLE_TEXT_W = 210

WATER = ["Drink some water.", "Water. Go on.", "When did you last have a drink?",
         "Have a drink. I'll watch."]
STRETCH = ["Up you get. Stretch your legs.", "Stand up for a minute. I'll keep your seat warm.",
           "Look at something far away for a bit.",
           "You've been sat there ages. Even I move more than this."]
BEDTIME = ["It's getting late. Bed soon?", "I'm going to sleep. You should too.",
           "Still up? Tomorrow you would like some sleep.", "Bed. Go on."]
PURRS = ["prrrr", "mrrp", "prrrrrrr", "mrrrow", "prrp?"]
SCRATCH = ["*leans into it*", "Prrrrrrrr. Yes. There.", "*eyes close*", "Mrrp. Don't stop.",
           "*pushes her chin into your hand*"]
ALOOF = ["*flicks tail*", "*looks at your hand*", "Mrr.", "*tolerates it*"]
YAWNS = ["mrrrraaaow", "*meow-yawn*", "mraaawww"]
MEAL_LINES = [["Mrrrow? It's {meal} time.", "Is it {meal}? I think it's {meal}."],
              ["MEOW. {Meal}.", "MEOW. MEOW. {Meal}."],
              ["MEEEOOOOOW.", "MRROOOOOW. FOOD."],
              ["I am wasting away. {Meal}. Now."]]
FED = ["*satisfied tail*", "Prrrp. Thank you.", "*licks lips*", "Good. Carry on."]
LATE_EATER = ["{Meal}. I know you'll be ages. I'm saying it anyway.",
              "{Meal}. I know, you never eat till later. Still."]


def _factor(screen):
    """Logical to native pixels for this screen (see desktop.py). macOS is all points."""
    return 1.0 if IS_MAC else screen.devicePixelRatio()


def _count(n, unit):
    return f"{n} {unit}" if n == 1 else f"{n} {unit}s"


def _hm(mins):
    mins = int(mins)
    return f"{mins // 60}h {mins % 60}m" if mins >= 60 else _count(mins, "minute")


class TalkBox(QLineEdit):
    def __init__(self, on_send):
        super().__init__(None)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setPlaceholderText("Talk to Fiona...")
        self.setFixedWidth(280)
        self.setStyleSheet("QLineEdit { background: #fffdf8; color: #202024; border: 2px solid #202024;"
                           " border-radius: 9px; padding: 6px 9px; font-size: 13px; }")
        self.returnPressed.connect(lambda: (self.hide(), on_send(self.text().strip())))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)


class Fiona(QWidget):
    def __init__(self, app):
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        if IS_LINUX:
            flags |= Qt.X11BypassWindowManagerHint    # no decorations, every workspace
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        if IS_MAC:
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setMouseTracking(True)
        self.app = app
        self.rng = random.Random()
        self.cfg, cfg_error = load_config()
        self.mem = Memory()

        self.net = Net()
        self.idle = IdleWatcher()
        self.calendar = Calendar(self.net)
        self.weather = Weather(self.net)
        self.brain = Brain(self.net)
        self.updater = update.Updater(self.net)
        update.clear_downloads()
        self.sound = Sound()
        self.talkbox = TalkBox(self.ask)

        self.font_bubble = QFont()
        self.font_bubble.setPointSizeF(10)
        self.font_loud = QFont()
        self.font_loud.setPointSizeF(12)
        self.font_loud.setBold(True)
        self.font_label = QFont()
        self.font_label.setPointSizeF(8.5)
        self.font_z = QFont()
        self.font_z.setBold(True)

        self.today_str = date.today().isoformat()
        self.hat = None
        self.scr = QGuiApplication.primaryScreen()     # the display whose floor she's on
        self.dpr = None
        self.build_sprites()

        # body
        self.t = 0
        self.state, self.left = "sit", 30
        self.facing = 1
        self.x = self.y = 0.0
        self.target, self.after_walk = 0.0, None
        self.dest = None                # (screen, x, after) when walking to another display
        self.hop = None
        self.entering = False
        self.walk_anim = 0
        self.vy = 0.0
        self.pounce = None
        self.blink = self.flick = self.happy = self.surprise = 0
        self.look = None
        self.hearts = []
        self.away_until = 0.0

        # speech
        self.bubble = None
        self.queue = []
        self.gap = 0

        # you
        self.press_global = self.press_origin = None
        self.dragging = False
        self.cursor_hist = deque()
        self.hover_hist = deque()
        self.last_stroke = 0.0
        self.last_hover_purr = 0.0
        self.play_until = 0.0
        self.user_away = False
        self.away_started = 0.0
        self.expect_back = None     # minutes after 04:00 you usually get back, if she knows
        self.waiting = False        # she's woken up to wait for you
        self.late_said = None       # the day she last said you're up late

        # day
        self.active_water = self.active_stretch = 0
        self.active_acc = 0
        self.daily_done = {}
        self.meal = None
        self.focus_until = self.break_until = self.quiet_until = self.hidden_until = None
        self.focus_len = self.cfg["focus_minutes"]
        self.last_bed_nudge = {}
        self.cal_warned = set()
        self.next_cal_refresh = 0.0
        self.greet_wants_weather = 0.0
        self.next_update_check = time.monotonic() + 3 * 60
        self._mask = None

        self.sound.enabled = self.cfg["sounds"]
        self.sound.volume = self.cfg["volume"]
        self.weather.set_place(self.cfg["weather_place"])

        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.build_menu)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(QIcon(QPixmap.fromImage(sprites.icon_image(64))), self)
            self.tray.setToolTip("Fiona")
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self.tray_clicked)
            self.tray.show()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        app.aboutToQuit.connect(self.mem.save)
        app.screenRemoved.connect(self.screen_gone)
        if cfg_error:
            self.queue.append(dict(text=cfg_error, seconds=20))
        if self.mem.recovered:
            self.queue.append(dict(text="I had a funny turn yesterday. I think I'm all right.", seconds=10))

    # ================================================================ basics

    @property
    def name(self):
        return (self.cfg.get("name") or "").strip() or guess_first_name()

    def today_hat(self):
        today = date.today()
        for b in self.cfg.get("birthdays", []):
            if b.get("date") == today.strftime("%m-%d"):
                return "party"
        if today.month == 12 and today.day <= 26:
            return "christmas"
        return None

    def build_sprites(self):
        screen = self.scr or QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        self.dpr = dpr
        block = max(1, round(float(self.cfg.get("scale", 3)) * dpr))
        self.u = block / dpr
        self.hat = self.today_hat()
        self.frames = sprites.build_frames(block, dpr, self.hat)
        self.sw, self.sh = sprites.GRID_W * self.u, sprites.GRID_H * self.u
        # Her own record of her size. On Windows, moving to a display with a different
        # scale briefly resizes the window before Qt restores it, and her floor and
        # position mustn't follow that.
        self.win_w, self.win_h = int(max(280, self.sw + 60)), int(BUBBLE_SPACE + self.sh)
        self.setFixedSize(self.win_w, self.win_h)
        self._mask = None

    def avail(self):
        return self.screen_now().availableGeometry()

    def screen_now(self):
        if self.scr is None or self.scr not in QGuiApplication.screens():
            self.scr = QGuiApplication.primaryScreen()
        return self.scr

    def use_screen(self, screen):
        """She's on this display now. Her pixels are redrawn for its scaling so
        they stay crisp, keeping her feet where they were."""
        self.scr = screen
        if screen.devicePixelRatio() != self.dpr:
            fx, fy = self.feet()
            self.build_sprites()
            self.x, self.y = fx - self.win_w / 2, fy - self.win_h + self.u

    def feet(self):
        return self.x + self.win_w / 2, self.y + self.win_h - self.u

    def displays(self):
        return [desktop.Display(s, s.geometry().getRect(), s.availableGeometry().getRect(), _factor(s))
                for s in QGuiApplication.screens()]

    @staticmethod
    def display_of(screen, ds):
        return next((d for d in ds if d.key is screen), None)

    def floor_y(self, g):
        return g.y() + g.height() - self.win_h + self.u

    def x_range(self, g):
        margin = (self.win_w - self.sw) / 2
        return g.x() - margin, g.x() + g.width() - margin - self.sw

    def origin(self):
        return QPointF((self.win_w - self.sw) / 2, self.win_h - self.sh)

    def frame(self):
        F, s, t = self.frames, self.state, self.t
        if s == "walk":
            return F["walk"][(self.walk_anim // 2) % 4]
        if s in ("sleep", "blanket"):
            return F[s][(t // 15) % 2]
        if s in ("groom", "meow", "held"):
            return F[s][(t // 4) % 2]
        if s in ("crouch", "kick"):
            return F[s][(t // 2) % 2]
        if s in ("stretch", "yawn", "pounce", "fall"):
            return F[s][0]
        if s == "hop":
            return F["pounce"][0]
        if self.surprise:
            return F["sit_wide"][0]
        if self.happy:
            return F["sit_happy"][0]
        if self.blink:
            return F["sit_blink"][0]
        if self.look:
            return F["sit_look_" + self.look][0]
        if self.flick:
            return F["sit_flick"][0]
        return F["sit"][0]

    def head_global(self):
        fr = self.frame()
        return QPointF(self.x, self.y) + self.origin() + fr.head[self.facing]

    def centre_x_global(self):
        return self.x + self.win_w / 2

    # ================================================================ behaviour

    def start(self):
        self.use_screen(QGuiApplication.primaryScreen())
        g = self.scr.availableGeometry()
        self.y = self.floor_y(g)
        lo, hi = self.x_range(g)
        self.x = self.rng.uniform(lo + (hi - lo) * 0.3, lo + (hi - lo) * 0.8)
        self.move(round(self.x), round(self.y))
        self.show()
        # Only with real Cocoa windows: under any other Qt platform (offscreen, in
        # tests) winId() isn't an NSView, and pyobjc crashes on it, past any except
        if IS_MAC and QGuiApplication.platformName() == "cocoa":
            self.mac_tweaks()
        self.timer.start(TICK_MS)
        self.refresh_world()
        self.greet(startup=True)

    def mac_tweaks(self):
        """Needs pyobjc. No Dock icon, and she shows on every Space."""
        try:
            import AppKit
            import objc
            AppKit.NSApplication.sharedApplication().setActivationPolicy_(
                AppKit.NSApplicationActivationPolicyAccessory)
            win = objc.objc_object(c_void_p=int(self.winId())).window()
            win.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                       | AppKit.NSWindowCollectionBehaviorStationary
                                       | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        except Exception:
            pass

    def set_state(self, name, ticks=None):
        self.state = name
        self.dest = self.hop = None
        night = datetime.now().hour >= 23 or datetime.now().hour < 6
        spans = {"sit": (40, 150), "groom": (40, 90), "stretch": (16, 16), "yawn": (14, 14),
                 "sleep": (3000, 6000) if night else (900, 3000), "crouch": (10, 16),
                 "kick": (20, 26), "meow": (24, 24)}
        spans["blanket"] = spans["sleep"]
        lo, hi = spans.get(name, (30, 30))
        self.left = ticks if ticks is not None else self.rng.randint(lo, hi)
        if name == "walk":
            ds = self.displays()
            if len(ds) > 1:
                # Mostly stays on the display you're using; wanders back to it if not
                yours = QGuiApplication.screenAt(QCursor.pos())
                if self.rng.random() < (0.12 if yours is self.scr else 0.35) \
                        and self.wander_elsewhere(ds, yours):
                    return
            lo, hi = self.x_range(self.avail())
            for _ in range(10):
                tx = self.rng.uniform(lo, hi)
                if abs(tx - self.x) > 80:
                    break
            self.walk_to(tx)

    def walk_to(self, x, after=None, screen=None):
        if screen is not None and screen is not self.scr:
            self.dest = (screen, x, after)
            return self.next_leg()
        self.dest = None
        self.state = "walk"
        self.target = x
        self.after_walk = after
        self.facing = 1 if x > self.x else -1

    # ---- getting about between displays

    def wander_elsewhere(self, ds, yours):
        """Over to where you are, or failing that another display she can reach."""
        here = self.display_of(self.scr, ds)
        reachable = [d for d in ds if d is not here and here and desktop.route(here, d, ds)]
        if not reachable:
            return False
        there = next((d for d in reachable if d.key is yours), None) or self.rng.choice(reachable)
        lo, hi = self.x_range(there.key.availableGeometry())
        self.walk_to(self.rng.uniform(lo, hi), screen=there.key)
        return True

    def next_leg(self):
        """Walk to where she steps over to the next display on the way to self.dest."""
        screen, x, after = self.dest
        ds = self.displays()
        here, there = self.display_of(self.scr, ds), self.display_of(screen, ds)
        path = desktop.route(here, there, ds) if here and there else None
        if not path or len(path) == 1:
            if not path and after != "exit":
                lo, hi = self.x_range(self.avail())
                x = min(max(x, lo), hi)
            return self.walk_to(x, after)
        side = desktop.neighbours(here, ds)[path[1]]
        cross_x = desktop.crossing_x(here, path[1], side, self.feet()[0]) - self.win_w / 2
        self.state = "walk"
        self.target = cross_x
        self.after_walk = "cross"
        if cross_x != self.x:
            self.facing = 1 if cross_x > self.x else -1

    def cross(self):
        ds = self.displays()
        here = self.display_of(self.scr, ds)
        path = desktop.route(here, self.display_of(self.dest[0], ds), ds) if here else None
        if not path or len(path) < 2:
            self.dest = None
            return self.set_state("sit")
        nxt = path[1]
        # Taskbars differ in height between displays, so a small step still counts as level
        how, fx, fy, land_x = desktop.arrive(here, nxt, *self.feet(), tolerance=max(24, 5 * self.u))
        self.use_screen(nxt.key)
        # Same tick as her centre crosses the seam, which is when Qt starts
        # placing the window by the new display's scale
        self.x, self.y = fx - self.win_w / 2, fy - self.win_h + self.u
        if how == "walk":
            return self.next_leg()
        if how == "drop":
            self.state, self.vy = "fall", 0
            return
        x1 = land_x - self.win_w / 2 + self.facing * 6 * self.u
        lo, hi = self.x_range(nxt.key.availableGeometry())
        x1 = min(max(x1, lo), hi)
        y1 = self.floor_y(nxt.key.availableGeometry())
        n = max(8, int(math.hypot(x1 - self.x, y1 - self.y) / (10 * self.u)))
        self.hop = (self.x, self.y, x1, y1, self.t, n)
        self.state = "hop"

    def landing_screen(self):
        """Where she comes down after being carried: the display Qt has her
        window on, which is also the one her position is measured against."""
        centre = self.geometry().center()
        return QGuiApplication.screenAt(centre) or self.screen() or QGuiApplication.primaryScreen()

    def screen_gone(self, screen):
        """A display was unplugged. If she was on it she turns up on the main one."""
        if self.dest and self.dest[0] is screen:
            self.dest = None
            if self.state in ("walk", "hop"):
                self.set_state("sit")
        if screen is not self.scr:
            return
        left = [s for s in QGuiApplication.screens() if s is not screen]
        if not left:
            return
        primary = QGuiApplication.primaryScreen()
        self.use_screen(primary if primary is not screen and primary in left else left[0])
        g = self.scr.availableGeometry()
        lo, hi = self.x_range(g)
        self.x = self.rng.uniform(lo + (hi - lo) * 0.3, lo + (hi - lo) * 0.8)
        self.y = self.floor_y(g)
        if self.state not in ("away",):
            self.set_state("sit")
            self.move(round(self.x), round(self.y))

    def next_state(self):
        prev = self.state
        if self.focus_until:
            return self.set_state("sleep", 600)
        if prev in ("sleep", "blanket"):
            if self.rng.random() < 0.4:
                self.say(self.rng.choice(YAWNS), seconds=2, chatter=True)
            return self.set_state("yawn")
        if prev == "yawn":
            return self.set_state("stretch")
        if prev in ("stretch", "kick", "meow"):
            return self.set_state("sit")
        if prev == "crouch":
            return self.start_pounce()
        h = datetime.now().hour
        night = h >= 23 or h < 6
        w = {"walk": 28, "sit": 25, "groom": 0 if prev == "groom" else 14,
             "sleep": 70 if (night or self.user_away) else 16, "stretch": 4, "leave": 0}
        if (self.cfg["wanders_off"] and 10 <= h < 16 and not self.user_away and not self.meal
                and not self.bubble and not self.queue and not self.calendar.upcoming(30)):
            w["leave"] = 3
        r = self.rng.uniform(0, sum(w.values()))
        for pick, weight in w.items():
            r -= weight
            if r <= 0:
                break
        if pick == "sleep":
            self.go_to_sleep()
        elif pick == "leave":
            self.leave()
        else:
            self.set_state(pick)

    def go_to_sleep(self, near_you=None):
        month = date.today().month
        cold = month in (11, 12, 1, 2, 3)
        kind = "blanket" if self.rng.random() < (0.45 if cold else 0.2) else "sleep"
        trust = self.mem.affection
        if near_you is None:
            near_you = self.rng.random() < trust / 130
        if near_you:
            # She comes and sleeps near people she trusts
            pos = QCursor.pos()
            cx = pos.x() - self.win_w / 2 + self.rng.choice((-1, 1)) * self.rng.uniform(50, 110)
            yours = QGuiApplication.screenAt(pos)
            if yours is not None and yours is not self.scr and len(QGuiApplication.screens()) > 1:
                lo, hi = self.x_range(yours.availableGeometry())
                return self.walk_to(min(max(cx, lo), hi), after=kind, screen=yours)
            lo, hi = self.x_range(self.avail())
            cx = min(max(cx, lo), hi)
            if abs(cx - self.x) > 30:
                return self.walk_to(cx, after=kind)
        self.set_state(kind)

    def leave(self):
        """Very much her own cat: off for a nap somewhere else."""
        lo, hi = self.x_range(self.avail())
        go_left = self.x - lo < hi - self.x
        ds = self.displays()
        here = self.display_of(self.scr, ds)
        if len(ds) > 1 and here:
            # Off the far edge of the desktop, not onto the next display
            end = desktop.outermost(here, "left" if go_left else "right", ds)
            if end is not here:
                lo, hi = self.x_range(end.key.availableGeometry())
                return self.walk_to(lo - self.sw - 40 if go_left else hi + self.sw + 40,
                                    after="exit", screen=end.key)
        self.walk_to(lo - self.sw - 40 if go_left else hi + self.sw + 40, after="exit")

    def vanish(self):
        self.state = "away"
        self.hide()
        self.away_until = time.monotonic() + self.rng.uniform(15, 45) * 60

    def come_in(self):
        if self.state != "away":
            return
        self.use_screen(QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen())
        g = self.scr.availableGeometry()
        lo, hi = self.x_range(g)
        from_left = self.rng.random() < 0.5
        self.x = lo - self.sw - 30 if from_left else hi + self.sw + 30
        ds = self.displays()
        if len(ds) > 1:
            # In from an edge with no display beyond it, so she isn't drawn on
            # the neighbour. Between two displays, she steps out of the edge.
            open_sides = {"left", "right"} - set(desktop.neighbours(self.display_of(self.scr, ds), ds).values())
            if ("left" if from_left else "right") not in open_sides:
                if open_sides:
                    from_left = not from_left
                    self.x = lo - self.sw - 30 if from_left else hi + self.sw + 30
                else:
                    self.x = lo if from_left else hi
        self.y = self.floor_y(g)
        self.move(round(self.x), round(self.y))
        if self.hidden_until is None:
            self.show()
        self.entering = True
        self.walk_to(self.rng.uniform(lo + (hi - lo) * 0.15, lo + (hi - lo) * 0.85))

    def start_play(self, cursor_x):
        self.facing = 1 if cursor_x > self.centre_x_global() else -1
        self.pounce_x = cursor_x
        self.set_state("crouch")
        self.bubble = None if (self.bubble and self.bubble["chatter"]) else self.bubble

    def start_pounce(self):
        lo, hi = self.x_range(self.avail())
        want = QCursor.pos().x() - self.win_w / 2
        dx = max(-200, min(200, want - self.x))
        x1 = min(max(self.x + dx, lo), hi)
        self.facing = 1 if x1 >= self.x else -1
        self.pounce = (self.x, x1, self.t, 7)
        self.state = "pounce"
        self.mem.bump("plays")

    def tick(self):
        self.t += 1
        mono = time.monotonic()
        if self.state == "away":
            if self.t % 10 == 0:
                self.second()
            return
        g = self.avail()
        floor = self.floor_y(g)
        s = self.state

        if s == "fall":
            self.vy = min(self.vy + 1.2 * self.u, 45)
            self.y += self.vy
            if self.y >= floor:
                self.y = floor
                if self.dest:
                    self.next_leg()                # she meant to jump down
                else:
                    self.set_state("sleep" if self.focus_until else "sit")
                    self.surprise = 0 if self.focus_until else 10
        elif s == "hop":
            x0, y0, x1, y1, t0, n = self.hop
            k = min(1.0, (self.t - t0) / n)
            self.x = x0 + (x1 - x0) * k
            self.y = y0 + (y1 - y0) * k - math.sin(math.pi * k) * 14 * self.u
            if k >= 1:
                self.y = y1
                self.hop = None
                if self.dest:
                    self.next_leg()
                else:
                    self.set_state("sit")
        elif s == "pounce":
            x0, x1, t0, n = self.pounce
            k = min(1.0, (self.t - t0) / n)
            self.x = x0 + (x1 - x0) * k
            self.y = floor - math.sin(math.pi * k) * 16 * self.u
            if k >= 1:
                self.y = floor
                caught = abs(QCursor.pos().x() - self.head_global().x()) < 90
                if caught:
                    self.set_state("kick")
                    self.mem.warm(0.5)
                else:
                    self.set_state("sit", 30)
        elif s == "walk":
            leaving = self.after_walk == "exit" or (self.dest and self.dest[2] == "exit")
            step = (2.6 if self.entering or leaving else 1.6) * self.u
            d = self.target - self.x
            if abs(d) <= step:
                self.x = self.target
                after, self.after_walk = self.after_walk, None
                self.entering = False
                if after == "exit":
                    return self.vanish()
                if after == "cross":
                    self.cross()
                    g = self.avail()
                    floor = self.floor_y(g)
                elif after in ("sleep", "blanket"):
                    self.set_state(after)
                else:
                    self.set_state("sit")
            else:
                self.x += step if d > 0 else -step
                self.walk_anim += 1
        elif s != "held":
            self.left -= 1
            if self.left <= 0:
                self.next_state()

        if self.state not in ("held", "fall", "pounce", "hop"):
            if self.y < floor - 2:
                self.set_state("fall")
                self.vy = 0
            else:
                self.y = floor
            lo, hi = self.x_range(g)
            # Just over a seam she's partly on the last display: let her walk in
            walking_in = self.state == "walk" and lo <= self.target <= hi
            if not (self.state == "walk" and (self.entering or self.after_walk == "exit")) \
                    and self.dest is None and not walking_in:
                self.x = min(max(self.x, lo), hi)

        for n in ("blink", "flick", "happy", "surprise"):
            v = getattr(self, n)
            if v:
                setattr(self, n, v - 1)
        if self.state == "sit":
            if not self.blink and self.rng.random() < 0.02:
                self.blink = 2
            if not self.flick and self.rng.random() < 0.012:
                self.flick = 5

        self.watch_cursor(mono)

        for h in self.hearts:
            h[1] += 1
        self.hearts = [h for h in self.hearts if h[1] < 25]

        if self.bubble:
            self.bubble["ticks"] -= 1
            if self.bubble["ticks"] <= 0:
                self.bubble = None
                self.gap = 10
        elif self.gap:
            self.gap -= 1
        elif self.queue and not self.entering and self.state not in ("held", "fall", "pounce", "hop"):
            self.say(**self.queue.pop(0))

        if self.t % 10 == 0:
            self.second()

        self.place()

    def place(self):
        self.move(round(self.x), round(self.y))
        self.refresh_mask()
        self.update()

    # ================================================================ you

    def watch_cursor(self, mono):
        pos = QCursor.pos()
        hist = self.cursor_hist
        hist.append((mono, pos.x(), pos.y()))
        while hist and mono - hist[0][0] > 1.5:
            hist.popleft()

        head = self.head_global()
        dx, dy = pos.x() - head.x(), pos.y() - head.y()
        if self.state == "sit" and math.hypot(dx, dy) < 600 and abs(dx) > 30:
            self.look = "r" if dx * self.facing > 0 else "l"
        else:
            self.look = None

        # Wiggling the cursor near her (not on her) is an invitation to play
        if self.state not in ("sit", "walk", "groom") or self.focus_until or self.user_away \
                or self.quiet_active() or self.bubble and not self.bubble["chatter"]:
            return
        g = self.avail()
        floor_g = g.y() + g.height()
        near = abs(pos.x() - self.centre_x_global()) < 280 and floor_g - pos.y() < 240
        over = self.geometry().contains(pos) and self.sprite_rect_global().contains(QPointF(pos))
        if not near or over or len(hist) < 4:
            return
        reversals, last_dir, travel = 0, 0, 0
        for (_, x0, _), (_, x1, _) in zip(hist, list(hist)[1:]):
            d = x1 - x0
            if abs(d) < 3:
                continue
            travel += abs(d)
            sgn = 1 if d > 0 else -1
            if last_dir and sgn != last_dir:
                reversals += 1
            last_dir = sgn
        needed = 2 if self.play_until > mono else 4
        if reversals >= needed and travel > 120:
            self.cursor_hist.clear()
            self.start_play(pos.x())

    def sprite_rect_global(self):
        return self.frame().bbox[self.facing].translated(self.origin() + QPointF(self.x, self.y))

    def grid_at(self, local):
        """Window position to sprite-grid coordinates of the current frame."""
        o = self.origin()
        gx = (local.x() - o.x()) / self.u
        gy = (local.y() - o.y()) / self.u
        if self.facing == -1:
            gx = sprites.GRID_W - gx
        return gx, gy

    def zone_at(self, local):
        gx, gy = self.grid_at(local)
        hx, hy = self.frame().head_grid
        if abs(gx - hx) < 9:
            if hy - 13 <= gy < hy - 3:
                return "ears"
            if hy + 3 <= gy <= hy + 8 and abs(gx - hx) < 5:
                return "chin"
            if abs(gy - hy) <= 7:
                return "head"
        return "body"

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.press_global = e.globalPosition().toPoint()
            self.press_origin = QPointF(self.x, self.y)
            self.dragging = False
        elif e.button() == Qt.RightButton:
            self.menu.popup(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self.press_global is not None and e.buttons() & Qt.LeftButton:
            d = e.globalPosition().toPoint() - self.press_global
            if not self.dragging and d.manhattanLength() > 6 and self.state not in ("away",):
                self.dragging = True
                self.set_state("held")
            if self.dragging:
                self.x = self.press_origin.x() + d.x()
                self.y = self.press_origin.y() + d.y()
                self.move(round(self.x), round(self.y))
            return
        self.hover(e.position())

    def hover(self, local):
        """Stroking: moving the pointer back and forth over her."""
        if not self.frame().bbox[self.facing].translated(self.origin()).contains(local):
            return
        mono = time.monotonic()
        if self.state in ("sleep", "blanket") and mono - self.last_hover_purr > 12:
            self.last_hover_purr = mono
            self.sound.purr()                     # she purred in her sleep
        h = self.hover_hist
        h.append((mono, local.x()))
        while h and mono - h[0][0] > 1.4:
            h.popleft()
        reversals, last = 0, 0
        for (_, a), (_, b) in zip(h, list(h)[1:]):
            if abs(b - a) < 2:
                continue
            sgn = 1 if b > a else -1
            if last and sgn != last:
                reversals += 1
            last = sgn
        if reversals >= 3 and mono - self.last_stroke > 2.5:
            self.last_stroke = mono
            h.clear()
            self.pet(self.zone_at(local), stroke=True)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.press_global is None:
            return
        if self.dragging:
            self.use_screen(self.landing_screen())
            self.set_state("fall")
            self.vy = 0
        else:
            geo = self.bubble_geometry()
            if geo and geo[0].adjusted(-2, -2, 2, 10).contains(e.position()):
                self.click_bubble()
            else:
                self.pet(self.zone_at(e.position()))
        self.press_global = None
        self.dragging = False

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.open_talk()

    def pet(self, zone, stroke=False):
        if self.state in ("held", "fall", "pounce", "hop", "away"):
            return
        self.mem.bump("pets")
        special = zone in ("ears", "chin")
        trust = self.mem.affection
        self.mem.warm(2.0 if special else 0.7)
        n = 5 if special else 3 if zone == "head" else 2
        side = self.rng.choice((-1, 1))
        self.hearts += [[side * (1 if i % 2 else -1) * self.u * self.rng.uniform(8, 12), -i * 5]
                        for i in range(n)]
        self.sound.purr()
        if self.state in ("sleep", "blanket") and not special:
            return                                 # purrs without waking
        if self.focus_until:
            return
        if self.state in ("sleep", "blanket", "walk", "groom", "stretch", "yawn", "crouch", "meow"):
            self.set_state("sit", 60)
        self.happy = 30 if special else 20
        if special:
            line = self.rng.choice(SCRATCH)
        elif trust < 20 and self.rng.random() < 0.4:
            line = self.rng.choice(ALOOF)
        else:
            line = self.rng.choice(PURRS)
        self.say(line, seconds=2.5, chatter=True)

    # ================================================================ speech

    def say(self, text, seconds=None, action=None, label=None, chatter=False, loud=False,
            wake=True, urgent=False):
        if not text:
            return
        if chatter:
            if self.quiet_active() or self.state == "away" or (self.bubble and not self.bubble["chatter"]):
                return
        else:
            if self.hidden_until is not None and urgent:
                self.come_back(quietly=True)
            if self.state == "away":
                self.come_in()
            if self.entering or (self.bubble and not self.bubble["chatter"]):
                self.queue.append(dict(text=text, seconds=seconds, action=action, label=label,
                                       loud=loud, wake=wake, urgent=urgent))
                return
        secs = seconds or self.cfg.get("speech_seconds", 12)
        self.bubble = {"text": text, "ticks": int(secs * 1000 / TICK_MS), "action": action,
                       "label": label, "chatter": chatter, "loud": loud}
        if not chatter:
            if wake and self.state in ("sleep", "blanket") and not self.focus_until:
                self.set_state("yawn")
            elif self.state in ("walk", "groom", "crouch", "kick"):
                self.set_state("sit", self.bubble["ticks"] + 20)
            if self.tray and not self.isVisible():
                self.tray.showMessage("Fiona", text, self.tray.icon(), 8000)

    def click_bubble(self):
        action = self.bubble["action"] if self.bubble else None
        self.bubble = None
        self.gap = 5
        if action:
            action()

    def bubble_geometry(self):
        if not self.bubble or self.state in ("held", "fall", "pounce", "hop"):
            return None
        b = self.bubble
        font = self.font_loud if b["loud"] else self.font_bubble
        br = QFontMetrics(font).boundingRect(QRect(0, 0, BUBBLE_TEXT_W, 1000), Qt.TextWordWrap, b["text"])
        w, h = br.width() + 26, br.height() + 16
        lab_h = 0
        if b["label"]:
            lab = QFontMetrics(self.font_label).boundingRect(b["label"])
            w = max(w, lab.width() + 26)
            lab_h = lab.height() + 3
        h += lab_h
        o = self.origin()
        head = self.frame().head[self.facing]
        top = head.y() - (17 if self.hat else 13) * self.u
        tip = QPointF(o.x() + head.x(), o.y() + top)
        rx = tip.x() - w / 2
        g = self.avail()
        rx = max(rx, 2, g.x() + 4 - self.x)
        rx = min(rx, self.win_w - 2 - w, g.x() + g.width() - 4 - w - self.x)
        ry = max(2, tip.y() - 9 - h)
        rect = QRectF(rx, ry, w, h)
        tip.setX(min(max(tip.x(), rect.left() + 14), rect.right() - 14))
        return rect, tip, lab_h

    # ================================================================ painting

    def paintEvent(self, _):
        p = QPainter(self)
        fr = self.frame()
        o = self.origin()
        p.drawImage(o, fr.img[self.facing])
        head = fr.head[self.facing] + o
        p.setRenderHint(QPainter.Antialiasing)

        # Long white whiskers, drawn smooth on top of the pixels
        if self.state not in ("blanket",):
            pen = QPen(QColor(245, 245, 245, 215))
            pen.setWidthF(max(1.0, self.u * 0.33))
            p.setPen(pen)
            for side in (-1, 1):
                sx, sy = head.x() + side * 2.4 * self.u, head.y() + 3.3 * self.u
                for ey, curl in ((-1.6, -0.6), (0.4, 0.2), (2.4, 1.0)):
                    path = QPainterPath(QPointF(sx, sy + ey * 0.3 * self.u))
                    path.quadTo(QPointF(sx + side * 6 * self.u, sy + ey * self.u),
                                QPointF(sx + side * 12 * self.u, sy + (ey + curl) * self.u))
                    p.drawPath(path)

        if self.state in ("sleep", "blanket"):
            for k, size in ((0, 9), (20, 12)):
                ph = ((self.t + k) % 40) / 40
                self.font_z.setPointSize(size)
                pt = QPointF(head.x() + self.facing * (7 * self.u + ph * 18) - 5,
                             head.y() - 8 * self.u - ph * 26)
                path = QPainterPath()
                path.addText(pt, self.font_z, "z")
                p.strokePath(path, QPen(QColor(30, 30, 36, int(220 * (1 - ph))), 3))
                p.fillPath(path, QColor(245, 245, 245, int(255 * (1 - ph))))

        hp = max(2, round(self.u * 0.7))
        for dx, age in self.hearts:
            if age < 0:
                continue
            col = QColor("#ff7f9e")
            col.setAlpha(int(255 * (1 - age / 25)))
            x0 = head.x() + dx - 3.5 * hp
            y0 = head.y() - 6 * self.u - age * 1.6
            for r, row in enumerate(sprites.HEART):
                for c, ch in enumerate(row):
                    if ch == "X":
                        p.fillRect(QRectF(x0 + c * hp, y0 + r * hp, hp, hp), col)

        geo = self.bubble_geometry()
        if geo:
            rect, tip, lab_h = geo
            b = self.bubble
            if b["loud"]:
                shake = (self.t % 4 < 2) * 2 - 1
                rect = rect.translated(shake, 0)
            path = QPainterPath()
            path.addRoundedRect(rect, 9, 9)
            tail = QPainterPath()
            tail.moveTo(tip.x() - 6, rect.bottom() - 2)
            tail.lineTo(tip.x() + 6, rect.bottom() - 2)
            tail.lineTo(tip)
            tail.closeSubpath()
            path = path.united(tail)
            p.setPen(QPen(QColor("#202024"), 2))
            p.setBrush(QColor("#fffdf8"))
            p.drawPath(path)
            text_rect = rect.adjusted(13, 8, -13, -8 - lab_h)
            p.setFont(self.font_loud if b["loud"] else self.font_bubble)
            text = b["text"]
            if b.get("thinking"):
                text = "." * (1 + (self.t // 4) % 3)
            p.drawText(text_rect, Qt.TextWordWrap | Qt.AlignCenter, text)
            if b["label"]:
                p.setFont(self.font_label)
                p.setPen(QColor("#4a6fa5"))
                p.drawText(QRectF(rect.left(), rect.bottom() - 8 - lab_h, rect.width(), lab_h),
                           Qt.AlignCenter, b["label"])
        p.end()

    def refresh_mask(self):
        # X11 and macOS don't reliably pass clicks through transparent pixels.
        if IS_WIN:
            return
        fr = self.frame()
        o = self.origin()
        reg = QRegion(fr.bbox[self.facing].translated(o).toAlignedRect().adjusted(-1, -1, 1, 1))
        head = fr.head[self.facing] + o
        u = self.u
        reg += QRegion(int(head.x() - 15 * u), int(head.y() - 2 * u), int(30 * u), int(8 * u))  # whiskers
        if self.hearts or self.state in ("sleep", "blanket"):
            reg += QRegion(int(head.x() - 70), int(head.y() - 100), 140, 100)
        geo = self.bubble_geometry()
        if geo:
            reg += QRegion(geo[0].toAlignedRect().adjusted(-5, -3, 5, 14))
        if reg != self._mask:
            self._mask = reg
            self.setMask(reg)

    # ================================================================ the day

    def quiet_active(self):
        if self.quiet_until and time.monotonic() >= self.quiet_until:
            self.quiet_until = None
        return self.quiet_until is not None

    def blocked(self):
        return bool(self.focus_until or self.quiet_active() or self.hidden_until or self.user_away)

    def in_active_hours(self, now):
        try:
            a, b = (parse_hhmm(x) for x in self.cfg["active_hours"])
        except (ValueError, TypeError):
            return True
        cur = (now.hour, now.minute)
        return a <= cur < b if a <= b else (cur >= a or cur < b)

    def refresh_world(self):
        self.next_cal_refresh = time.monotonic() + 15 * 60
        if self.cfg["calendar_urls"]:
            self.calendar.refresh(self.cfg["calendar_urls"])
        self.weather.refresh()

    def second(self):
        now = datetime.now()
        mono = time.monotonic()

        if now.date().isoformat() != self.today_str:
            self.today_str = now.date().isoformat()
            self.cal_warned.clear()
            if self.today_hat() != self.hat:
                self.build_sprites()
            self.mem.save()

        if self.scr is not None and self.scr.devicePixelRatio() != self.dpr:
            self.use_screen(self.scr)                 # display scaling was changed
        if self.hidden_until and mono >= self.hidden_until:
            self.come_back()
        if self.state == "away" and mono >= self.away_until:
            self.come_in()
        if mono >= self.next_cal_refresh:
            self.refresh_world()

        # Are you there?
        idle = self.idle.seconds()
        if not self.user_away and idle >= self.cfg["away_minutes"] * 60:
            self.user_away = True
            self.away_started = mono - idle
            left = now - timedelta(seconds=idle)
            self.expect_back = routine.usual_return(self.mem.data["days"], routine.day_of(left),
                                                    routine.mins(left))
            self.waiting = False
            if self.state in ("sit", "groom", "walk") and not self.meal:
                self.go_to_sleep(near_you=False)
        elif self.user_away and idle < 5:
            self.user_away = False
            self.welcome_back(mono - self.away_started)
        if self.user_away:
            self.wait_for_you(now)
        if not self.user_away and idle < 60:
            routine.seen(self.mem.data["days"], now)
            self.active_water += 1
            self.active_stretch += 1
            self.active_acc += 1
            if self.active_acc >= 60:
                self.active_acc = 0
                self.mem.bump("active_min")
                self.mem.warm(0.02)              # time together builds trust
        if self.t % 600 == 0:
            self.mem.save()

        self.check_focus(mono)
        self.check_reminders(now)
        self.check_calendar(now)
        if self.focus_until:
            return

        if self.mem.data.get("last_greeting") != now.date().isoformat() and now.hour >= 5 \
                and not self.user_away and not self.hidden_until:
            self.greet()
        if self.greet_wants_weather and mono < self.greet_wants_weather and self.weather.summary():
            self.greet_wants_weather = 0
            self.say(self.weather.summary())
        self.check_meals(now, mono)
        if self.blocked():
            return
        self.check_nudges(now)
        self.check_daily(now)
        self.check_late(now)
        self.check_bedtime(now, mono)
        self.check_updates(now, mono)

    def wait_for_you(self, now):
        """She knows roughly when you get back from this break, and wakes up for it."""
        if self.waiting or self.expect_back is None:
            return
        if 0 <= self.expect_back - routine.mins(now) <= 5:
            self.waiting = True
            if self.state in ("sleep", "blanket"):
                self.set_state("yawn")

    def check_late(self, now):
        m = routine.mins(now)
        day = routine.day_of(now)
        if m < 17 * 60 or self.late_said == day:          # only after 21:00
            return
        usual = routine.usual(self.mem.data["days"], day, "last")
        if usual is not None and m >= usual + 60:
            self.late_said = day
            self.say("You're not normally up this late.", seconds=6)

    def forget_routine(self):
        routine.forget(self.mem.data["days"])
        self.expect_back, self.waiting = None, False
        self.mem.save()

    def welcome_back(self, gone):
        mins = gone / 60
        if mins >= self.cfg["away_minutes"]:
            routine.away(self.mem.data["days"], datetime.now() - timedelta(seconds=gone), mins)
        waited, self.waiting, self.expect_back = self.waiting, False, None
        self.active_stretch = 0                       # you've been up and about
        if self.quiet_active() or self.focus_until or self.hidden_until:
            return
        if self.mem.data.get("last_greeting") != date.today().isoformat() and datetime.now().hour >= 5:
            return                                    # the morning greeting covers it
        if self.state == "away" and self.rng.random() < 0.5:
            self.come_in()
        if mins < 20:
            line = self.rng.choice(["Oh. You're back.", "*looks up*", "Mrrp. Welcome back."])
        elif mins < 120:
            line = self.rng.choice(["There you are.", f"You were gone {_hm(mins)}."])
        else:
            line = self.rng.choice(["You've been ages.", "I wondered where you'd got to."])
        if waited and self.rng.random() < 0.5:
            line = "Thought you'd be about now."
        self.say(line, seconds=5)
        if self.mem.affection > 50 and self.state in ("sit", "sleep", "blanket") and self.rng.random() < 0.5:
            self.go_to_sleep(near_you=True) if self.state != "sit" else None

    def greet(self, startup=False):
        now = datetime.now()
        h = now.hour
        n = f", {self.name}" if self.name else ""
        if 5 <= h < 12:
            hello = self.rng.choice([f"Morning{n}.", "Morning. I've been waiting.", f"Morning{n}. Breakfast first?"])
        elif 12 <= h < 17:
            hello = f"Afternoon{n}."
        elif 17 <= h < 23:
            hello = f"Evening{n}."
        else:
            hello = f"Hello{n}. It's late, you know."
        parts = [hello]
        today = now.date()
        for b in self.cfg.get("birthdays", []):
            if b.get("date") == today.strftime("%m-%d"):
                parts = [f"Happy birthday, {b.get('name') or self.name}!"]
        if today.month == 12 and today.day == 25:
            parts = [f"Happy Christmas{n}."]
        if h >= 5:
            self.mem.data["last_greeting"] = today.isoformat()
            usual = routine.usual(self.mem.data["days"], routine.day_of(now), "first")
            if usual is not None and not startup:
                early = usual - routine.mins(now)
                if early >= 75:
                    parts.append("You're early.")
                elif early <= -75:
                    parts.append(self.rng.choice(["Lie-in?", "Late start."]))
            if self.weather.summary():
                parts.append(self.weather.summary())
            elif self.cfg["weather_place"]:
                self.greet_wants_weather = time.monotonic() + 90
            all_day = self.calendar.today_all_day()
            if all_day:
                parts.append("Today: " + ", ".join(all_day[:3]) + ".")
            todays = [(s, t) for s, t in self.calendar.upcoming(18 * 60) if s.date() == today]
            if todays:
                s, t = todays[0]
                parts.append(f"First up: {t} at {s:%H:%M}.")
            days = self.mem.days_together()
            if (days in (7, 30, 100, 365) or days % 100 == 0) and days > 1 and self.mem.flag(f"days{days}"):
                parts.append(f"That's {days} days we've been together.")
            self.mem.save()
        self.say(" ".join(parts), seconds=16 if len(parts) > 1 else 8)

    def check_focus(self, mono):
        if self.focus_until:
            left = max(0, int((self.focus_until - mono) // 60) + 1)
            self.setToolTip(f"Focus: {left} min left")
            if mono >= self.focus_until:
                self.focus_until = None
                self.setToolTip("")
                self.mem.bump("focus")
                self.mem.bump("focus_min", self.focus_len)
                n = self.mem.get("focus")
                bm = self.cfg["break_minutes"]
                self.break_until = mono + bm * 60
                self.set_state("yawn")
                extra = f" That's {n} today." if n > 1 else ""
                self.say(f"That's {self.focus_len} minutes.{extra} Take {bm}.")
        elif self.break_until and mono >= self.break_until:
            self.break_until = None
            self.say("Break's over.", seconds=60, action=self.start_focus,
                     label="Click for another round")

    def check_reminders(self, now):
        for r in self.mem.pop_due_reminders(now):
            due = datetime.fromisoformat(r["due"])
            text = r["text"]
            if now - due > timedelta(minutes=10):
                text = f"Earlier ({due:%H:%M}): {text}"
            self.say(text, seconds=40, urgent=True, wake=True)

    def check_calendar(self, now):
        if not self.calendar.events or self.t % 50:
            return
        warn = self.cfg["calendar_warn_minutes"]
        for start, title in self.calendar.upcoming(warn + 1):
            mins = (start - now).total_seconds() / 60
            key = (start.isoformat(), title)
            if 0.5 < mins <= warn and ("pre",) + key not in self.cal_warned:
                self.cal_warned.add(("pre",) + key)
                self.say(f"In {round(mins)} minutes: {title}.", seconds=20, urgent=True)
            elif -1 <= mins <= 0.5 and ("now",) + key not in self.cal_warned:
                self.cal_warned.add(("now",) + key)
                self.cal_warned.add(("pre",) + key)
                self.say(f"{title} is starting.", seconds=20, urgent=True)

    def check_meals(self, now, mono):
        """She was loud when she wanted food. She still is."""
        if self.meal:
            if mono - self.meal["started"] > 40 * 60:
                self.meal = None
                self.say("Fine. I'll find my own.", seconds=4, chatter=True)
            elif mono >= self.meal["next"] and not self.blocked():
                self.meal["level"] = min(self.meal["level"] + 1, len(MEAL_LINES) - 1)
                self.meal["next"] = mono + 4 * 60
                self.yowl()
            return
        if self.blocked():
            return
        today = now.date().isoformat()
        for m in self.cfg["meals"]:
            key = f'meal|{m.get("time")}|{today}'
            if self.daily_done.get(key) or not day_matches(m.get("days"), now):
                continue
            try:
                hh, mm = parse_hhmm(m["time"])
            except (ValueError, KeyError):
                continue
            due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if now < due:
                continue
            self.daily_done[key] = True
            if now - due <= timedelta(minutes=45):
                self.meal = {"name": m.get("name") or "food", "started": mono,
                             "next": mono + 4 * 60, "level": 0}
                self.yowl()
            return

    def yowl(self):
        meal = self.meal["name"]
        line = self.rng.choice(MEAL_LINES[self.meal["level"]]).format(meal=meal, Meal=meal.capitalize())
        if self.meal["level"] == 0 and self.eats_late(meal) and self.rng.random() < 0.5:
            line = self.rng.choice(LATE_EATER).format(Meal=meal.capitalize())
        self.bubble = None if (self.bubble and self.bubble["chatter"]) else self.bubble
        self.say(line, seconds=30, action=self.fed, label="Click when you've eaten",
                 loud=self.meal["level"] >= 1)
        if self.state != "away":
            self.set_state("meow", 30)

    def eats_late(self, meal):
        """You usually eat this a good half hour after she starts asking."""
        now = datetime.now()
        usual = routine.usual_meal(self.mem.data["days"], routine.day_of(now), meal)
        if usual is None:
            return False
        for m in self.cfg["meals"]:
            if (m.get("name") or "food") == meal:
                try:
                    hh, mm = parse_hhmm(m["time"])
                except (ValueError, KeyError):
                    continue
                return usual - routine.mins(now.replace(hour=hh, minute=mm)) >= 30
        return False

    def fed(self):
        if self.meal:
            routine.ate(self.mem.data["days"], datetime.now(), self.meal["name"])
            self.meal = None
        self.mem.bump("meals")
        self.mem.warm(1)
        self.happy = 30
        self.hearts += [[self.u * self.rng.uniform(-12, 12), -i * 5] for i in range(3)]
        self.sound.purr()
        self.say(self.rng.choice(FED), seconds=3)

    def drank(self):
        self.mem.bump("water")
        self.happy = 15
        self.say("Good.", seconds=2, chatter=True)

    def check_nudges(self, now):
        if not self.in_active_hours(now):
            self.active_water = min(self.active_water, 60)
            self.active_stretch = min(self.active_stretch, 60)
            return
        if self.cfg["water_on"] and self.active_water >= self.cfg["water_every"] * 60:
            self.active_water = 0
            self.say(self.rng.choice(WATER), seconds=25, action=self.drank,
                     label="Click when you've had some")
        elif self.cfg["stretch_on"] and self.active_stretch >= self.cfg["stretch_every"] * 60:
            self.active_stretch = 0
            self.say(self.rng.choice(STRETCH))
            self.set_state("stretch")

    def summary_text(self):
        t = self.mem.today()
        bits = []
        if t.get("focus"):
            bits.append(f"{t['focus']} focus session{'s' if t['focus'] > 1 else ''}")
        if t.get("water"):
            bits.append(f"{t['water']} drink{'s' if t['water'] > 1 else ''} of water")
        if t.get("pets"):
            bits.append(f"{t['pets']} pet{'s' if t['pets'] > 1 else ''}")
        screen = t.get("active_min", 0)
        lead = f"About {_hm(screen)} at the screen today" if screen >= 30 else "Today"
        if not bits:
            return f"{lead}. Go and do something nice."
        tail = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]
        return f"{lead}: {tail}. Not bad."

    def check_daily(self, now):
        today = now.date().isoformat()
        items = list(self.cfg["daily"])
        if self.cfg.get("summary_time"):
            items.append({"time": self.cfg["summary_time"], "days": "all", "message": None})
        for item in items:
            key = f'{item.get("time")}|{item.get("message")}|{today}'
            if self.daily_done.get(key) or not day_matches(item.get("days"), now):
                continue
            try:
                hh, mm = parse_hhmm(item["time"])
            except (ValueError, KeyError):
                continue
            due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if now < due:
                continue
            self.daily_done[key] = True
            if now - due <= timedelta(minutes=90):
                self.say(item["message"] or self.summary_text(), seconds=18)

    def check_bedtime(self, now, mono):
        try:
            bh, bm = parse_hhmm(self.cfg.get("bedtime") or "")
        except ValueError:
            return
        cur = (now.hour, now.minute)
        if not (cur >= (bh, bm) or cur < (4, 0)):
            return
        night = (now - timedelta(hours=12)).date()
        last = self.last_bed_nudge.get(night)
        repeat = self.cfg.get("bedtime_repeat_minutes", 0)
        if last is None or (repeat and mono - last >= repeat * 60):
            self.last_bed_nudge[night] = mono
            self.say(self.rng.choice(BEDTIME), wake=False)
            if self.state not in ("sleep", "blanket", "away"):
                self.go_to_sleep()

    def check_updates(self, now, mono):
        """Looks for a new version once a day, a few minutes after she starts, and
        mentions one at most once a day. Nothing is fetched until you click."""
        today = now.date().isoformat()
        if self.cfg.get("auto_update") and mono >= self.next_update_check and update.why_not() is None:
            self.next_update_check = mono + 6 * 3600          # tries again later if offline
            if self.mem.data.get("update_checked") != today:
                def checked(found, err):
                    if not err:
                        self.mem.data["update_checked"] = today
                self.updater.check(checked)
        found = self.updater.found
        if found and not self.updater.busy and self.mem.data.get("update_offered") != today:
            self.mem.data["update_offered"] = today
            self.mem.save()
            self.offer_update(found)

    def offer_update(self, found):
        self.say(f"There's a newer me ({found['version']}). Click to update.", seconds=40,
                 action=self.update_now, label="Click to update")

    def update_now(self):
        found = self.updater.found
        if not found or self.updater.busy:
            return
        reason = update.why_not()
        if reason:
            return self.say(reason, seconds=10)
        self.say("Fetching the new me. Carry on.", seconds=6)
        self.updater.fetch(found, self.update_fetched)

    def update_fetched(self, path, err):
        if err:
            return self.say(err, seconds=12)
        try:
            quit_now, msg = update.install(path)
        except OSError as e:
            quit_now, msg = False, f"I couldn't start the update: {e.strerror or e}"
        if msg:
            self.say(msg, seconds=15)
        if quit_now:
            self.bubble = None
            self.say("Back in a minute.", seconds=3)
            self.mem.save()
            QTimer.singleShot(1500, self.app.quit)

    def check_updates_now(self, report):
        """Settings' Check now. report(text) shows how it went."""
        reason = update.why_not()
        if reason:
            return report(reason)
        report("Looking...")

        def done(found, err):
            if err:
                report(err)
            elif found:
                report(f"{found['version']} is out. Click her to update.")
                self.offer_update(found)
            else:
                report(f"You've got the latest ({__version__}).")
        self.updater.check(done)

    # ================================================================ talking

    def open_talk(self, text=""):
        if self.state == "away":
            self.come_in()
        head = self.head_global()
        self.talkbox.setText(text)
        g = self.avail()
        x = int(min(max(head.x() - 140, g.x() + 4), g.x() + g.width() - 284))
        y = int(head.y() - 15 * self.u - 140)
        self.talkbox.move(x, max(g.y() + 4, y))
        self.talkbox.show()
        self.talkbox.activateWindow()
        self.talkbox.setFocus()

    def ask(self, text):
        if not text:
            return
        self.bubble = {"text": "...", "ticks": 600, "action": None, "label": None,
                       "chatter": False, "loud": False, "thinking": True}
        if self.state not in ("sit",):
            self.set_state("sit", 200)
        cfg = dict(self.cfg)
        cfg["name_resolved"] = self.name
        self.brain.ask(text, cfg, self.brain_context(), self.answered)

    def answered(self, reply, actions):
        if self.bubble and self.bubble.get("thinking"):
            self.bubble = None
        for a in actions:
            if a["type"] == "remind":
                self.mem.add_reminder(a["due"], a["text"])
            elif a["type"] == "focus":
                self.start_focus(a["minutes"], quietly=bool(reply))
            elif a["type"] == "water":
                self.mem.bump("water")
            elif a["type"] == "fed":
                if self.meal:
                    self.meal = None
                self.mem.bump("meals")
            elif a["type"] == "quiet":
                self.quiet_until = time.monotonic() + a["minutes"] * 60
        if reply:
            self.bubble = None
            self.say(reply, seconds=max(6, min(20, len(reply) / 8)))

    def brain_context(self):
        now = datetime.now()
        mono = time.monotonic()
        t = self.mem.today()
        parts = [f"It's {now:%A %d %B %Y, %H:%M}."]
        if self.focus_until:
            parts.append(f"They're in a focus session, {int((self.focus_until - mono) // 60) + 1} minutes left.")
        elif self.break_until:
            parts.append("They're on a break between focus sessions.")
        parts.append(f"Today so far: {t.get('water', 0)} drinks of water, {t.get('focus', 0)} focus sessions, "
                     f"{t.get('pets', 0)} pets, {_hm(t.get('active_min', 0))} at the screen.")
        if self.meal:
            parts.append(f"You are yowling because it's {self.meal['name']} time and they haven't eaten.")
        evs = self.calendar.upcoming(12 * 60)[:5]
        if evs:
            parts.append("Coming up: " + "; ".join(f"{s:%H:%M} {title}" for s, title in evs) + ".")
        rems = self.mem.data["reminders"][:5]
        if rems:
            parts.append("Reminders already set: " + "; ".join(
                f"{describe_due(datetime.fromisoformat(r['due']), now)} {r['text']}" for r in rems) + ".")
        if self.weather.summary():
            parts.append("Weather today: " + self.weather.summary())
        parts.append(f"You've lived on this desktop {_count(self.mem.days_together(), 'day')}. "
                     f"Your trust in them, 0 to 100: {round(self.mem.affection)}.")
        if now.hour >= 23 or now.hour < 5:
            parts.append("It's late.")
        return " ".join(parts)

    # ================================================================ menu actions

    def start_focus(self, minutes=None, quietly=False):
        mins = int(minutes or self.cfg["focus_minutes"])
        self.focus_len = mins
        self.break_until = None
        self.focus_until = time.monotonic() + mins * 60
        if self.state == "away":
            self.come_in()
        if not quietly:
            self.bubble = None
            self.say(f"{_count(mins, 'minute')}. I'll be right here.", seconds=4, wake=False)
        self.set_state("sleep", 600)

    def stop_focus(self):
        self.focus_until = None
        self.setToolTip("")
        self.set_state("stretch")
        self.say("Fair enough.", seconds=3)

    def start_quiet(self):
        self.quiet_until = time.monotonic() + 3600
        self.bubble = None
        self.queue.clear()

    def play(self):
        if self.state == "away":
            self.come_in()
        self.play_until = time.monotonic() + 90
        self.set_state("crouch", 14)
        self.say("*wiggles*", seconds=2, chatter=True)

    def hide_for(self, minutes=30):
        self.hidden_until = time.monotonic() + minutes * 60
        self.hide()

    def come_back(self, quietly=False):
        self.hidden_until = None
        if self.state != "away":
            self.show()
            if not quietly:
                self.say("I'm back.", seconds=4)

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.hidden_until is not None:
                self.come_back()
            elif self.state == "away":
                self.come_in()
            else:
                self.hide_for(24 * 60)

    def open_settings(self):
        dlg = SettingsDialog(self.cfg, check_now=self.check_updates_now, forget=self.forget_routine)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            set_autostart(dlg.autostart_wanted)
        except OSError as e:
            self.say(f"Couldn't change start-up: {e}", seconds=10)
        old_scale = self.cfg["scale"]
        self.cfg = dlg.cfg
        save_config(self.cfg)
        self.sound.enabled = self.cfg["sounds"]
        self.sound.volume = self.cfg["volume"]
        self.weather.set_place(self.cfg["weather_place"])
        self.refresh_world()
        if self.cfg["scale"] != old_scale or self.today_hat() != self.hat:
            self.build_sprites()
        self.say("Got it.", seconds=3)

    def show_about(self):
        dlg = QDialog()
        dlg.setWindowTitle("Fiona")
        lay = QVBoxLayout(dlg)
        photo = self.cfg.get("memory_photo")
        if photo:
            pm = QPixmap(photo)
            if not pm.isNull():
                img = QLabel()
                img.setPixmap(pm.scaled(340, 340, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                img.setAlignment(Qt.AlignCenter)
                lay.addWidget(img)
        total_pets = sum(d.get("pets", 0) for d in self.mem.data["days"].values())
        text = QLabel(f"<h2>Fiona</h2><p>In loving memory of Fiona.</p><p>Version {__version__}</p>"
                      f"<p>{_count(self.mem.days_together(), 'day')} on this desktop. "
                      f"{_count(total_pets, 'pet')} in the last two months.</p>")
        text.setAlignment(Qt.AlignCenter)
        text.setWordWrap(True)
        lay.addWidget(text)
        dlg.exec()

    def build_menu(self):
        m = self.menu
        m.clear()

        def add(text, fn, enabled=True):
            a = m.addAction(text)
            a.setEnabled(enabled)
            if fn:
                a.triggered.connect(fn)
            return a

        add("About Fiona", self.show_about)
        m.addSeparator()
        add("Talk to her...", lambda: self.open_talk())
        add("Remind me...", lambda: self.open_talk("Remind me to "))
        add("Play with her", self.play)
        m.addSeparator()
        if self.focus_until:
            left = max(1, int((self.focus_until - time.monotonic()) // 60) + 1)
            add(f"Stop focus ({left} min left)", self.stop_focus)
        else:
            add(f'Focus for {self.cfg["focus_minutes"]} minutes', lambda: self.start_focus())
        if self.quiet_active():
            until = datetime.now() + timedelta(seconds=self.quiet_until - time.monotonic())
            add(f"Quiet until {until:%H:%M}. Talk again", lambda: setattr(self, "quiet_until", None))
        else:
            add("Quiet for an hour", self.start_quiet)
        add("Hide for 30 minutes", lambda: self.hide_for(30))
        rems = self.mem.data["reminders"]
        if rems:
            sub = m.addMenu(f"Reminders ({len(rems)})")
            now = datetime.now()
            for r in rems[:12]:
                a = sub.addAction(f"{describe_due(datetime.fromisoformat(r['due']), now)}: {r['text'][:50]}")
                a.triggered.connect(lambda _=False, r=r: self.cancel_reminder(r))
            sub.addSeparator()
            sub.addAction("Click one to cancel it").setEnabled(False)
        m.addSeparator()
        if self.updater.found:
            add(f"Update to {self.updater.found['version']}", self.update_now, not self.updater.busy)
        add("Settings...", self.open_settings)
        add("Quit", self.app.quit)

    def cancel_reminder(self, r):
        if r in self.mem.data["reminders"]:
            self.mem.data["reminders"].remove(r)
            self.mem.save()
            self.say("Forgotten.", seconds=3)
