# Roadmap

Ideas and proposals for Fiona. Nothing here is promised; it's a place to put things so they aren't lost. Add to it freely. When something is built, move it to **Done**, with the version.

How to judge an idea: does it make her feel more like a cat living on the desktop? Her character matters more than features. Every idea has to work on Windows, macOS and Fedora, never block her, and leave existing `config.json` and `memory.json` files working.

## Direction: she grows

She should be the same cat after every update, and become more herself over time: more curious, more aware of your habits, with a longer memory. Proposals:

- **She learns your routine.** *First part built: start, finish, meals and breaks per weekday (see CLAUDE.md, "Your routine"). Still to do: walking to the screen edge to wait, rather than just waking up.* Keep running averages per weekday of when you first appear, take lunch, step away and stop for the day, from the idle and active data she already collects. Use them as a cat would. She waits by the edge of the screen around the time you usually get back. She starts hinting at lunch a little before her yowling starts, if you usually eat late. She mentions it when you're up much later than usual. Summaries only, no raw logs, kept in `memory.json` with the 60-day trim.
- **Curiosity that grows with familiarity.** A slowly rising "settled" level, separate from trust. Early on she's wary of the pointer and of new things. Later she investigates more: following the pointer across displays, sitting on the edge of the window you're using, batting at a new notification.
- **Noticing change.** A new display plugged in, a different wallpaper brightness, the first day back after a week away ("You were gone five days. I counted."), a birthday coming up, a calendar much busier than usual.
- **Memories she brings up.** One-off moments she remembers and mentions now and then: the first time you scratched her chin, a run of late nights, a record focus day. Short, dry, occasional.
- **Conversations that remember.** With a Claude key, a small, summarised memory of past conversations (her notes, not transcripts), so she can follow up: "Did the garage ring back?"
- **Her own moods.** A day-to-day mood, nudged by weather, how much attention she's had and the time of year, that changes how often she naps, plays and wanders.

Ground rules for all of this: everything she learns stays on your computer, in her memory file. It's trimmed so it can't grow for ever. It survives updates (see "Keeping her across updates" in CLAUDE.md). It can be reset from Settings.

## Proposed

- **Sounds:** a soft chirp when she sees you come back, and a meow-yawn sound, off by default like the purr.
- **Weather she can feel:** the radiator in winter, stretched out on hot days.
- **Notifications:** she glances at them, or tells you when one has been waiting a while.
- **Multi-display:** prefer the display with the active window, not just the pointer.
- **More poses:** loaf, kneading, tail up, sitting in a box.
- **Settings:** reset her memory, export and import her memory (moving to a new computer), choose which display is home.
- **Signing:** code-sign the Windows installer and notarise the Mac app, so SmartScreen and Gatekeeper stop warning.
- **Updates:** a way to go back to the previous version; signed update metadata (for example with `tufup`) if more people start using her.
- **Linux on ARM:** an aarch64 AppImage.

## Done

- 2.1.0 (unreleased): roams across every display; tests and CI test runs; updates herself from GitHub releases; keeps a backup of her memory.
- 2.0.0: Fiona 2.0.
