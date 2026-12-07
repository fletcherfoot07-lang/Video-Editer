#!/usr/bin/env python3
"""Cut the dialogue from the EDL into one speech track (48 kHz mono wav)."""
import subprocess, sys, wave
import numpy as np
from edl import EDL, END_HOLD

SR = 48000


def main(footage, out):
    parts = []
    for clip, a, b in EDL:
        raw = subprocess.check_output([
            "ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
            "-i", f"{footage}/{clip}.MP4", "-vn", "-ac", "1", "-ar", str(SR),
            "-f", "s16le", "-"])
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        x = x[: int(round((b - a) * SR))]
        f = int(0.012 * SR)                          # short fades = no clicks
        x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
        parts.append(x)
    x = np.concatenate(parts + [np.zeros(int(END_HOLD * SR), np.float32)])
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    print(f"{len(x) / SR:.2f}s -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
