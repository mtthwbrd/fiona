"""Where you touch her, and what she makes of it."""

import pytest
from PySide6.QtCore import QPointF

from fiona import sprites
from fiona.cat import ALOOF, PURRS, SCRATCH


def local(cat, gx, gy):
    """A point on her sprite grid, in window coordinates, whichever way she faces."""
    o = cat.origin()
    if cat.facing == -1:
        gx = sprites.GRID_W - gx
    return QPointF(o.x() + gx * cat.u, o.y() + gy * cat.u)


@pytest.mark.parametrize("facing", [1, -1])
@pytest.mark.parametrize("dx, dy, zone", [
    (0, -8, "ears"), (-6, -6, "ears"), (0, 5, "chin"), (2, 7, "chin"),
    (6, 0, "head"), (0, -1, "head"), (0, 16, "body"), (-14, 12, "body"),
])
def test_zones(cat, facing, dx, dy, zone):
    cat.set_state("sit", 100)
    cat.facing = facing
    hx, hy = cat.frame().head_grid
    assert cat.zone_at(local(cat, hx + dx + 0.5, hy + dy + 0.5)) == zone


def test_zones_follow_her_head_when_she_lies_down(cat):
    cat.set_state("sleep")
    hx, hy = cat.frame().head_grid
    assert (hx, hy) != (25, 17)
    assert cat.zone_at(local(cat, hx + 0.5, hy - 7.5)) == "ears"


def test_ear_scratch_goes_down_best(cat):
    a = cat.mem.affection
    cat.pet("ears")
    assert cat.mem.affection == pytest.approx(a + 2.0)
    assert len(cat.hearts) == 5 and cat.purrs == 1
    assert cat.said[-1] in SCRATCH and cat.happy == 30


def test_body_pet(cat):
    a = cat.mem.affection
    cat.pet("body")
    assert cat.mem.affection == pytest.approx(a + 0.7)
    assert len(cat.hearts) == 2
    assert cat.said[-1] in PURRS + ALOOF


def test_she_purrs_in_her_sleep_without_waking(cat):
    cat.set_state("sleep")
    cat.pet("body")
    assert cat.state == "sleep" and cat.purrs == 1 and not cat.said


def test_a_chin_scratch_wakes_her(cat):
    cat.set_state("sleep")
    cat.pet("chin")
    assert cat.state == "sit" and cat.said[-1] in SCRATCH


def test_not_while_shes_being_carried(cat):
    cat.set_state("held")
    cat.pet("ears")
    assert cat.purrs == 0 and cat.mem.get("pets") == 0


def test_stroking_back_and_forth_counts_as_a_pet(cat, clock):
    cat.set_state("sit", 500)
    hx, hy = cat.frame().head_grid
    for i in range(8):
        clock.advance(0.1)
        cat.hover(local(cat, hx + (3 if i % 2 else -3), hy + 1))
    assert cat.mem.get("pets") == 1 and cat.purrs == 1


def test_stroking_her_while_she_sleeps_gets_a_sleepy_purr(cat, clock):
    cat.set_state("sleep")
    hx, hy = cat.frame().head_grid
    cat.hover(local(cat, hx, hy))
    assert cat.purrs == 1
    clock.advance(5)
    cat.hover(local(cat, hx, hy))
    assert cat.purrs == 1                    # not again for a while
