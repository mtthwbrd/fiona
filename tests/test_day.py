"""The day scheduler: meals, nudges, reminders, calendar warnings, focus, bedtime."""

from datetime import datetime, timedelta

from fiona.cat import BEDTIME, FED, MEAL_LINES, STRETCH, WATER


def test_she_yowls_at_lunch_and_gets_louder(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 12, 29, 50))
    live(5)
    assert cat.meal is None
    live(10)
    assert cat.meal and cat.meal["name"] == "lunch"
    assert cat.said[-1] in [x.format(meal="lunch", Meal="Lunch") for x in MEAL_LINES[0]]
    assert cat.bubble["action"] == cat.fed and not cat.bubble["loud"]
    live(4 * 60)
    assert cat.meal["level"] == 1
    assert cat.bubble["loud"] or cat.queue and cat.queue[-1]["loud"]


def test_feeding_her_stops_the_yowling_for_the_day(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 12, 30, 5))
    live(2)                         # one due meal a second: the missed breakfast goes first
    assert cat.meal
    cat.bubble = None
    cat.fed()
    assert cat.meal is None and cat.said[-1] in FED
    assert cat.mem.get("meals") == 1
    n = len(cat.said)
    live(30 * 60)
    assert not any("unch" in s for s in cat.said[n:]), cat.said[n:]


def test_she_gives_up_after_forty_minutes(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 12, 30, 5))
    live(41 * 60)
    assert cat.meal is None
    assert "Fine. I'll find my own." in cat.said


def test_a_meal_long_past_doesnt_start_yowling(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 13, 30))     # lunch was 12:30, more than 45 minutes ago
    live(5)
    assert cat.meal is None


def test_meal_days(cat, clock, live):
    cat.cfg["meals"] = [{"time": "09:00", "name": "brunch", "days": "weekends"}]
    clock.set(datetime(2026, 6, 10, 9, 0, 5))     # Wednesday
    live(3)
    assert cat.meal is None
    clock.set(datetime(2026, 6, 13, 9, 0, 5))     # Saturday
    live(3)
    assert cat.meal and cat.meal["name"] == "brunch"


def test_water_after_an_hour_of_screen_time(cat, clock, live):
    cat.cfg["stretch_on"] = False
    live(59 * 60)
    assert not any(s in WATER for s in cat.said)
    live(61)
    assert any(s in WATER for s in cat.said)


def test_time_away_doesnt_count_towards_nudges(cat, clock, live):
    cat.cfg["stretch_on"] = False
    cat._idle = 10 * 60                        # away from the keyboard
    live(2 * 60 * 60)
    assert not any(s in WATER for s in cat.said)
    assert cat.user_away


def test_stretch_nudge(cat, clock, live):
    cat.cfg["water_on"] = False
    live(50 * 60 + 2)
    assert any(s in STRETCH for s in cat.said)


def test_no_nudges_outside_active_hours(cat, clock, live):
    cat.cfg["active_hours"] = ["08:00", "09:00"]
    live(2 * 60 * 60)
    assert not any(s in WATER or s in STRETCH for s in cat.said)


def test_welcome_back(cat, clock, live):
    cat._idle = 6 * 60
    live(2)
    assert cat.user_away
    cat._idle = 0
    live(1)
    assert not cat.user_away
    assert cat.said and cat.said[-1] in ("Oh. You're back.", "*looks up*", "Mrrp. Welcome back.",
                                         "There you are.", "You were gone 6 minutes.")


def test_reminder_comes_due(cat, clock, live):
    cat.mem.add_reminder(clock.now + timedelta(minutes=5), "Ring the garage.")
    live(4 * 60)
    assert "Ring the garage." not in cat.said
    live(61)
    assert "Ring the garage." in cat.said
    assert cat.mem.data["reminders"] == []


def test_late_reminder_says_when_it_was_for(cat, clock, live):
    cat.mem.add_reminder(clock.now - timedelta(minutes=30), "Post the card.")
    live(1)
    assert cat.said[-1] == f"Earlier ({(clock.now - timedelta(minutes=30, seconds=1)):%H:%M}): Post the card."


def test_calendar_warning_then_start(cat, clock, live):
    start = clock.now + timedelta(minutes=9, seconds=55)
    cat.calendar.events = [(start, start + timedelta(hours=1), "Standup", False)]
    cat.t = 49                                  # calendar is checked every fifth second
    for _ in range(10):
        cat.t += 1
        clock.advance(1)
        cat.second()
    assert "In 10 minutes: Standup." in cat.said
    clock.set(start)
    cat.t = 99
    for _ in range(10):
        cat.t += 1
        clock.advance(1)
        cat.second()
    assert "Standup is starting." in cat.said
    assert cat.said.count("In 10 minutes: Standup.") == 1


def test_focus_she_sleeps_through_it_then_suggests_a_break(cat, clock, live):
    cat.start_focus(25)
    assert cat.state == "sleep" and cat.focus_until
    cat.cfg["water_every"] = 10
    live(24 * 60)
    assert not any(s in WATER for s in cat.said)            # held during focus
    live(61)
    assert cat.focus_until is None
    assert any(s.startswith("That's 25 minutes.") for s in cat.said)
    assert cat.mem.get("focus") == 1 and cat.mem.get("focus_min") == 25
    live(cat.cfg["break_minutes"] * 60 + 1)
    assert "Break's over." in cat.said


def test_bedtime_nudge_and_repeat(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 23, 29))
    live(30)
    assert not any(s in BEDTIME for s in cat.said)
    live(60)
    assert sum(s in BEDTIME for s in cat.said) == 1
    assert cat.state in ("sleep", "blanket", "walk")
    live(59 * 60)
    assert sum(s in BEDTIME for s in cat.said) == 1
    live(2 * 60)
    assert sum(s in BEDTIME for s in cat.said) == 2


def test_daily_reminder_and_summary(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 17, 30))
    live(2)
    assert "Time to start wrapping up." in cat.said
    clock.set(datetime(2026, 6, 10, 17, 45))
    live(2)
    assert any(s.startswith("Today") or s.startswith("About") for s in cat.said)


def test_daily_reminder_respects_days(cat, clock, live):
    clock.set(datetime(2026, 6, 13, 17, 30))          # Saturday; the default is weekdays
    live(2)
    assert "Time to start wrapping up." not in cat.said


def test_quiet_holds_nudges(cat, clock, live):
    cat.start_quiet()
    cat.cfg["water_every"] = 10
    live(30 * 60)
    assert not any(s in WATER for s in cat.said)
