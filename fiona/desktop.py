"""How the displays fit together, so she can roam the whole desktop.

Qt gives every screen a logical rectangle, but with mixed scaling those
rectangles don't line up the way the monitors do. On Windows (and on X11
when Qt scales), a screen keeps its top-left corner in native pixels and
only its size is divided by the scale factor. So a laptop at 125% with an
external monitor on its right has a logical gap between them, and two
floors that line up physically can be hundreds of logical pixels apart.

Everything here that compares screens therefore works in native pixels:
native = origin + (logical - origin) * factor. macOS already reports one
consistent coordinate space (points), so its factor is 1.

Pure geometry with plain tuples, no Qt, so it can be tested directly.
"""

from collections import deque
from dataclasses import dataclass

TOUCH = 2           # native pixels of slack when deciding that two screens touch


@dataclass(frozen=True, eq=False)
class Display:
    key: object         # the QScreen, or anything in tests
    geo: tuple          # logical (x, y, w, h) of the whole screen
    avail: tuple        # logical (x, y, w, h) without taskbars, Dock and menu bar
    factor: float = 1.0

    # ---- logical <-> native
    def to_native(self, x, y):
        ox, oy = self.geo[0], self.geo[1]
        return ox + (x - ox) * self.factor, oy + (y - oy) * self.factor

    def from_native(self, x, y):
        ox, oy = self.geo[0], self.geo[1]
        return ox + (x - ox) / self.factor, oy + (y - oy) / self.factor

    def native(self):
        x, y, w, h = self.geo
        return x, y, x + w * self.factor, y + h * self.factor      # left, top, right, bottom

    # ---- her floor, in logical pixels
    @property
    def left(self):
        return self.avail[0]

    @property
    def right(self):
        return self.avail[0] + self.avail[2]

    @property
    def floor(self):
        return self.avail[1] + self.avail[3]


def _overlap(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def neighbours(d, displays):
    """{other: direction} for the screens that touch d, or are the nearest across
    a gap, on each side. direction is "left", "right", "up" or "down"."""
    l, t, r, b = d.native()
    out = {}
    for side in ("left", "right", "up", "down"):
        found = []
        for o in displays:
            if o is d:
                continue
            ol, ot, orr, ob = o.native()
            if side in ("left", "right"):
                if _overlap(t, b, ot, ob) <= 0:
                    continue
                dist = ol - r if side == "right" else l - orr
            else:
                if _overlap(l, r, ol, orr) <= 0:
                    continue
                dist = ot - b if side == "down" else t - ob
            if dist >= -TOUCH:
                found.append((dist, o))
        if found:
            nearest = min(dist for dist, _ in found)
            for dist, o in found:
                if dist <= nearest + TOUCH:
                    out.setdefault(o, side)
    return out


def route(a, b, displays):
    """Displays to pass through from a to b, both included. None if unreachable."""
    if a is b:
        return [a]
    prev = {a: None}
    todo = deque([a])
    while todo:
        cur = todo.popleft()
        for nxt in neighbours(cur, displays):
            if nxt not in prev:
                prev[nxt] = cur
                if nxt is b:
                    path = [b]
                    while prev[path[-1]] is not None:
                        path.append(prev[path[-1]])
                    return path[::-1]
                todo.append(nxt)
    return None


def outermost(d, side, displays):
    """Keep going left or right from d until there's no next screen."""
    seen = {d}
    while True:
        nxt = [o for o, s in neighbours(d, displays).items() if s == side and o not in seen]
        if not nxt:
            return d
        d = min(nxt, key=lambda o: abs(o.floor - d.floor))
        seen.add(d)


def crossing_x(a, b, side, feet_x):
    """Where her feet have to reach on a to step over to b."""
    if side == "right":
        return a.right
    if side == "left":
        return a.left
    # Up or down: anywhere over the stretch the two screens share, nearest first
    l, _, r, _ = b.native()
    lo = max(a.left, a.from_native(l, 0)[0] + 20)
    hi = min(a.right, a.from_native(r, 0)[0] - 20)
    if lo > hi:
        lo = hi = (max(a.left, a.from_native(l, 0)[0]) + min(a.right, a.from_native(r, 0)[0])) / 2
    return min(max(feet_x, lo), hi)


def arrive(a, b, feet_x, feet_y, tolerance):
    """Her feet at (feet_x, feet_y) in a's logical space, stepping onto b.

    Returns (how, x, y, land_x): her feet in b's logical space, and where on
    b's floor she should end up. how is "walk" (the floors meet), "drop" (b's
    floor is lower) or "hop" (b's floor is higher, or there's a gap to cross).
    """
    x, y = b.from_native(*a.to_native(feet_x, feet_y))
    land_x = min(max(x, b.left), b.right)
    gap = abs(land_x - x) > 1
    if not gap and abs(y - b.floor) <= tolerance:
        return "walk", land_x, b.floor, land_x
    if not gap and y < b.floor:
        return "drop", x, y, land_x
    return "hop", x, y, land_x
