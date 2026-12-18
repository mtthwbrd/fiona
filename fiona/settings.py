"""Settings window. Edits a copy of the config and hands it back on Save."""

import copy

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QTimeEdit, QVBoxLayout, QWidget)

from . import __version__
from .store import DEFAULT_PERSONALITY, autostart_enabled, guess_first_name, parse_hhmm


def _time_edit(value, default="12:00"):
    w = QTimeEdit()
    w.setDisplayFormat("HH:mm")
    try:
        h, m = parse_hhmm(value or default)
    except ValueError:
        h, m = parse_hhmm(default)
    w.setTime(QTime(h, m))
    return w


def _hhmm(w):
    return w.time().toString("HH:mm")


def _optional_time(value, default):
    """A checkbox plus a time. Unticked means off ("")."""
    box, row = QCheckBox(), QWidget()
    t = _time_edit(value, default)
    box.setChecked(bool(value))
    t.setEnabled(bool(value))
    box.toggled.connect(t.setEnabled)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(box)
    lay.addWidget(t)
    lay.addStretch()
    return row, box, t


def _days_text(days):
    if isinstance(days, list):
        return ",".join(days)
    return days or "all"


def _spin(value, lo, hi, suffix=""):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(value))
    s.setSuffix(suffix)
    return s


def _table(headers, rows):
    t = QTableWidget(len(rows), len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            t.setItem(r, c, QTableWidgetItem(str(val)))
    return t


def _table_with_buttons(table, blank):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(table)
    btns = QHBoxLayout()
    add, rem = QPushButton("Add"), QPushButton("Remove")

    def do_add():
        r = table.rowCount()
        table.insertRow(r)
        for c, val in enumerate(blank):
            table.setItem(r, c, QTableWidgetItem(val))
    add.clicked.connect(do_add)
    rem.clicked.connect(lambda: table.removeRow(table.currentRow()) if table.currentRow() >= 0 else None)
    btns.addWidget(add)
    btns.addWidget(rem)
    btns.addStretch()
    lay.addLayout(btns)
    return w


def _rows(table):
    out = []
    for r in range(table.rowCount()):
        out.append([(table.item(r, c).text().strip() if table.item(r, c) else "")
                    for c in range(table.columnCount())])
    return out


class SettingsDialog(QDialog):
    def __init__(self, cfg, parent=None, check_now=None, forget=None):
        super().__init__(parent)
        self.setWindowTitle("Fiona's settings")
        self.setMinimumWidth(520)
        self.cfg = copy.deepcopy(cfg)
        tabs = QTabWidget()

        # ---- You
        you = QWidget()
        f = QFormLayout(you)
        self.name = QLineEdit(cfg["name"])
        self.name.setPlaceholderText(guess_first_name() or "Your name")
        f.addRow("Your name", self.name)
        self.scale = _spin(cfg["scale"], 2, 8, "x")
        f.addRow("Her size", self.scale)
        self.sounds = QCheckBox("Purring")
        self.sounds.setChecked(cfg["sounds"])
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(5, 100)
        self.volume.setValue(int(cfg["volume"] * 100))
        f.addRow("Sound", self.sounds)
        f.addRow("Volume", self.volume)
        self.wanders = QCheckBox("Sometimes takes herself off for a nap in the day")
        self.wanders.setChecked(cfg["wanders_off"])
        f.addRow("", self.wanders)
        self.autostart = QCheckBox("Start when I log in")
        self.autostart.setChecked(autostart_enabled())
        f.addRow("", self.autostart)
        self.auto_update = QCheckBox("Look for a new version once a day")
        self.auto_update.setChecked(cfg["auto_update"])
        check = QPushButton("Check now")
        self.update_note = QLabel(f"Version {__version__}")
        self.update_note.setStyleSheet("color: gray")
        check.setEnabled(check_now is not None)
        check.clicked.connect(lambda: check_now(self._update_report))
        f.addRow("Updates", self._pair(self.auto_update, check))
        f.addRow("", self.update_note)
        forget_btn = QPushButton("Forget my routine")
        forget_btn.setToolTip("When you usually start, finish, eat and take breaks. "
                              "She starts learning again from today.")
        forget_btn.setEnabled(forget is not None)

        def forget_now():
            forget()
            forget_btn.setText("Forgotten")
            forget_btn.setEnabled(False)
        forget_btn.clicked.connect(forget_now)
        f.addRow("What she's learned", forget_btn)
        photo_row = QWidget()
        pl = QHBoxLayout(photo_row)
        pl.setContentsMargins(0, 0, 0, 0)
        self.photo = QLineEdit(cfg["memory_photo"])
        browse = QPushButton("Choose...")
        browse.clicked.connect(self._pick_photo)
        pl.addWidget(self.photo)
        pl.addWidget(browse)
        f.addRow("Photo of Fiona", photo_row)
        self.birthdays = _table(["Name", "Birthday (MM-DD)"],
                                [[b.get("name", ""), b.get("date", "")] for b in cfg["birthdays"]])
        f.addRow("Birthdays", _table_with_buttons(self.birthdays, ["", "01-01"]))
        tabs.addTab(you, "You")

        # ---- Day
        day = QWidget()
        f = QFormLayout(day)
        self.water_on = QCheckBox("every")
        self.water_on.setChecked(cfg["water_on"])
        self.water_every = _spin(cfg["water_every"], 10, 240, " min of screen time")
        f.addRow("Water", self._pair(self.water_on, self.water_every))
        self.stretch_on = QCheckBox("every")
        self.stretch_on.setChecked(cfg["stretch_on"])
        self.stretch_every = _spin(cfg["stretch_every"], 10, 240, " min of screen time")
        f.addRow("Get up", self._pair(self.stretch_on, self.stretch_every))
        hours = cfg["active_hours"] if len(cfg["active_hours"]) == 2 else ["08:00", "22:30"]
        self.active_from = _time_edit(hours[0])
        self.active_to = _time_edit(hours[1])
        f.addRow("Nudges between", self._pair(self.active_from, QLabel("and"), self.active_to))
        self.away = _spin(cfg["away_minutes"], 2, 60, " min")
        f.addRow("You're away after", self.away)
        self.meals = _table(["Time", "Meal", "Days"],
                            [[m.get("time", ""), m.get("name", ""), _days_text(m.get("days"))] for m in cfg["meals"]])
        f.addRow("Food time\n(she yowls)", _table_with_buttons(self.meals, ["12:00", "lunch", "all"]))
        self.daily = _table(["Time", "Days", "Message"],
                            [[d.get("time", ""), _days_text(d.get("days")), d.get("message", "")] for d in cfg["daily"]])
        f.addRow("Daily reminders", _table_with_buttons(self.daily, ["09:00", "weekdays", ""]))
        row, self.summary_on, self.summary_time = _optional_time(cfg["summary_time"], "17:45")
        f.addRow("End of day summary", row)
        row, self.bed_on, self.bedtime = _optional_time(cfg["bedtime"], "23:30")
        f.addRow("Bedtime", row)
        self.focus = _spin(cfg["focus_minutes"], 5, 180, " min")
        self.brk = _spin(cfg["break_minutes"], 1, 60, " min")
        f.addRow("Focus / break", self._pair(self.focus, self.brk))
        days_note = QLabel("Days can be all, weekdays, weekends, or a list like mon,wed,fri.")
        days_note.setWordWrap(True)
        days_note.setStyleSheet("color: gray")
        f.addRow("", days_note)
        tabs.addTab(day, "Day")

        # ---- Calendar and weather
        cal = QWidget()
        f = QFormLayout(cal)
        self.cal_urls = QPlainTextEdit("\n".join(cfg["calendar_urls"]))
        self.cal_urls.setPlaceholderText("One iCal link per line")
        self.cal_urls.setFixedHeight(90)
        f.addRow("Calendars", self.cal_urls)
        hint = QLabel("Google Calendar: Settings, click your calendar, then copy "
                      "\"Secret address in iCal format\". Outlook and iCloud have the same thing "
                      "under publish or share.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray")
        f.addRow("", hint)
        self.warn = _spin(cfg["calendar_warn_minutes"], 1, 60, " min before")
        f.addRow("Warn me", self.warn)
        self.place = QLineEdit(cfg["weather_place"])
        self.place.setPlaceholderText("Town, for the morning weather")
        f.addRow("Weather", self.place)
        tabs.addTab(cal, "Calendar")

        # ---- Talking
        talk = QWidget()
        f = QFormLayout(talk)
        self.api_key = QLineEdit(cfg["api_key"])
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("sk-ant-...")
        f.addRow("Claude API key", self.api_key)
        key_hint = QLabel("From console.anthropic.com. Without one she still understands "
                          "reminders, focus, water and food. The key is stored in her settings file.")
        key_hint.setWordWrap(True)
        key_hint.setStyleSheet("color: gray")
        f.addRow("", key_hint)
        self.model = QLineEdit(cfg["model"])
        f.addRow("Model", self.model)
        self.personality = QPlainTextEdit(cfg["personality"])
        f.addRow("Her character", self.personality)
        reset = QPushButton("Reset character")
        reset.clicked.connect(lambda: self.personality.setPlainText(DEFAULT_PERSONALITY))
        f.addRow("", reset)
        tabs.addTab(talk, "Talking")

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    @staticmethod
    def _pair(*widgets):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            lay.addWidget(x)
        lay.addStretch()
        return w

    def _update_report(self, text):
        try:
            self.update_note.setText(text)
        except RuntimeError:
            pass                        # the dialog was closed before the answer came

    def _pick_photo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a photo of Fiona", "",
                                              "Images (*.png *.jpg *.jpeg *.heic *.webp)")
        if path:
            self.photo.setText(path)

    def _save(self):
        c = self.cfg
        c["name"] = self.name.text().strip()
        c["scale"] = self.scale.value()
        c["sounds"] = self.sounds.isChecked()
        c["volume"] = self.volume.value() / 100
        c["wanders_off"] = self.wanders.isChecked()
        c["memory_photo"] = self.photo.text().strip()
        c["auto_update"] = self.auto_update.isChecked()
        c["birthdays"] = [{"name": n, "date": d} for n, d in _rows(self.birthdays) if d]
        c["water_on"] = self.water_on.isChecked()
        c["water_every"] = self.water_every.value()
        c["stretch_on"] = self.stretch_on.isChecked()
        c["stretch_every"] = self.stretch_every.value()
        c["active_hours"] = [_hhmm(self.active_from), _hhmm(self.active_to)]
        c["away_minutes"] = self.away.value()
        c["meals"] = [{"time": t, "name": n or "food", "days": d or "all"}
                      for t, n, d in _rows(self.meals) if t]
        c["daily"] = [{"time": t, "days": d or "all", "message": m}
                      for t, d, m in _rows(self.daily) if t and m]
        c["summary_time"] = _hhmm(self.summary_time) if self.summary_on.isChecked() else ""
        c["bedtime"] = _hhmm(self.bedtime) if self.bed_on.isChecked() else ""
        c["focus_minutes"] = self.focus.value()
        c["break_minutes"] = self.brk.value()
        c["calendar_urls"] = [u.strip() for u in self.cal_urls.toPlainText().splitlines() if u.strip()]
        c["calendar_warn_minutes"] = self.warn.value()
        c["weather_place"] = self.place.text().strip()
        c["api_key"] = self.api_key.text().strip()
        c["model"] = self.model.text().strip() or "claude-haiku-5-5"
        c["personality"] = self.personality.toPlainText().strip() or DEFAULT_PERSONALITY
        for item in c["meals"] + c["daily"]:
            d = str(item["days"]).strip().lower()
            if d not in ("all", "weekdays", "weekends"):
                item["days"] = [x.strip()[:3] for x in d.replace(" ", ",").split(",") if x.strip()]
        self.autostart_wanted = self.autostart.isChecked()
        self.accept()
