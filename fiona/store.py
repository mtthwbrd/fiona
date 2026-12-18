"""Settings, Fiona's memory, and start-at-login. No Qt in here."""

import json
import os
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
FROZEN = getattr(sys, "frozen", False)

DEFAULT_PERSONALITY = (
    "Loud when she wants food. Loving: she comes and sleeps near people she trusts. "
    "Interested and attentive, but very much her own cat; she takes herself off to sleep "
    "alone in the day and turns up at food time. Playful, loves to bunny kick. "
    "Meow-yawns. Purrs when content, and when asleep. Sleeps on radiators, under the bed "
    "and under blankets, hardly ever in her own bed. Loves a scratch behind the ears and "
    "under the chin. Black with white socks, a white chest and a white chin, green eyes."
)

DEFAULT_CONFIG = {
    "name": "",                         # blank: the logged-in user's first name
    "scale": 3,
    "sounds": True,
    "volume": 0.5,
    "speech_seconds": 12,
    "active_hours": ["08:00", "22:30"],
    "water_on": True,
    "water_every": 60,                  # minutes of screen time, not clock time
    "stretch_on": True,
    "stretch_every": 50,
    "away_minutes": 5,                  # idle this long and she counts you as away
    "meals": [
        {"time": "08:00", "name": "breakfast", "days": "all"},
        {"time": "12:30", "name": "lunch", "days": "all"},
        {"time": "18:00", "name": "dinner", "days": "all"},
    ],
    "daily": [
        {"time": "17:30", "days": "weekdays", "message": "Time to start wrapping up."},
    ],
    "summary_time": "17:45",            # end-of-day summary. "" for none
    "bedtime": "23:30",
    "bedtime_repeat_minutes": 60,
    "focus_minutes": 25,
    "break_minutes": 5,
    "calendar_urls": [],                # Google Calendar: Settings > your calendar > Secret address in iCal format
    "calendar_warn_minutes": 10,
    "weather_place": "",                # e.g. "York"
    "birthdays": [],                    # [{"name": "Sam", "date": "03-21"}]
    "wanders_off": True,
    "api_key": "",
    "model": "claude-haiku-5-5",
    "personality": DEFAULT_PERSONALITY,
    "memory_photo": "",
    "auto_update": True,                # look for a new version once a day
}


def config_dir() -> Path:
    if IS_WIN:
        d = Path(os.environ.get("APPDATA", Path.home())) / "Fiona"
    elif IS_MAC:
        d = Path.home() / "Library" / "Application Support" / "Fiona"
    else:
        d = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "fiona"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config():
    """Returns (config, error or None). Writes defaults on first run."""
    path = config_path()
    if not path.exists():
        save_config(DEFAULT_CONFIG)
    try:
        user = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return dict(DEFAULT_CONFIG), f"I couldn't read my settings: {e}"
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in user.items() if k in DEFAULT_CONFIG})
    return cfg, None


def save_config(cfg):
    tmp = config_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(config_path())


def parse_hhmm(s):
    h, m = str(s).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(s)
    return h, m


DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def day_matches(days, when):
    if days in (None, "", "all"):
        return True
    wd = when.weekday()
    if days == "weekdays":
        return wd < 5
    if days == "weekends":
        return wd >= 5
    if isinstance(days, list):
        return DAY_NAMES[wd] in [str(d).lower()[:3] for d in days]
    return True


def guess_first_name():
    full = ""
    try:
        if IS_MAC:
            import subprocess
            full = subprocess.run(["id", "-F"], capture_output=True, text=True, timeout=2).stdout
        elif IS_LINUX:
            import pwd
            full = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0]
        if not full.strip():
            import getpass
            full = getpass.getuser()
    except Exception:
        return ""
    first = full.strip().split()[0] if full.strip() else ""
    return first[:1].upper() + first[1:]


# --------------------------------------------------------------------------
# Memory: what she remembers between runs
# --------------------------------------------------------------------------

class Memory:
    """Who she is: kept across restarts and updates. Keys this version doesn't
    know (from a newer one) are kept as they are. If the file is ever
    unreadable it's moved aside, not overwritten, and yesterday's backup is used."""

    KEEP_DAYS = 60
    SCHEMA = 1                      # bump, and migrate in _load, if a field changes meaning
    FIELDS = {"first_day": str, "affection": (int, float), "days": dict, "reminders": list,
              "flags": dict}

    def __init__(self):
        self.path = config_dir() / "memory.json"
        self.backup = self.path.with_name("memory.backup.json")
        self.recovered = False      # True if she came back from the backup
        self._backed_up = None
        self.data = self._load()
        for key, kind in self.FIELDS.items():
            if key in self.data and not isinstance(self.data[key], kind):
                del self.data[key]  # one bad field shouldn't cost her everything else
        self.data.setdefault("schema", self.SCHEMA)
        self.data.setdefault("first_day", date.today().isoformat())
        self.data.setdefault("affection", 25.0)      # 0..100, how much she trusts you
        self.data.setdefault("days", {})
        self.data.setdefault("reminders", [])        # [{"due": iso, "text": str}]
        self.data.setdefault("flags", {})            # one-off things she has said

    def _load(self):
        for p in (self.path, self.backup):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("not a dict")
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                if p == self.path:
                    try:
                        p.replace(p.with_name(f"memory.broken-{datetime.now():%Y%m%d-%H%M%S}.json"))
                    except OSError:
                        pass
                continue
            self.recovered = p == self.backup
            return data
        return {}

    def save(self):
        days = self.data["days"]
        for k in sorted(days)[:-self.KEEP_DAYS]:
            del days[k]
        try:
            today = date.today().isoformat()
            if self._backed_up != today and self.path.exists():
                shutil.copyfile(self.path, self.backup)
                self._backed_up = today
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def today(self):
        return self.data["days"].setdefault(date.today().isoformat(), {})

    def bump(self, key, n=1):
        t = self.today()
        t[key] = t.get(key, 0) + n
        return t[key]

    def get(self, key, default=0):
        return self.today().get(key, default)

    @property
    def affection(self):
        return self.data["affection"]

    def warm(self, amount):
        self.data["affection"] = max(0.0, min(100.0, self.data["affection"] + amount))

    def days_together(self):
        try:
            return (date.today() - date.fromisoformat(self.data["first_day"])).days + 1
        except ValueError:
            return 1

    def flag(self, key):
        """True the first time it's called for this key."""
        if self.data["flags"].get(key):
            return False
        self.data["flags"][key] = datetime.now().isoformat(timespec="minutes")
        return True

    def add_reminder(self, due: datetime, text: str):
        self.data["reminders"].append({"due": due.isoformat(timespec="minutes"), "text": text})
        self.data["reminders"].sort(key=lambda r: r["due"])
        self.save()

    def pop_due_reminders(self, now: datetime):
        due, keep = [], []
        for r in self.data["reminders"]:
            try:
                (due if datetime.fromisoformat(r["due"]) <= now else keep).append(r)
            except ValueError:
                pass
        if due:
            self.data["reminders"] = keep
            self.save()
        return due


# --------------------------------------------------------------------------
# Start with computer
# --------------------------------------------------------------------------

def launch_command():
    if FROZEN:
        if IS_LINUX and os.environ.get("APPIMAGE"):
            return [os.environ["APPIMAGE"]]           # the .AppImage file, not its temp mount
        return [sys.executable]
    exe = Path(sys.executable)
    if IS_WIN and exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")
    return [str(exe), str(Path(__file__).resolve().parent.parent / "run_fiona.py")]


def _autostart_file():
    if IS_MAC:
        return Path.home() / "Library" / "LaunchAgents" / "com.fiona.desktoppet.plist"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "fiona.desktop"


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled():
    if IS_WIN:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, "Fiona")
                return True
        except OSError:
            return False
    return _autostart_file().exists()


def set_autostart(on):
    cmd = launch_command()
    if IS_WIN:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, "Fiona", 0, winreg.REG_SZ, " ".join(f'"{c}"' for c in cmd))
            else:
                try:
                    winreg.DeleteValue(k, "Fiona")
                except OSError:
                    pass
        return
    f = _autostart_file()
    if not on:
        if f.exists():
            f.unlink()
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    if IS_MAC:
        import plistlib
        with open(f, "wb") as fh:
            plistlib.dump({"Label": "com.fiona.desktoppet", "ProgramArguments": cmd,
                           "RunAtLoad": True, "ProcessType": "Interactive"}, fh)
    else:
        f.write_text("[Desktop Entry]\nType=Application\nName=Fiona\n"
                     "Exec=" + " ".join(f'"{c}"' for c in cmd) + "\n"
                     "X-GNOME-Autostart-enabled=true\n", encoding="utf-8")
