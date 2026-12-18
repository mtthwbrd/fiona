"""Her purr, synthesised once and cached as a WAV. Played with whatever the
platform has built in, so there's no audio dependency."""

import math
import random
import shutil
import struct
import subprocess
import wave

from .store import IS_LINUX, IS_MAC, IS_WIN, config_dir

RATE = 22050


def _make_purr(path, volume, seconds=3.2):
    """A purr is a ~25 Hz train of soft pulses, louder on the out-breath."""
    rnd = random.Random(7)
    n = int(seconds * RATE)
    lp1 = lp2 = 0.0
    samples = []
    for i in range(n):
        t = i / RATE
        phase = (t * 25.0) % 1.0
        pulse = math.exp(-phase * 6.0)
        breath_phase = (t % 1.6) / 1.6
        breath = 1.0 if breath_phase < 0.55 else 0.6              # out-breath, in-breath
        breath *= 0.5 - 0.5 * math.cos(2 * math.pi * min(1, breath_phase / 0.55 if breath_phase < 0.55
                                                          else (breath_phase - 0.55) / 0.45))
        noise = rnd.uniform(-1, 1)
        lp1 += 0.10 * (noise - lp1)                                # two one-pole low-passes
        lp2 += 0.10 * (lp1 - lp2)
        thump = math.sin(2 * math.pi * 25.0 * t) * 0.35
        samples.append((lp2 * 3.0 + thump) * pulse * (0.35 + 0.65 * breath))
    fade = int(0.25 * RATE)
    for i in range(fade):
        samples[i] *= i / fade
        samples[-1 - i] *= i / fade
    peak = max(abs(s) for s in samples) or 1.0
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        amp = 26000 * max(0.0, min(1.0, volume))
        w.writeframes(b"".join(struct.pack("<h", int(s / peak * amp)) for s in samples))


class Sound:
    def __init__(self):
        self.enabled = True
        self.volume = 0.5
        self._proc = None
        self._player = None
        if IS_LINUX:
            self._player = next((p for p in ("pw-play", "paplay", "aplay") if shutil.which(p)), None)

    def purr(self):
        if not self.enabled or self.volume <= 0:
            return
        if self._proc and self._proc.poll() is None:
            return                                   # still purring
        v = round(max(0.05, min(1.0, self.volume)), 2)
        path = config_dir() / f"purr-{int(v * 100)}.wav"      # volume baked in, same on every OS
        try:
            if not path.exists():
                _make_purr(path, v)
            if IS_WIN:
                import winsound
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC
                                   | winsound.SND_NODEFAULT)
            elif IS_MAC:
                self._proc = subprocess.Popen(["afplay", str(path)])
            elif self._player:
                args = [self._player, "-q", str(path)] if self._player == "aplay" else [self._player, str(path)]
                self._proc = subprocess.Popen(args, stderr=subprocess.DEVNULL)
        except Exception as e:
            print("purr failed:", e)
