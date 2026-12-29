# Fiona

A desktop pet cat, made in memory of a real cat called Fiona. She lives along the bottom of the screen, wanders about, naps, yowls at meal times and helps with the day: water and get-up nudges, reminders, calendar warnings, a focus timer, bedtime. PySide6, one code base for Windows 11, macOS (Apple Silicon and Intel) and Fedora GNOME (Wayland, run through XWayland).

**Her character matters more than features.** Read "Who she is" below before changing anything she says or does.

## Modules (`fiona/`)

- `boot.py`: environment set-up that must happen before Qt is imported. Tool runs (`--icon`, `--preview`, `--selftest`) get `QT_QPA_PLATFORM=offscreen`. Linux under Wayland is forced to `xcb` (XWayland), because native Wayland won't let an app place its own windows.
- `app.py`: entry point. `main()` holds a `QLockFile` so only one Fiona runs, and `crash_log()` sends hard crashes (`faulthandler`) and uncaught errors to `crash.log` in her settings folder, since the packaged app has no console. `--icon PATH` writes an app icon (`.png`, `.ico`, `.icns`), `--preview [PATH]` draws every sprite to a sheet, and `--selftest` checks what packaging can break (sprites, calendar libraries, purr synthesis, idle detection, a real HTTPS request to api.github.com, the offline parser, the updater). CI runs `--selftest` against each packaged build.
- `sprites.py`: procedural pixel art. Every pose is drawn onto a 48 x 40 grid facing right, feet on row 38, outlined in mid-grey so she reads on light and dark wallpaper, then rendered at `block` device pixels per grid cell and mirrored for facing left. Her markings come from photos: black, white on one side of the muzzle and the chin running into a big bib, a thin white streak beside one eye, white toes, pale yellow-green eyes, long white whiskers (drawn smooth in `cat.py`, not as pixels). Each `Frame` carries the head position and opaque bounding box that petting zones and speech bubbles use. Hats: Christmas (1 to 26 December), party (birthdays).
- `cat.py`: Fiona herself, a frameless, always-on-top, translucent `QWidget`.
  - **Behaviour state machine.** `tick()` runs every 100 ms. States: `sit`, `walk`, `groom`, `sleep`, `blanket`, `stretch`, `yawn`, `meow`, `crouch`, `pounce`, `kick`, `held`, `fall`, `hop`, `away`. `set_state()` picks a duration and `next_state()` picks what comes next (weighted, with forced chains: sleep goes to yawn, then stretch, then sit; crouch goes to pounce).
  - **Displays.** `self.scr` is the display whose floor she's on. `desktop.py` routes her between displays (more below).
  - **Day scheduler.** `second()` runs once every 10 ticks: date rollover, idle and away detection, screen-time counters, focus and break, reminders, calendar warnings, greeting, meals, water and stretch nudges, daily messages, the end-of-day summary, bedtime. `blocked()` (focus, quiet, hidden, you're away) holds nudges. Meals are handled one per second.
  - **Petting.** `zone_at()` maps a point to `ears`, `chin`, `head` or `body` relative to the current frame's head. Clicks pet, stroking is detected from pointer reversals in `hover()`, dragging picks her up, wiggling the pointer near her starts play.
  - **Menu.** Right-click or tray: talk, remind, play, focus, quiet, hide, reminders, settings, about.
  - **Speech.** `say()` uses a bubble and a queue. `chatter=True` lines are droppable, others queue and can wake her.
- `desktop.py`: pure geometry, no Qt. How displays fit together: neighbours, routes, where she steps over and whether that's a walk, a drop or a hop.
- `senses.py`: what she perceives.
  - `IdleWatcher` reads seconds since the last input: `GetLastInputInfo` on Windows, CoreGraphics on macOS, Mutter or KDE over D-Bus on Linux, then `WaylandIdle` (`ext-idle-notify-v1`, which KDE needs on Wayland), then XScreenSaver. It falls back to cursor movement.
  - `Net` wraps `QNetworkAccessManager`; callbacks run on the UI thread. On Windows it switches Qt to Schannel (`use_native_tls()`) before any TLS is used.
  - `Weather` uses Open-Meteo, with no key needed.
  - `Calendar` reads iCal links and expands them with `recurring_ical_events` on a worker thread, handing the results back through a Qt signal.
- `brain.py`: talking. With an API key it calls the Claude Messages API through `Net` with tools (`set_reminder`, `start_focus`, `log_water`, `log_meal`, `quiet`), which come back to `cat.py` as action dicts. Without a key, offline or on an API error, `understand_locally()` parses plain requests: "remind me to call the garage at 3", "focus 45", "I've had lunch", "shh".
- `routine.py`: no Qt. Your routine as she learns it (more below).
- `update.py`: updating from GitHub releases (more below).
- `store.py`: no Qt. `config.json` (`DEFAULT_CONFIG`, `load_config`, `save_config`), `Memory` (`memory.json`: trust, per-day counters kept 60 days, reminders, one-off flags; a daily `memory.backup.json`), start at login (registry Run key, LaunchAgent plist, XDG autostart), and the `IS_WIN`/`IS_MAC`/`IS_LINUX` flags.
- `settings.py`: the settings dialog. It edits a deep copy of the config and hands it back on Save.
- `sound.py`: her purr, synthesised once per volume into a cached WAV and played with what each OS has built in: `winsound`, `afplay`, or `pw-play`/`paplay`/`aplay`. No audio dependency.

Settings and memory live in `%APPDATA%\Fiona`, `~/Library/Application Support/Fiona` or `~/.config/fiona`.

## Running from source

```
python -m venv .venv            # keep it out of the repo, or add it to .gitignore
.venv/bin/pip install -r requirements.txt pytest      # .venv\Scripts\ on Windows
python run_fiona.py
python run_fiona.py --preview sheet.png      # all her sprites on one sheet
python run_fiona.py --selftest
```

## Tests

```
python -m pytest tests -q
```

Headless (`QT_QPA_PLATFORM=offscreen`). `tests/conftest.py` sends config and memory to a temporary folder, and fakes the clock (`time.monotonic`, `datetime.now` and `date.today` in `cat`, `store`, `senses` and `brain`), idle time and the pointer. Nothing sleeps: tests call `tick()` and `second()` themselves. The `live(n)` fixture runs n seconds of her day.

Multi-display tests (`test_displays.py`) each start a process running `tests/screens_runner.py <layout> <scenario>`, because Qt reads the offscreen screen layout only at start-up. Offscreen quirks:

- The screen whose **name sorts first** is primary, hence names like `1-laptop`.
- `availableGeometry()` always equals `geometry()`, so taskbars can't be faked.
- Offscreen treats logical and native pixels as the same (like macOS). Layouts marked `"mapping": "windows"` patch `cat._factor` to reproduce Windows' mapping.
- Qt splits the platform string on `:`, so the config file path must be relative (a drive letter breaks it).

To show a change leaves single-display behaviour exactly as it was, run `python tests/screens_runner.py single single_trace_busy > before.txt` on the old code and the new, and compare. Same seed, same clock: the outputs should be byte-identical.

## Releasing

CI (`.github/workflows/build.yml`) runs when a GitHub **release is published**, not when a tag is pushed. It also runs from **Actions, Build Fiona, Run workflow**, which builds without releasing. For each target (Windows, Mac Apple Silicon, Mac Intel, Linux on Ubuntu 22.04 for an older glibc) it:

1. Installs the requirements and runs the tests.
2. Makes the icons and builds with PyInstaller (`fiona.spec`).
3. Runs `--selftest` on the packaged app.
4. Wraps it in an Inno Setup installer (`packaging/windows/fiona.iss`), a `.dmg` (ad-hoc signed, not notarised) or an AppImage (`packaging/linux/build-appimage.sh`).

The `attach` job then adds them to the release with a `SHA256SUMS` file. The version comes from the tag (`v2.1.0` becomes `2.1.0`) and is stamped into `fiona/__init__.py` in the build. A release tag must be `vX.Y.Z`. Other builds are `dev-<sha>` and never update themselves. Never publish a release unless asked.

The repo is public. Anything committed is published, history included.

Lessons from 2.1.0, which shipped broken:

- **A packaged check must do the real thing.** "TLS is available" passed while every HTTPS request crashed: PyInstaller had bundled the build machine's OpenSSL DLLs. Windows now uses Schannel, `fiona.spec` leaves those DLLs out, and `--selftest` makes a real request.
- **Offscreen is not a real window.** Mac-only code that touches the native window (`mac_tweaks`) only runs when `QGuiApplication.platformName() == "cocoa"`; pyobjc segfaults on an offscreen `winId()`.
- Before telling the user to release, start **Actions, Build Fiona, Run workflow** on the branch and wait for all four builds to go green.

## When she crashes

Look at `crash.log` in her settings folder first. On Windows, Event Viewer's Application log also records `Fiona.exe` faults (Event ID 1000) with the faulting DLL; the start time is in the event, so the seconds she ran point at what she was doing (the first update check is 3 minutes after start-up). Her memory is saved atomically, so a crash loses at most the last few minutes of counters.

## Rules

- **One code path for all three OSes.** Anything platform-specific is guarded (`IS_WIN`, `IS_MAC`, `IS_LINUX`, or `try`) and falls back gracefully. She must still run if pyobjc, D-Bus, XScreenSaver, a tray or a sound player is missing.
- **Never block the UI thread.** Network goes through `Net` (async `QNetworkAccessManager`). Slow work goes on a thread and comes back through a Qt signal, as calendar parsing does. No `time.sleep`, no `requests`, no synchronous subprocess waits.
- **Stay backward compatible with existing `config.json` and `memory.json`.** `load_config()` keeps only known keys and fills the rest from `DEFAULT_CONFIG`, so every new setting needs a default there. `Memory` uses `setdefault` for every field. Never rename or reinterpret an existing key; add a new one.
- **Nothing personal in the repo:** no photos, API keys, calendar links or real config. The photo for the About window is a path in the user's config.
- Prefer a proper library over custom code where one exists, as with `icalendar` and `recurring_ical_events`.
- Comment only the non-obvious.

## More than one display

She roams the whole desktop. The trap: with mixed scaling on Windows (and on X11 when Qt scales), Qt keeps each screen's **top-left corner in native pixels** and divides only its size by the scale factor. So:

- **Logical rectangles don't fit together.** A 125% laptop with a monitor on its right has a gap between them in logical pixels. Two floors that line up on the desk can be 300 logical pixels apart.
- **A window is placed by the scale of the screen under its centre.** At the same logical y, it sits at a different physical height on either side of a seam. This was measured on real hardware.

So `desktop.py` compares displays in native pixels: `native = origin + (logical - origin) * factor`, where `factor` is the device pixel ratio, or 1 on macOS, which uses points throughout. `cat.cross()` switches her to the next display in the same tick that her centre reaches the seam, maps her feet across, and then walks on (the floors meet, within 24 px), drops (the next floor is lower) or hops (it's higher, or there's a gap or a vertical taskbar between them). She is clamped to `self.scr`'s floor, not to whatever `screenAt()` says. Sprites are rebuilt at each display's pixel ratio, keeping her feet in place, so her pixels stay crisp.

On Windows, crossing to a display with a different scale briefly resizes and moves her window (`WM_DPICHANGED`) before Qt restores it. Her model therefore uses `self.win_w`/`self.win_h`, never `self.width()`/`self.height()`.

Wandering off goes past the outer edge of the desktop, not onto the next display. Coming back happens on the display the pointer is on. If her display is unplugged (`screenRemoved`), she moves to the primary.

## Updates

`update.py` asks `api.github.com/repos/mtthwbrd/fiona/releases/latest` once a day (and from **Settings, Check now**), through `Net`.

- **What she offers.** Only a newer `vX.Y.Z` release that has both this computer's file and a `SHA256SUMS` listing it. Older releases without checksums are never offered.
- **When she offers it.** At most once a day, and never while she's blocked (focus, quiet, hidden, you're away). Nothing downloads until you click.
- **Checking the download.** It streams to disk with `Net.download`, hashing as it goes. A wrong hash or size deletes it.
- **Installing:**
  - Windows: the Inno installer runs silently with `/MERGETASKS=!startup`, so it doesn't change her start-at-login setting, and `fiona.iss` starts her again when silent.
  - macOS: a detached script waits for her to quit, swaps `Fiona.app` from the disk image and opens it. If the app isn't writable, the disk image just opens.
  - Linux: she downloads next to the AppImage and renames over it.
- **Where she can't update.** From source (`git pull`), dev builds, and a Linux copy that isn't an AppImage.

## Keeping her across updates

She must be the same cat after every update.

- **Her memory is left alone.** `memory.json` and `config.json` live in the config folder, which no installer touches. `clear_downloads()` only empties `updates/`.
- **Compatible both ways.** `Memory` keeps keys it doesn't know (an older version must not drop what a newer one learned), resets only a field with the wrong type, and records a `schema` number. If a field changes meaning, bump `Memory.SCHEMA` and migrate in `_load`; never reinterpret old data silently.
- **Recovering from damage.** If `memory.json` won't parse, it's moved to `memory.broken-<time>.json` and the daily `memory.backup.json` is used. She mentions she had "a funny turn".
- **She saves before an update.** `cat.update_fetched` saves her memory before quitting for the installer.

## Your routine

`routine.py` notes a few times per day in her existing day records in `memory.json`, so the 60-day trim covers them:

- `first` and `last`: when she first and last saw you active.
- `ate`: when you clicked that you'd eaten each meal.
- `away`: each break of at least `away_minutes`, as `[start, minutes]`, up to 12 a day.

Her day runs from 04:00 to 04:00, so a late night counts with the day before. That day key can differ from the calendar date the counters use, between midnight and 04:00. "Usual" is a median over the last 6 records for the same weekday (at least 3 needed), falling back to the last 10 weekdays or weekend days (at least 4). Today never counts.

What she does with it (`cat.py`):

- The morning greeting notices if you're 75 minutes or more earlier or later than usual.
- After 21:00, an hour past your usual finish, she says once that you're not normally up this late.
- If you usually eat a meal 30 minutes or more after its time, her first yowl sometimes admits it. She still yowls on time.
- During a regular break, she wakes up in the last 5 minutes before you usually get back (`wait_for_you`), and sometimes says so when you return.

Without learned data none of this draws a random number, so the single-display trace stays byte-identical. **Settings, What she's learned, Forget my routine** clears it all (`cat.forget_routine`).

## Who she is

Loud at food time, and gets louder until you click to say you've eaten. Loving, but very much her own cat: she takes herself off for a nap somewhere else in the day and turns up at food time. She comes and sleeps near people she trusts, and how much she trusts you grows slowly with time and petting. Bunny kicks when she catches the pointer. Meow-yawns. Purrs when content, and when asleep (stroking her in her sleep gets a sleepy purr without waking her). Loves a scratch behind the ears or under the chin above anything else. Sleeps under blankets more in the cold months.

Her lines are short and dry. British English spelling and phrasing ("You've been sat there ages"). Warm, never gushing. A cat noise now and then (mrrp, prrp, mrow). **No em dashes, no emojis**, no lists or markdown. She never says she's an AI. The Claude system prompt in `brain.py` says the same; keep them in step.
