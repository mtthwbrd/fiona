"""Your routine, as she learns it. No Qt.

What she notes goes into memory.json's day records ("first", "last", "ate",
"away"), so it's trimmed with them after 60 days and never grows for ever.
Her day runs from 04:00 to 04:00, so a late night counts with the day before.
What's usual is a median over recent matching days: one odd day can't throw her.
"""

from datetime import date, datetime, timedelta
from statistics import median

DAY_STARTS = 4
KEYS = ("first", "last", "ate", "away")
MAX_AWAYS = 12                  # per day; plenty for real breaks


def day_of(now: datetime) -> date:
    return (now - timedelta(hours=DAY_STARTS)).date()


def mins(now: datetime) -> int:
    """Minutes since her day began at 04:00."""
    return ((now.hour - DAY_STARTS) % 24) * 60 + now.minute


def _hhmm(now: datetime) -> str:
    return f"{now:%H:%M}"


def _to_mins(text) -> int | None:
    try:
        h, m = (int(x) for x in str(text).split(":"))
    except ValueError:
        return None
    return ((h - DAY_STARTS) % 24) * 60 + m


def _record(days: dict, now: datetime) -> dict:
    rec = days.setdefault(day_of(now).isoformat(), {})
    return rec if isinstance(rec, dict) else {}


def seen(days: dict, now: datetime):
    """You're at the computer now."""
    rec = _record(days, now)
    rec.setdefault("first", _hhmm(now))
    rec["last"] = _hhmm(now)


def ate(days: dict, now: datetime, meal: str):
    ate = _record(days, now).setdefault("ate", {})
    if isinstance(ate, dict):
        ate.setdefault(meal, _hhmm(now))


def away(days: dict, start: datetime, minutes: float):
    aways = _record(days, start).setdefault("away", [])
    if isinstance(aways, list) and len(aways) < MAX_AWAYS:
        aways.append([_hhmm(start), round(minutes)])


def forget(days: dict):
    for rec in days.values():
        if isinstance(rec, dict):
            for k in KEYS:
                rec.pop(k, None)


def _matching(days: dict, today: date):
    """Earlier records like today: the same weekday if there are enough of them,
    otherwise weekdays or weekends."""
    earlier = []
    for k, rec in days.items():
        try:
            d = date.fromisoformat(k)
        except ValueError:
            continue
        if d < today and isinstance(rec, dict):
            earlier.append((d, rec))
    earlier.sort(key=lambda x: x[0], reverse=True)
    same = [rec for d, rec in earlier if d.weekday() == today.weekday()][:6]
    group = [rec for d, rec in earlier if (d.weekday() >= 5) == (today.weekday() >= 5)][:10]
    return same, group


def _usual(samples_of, days, today, need_same=3, need_group=4):
    same, group = _matching(days, today)
    for recs, need in ((same, need_same), (group, need_group)):
        samples = [s for rec in recs for s in samples_of(rec) if s is not None]
        if len(samples) >= need:
            return median(samples)
    return None


def usual(days: dict, today: date, key: str):
    """Usual minutes after 04:00 for "first" or "last", or None if she can't tell yet."""
    return _usual(lambda rec: [_to_mins(rec[key])] if key in rec else [], days, today)


def usual_meal(days: dict, today: date, meal: str):
    def samples(rec):
        ate = rec.get("ate")
        return [_to_mins(ate[meal])] if isinstance(ate, dict) and meal in ate else []
    return _usual(samples, days, today)


def usual_return(days: dict, today: date, start: int, window=40):
    """When you usually get back from a break that starts around `start`."""
    def samples(rec):
        out = []
        for a in rec.get("away") or []:
            try:
                s, length = _to_mins(a[0]), int(a[1])
            except (TypeError, ValueError, IndexError):
                continue
            if s is not None and abs(s - start) <= window:
                out.append(s + length)
        return out
    return _usual(samples, days, today)
