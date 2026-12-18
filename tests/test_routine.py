"""She learns your routine: the pure bookkeeping, then what she does with it."""

from datetime import date, datetime, timedelta

from fiona import routine

WED = date(2026, 6, 10)


def days_with(n, every=7, **rec):
    """n earlier records, `every` days apart, ending the day before WED's slot."""
    return {(WED - timedelta(days=every * (i + 1))).isoformat(): dict(rec) for i in range(n)}


def test_her_day_runs_from_four_in_the_morning():
    late = datetime(2026, 6, 11, 1, 30)               # Thursday 01:30 belongs to Wednesday
    assert routine.day_of(late) == WED
    assert routine.mins(datetime(2026, 6, 10, 4, 0)) == 0
    assert routine.mins(late) == 21 * 60 + 30


def test_seen_keeps_the_first_and_moves_the_last():
    days = {}
    routine.seen(days, datetime(2026, 6, 10, 8, 5))
    routine.seen(days, datetime(2026, 6, 10, 17, 40))
    routine.seen(days, datetime(2026, 6, 11, 0, 20))   # still Wednesday's night
    assert days["2026-06-10"] == {"first": "08:05", "last": "00:20"}


def test_she_needs_a_few_days_before_she_guesses():
    assert routine.usual(days_with(2, first="08:00"), WED, "first") is None
    assert routine.usual(days_with(3, first="08:00"), WED, "first") == 4 * 60


def test_one_odd_day_doesnt_throw_her():
    days = days_with(4, first="08:00")
    days[(WED - timedelta(days=35)).isoformat()] = {"first": "13:00"}
    assert routine.usual(days, WED, "first") == 4 * 60


def test_weekdays_stand_in_until_she_knows_this_one():
    # Mon, Tue and last Thu/Fri are weekdays like Wednesday; Saturday isn't
    days = {d: {"first": "08:30"} for d in ("2026-06-08", "2026-06-09", "2026-06-05", "2026-06-04")}
    days["2026-06-06"] = {"first": "11:00"}
    assert routine.usual(days, WED, "first") == 4 * 60 + 30


def test_weekends_are_their_own_thing():
    days = days_with(3, first="08:00")
    assert routine.usual(days, date(2026, 6, 13), "first") is None


def test_today_doesnt_count_towards_usual():
    days = days_with(3, first="08:00")
    days[WED.isoformat()] = {"first": "05:00"}
    assert routine.usual(days, WED, "first") == 4 * 60


def test_meals_and_returns():
    days = days_with(3, ate={"lunch": "13:15"}, away=[["12:50", 40], ["15:00", 10]])
    assert routine.usual_meal(days, WED, "lunch") == 9 * 60 + 15
    assert routine.usual_meal(days, WED, "breakfast") is None
    assert routine.usual_return(days, WED, routine.mins(datetime(2026, 6, 10, 13, 5))) == 9 * 60 + 30
    assert routine.usual_return(days, WED, routine.mins(datetime(2026, 6, 10, 10, 0))) is None


def test_forget_leaves_the_rest_of_her_memory():
    days = {"2026-06-09": {"pets": 4, "first": "08:00", "last": "18:00", "ate": {}, "away": []}}
    routine.forget(days)
    assert days == {"2026-06-09": {"pets": 4}}


def test_bad_records_are_skipped_not_fatal():
    days = days_with(3, first="08:00")
    days["junk"] = {"first": "08:00"}
    days["2026-05-01"] = "not a record"
    days["2026-05-06"] = {"first": "soon", "away": [["x"], None, ["12:00", "long"]]}
    assert routine.usual(days, WED, "first") == 4 * 60
    assert routine.usual_return(days, WED, 8 * 60) is None


# --- what she does with it ------------------------------------------------

def learn(cat, n, **rec):
    cat.mem.data["days"].update(days_with(n, **rec))


def test_she_notices_youre_early(cat, clock, live):
    learn(cat, 3, first="09:00")
    cat.mem.data.pop("last_greeting", None)
    clock.set(datetime(2026, 6, 10, 7, 15))
    live(2)
    assert any("You're early." in s for s in cat.said), cat.said


def test_she_notices_a_lie_in(cat, clock, live):
    learn(cat, 3, first="07:30")
    cat.mem.data.pop("last_greeting", None)
    clock.set(datetime(2026, 6, 10, 9, 30))
    live(2)
    assert any(x in s for s in cat.said for x in ("Lie-in?", "Late start.")), cat.said


def test_no_comment_on_a_normal_morning(cat, clock, live):
    learn(cat, 3, first="08:00")
    cat.mem.data.pop("last_greeting", None)
    clock.set(datetime(2026, 6, 10, 8, 20))
    live(2)
    assert not any(x in s for s in cat.said for x in ("early", "Lie-in", "Late start")), cat.said


def test_she_mentions_a_late_night_once(cat, clock, live):
    learn(cat, 3, last="22:00")
    cat.cfg["bedtime"] = ""
    clock.set(datetime(2026, 6, 10, 23, 1))
    live(3)
    assert cat.said.count("You're not normally up this late.") == 1
    live(60)
    assert cat.said.count("You're not normally up this late.") == 1


def test_no_late_comment_for_an_ordinary_evening(cat, clock, live):
    learn(cat, 3, last="17:30")                 # an hour past that is still early evening
    cat.cfg["bedtime"] = ""
    clock.set(datetime(2026, 6, 10, 19, 0))
    live(3)
    assert "You're not normally up this late." not in cat.said


def test_she_remembers_when_you_actually_eat(cat, clock, live):
    clock.set(datetime(2026, 6, 10, 12, 30, 5))
    live(2)
    assert cat.meal and cat.meal["name"] == "lunch"
    clock.advance(minutes=20)
    cat.fed()
    assert cat.mem.data["days"]["2026-06-10"]["ate"] == {"lunch": "12:50"}


def test_she_knows_youll_be_ages_but_yowls_anyway(cat, clock, live):
    learn(cat, 3, ate={"lunch": "13:20"})
    lines = []
    for seed in range(8):
        cat.rng.seed(seed)
        cat.meal = {"name": "lunch", "started": clock.mono, "next": clock.mono + 240, "level": 0}
        cat.bubble = None
        cat.yowl()
        lines.append(cat.said[-1])
    assert any("I know" in s for s in lines), lines
    assert cat.meal                               # still yowling, on time


def test_breaks_are_noted_when_you_get_back(cat, clock, live):
    cat.cfg["away_minutes"] = 5
    clock.set(datetime(2026, 6, 10, 12, 50))
    cat._idle = 6 * 60
    live(1)
    assert cat.user_away
    cat._idle = 0
    clock.advance(minutes=34)
    live(1)
    assert cat.mem.data["days"]["2026-06-10"]["away"] == [["12:44", 40]]


def test_she_wakes_up_just_before_you_usually_get_back(cat, clock, live):
    learn(cat, 3, away=[["12:45", 45]])           # back about 13:30 most Wednesdays
    cat.cfg["away_minutes"] = 5
    clock.set(datetime(2026, 6, 10, 12, 52))
    cat._idle = 6 * 60                            # left at 12:46
    live(1)
    assert cat.user_away
    cat.set_state("sleep", 3000)
    cat._idle += 31 * 60
    clock.advance(minutes=31)                     # 13:23: usually back in about 7 minutes
    live(1)
    assert cat.state == "sleep"
    cat._idle += 3 * 60
    clock.advance(minutes=3)                      # 13:26: about 4 minutes
    live(1)
    assert cat.waiting and cat.state != "sleep"


def test_forget_my_routine(cat, clock):
    learn(cat, 3, first="08:00", last="18:00")
    cat.mem.data["days"]["2026-06-03"]["pets"] = 7
    cat.forget_routine()
    assert routine.usual(cat.mem.data["days"], WED, "first") is None
    assert cat.mem.data["days"]["2026-06-03"] == {"pets": 7}


def test_settings_forget_button(qapp):
    from PySide6.QtWidgets import QPushButton
    from fiona.settings import SettingsDialog
    from fiona.store import DEFAULT_CONFIG
    import copy
    called = []
    dlg = SettingsDialog(copy.deepcopy(DEFAULT_CONFIG), forget=lambda: called.append(1))
    btn = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Forget my routine")
    btn.click()
    assert called == [1] and btn.text() == "Forgotten" and not btn.isEnabled()
    dlg.deleteLater()
