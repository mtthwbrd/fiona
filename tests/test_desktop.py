"""The display geometry on its own: no Qt."""

import pytest

from fiona.desktop import Display, arrive, crossing_x, neighbours, outermost, route

# The laptop where she got stuck, as Qt reports it on Windows: a 13-inch
# panel at 125% with an LG on its left at 100%.
LAPTOP = Display("laptop", (0, 0, 1805, 1203), (0, 0, 1805, 1155), 1.25)
LG_LEFT = Display("lg", (-1920, 426, 1920, 1080), (-1920, 426, 1920, 1032), 1.0)
# The same LG plugged in on the right: a 451 px gap in logical pixels, none on the desk
LG_RIGHT = Display("lg", (2256, 426, 1920, 1080), (2256, 426, 1920, 1032), 1.0)


def test_native_mapping_matches_what_windows_reports():
    # Measured with GetMonitorInfo on that laptop
    # Qt rounds 2256 / 1.25 = 1804.8 up to 1805, so native comes back a fraction over
    assert LAPTOP.native() == pytest.approx((0, 0, 2256, 1504), abs=0.5)
    assert LAPTOP.to_native(1805, 1155) == (2256.25, 1443.75)          # work area bottom 1444
    assert LAPTOP.from_native(*LAPTOP.to_native(300, 700)) == (300, 700)


@pytest.mark.parametrize("lg, side", [(LG_LEFT, "left"), (LG_RIGHT, "right")])
def test_the_lg_is_next_to_the_laptop(lg, side):
    ds = [LAPTOP, lg]
    assert neighbours(LAPTOP, ds) == {lg: side}
    assert route(LAPTOP, lg, ds) == [LAPTOP, lg]


def test_floors_that_line_up_on_the_desk_are_walked_across():
    # 303 logical px apart, 14 native px apart
    how, x, y, land_x = arrive(LAPTOP, LG_LEFT, LAPTOP.left, LAPTOP.floor, tolerance=16)
    assert how == "walk" and x == LG_LEFT.right and y == LG_LEFT.floor


def test_the_logical_gap_on_the_right_is_crossed_in_one_step():
    how, x, y, land_x = arrive(LAPTOP, LG_RIGHT, LAPTOP.right, LAPTOP.floor, tolerance=16)
    assert how == "walk" and x == pytest.approx(LG_RIGHT.left, abs=0.5)


def test_lower_floor_is_a_drop_higher_is_a_hop():
    a = Display("a", (0, 0, 1000, 800), (0, 0, 1000, 800))
    low = Display("low", (1000, 0, 1000, 1000), (1000, 0, 1000, 1000))
    high = Display("high", (1000, -300, 1000, 900), (1000, -300, 1000, 900))
    assert arrive(a, low, a.right, a.floor, 16)[0] == "drop"
    assert arrive(a, high, a.right, a.floor, 16)[0] == "hop"
    assert arrive(low, a, low.left, low.floor, 16)[0] == "hop"


def test_a_real_gap_between_displays_is_hopped():
    a = Display("a", (0, 0, 1000, 800), (0, 0, 1000, 800))
    b = Display("b", (1100, 0, 1000, 800), (1100, 0, 1000, 800))
    assert neighbours(a, [a, b]) == {b: "right"}
    how, x, y, land_x = arrive(a, b, a.right, a.floor, 16)
    assert how == "hop" and land_x == b.left


def test_a_vertical_taskbar_on_the_seam_is_hopped_over():
    a = Display("a", (0, 0, 1000, 800), (0, 0, 1000, 760))
    b = Display("b", (1000, 0, 1000, 800), (1060, 0, 940, 760))    # taskbar on its left
    assert arrive(a, b, a.right, a.floor, 16)[0] == "hop"


def test_stacked_displays_drop_down_and_hop_up():
    low = Display("low", (0, 0, 1512, 945), (0, 0, 1512, 945))
    top = Display("top", (-200, -1080, 1920, 1080), (-200, -1080, 1920, 1080))
    ds = [low, top]
    assert neighbours(low, ds) == {top: "up"} and neighbours(top, ds) == {low: "down"}
    x = crossing_x(top, low, "down", feet_x=-150)
    assert 0 < x < 1512                       # over the laptop
    assert arrive(top, low, x, top.floor, 16)[0] == "drop"
    assert arrive(low, top, 700, low.floor, 16)[0] == "hop"


def test_three_in_a_row_routes_through_the_middle():
    left = Display("left", (-1920, 0, 1920, 1080), (-1920, 0, 1920, 1080))
    mid = Display("mid", (0, 0, 1920, 1080), (0, 0, 1920, 1080))
    right = Display("right", (1920, 0, 1920, 1080), (1920, 0, 1920, 1080))
    ds = [mid, left, right]
    assert route(left, right, ds) == [left, mid, right]
    assert outermost(mid, "left", ds) is left
    assert outermost(left, "left", ds) is left
    assert outermost(left, "right", ds) is right


def test_diagonal_corner_is_not_a_neighbour():
    a = Display("a", (0, 0, 1000, 800), (0, 0, 1000, 800))
    b = Display("b", (1000, 800, 1000, 800), (1000, 800, 1000, 800))
    assert neighbours(a, [a, b]) == {}
    assert route(a, b, [a, b]) is None
