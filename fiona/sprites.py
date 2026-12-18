"""Fiona's sprites.

Drawn procedurally onto a 48 x 40 pixel grid, facing right, feet on row 38,
then blown up with hard edges. A pixel is filled if its centre is inside the
shape. Heads are centred on a pixel boundary so faces stay symmetrical apart
from her own markings.

Her markings, from photos: black all over, white on one side of the muzzle
and the chin running down into a big bib, a thin white streak beside one eye,
a dark nose, pale yellow-green eyes, long white whiskers, white toes.
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

GRID_W, GRID_H = 48, 40

FUR = "#1c1c21"
FUR_FAR = "#33333b"       # far-side legs, a touch lighter for depth
FUR_LINE = "#3d3d47"      # where the tail crosses the body
WHITE = "#f4f1ea"
WHITE_FAR = "#cfccc4"
EAR = "#b9858f"
NOSE = "#3a2c30"
MOUTH = "#5b2a33"
TONGUE = "#e58b9b"
EYE = "#c2d67e"
PUPIL = "#0a0a0c"
WHISKER = "#cfcfd6"
SOFT = "#a9a9b4"          # closed eyes
OUTLINE = "#8a8a94"       # mid grey so she reads on light and dark wallpaper
BLANKET = "#2f7d8a"       # teal throw
BLANKET_LIGHT = "#4c9aa6"
HAT_RED = "#c8323c"
HAT_WHITE = "#f7f7f2"
PARTY = ["#ffcc4d", "#5ab0e8", "#ff7f9e"]


class Canvas:
    def __init__(self, w=GRID_W, h=GRID_H):
        self.w, self.h = w, h
        self.px = [[None] * w for _ in range(h)]

    def set(self, x, y, c):
        x, y = int(math.floor(x)), int(math.floor(y))
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = c

    def rect(self, x, y, w, h, c):
        for yy in range(int(y), int(y + h)):
            for xx in range(int(x), int(x + w)):
                self.set(xx, yy, c)

    def ellipse(self, cx, cy, rx, ry, c):
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                dx, dy = (x + 0.5 - cx) / rx, (y + 0.5 - cy) / ry
                if dx * dx + dy * dy <= 1.0:
                    self.set(x, y, c)

    def poly(self, pts, c):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
            for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
                px, py = x + 0.5, y + 0.5
                inside, j = False, len(pts) - 1
                for i in range(len(pts)):          # ray casting
                    xi, yi = pts[i]
                    xj, yj = pts[j]
                    if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                        inside = not inside
                    j = i
                if inside:
                    self.set(x, y, c)

    def stroke(self, pts, r, c):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = int(math.hypot(x1 - x0, y1 - y0) * 3) + 1
            for i in range(n + 1):
                t = i / n
                self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, r, c)

    def recolour_if(self, x, y, old, new):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h and self.px[y][x] == old:
            self.px[y][x] = new

    def outlined(self):
        src = [row[:] for row in self.px]
        for y in range(self.h):
            for x in range(self.w):
                if src[y][x] is None and any(
                        0 <= x + dx < self.w and 0 <= y + dy < self.h and src[y + dy][x + dx]
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    self.px[y][x] = OUTLINE
        return self

    def bbox(self):
        pts = [(x, y) for y in range(self.h) for x in range(self.w) if self.px[y][x]]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------- head

def draw_eye(c, x0, y0, kind, side):
    """3 wide by 2 tall, top-left at (x0, y0). side -1 = her right eye (viewer's left)."""
    if kind in ("open", "look_l", "look_r"):
        # Round-ish 3x3 eye with a 1x2 pupil, like her big yellow-green eyes
        c.rect(x0, y0 - 1, 3, 3, EYE)
        col = {"open": 1, "look_l": 0, "look_r": 2}[kind]
        c.set(x0 + col, y0, PUPIL)
    elif kind == "wide":
        c.rect(x0, y0 - 1, 3, 3, EYE)
        c.rect(x0 + 1, y0 - 1, 1, 3, PUPIL)
    elif kind == "blink":
        c.rect(x0, y0 + 1, 3, 1, SOFT)
    elif kind == "happy":                          # ^ ^
        c.set(x0, y0 + 1, SOFT)
        c.set(x0 + 1, y0, SOFT)
        c.set(x0 + 2, y0 + 1, SOFT)
    elif kind == "sleep":                          # u u
        c.set(x0, y0, SOFT)
        c.set(x0 + 1, y0 + 1, SOFT)
        c.set(x0 + 2, y0, SOFT)


def draw_hat(c, hx, hy, hat):
    if hat == "christmas":
        c.poly([(hx - 5.5, hy - 5), (hx + 4.5, hy - 6), (hx + 9, hy - 15.5)], HAT_RED)
        c.rect(hx - 6, hy - 6.5, 11, 2, HAT_WHITE)
        c.ellipse(hx + 9.2, hy - 15.6, 1.6, 1.6, HAT_WHITE)
    elif hat == "party":
        c.poly([(hx - 4, hy - 6), (hx + 4, hy - 6), (hx, hy - 16)], PARTY[0])
        for i, y in enumerate((hy - 9, hy - 12)):
            for x in range(int(hx - 4), int(hx + 4)):
                c.recolour_if(x, y, PARTY[0], PARTY[1 + i % 2])
        c.ellipse(hx, hy - 16.3, 1.5, 1.5, PARTY[2])


def draw_head(c, hx, hy, eyes="open", mouth=None, hat=None):
    """Front-facing head centred on (hx, hy). Ears reach hy-12."""
    c.poly([(hx - 7.9, hy - 2.8), (hx - 7.6, hy - 12), (hx - 1.5, hy - 5.3)], FUR)
    c.poly([(hx + 7.9, hy - 2.8), (hx + 7.6, hy - 12), (hx + 1.5, hy - 5.3)], FUR)
    c.poly([(hx - 6.9, hy - 4.2), (hx - 6.9, hy - 9.5), (hx - 3.9, hy - 5.8)], EAR)
    c.poly([(hx + 6.9, hy - 4.2), (hx + 6.9, hy - 9.5), (hx + 3.9, hy - 5.8)], EAR)
    c.ellipse(hx, hy, 8.2, 6.6, FUR)
    # Her white: the left side of her muzzle (viewer's right) and the chin
    c.ellipse(hx + 2.0, hy + 3.6, 3.4, 2.7, WHITE)
    c.rect(hx - 2, hy + 5, 6, 2, WHITE)
    c.rect(hx + 2, hy - 2, 1, 3, WHITE)            # the streak beside her eye
    c.rect(hx - 1, hy + 1, 2, 1, NOSE)
    c.set(hx, hy + 2, NOSE)
    if mouth == "yawn":
        c.rect(hx - 1, hy + 2, 3, 3, MOUTH)
        c.rect(hx - 1, hy + 4, 3, 1, TONGUE)
    elif mouth == "meow":
        c.rect(hx - 1, hy + 2, 2, 2, MOUTH)
        c.set(hx - 1, hy + 3, TONGUE)
    draw_eye(c, hx - 6, hy - 2, eyes, -1)
    draw_eye(c, hx + 3, hy - 2, eyes, 1)
    if hat:
        draw_hat(c, hx, hy, hat)


def draw_leg(c, x, top, lift, fur, paw, bottom=39):
    bottom -= lift
    c.rect(x, top, 3, bottom - top, fur)
    c.rect(x, bottom - 1, 3, 1, paw)               # white toes


# ---------------------------------------------------------------- poses

def _sit_body(c, flick):
    c.ellipse(19, 31.5, 8, 7, FUR)                # haunch
    c.ellipse(24, 26, 6, 8, FUR)                  # torso
    c.ellipse(25.3, 25.8, 4.4, 5.8, WHITE)        # big bib
    c.ellipse(25, 33, 2.2, 1.6, WHITE)            # belly patch
    tip = (21.5, 36) if flick else (22, 38)
    c.stroke([(12, 33), (13.5, 37), (17.5, 38), tip], 1.3, FUR_LINE)


def pose_sit(eyes="open", flick=False, mouth=None, hat=None, head_dy=0):
    c = Canvas()
    _sit_body(c, flick)
    for lx in (22, 27):
        draw_leg(c, lx, 30, 0, FUR, WHITE)
    draw_head(c, 25, 17 + head_dy, eyes, mouth, hat)
    return c, (25, 17 + head_dy)


def pose_groom(f, hat=None):
    c = Canvas()
    _sit_body(c, False)
    draw_leg(c, 22, 30, 0, FUR, WHITE)
    draw_head(c, 25, 17 + f, "happy", hat=hat)
    py = 22 - f
    c.stroke([(28.5, 31), (29.5, py + 1.5)], 1.4, FUR)
    c.ellipse(30, py, 1.7, 1.6, WHITE)
    return c, (25, 17 + f)


def pose_walk(phase, hat=None):
    c = Canvas()
    sway = (0, 1, 0, -1)[phase]
    bob = -1 if phase in (1, 3) else 0
    near = (1, 0, -1, 0)[phase]
    far = -near
    c.stroke([(12, 26 + bob), (8, 23 + bob), (6, 19 + bob),
              (6 + sway, 15 + bob), (8 + sway, 12 + bob)], 1.3, FUR)
    for lx in (16, 31):
        draw_leg(c, lx + far, 30 + bob, 1 if phase == 3 else 0, FUR_FAR, WHITE_FAR)
    c.ellipse(21, 27 + bob, 11, 5.5, FUR)
    c.ellipse(14, 28 + bob, 5, 5, FUR)
    c.ellipse(32.5, 28.5 + bob, 2.8, 3, WHITE)
    for lx in (12, 28):
        draw_leg(c, lx + near, 30 + bob, 1 if phase == 1 else 0, FUR, WHITE)
    draw_head(c, 34, 21 + bob, hat=hat)
    return c, (34, 21 + bob)


def pose_sleep(breath, hat=None):
    c = Canvas()
    ry = 5.5 + 0.7 * breath
    c.ellipse(22, 39 - ry, 13, ry, FUR)
    c.stroke([(10, 36), (12, 38), (19, 38.3), (25, 38.3)], 1.1, FUR_LINE)
    c.rect(28, 37, 4, 2, WHITE)
    draw_head(c, 34, 31, "sleep", hat=hat)
    return c, (34, 31)


def pose_blanket(breath, hat=None):
    """Under a blanket: a lump, ears poking out the front, tail out the back."""
    c = Canvas()
    c.stroke([(9, 36), (5, 34), (4, 31)], 1.2, FUR)
    ry = 7 + 0.6 * breath
    c.ellipse(22, 39 - ry, 15, ry, BLANKET)
    for i, x in enumerate(range(10, 36, 5)):
        c.stroke([(x, 39 - ry * 1.6 + 2), (x + 2, 38)], 0.5, BLANKET_LIGHT)
    c.rect(7, 37, 31, 2, BLANKET)
    # Ears and the top of her head peeking out
    hx, hy = 33, 31
    c.poly([(hx - 7, hy), (hx - 6.3, hy - 8.5), (hx - 1.5, hy - 3.5)], FUR)
    c.poly([(hx + 5, hy), (hx + 5.3, hy - 8.5), (hx + 1, hy - 3.5)], FUR)
    c.poly([(hx - 5.7, hy - 2), (hx - 5.6, hy - 6.5), (hx - 3.2, hy - 4)], EAR)
    c.poly([(hx + 4.2, hy - 2), (hx + 4.1, hy - 6.5), (hx + 1.8, hy - 4)], EAR)
    c.ellipse(hx - 1, hy - 0.5, 7, 3.5, FUR)
    c.ellipse(22, 39 - ry, 15, ry * 0.55, BLANKET)  # blanket edge over her head
    if hat:
        draw_hat(c, hx - 1, hy + 4, hat)
    return c, (hx - 1, hy + 2)


def pose_stretch(hat=None):
    c = Canvas()
    c.stroke([(11, 24), (8, 19), (8.5, 14), (11, 10.5)], 1.3, FUR)
    draw_leg(c, 15, 28, 0, FUR_FAR, WHITE_FAR)
    c.rect(28, 34, 13, 2, FUR_FAR)
    c.rect(39, 34, 2, 2, WHITE_FAR)
    c.ellipse(14, 25, 6, 5, FUR)
    c.ellipse(22, 30, 8.5, 4.5, FUR)
    draw_leg(c, 10, 28, 0, FUR, WHITE)
    c.rect(26, 36, 15, 3, FUR)
    c.rect(39, 36, 2, 3, WHITE)
    draw_head(c, 32, 28, "happy", hat=hat)
    return c, (32, 28)


def pose_crouch(f, hat=None):
    """Bum up, wiggling, about to pounce."""
    c = Canvas()
    wig = (-0.6, 0.6)[f]
    c.stroke([(12 + wig, 32), (7, 35), (3, 36)], 1.2, FUR)
    draw_leg(c, 15 + wig, 31, 0, FUR_FAR, WHITE_FAR)
    c.ellipse(15 + wig, 31, 5.5, 4.5, FUR)
    c.ellipse(23, 34, 9, 3.6, FUR)
    c.ellipse(30.5, 35.5, 2.6, 2, WHITE)
    draw_leg(c, 11 + wig, 32, 0, FUR, WHITE)
    c.rect(28, 37, 9, 2, FUR)
    c.rect(35, 37, 2, 2, WHITE)
    draw_head(c, 33, 30, "wide", hat=hat)
    return c, (33, 30)


def pose_pounce(hat=None):
    c = Canvas()
    c.stroke([(10, 28), (5, 26), (2, 23)], 1.2, FUR)
    c.stroke([(14, 30), (8, 34)], 1.3, FUR_FAR)    # hind legs trailing
    c.stroke([(15, 30), (10, 35)], 1.3, FUR)
    c.ellipse(9.5, 35, 1.6, 1.5, WHITE)
    c.ellipse(21, 28, 11, 4.5, FUR)
    c.ellipse(29, 30, 2.6, 2.2, WHITE)
    c.stroke([(28, 29), (40, 31)], 1.3, FUR)       # forelegs reaching
    c.ellipse(41, 31, 1.6, 1.5, WHITE)
    draw_head(c, 32, 22, "wide", hat=hat)
    return c, (32, 22)


def pose_kick(f, hat=None):
    """On her back, bunny kicking."""
    c = Canvas()
    c.stroke([(10, 37), (5, 37.5), (2, 36)], 1.2, FUR)
    c.ellipse(21, 34, 11, 5, FUR)
    c.ellipse(24, 32, 7, 2.8, WHITE)               # belly up
    kicks = (((13, 31), (9, 24)), ((16, 31), (14, 23))) if f == 0 else \
            (((13, 31), (11, 22)), ((16, 31), (17, 25)))
    for (x0, y0), (x1, y1) in kicks:
        c.stroke([(x0, y0), (x1, y1)], 1.4, FUR)
        c.ellipse(x1, y1 - 0.8, 1.6, 1.6, WHITE)
    for x0, x1 in ((27, 25), (30, 31)):            # front paws curled up
        c.stroke([(x0, 31), (x1, 26)], 1.2, FUR)
        c.ellipse(x1, 25.5, 1.4, 1.4, WHITE)
    draw_head(c, 36, 32, "happy", hat=hat)
    return c, (36, 32)


def pose_held(f, splay=False, hat=None):
    c = Canvas()
    sway = (-1, 1)[f]
    c.stroke([(24, 33), (24 + sway, 36), (24 + 2 * sway, 38.5)], 1.2, FUR)
    c.ellipse(24, 25, 6, 9, FUR)
    c.ellipse(24, 22.5, 3, 4.5, WHITE)
    if splay:
        for (x0, y0), (x1, y1) in (((21, 21), (16, 27)), ((27, 21), (32, 27)),
                                   ((21, 31), (17, 36)), ((27, 31), (31, 36))):
            c.stroke([(x0, y0), (x1, y1)], 1.3, FUR)
            c.ellipse(x1, y1 + 0.5, 1.4, 1.4, WHITE)
    else:
        for lx in (18, 27):
            c.rect(lx, 20, 3, 10, FUR)
            c.rect(lx, 29, 3, 1, WHITE)
        for lx in (19, 26):
            c.rect(lx, 31, 3, 6, FUR)
            c.rect(lx, 36, 3, 1, WHITE)
    draw_head(c, 24, 13, "wide", hat=hat)
    return c, (24, 13)


# ---------------------------------------------------------------- rendering

def render_canvas(c, block, dpr, mirror):
    img = QImage(c.w * block, c.h * block, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    cache = {}
    for y, row in enumerate(c.px):
        for x, col in enumerate(row):
            if col:
                xx = c.w - 1 - x if mirror else x
                p.fillRect(xx * block, y * block, block, block, cache.setdefault(col, QColor(col)))
    p.end()
    img.setDevicePixelRatio(dpr)
    return img


class Frame:
    """One pose rendered facing right (1) and left (-1), with the head position,
    opaque bounding box and grid-to-logical scale."""

    def __init__(self, canvas_and_head, block, dpr):
        canvas, (hx, hy) = canvas_and_head
        canvas.outlined()
        self.u = u = block / dpr
        self.img = {1: render_canvas(canvas, block, dpr, False),
                    -1: render_canvas(canvas, block, dpr, True)}
        self.head = {1: QPointF(hx * u, hy * u), -1: QPointF((GRID_W - hx) * u, hy * u)}
        self.head_grid = (hx, hy)
        self.whiskers = True
        x0, y0, x1, y1 = canvas.bbox()
        self.bbox = {1: QRectF(x0 * u, y0 * u, (x1 - x0 + 1) * u, (y1 - y0 + 1) * u),
                     -1: QRectF((GRID_W - 1 - x1) * u, y0 * u, (x1 - x0 + 1) * u, (y1 - y0 + 1) * u)}


def build_frames(block, dpr, hat=None):
    def mk(*poses):
        return [Frame(p, block, dpr) for p in poses]
    return {
        "sit": mk(pose_sit(hat=hat)),
        "sit_blink": mk(pose_sit("blink", hat=hat)),
        "sit_flick": mk(pose_sit(flick=True, hat=hat)),
        "sit_happy": mk(pose_sit("happy", hat=hat)),
        "sit_wide": mk(pose_sit("wide", hat=hat)),
        "sit_look_l": mk(pose_sit("look_l", hat=hat)),
        "sit_look_r": mk(pose_sit("look_r", hat=hat)),
        "meow": mk(pose_sit("open", mouth="meow", hat=hat, head_dy=-1), pose_sit("open", hat=hat)),
        "yawn": mk(pose_sit("sleep", mouth="yawn", hat=hat, head_dy=-1)),
        "walk": mk(*(pose_walk(i, hat) for i in range(4))),
        "sleep": mk(pose_sleep(0, hat), pose_sleep(1, hat)),
        "blanket": mk(pose_blanket(0, hat), pose_blanket(1, hat)),
        "groom": mk(pose_groom(0, hat), pose_groom(1, hat)),
        "stretch": mk(pose_stretch(hat)),
        "crouch": mk(pose_crouch(0, hat), pose_crouch(1, hat)),
        "pounce": mk(pose_pounce(hat)),
        "kick": mk(pose_kick(0, hat), pose_kick(1, hat)),
        "held": mk(pose_held(0, hat=hat), pose_held(1, hat=hat)),
        "fall": mk(pose_held(0, splay=True, hat=hat)),
    }


HEART = [".XX.XX.", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X..."]


def icon_image(size=256):
    c, _ = pose_sit()
    c.outlined()
    x0, y0, x1, y1 = c.bbox()
    block = (size - 8) // max(x1 - x0 + 1, y1 - y0 + 1)
    sprite = render_canvas(c, block, 1.0, False).copy(
        x0 * block, y0 * block, (x1 - x0 + 1) * block, (y1 - y0 + 1) * block)
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.drawImage((size - sprite.width()) // 2, size - sprite.height() - 4, sprite)
    p.end()
    return img


def preview_sheet(path, hat=None):
    block = 4
    frames = [f for lst in build_frames(block, 1.0, hat).values() for f in lst]
    per_row = 12
    cw, ch = GRID_W * block + 16, GRID_H * block + 16
    rows = (len(frames) + per_row - 1) // per_row
    sheet = QImage(cw * per_row, ch * rows * 2, QImage.Format_ARGB32)
    p = QPainter(sheet)
    for r in range(rows):
        p.fillRect(0, r * 2 * ch, sheet.width(), ch, QColor("#e9e6df"))
        p.fillRect(0, (r * 2 + 1) * ch, sheet.width(), ch, QColor("#2b2e36"))
    for i, f in enumerate(frames):
        r, col = divmod(i, per_row)
        for k in (0, 1):
            p.drawImage(col * cw + 8, (r * 2 + k) * ch + 8, f.img[1])
    p.end()
    sheet.save(path)
