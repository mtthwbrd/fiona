# Fiona

A small black-and-white cat who lives along the bottom of your screen and helps you through the day. In loving memory of Fiona.

She wanders about, grooms, naps (on the open floor or under a blanket), and is very much her own cat: some days she takes herself off for a sleep somewhere else and turns up again at food time.

## What she does

**Notices you.** She knows when you step away and welcomes you back. Water and get-up nudges count your screen time, not clock time, so a lunch break resets them. She watches your cursor, and the more she trusts you, the more often she comes over to sleep near it.

**Food time.** At breakfast, lunch and dinner she yowls, and she gets louder until you click to say you've eaten.

**Your day.** She warns you before calendar events (any iCal link, such as Google's secret address), gives the weather with the morning greeting, and runs a focus timer she sleeps through. She also gives an end-of-day summary and nudges you towards bed.

**Talk to her.** Double-click her or use her menu. Without a key she understands plain requests like "remind me to call the garage at 3", "focus 45" or "I've had lunch". With a Claude API key she holds a proper conversation in character, and she knows your calendar, your reminders and how your day's going.

**Petting.** Click her to pet her, or stroke her by moving the pointer back and forth over her. Scratches behind the ears or under the chin go down best. She purrs, including in her sleep.

**Play.** Wiggle the pointer near her and she'll crouch, wiggle, pounce, and flop over to bunny kick. Drag her to pick her up.

She wears a Christmas hat in December and a party hat on birthdays.

## Installing

Download the file for your computer from [Releases](../../releases).

| | |
|---|---|
| **Windows** | `Fiona-Setup-x.y.z.exe`. SmartScreen may say it doesn't recognise the app: click *More info*, then *Run anyway*. |
| **Mac (M1 and later)** | `Fiona-x.y.z-mac-apple-silicon.dmg` |
| **Mac (Intel)** | `Fiona-x.y.z-mac-intel.dmg` |
| **Linux** | `Fiona-x.y.z-x86_64.AppImage`. Make it executable, then run it. |

On a Mac, open the disk image and drag Fiona into Applications. The first time you open her, macOS will say it can't check her for malicious software, because she isn't notarised by Apple. Open **System Settings, Privacy & Security**, scroll down and click **Open Anyway**. You only need to do this once.

On Fedora, she runs through XWayland, because Wayland doesn't let apps place their own windows.

## Settings

Right-click her and choose **Settings**. Everything is there: your name, her size, purring, nudges, meal times, daily reminders, bedtime, calendars, weather, birthdays, a photo for the About window, and the Claude key.

Settings and her memory live in:

- Windows: `%APPDATA%\Fiona`
- macOS: `~/Library/Application Support/Fiona`
- Linux: `~/.config/fiona`

The API key and calendar links are stored there in plain text. Treat that folder as private.

## Running from source

```
pip install -r requirements.txt
python run_fiona.py
```

`python run_fiona.py --preview sheet.png` draws all her sprites. `--selftest` checks the packaged app.

## Building

Publish a release on GitHub (**Releases, Draft a new release**, with a new tag such as `v2.0.0`). GitHub Actions then builds the Windows installer, both Mac disk images and the AppImage, self-tests each one, and attaches them to that release. **Actions, Build Fiona, Run workflow** builds without releasing.
