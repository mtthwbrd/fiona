"""Settings round-trip through the dialog, and old config.json and memory.json
files still load."""

import json
from datetime import date, datetime, timedelta

import pytest

from fiona import store
from fiona.settings import SettingsDialog


@pytest.fixture
def dialog(qapp):
    def make(cfg):
        d = SettingsDialog(cfg)
        d._save()
        return d
    return make


def test_defaults_round_trip_unchanged(dialog):
    cfg, err = store.load_config()
    assert err is None
    d = dialog(cfg)
    assert d.cfg == store.DEFAULT_CONFIG


def test_a_full_config_round_trips(dialog):
    cfg = dict(store.DEFAULT_CONFIG)
    cfg.update({
        "name": "Sam", "scale": 5, "sounds": False, "volume": 0.3, "wanders_off": False,
        "active_hours": ["07:30", "21:00"], "water_on": False, "water_every": 45,
        "stretch_every": 30, "away_minutes": 10,
        "meals": [{"time": "07:15", "name": "breakfast", "days": "weekdays"},
                  {"time": "19:00", "name": "tea", "days": ["mon", "wed", "fri"]}],
        "daily": [{"time": "09:00", "days": ["sat"], "message": "Bins out."}],
        "summary_time": "", "bedtime": "23:00", "focus_minutes": 50, "break_minutes": 10,
        "calendar_urls": ["https://example.com/a.ics", "https://example.com/b.ics"],
        "calendar_warn_minutes": 5, "weather_place": "York",
        "birthdays": [{"name": "Sam", "date": "03-21"}], "api_key": "sk-ant-test",
        "model": "claude-haiku-5-5", "memory_photo": "C:/photos/fiona.jpg",
    })
    assert dialog(cfg).cfg == cfg


def test_free_text_days_are_tidied(dialog):
    cfg = dict(store.DEFAULT_CONFIG)
    cfg["meals"] = [{"time": "12:00", "name": "lunch", "days": "Mon, Tuesday wed"}]
    assert dialog(cfg).cfg["meals"][0]["days"] == ["mon", "tue", "wed"]


def test_empty_rows_are_dropped(dialog):
    cfg = dict(store.DEFAULT_CONFIG)
    cfg["daily"] = [{"time": "09:00", "days": "all", "message": ""}]
    cfg["birthdays"] = [{"name": "Nobody", "date": ""}]
    d = dialog(cfg)
    assert d.cfg["daily"] == [] and d.cfg["birthdays"] == []


def test_saved_settings_load_back(dialog):
    cfg, _ = store.load_config()
    cfg["name"] = "Sam"
    store.save_config(dialog(cfg).cfg)
    again, err = store.load_config()
    assert err is None and again["name"] == "Sam"


def test_old_config_files_still_load(config_home):
    # A config from an older version: some keys missing, one that no longer exists
    store.config_path().write_text(json.dumps({"name": "Sam", "scale": 4, "old_setting": 1}))
    cfg, err = store.load_config()
    assert err is None
    assert cfg["name"] == "Sam" and cfg["scale"] == 4
    assert "old_setting" not in cfg
    assert cfg["meals"] == store.DEFAULT_CONFIG["meals"]


def test_a_broken_config_falls_back_to_defaults_and_says_so():
    store.config_path().write_text("{ not json")
    cfg, err = store.load_config()
    assert cfg == store.DEFAULT_CONFIG and "couldn't read my settings" in err
    assert store.config_path().read_text() == "{ not json"        # left for you to fix


def test_first_run_writes_defaults():
    assert not store.config_path().exists()
    store.load_config()
    assert json.loads(store.config_path().read_text()) == store.DEFAULT_CONFIG


def test_old_memory_files_still_load():
    (store.config_dir() / "memory.json").write_text(json.dumps({"affection": 60.0}))
    m = store.Memory()
    assert m.affection == 60.0
    assert m.data["reminders"] == [] and m.data["days"] == {} and m.data["flags"] == {}


def test_memory_round_trip_and_trimming():
    m = store.Memory()
    for i in range(70):
        m.data["days"][(date(2026, 1, 1) + timedelta(days=i)).isoformat()] = {"pets": i}
    m.add_reminder(datetime(2026, 6, 10, 15, 0), "Garage.")
    m.save()
    again = store.Memory()
    assert len(again.data["days"]) == store.Memory.KEEP_DAYS
    assert min(again.data["days"]) == (date(2026, 1, 1) + timedelta(days=10)).isoformat()
    assert again.data["reminders"] == [{"due": "2026-06-10T15:00", "text": "Garage."}]


def test_due_reminders_pop_once():
    m = store.Memory()
    m.add_reminder(datetime(2026, 6, 10, 9, 0), "Early.")
    m.add_reminder(datetime(2026, 6, 10, 15, 0), "Late.")
    assert [r["text"] for r in m.pop_due_reminders(datetime(2026, 6, 10, 10, 0))] == ["Early."]
    assert m.pop_due_reminders(datetime(2026, 6, 10, 10, 0)) == []
    assert [r["text"] for r in store.Memory().data["reminders"]] == ["Late."]


def test_affection_stays_between_0_and_100():
    m = store.Memory()
    m.warm(500)
    assert m.affection == 100
    m.warm(-500)
    assert m.affection == 0


# ---------------------------------------------------------------- she stays herself

def test_a_broken_memory_is_kept_and_yesterdays_backup_used():
    m = store.Memory()
    m.warm(40)
    m.save()                                    # first save of the day: no backup yet (nothing to copy)
    m.save()                                    # memory.json exists now, so it's backed up
    (store.config_dir() / "memory.json").write_text("{ half written")
    again = store.Memory()
    assert again.recovered and again.affection == pytest.approx(65)
    broken = list(store.config_dir().glob("memory.broken-*.json"))
    assert len(broken) == 1 and broken[0].read_text() == "{ half written"


def test_no_backup_means_a_fresh_start_but_the_broken_file_is_kept():
    (store.config_dir() / "memory.json").write_text("[]")
    m = store.Memory()
    assert m.affection == 25.0 and not m.recovered
    assert list(store.config_dir().glob("memory.broken-*.json"))


def test_one_bad_field_doesnt_cost_her_the_rest():
    (store.config_dir() / "memory.json").write_text(json.dumps(
        {"affection": "lots", "first_day": "2025-01-01", "days": {"2026-06-01": {"pets": 3}}}))
    m = store.Memory()
    assert m.affection == 25.0
    assert m.data["first_day"] == "2025-01-01" and m.data["days"] == {"2026-06-01": {"pets": 3}}


def test_things_a_newer_version_remembers_are_kept():
    (store.config_dir() / "memory.json").write_text(json.dumps(
        {"affection": 70.0, "routine": {"mon": {"arrives": "08:40"}}, "schema": 2}))
    m = store.Memory()
    m.save()
    saved = json.loads((store.config_dir() / "memory.json").read_text())
    assert saved["routine"] == {"mon": {"arrives": "08:40"}} and saved["schema"] == 2


def test_clearing_update_downloads_leaves_her_alone():
    from fiona import update
    m = store.Memory()
    m.warm(10)
    m.save()
    store.save_config(store.DEFAULT_CONFIG)
    (store.config_dir() / "updates").mkdir()
    (store.config_dir() / "updates" / "Fiona-Setup-2.1.0.exe").write_bytes(b"x")
    update.clear_downloads()
    assert not any((store.config_dir() / "updates").iterdir())
    assert store.Memory().affection == pytest.approx(35)
    assert store.load_config()[1] is None
