"""Assemble the Redefining the Blueprint podcast from the raw recordings.

Removes every mention of Jack Plummer / Jack Plummer Coaching (Nick from
GolfWithOcaz is now the only guest), trims mic-check chatter and fluffed
takes, and joins everything with short equal-power crossfades so the cuts
are inaudible.

Usage: python podcast_edit.py [src_dir] [out_dir]
"""
import os
import subprocess
import sys

import numpy as np

SR = 48000
SRC = sys.argv[1] if len(sys.argv) > 1 else "podcast_src"
OUT = sys.argv[2] if len(sys.argv) > 2 else "output/podcast"

INTRO = "Podcast intro Final.wav"
START = "Podacst start 1.wav"
OUTRO = "Podcast FF Outro Final.wav"

# (start, end) seconds to KEEP from each file, in order. Each join is
# crossfaded; cut points sit in pauses / low-energy dips found by analysis.
EDL = {
    INTRO: [
        # skip off-mic "wait, what? I'm dead" at the top
        (2.50, 29.70),   # welcome ... joined by Nick from Golf with Ocaz + Nick clip
        # cut: "And Jack from Jack Plummer Coaching" + Jack clip +
        #      "Two individuals carving their own paths ... entrepreneurship"
        (44.36, 48.34),  # we're talking the highs, the lows, the sacrifices, the grind,
        # cut: "building a business around family"
        (50.03, 74.10),  # and what it really takes ... jump straight in + music tail
    ],
    START: [
        # skip "don't talk for now"
        (1.80, 76.94),   # riser, Fletch Media story, Harvey chat ... "So I've got"
        # cut: "two guests at very different stages of their life. First up,"
        (80.42, 93.90),  # someone who's 19 ... Nick, welcome to the show + sting
    ],
    OUTRO: [
        # skip mic check, countdown and false starts
        (18.50, 29.30),  # that brings us to the end ... Nick ... successful brand online.
        # cut: Jack Plummer summary, "both very different journeys" (+ retake),
        #      first "exactly that Harvey"
        (56.66, 67.20),  # Exactly that Harvey ... take that first step.
        # cut: "Neither of them had it figured out ... part of the journey."
        (74.55, 76.70),  # So what did you think? Is the 9-5
        (77.40, 89.69),  # long gone? ... show some love to
        # cut: "both"
        (89.88, 90.12),  # Nick
        # cut: "and Jack" (keeps the 's' so it reads "Nick's socials")
        (90.66, 94.10),  # socials, which should be in the description. Thanks again, Nick.
        # cut: retake "Thanks again Nick and Jack for coming on"
        (98.62, 101.40),  # I've been Fletcher and I've been Harvey
        # cut: fluffed "and this has been read-"
        (103.78, 109.60),  # This has been Redefining the Blueprint ... Peace.
        # skip after-show chatter "I like that lot"
    ],
}

# crossfade length per join (seconds); tight ones for mid-phrase cuts
XF_DEFAULT = 0.08
XF_TIGHT = 0.012
TIGHT_JOINS = {(OUTRO, 4), (OUTRO, 5)}  # joins into "Nick" and into "socials"
XF_MUSIC = 0.15  # intro has a music bed under the voice
GAP_BETWEEN_PARTS = 0.6
TARGET_LUFS = -16.0


def load(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "2", "-ar", str(SR),
         "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def crossfade(a, b, secs):
    n = min(int(secs * SR), len(a), len(b))
    if n <= 0:
        return np.concatenate([a, b])
    t = np.linspace(0, np.pi / 2, n, dtype=np.float32)[:, None]
    mid = a[-n:] * np.cos(t) + b[:n] * np.sin(t)
    return np.concatenate([a[:-n], mid, b[n:]])


def fade(x, fin=0.03, fout=0.03):
    x = x.copy()
    ni, no = int(fin * SR), int(fout * SR)
    if ni:
        x[:ni] *= np.linspace(0, 1, ni, dtype=np.float32)[:, None]
    if no:
        x[-no:] *= np.linspace(1, 0, no, dtype=np.float32)[:, None]
    return x


def build_part(name):
    audio = load(os.path.join(SRC, name))
    out = None
    for i, (s, e) in enumerate(EDL[name]):
        seg = audio[int(s * SR):int(e * SR)]
        if out is None:
            out = seg
            continue
        if (name, i) in TIGHT_JOINS:
            xf = XF_TIGHT
        elif name == INTRO:
            xf = XF_MUSIC
        else:
            xf = XF_DEFAULT
        out = crossfade(out, seg, xf)
    fout = 0.8 if name != START else 0.4
    return fade(out, fin=0.05, fout=fout)


def write_wav(x, path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2",
         "-i", "-", "-c:a", "pcm_s24le", path],
        input=x.astype(np.float32).tobytes(), check=True)


def loudnorm(src, dst, extra=()):
    """Two-pass EBU R128 normalisation to TARGET_LUFS."""
    import json
    flt = f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=11"
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af",
                        flt + ":print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    js = json.loads(p.stderr[p.stderr.rindex("{"):p.stderr.rindex("}") + 1])
    flt2 = (f"{flt}:measured_I={js['input_i']}:measured_TP={js['input_tp']}"
            f":measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}"
            f":offset={js['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", flt2,
                    "-ar", str(SR), *extra, dst], check=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, "_tmp")
    os.makedirs(tmp, exist_ok=True)
    parts = []
    for label, name in [("1_intro", INTRO), ("2_opening", START), ("3_outro", OUTRO)]:
        raw_path = os.path.join(tmp, label + ".wav")
        write_wav(build_part(name), raw_path)
        # level-match each part on its own so the joins don't jump in volume
        norm_path = os.path.join(OUT, label + ".wav")
        loudnorm(raw_path, norm_path, ["-c:a", "pcm_s24le"])
        parts.append(load(norm_path))
        print(f"{label}: {len(parts[-1]) / SR:.1f}s")

    gap = np.zeros((int(GAP_BETWEEN_PARTS * SR), 2), np.float32)
    full = np.concatenate([parts[0], parts[1], gap, parts[2]])
    full_raw = os.path.join(tmp, "full.wav")
    write_wav(full, full_raw)
    loudnorm(full_raw, os.path.join(OUT, "podcast_edit_full.wav"), ["-c:a", "pcm_s24le"])
    loudnorm(full_raw, os.path.join(OUT, "podcast_edit_full.mp3"),
             ["-c:a", "libmp3lame", "-b:a", "192k"])
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)
    print(f"full: {len(full) / SR:.1f}s -> {OUT}")


if __name__ == "__main__":
    main()
