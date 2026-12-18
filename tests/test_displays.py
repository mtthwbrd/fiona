"""More than one display. Each scenario runs in its own process with its own
fake screen layout (see screens_runner.py)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).with_name("screens_runner.py")


def run(layout, scenario):
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    p = subprocess.run([sys.executable, str(RUNNER), layout, scenario], capture_output=True,
                       text=True, timeout=300, env=env)
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")]
    assert p.returncode == 0 and lines, p.stdout[-3000:] + p.stderr[-3000:]
    return json.loads(lines[-1][len("RESULT "):])


def test_wandering_off_doesnt_strand_her_on_the_next_display():
    # The bug as it happened: she sets off past the laptop's left edge for a
    # nap, the LG's floor is lower in Qt's coordinates, so she fell onto it.
    r = run("laptop_lg_left", "wander_off_left")
    assert r["final"] == "away"
    assert all(s[0] != "fall" for s in r["states"]), r["states"]


@pytest.mark.parametrize("layout", ["laptop_lg_left", "laptop_lg_right", "level", "raised",
                                    "stacked", "three"])
def test_she_finds_her_way_back_from_another_display(layout):
    r = run(layout, "roams_back")
    assert r["landed_on"] and r["landed_on"] != r["reached"], r
    assert r["reached"].startswith("1-"), r


@pytest.mark.parametrize("layout", ["laptop_lg_left", "laptop_lg_right", "level"])
def test_level_floors_are_walked_across(layout):
    # Floors that line up physically (even when Qt's logical ones don't): no drop, no hop
    r = run(layout, "walk_across")
    kinds = {s[0] for s in r["states"]}
    assert kinds <= {"walk", "sit"}, r["states"]
    assert r["final"][2] == r["floor"]
    assert r["max_jump"] < 30, r


def test_a_higher_display_is_hopped_up_to():
    r = run("raised", "walk_across")
    assert "hop" in {s[0] for s in r["states"]}
    assert r["final"][2] == r["floor"] and r["final"][3] == "2-side"


def test_a_stacked_display_is_reached_by_hopping_up():
    r = run("stacked", "walk_across")
    assert r["final"][3] == "2-above" and r["final"][2] == r["floor"]


def test_three_in_a_row():
    r = run("three", "walk_across")       # to whichever is listed second: two crossings or one
    assert r["final"][3] != "1-middle"


def test_she_comes_in_on_the_display_youre_using():
    r = run("laptop_lg_left", "come_in_where_you_are")
    assert r["screen"] == "2-lg"


def test_unplugging_her_display_brings_her_to_the_primary():
    r = run("laptop_lg_right", "unplugged")
    x, y, w, h = r["primary"]
    fx, fy = r["feet"]
    assert r["screen"] == "1-laptop"
    assert x <= fx <= x + w and fy == y + h, r
