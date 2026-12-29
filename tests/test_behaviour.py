"""Her behaviour state machine, on one display."""

from PySide6.QtCore import QPoint, QPointF


def ticks(cat, n, until=None):
    for _ in range(n):
        cat.tick()
        if until and until(cat):
            return True
    return False


def floor(cat):
    return cat.floor_y(cat.avail())


def test_she_starts_sitting_on_the_floor_of_the_main_display(cat, qapp):
    g = qapp.primaryScreen().availableGeometry()
    lo, hi = cat.x_range(g)
    assert cat.y == floor(cat)
    assert lo <= cat.x <= hi
    assert cat.isVisible()


def test_waking_up_goes_yawn_stretch_sit(cat):
    cat.set_state("sleep")
    seen = []
    for _ in range(3):
        cat.next_state()
        seen.append(cat.state)
    assert seen == ["yawn", "stretch", "sit"]


def test_crouch_leads_to_a_pounce(cat):
    cat.set_state("crouch")
    cat.next_state()
    assert cat.state == "pounce"
    assert cat.mem.get("plays") == 1


def test_focus_means_sleep(cat):
    cat.start_focus(25)
    cat.set_state("sit")
    cat.next_state()
    assert cat.state == "sleep" and cat.left == 600


def test_walks_to_her_target_then_sits(cat):
    lo, hi = cat.x_range(cat.avail())
    cat.x = lo + 50
    cat.walk_to(lo + 400)
    assert cat.facing == 1
    assert ticks(cat, 500, until=lambda c: c.state != "walk")
    assert cat.x == lo + 400 and cat.state == "sit"


def test_random_walks_stay_on_the_display(cat):
    lo, hi = cat.x_range(cat.avail())
    for _ in range(40):
        cat.set_state("walk")
        assert lo <= cat.target <= hi
        ticks(cat, 2000, until=lambda c: c.state != "walk")
        assert lo <= cat.x <= hi and cat.y == floor(cat)


def test_she_is_kept_on_screen(cat):
    lo, hi = cat.x_range(cat.avail())
    cat.set_state("sit", 100)
    cat.x = hi + 500
    cat.tick()
    assert cat.x == hi


def test_dropped_from_a_height_she_falls_and_lands_surprised(cat):
    cat.set_state("fall")
    cat.vy = 0
    cat.y = floor(cat) - 400
    assert ticks(cat, 200, until=lambda c: c.state != "fall")
    assert cat.y == floor(cat) and cat.state == "sit" and cat.surprise


def test_picking_her_up_and_letting_go(cat):
    class Ev:
        def __init__(self, pos, buttons=None):
            self._p = QPointF(pos)
            self._b = buttons

        def button(self):
            from PySide6.QtCore import Qt
            return Qt.LeftButton

        def buttons(self):
            from PySide6.QtCore import Qt
            return Qt.LeftButton

        def globalPosition(self):
            return self._p

        def position(self):
            return self._p

    start = QPoint(int(cat.x + 100), int(cat.y + 200))
    cat.mousePressEvent(Ev(start))
    cat.mouseMoveEvent(Ev(start + QPoint(40, -300)))
    assert cat.state == "held" and cat.dragging
    cat.mouseReleaseEvent(Ev(QPoint(140, 0)))
    assert cat.state == "fall"
    assert ticks(cat, 200, until=lambda c: c.state != "fall")
    assert cat.y == floor(cat)


def test_she_takes_herself_off_and_comes_back(cat, clock):
    lo, hi = cat.x_range(cat.avail())
    cat.x = lo + 100
    cat.leave()
    assert cat.target < lo                   # off the nearer edge
    assert ticks(cat, 3000, until=lambda c: c.state == "away")
    assert not cat.isVisible()
    assert 15 * 60 <= cat.away_until - clock.mono <= 45 * 60
    clock.advance(cat.away_until - clock.mono + 1)
    cat.second()
    assert cat.isVisible() and cat.entering and cat.state == "walk"
    assert ticks(cat, 3000, until=lambda c: not c.entering)
    assert lo <= cat.x <= hi


def test_she_comes_to_sleep_near_you_when_she_trusts_you(cat, pointer):
    g = cat.avail()
    lo, hi = cat.x_range(g)
    cat.x = lo + 20
    pointer.at = QPoint(int(hi - 100), g.bottom() - 300)
    cat.go_to_sleep(near_you=True)
    assert cat.state == "walk" and cat.after_walk in ("sleep", "blanket")
    assert ticks(cat, 3000, until=lambda c: c.state != "walk")
    assert cat.state in ("sleep", "blanket")
    assert abs(cat.centre_x_global() - pointer.at.x()) < 200


def test_she_naps_when_you_step_away(cat, clock, live):
    cat.set_state("sit", 500)
    cat._idle = cat.cfg["away_minutes"] * 60 + 1
    live(1)
    assert cat.user_away and cat.state in ("sleep", "blanket")


def test_wiggling_the_pointer_starts_play_and_a_caught_pointer_gets_bunny_kicks(cat, clock, pointer):
    cat.set_state("sit", 500)
    g = cat.avail()
    base = int(cat.centre_x_global()) + 150
    y = g.bottom() - 60
    for i in range(12):
        pointer.at = QPoint(base + (60 if i % 2 else -60), y)
        clock.advance(0.1)
        cat.watch_cursor(clock.mono)
        if cat.state == "crouch":
            break
    assert cat.state == "crouch"
    cat.next_state()
    assert cat.state == "pounce"
    x1 = cat.pounce[1]
    pointer.at = QPoint(int(x1 + cat.width() / 2), y)       # where she'll land
    ticks(cat, 10, until=lambda c: c.state != "pounce")
    assert cat.state == "kick"


def test_talking_wakes_her_but_chatter_doesnt(cat):
    cat.set_state("sleep")
    cat.say("*mrrp*", chatter=True)
    assert cat.state == "sleep"
    cat.bubble = None
    cat.say("Your meeting.")
    assert cat.state == "yawn"


def test_she_meow_yawns_sometimes_when_she_wakes(cat):
    yawned = 0
    for _ in range(50):
        cat.bubble = None
        cat.set_state("sleep")
        cat.next_state()
        yawned += cat.bubble is not None
    assert 5 < yawned < 45                    # about 40% of the time


def test_a_transient_window_resize_doesnt_move_her(cat, monkeypatch):
    # On Windows, crossing to a display with another scale briefly resizes the
    # window (seen on a real laptop: 280x245 became 224x196 for a moment). Her
    # floor and position come from her own size, so she mustn't fall or jump.
    lo, hi = cat.x_range(cat.avail())
    cat.x = lo + 50
    cat.walk_to(lo + 400)
    cat.tick()
    y = cat.y
    monkeypatch.setattr(cat, "width", lambda: 224)
    monkeypatch.setattr(cat, "height", lambda: 196)
    for _ in range(3):
        cat.tick()
    assert cat.state == "walk" and cat.y == y


def test_mac_window_tweaks_only_with_real_cocoa_windows(qapp, clock, pointer, monkeypatch):
    # Under offscreen, winId() isn't an NSView and pyobjc would crash the process
    import fiona.cat as cat_mod
    monkeypatch.setattr(cat_mod, "IS_MAC", True)
    called = []
    monkeypatch.setattr(cat_mod.Fiona, "mac_tweaks", lambda self: called.append(1))
    f = cat_mod.Fiona(qapp)
    f.start()
    f.timer.stop()
    assert called == []
    f.hide()
    f.deleteLater()


def test_one_of_something_is_not_plural(cat):
    from fiona.cat import _count, _hm
    assert (_count(1, "day"), _count(2, "day")) == ("1 day", "2 days")
    assert (_hm(1), _hm(59), _hm(61)) == ("1 minute", "59 minutes", "1h 1m")
    assert "lived on this desktop 1 day." in cat.brain_context()
    cat.start_focus(1)
    assert cat.said[-1] == "1 minute. I'll be right here."
