"""Assemble the Redefining the Blueprint podcast from the raw recordings.

Parts: corrected intro -> opening -> Nick interview -> outro.
Removes every mention of Jack Plummer / Jack Plummer Coaching (Nick from
GolfWithOcaz is now the only guest), trims mic-check chatter and fluffed
takes, and joins everything with short equal-power crossfades so the cuts
are inaudible. Long pauses are tightened and original synthesized sound
effects (podcast_sfx.py) are layered in.

Usage: python podcast_edit.py [src_dir] [out_dir]
"""
import os
import subprocess
import sys

import numpy as np

from podcast_sfx import EFFECTS

SR = 48000
SRC = sys.argv[1] if len(sys.argv) > 1 else "podcast_src_v2"
OUT = sys.argv[2] if len(sys.argv) > 2 else "output/podcast"

INTRO = "Redefining the Blue print Intro Final.wav"
START = "Podacst start 1.wav"
INTERVIEW = "Nick Ocaz.Final(Interview).wav"
OUTRO = "Podcast FF Outro Final.wav"

# (start, end) seconds to KEEP from each file, in order. Each join is
# crossfaded; cut points sit in pauses / low-energy dips found by analysis.
EDL = {
    INTRO: [
        # corrected intro is already edited and mastered (no Jack); use it whole
        (0.00, 46.05),
    ],
    START: [
        # skip "don't talk for now"
        (7.20, 76.94),   # tail of riser, Fletch Media story, Harvey chat ... "So I've got"
        # cut: "two guests at very different stages of their life. First up,"
        (80.42, 90.10),  # someone who's 19 ... Nick, welcome to the show + short sting
    ],
    INTERVIEW: [
        (0.00, 207.13),  # full Nick Ocaz interview (no Jack mentions)
    ],
    OUTRO: [
        # skip mic check, countdown and false starts
        (18.50, 29.30),  # that brings us to the end ... Nick ... successful brand online.
        # cut: Jack Plummer summary, "both very different journeys" (+ retake),
        #      first "exactly that Harvey"
        (56.66, 67.20),  # Exactly that Harvey ... take that first step.
        # cut: "Neither of them had it figured out ... part of the journey."
        (74.55, 76.70),  # So what did you think? Is the 9-5
        (77.40, 81.40),  # long gone? Let us know in the comments below.
        (82.55, 89.69),  # If you enjoyed ... show some love to
        # cut: "both"
        (89.88, 90.12),  # Nick
        # cut: "and Jack" (keeps the 's' so it reads "Nick's socials")
        (90.66, 92.55),  # socials, which should be in the description.
        (92.80, 94.10),  # Thanks again, Nick.
        # cut: retake "Thanks again Nick and Jack for coming on"
        (98.62, 101.40),  # I've been Fletcher and I've been Harvey
        # cut: fluffed "and this has been read-"
        (103.78, 109.60),  # This has been Redefining the Blueprint ... Peace.
        # skip after-show chatter "I like that lot"
    ],
}

# --- pause tightening ------------------------------------------------------
# Inside these source ranges, any pause longer than MAX_PAUSE is shortened to
# KEEP_PAUSE. The intro (music bed, scripted VO), the opening riser and the
# sting after "welcome to the show" are left untouched.
PAUSE_RANGES = {START: [(9.6, 85.3)], INTERVIEW: [(0.3, 206.9)],
                OUTRO: [(18.4, 109.0)]}
MAX_PAUSE = 0.50
KEEP_PAUSE = 0.30
SILENCE_MARGIN_DB = 9.0  # above the file's noise floor
XF_PAUSE = 0.04

# --- sound effects ---------------------------------------------------------
# (file, source time in seconds, effect, gain dB, alignment)
#   alignment: "start" = effect starts at time, "end" = effect ends there,
#   "center" = effect is centred on it. Times are in the ORIGINAL recordings
#   and are mapped through every cut automatically.
SFX = [
    # (the corrected intro already has its own hits/whoosh, so none added)
    (START, 17.45, "cash", -15, "start"),   # "...and paid me for it"
    (START, 32.30, "ticks", -19, "start"),  # "editing till 2am"
    (START, 41.22, "horn", -19, "start"),   # "you even missed my birthday"
    (INTERVIEW, 16.04, "whoosh_down", -17, "end"),  # "let's go right back to the beginning"
    (INTERVIEW, 98.12, "cash", -16, "start"),  # "...how much money they're getting"
    (INTERVIEW, 123.90, "tape_stop", -15, "start"),  # "Not a single one replied."
    (OUTRO, 81.15, "pop", -14, "start"),    # "let us know in the comments below"
    (OUTRO, 85.52, "pop", -18, "start"),    # "give us a follow"
    (OUTRO, 108.42, "boom", -11, "start"),  # "Peace."
]
JUNCTION_SFX_DB = -14  # whooshes across the part joins

# crossfade length per join (seconds); tight ones for mid-phrase cuts
XF_DEFAULT = 0.08
XF_TIGHT = 0.012
TIGHT_JOINS = {(OUTRO, 5), (OUTRO, 6)}  # joins into "Nick" and into "socials"
XF_MUSIC = 0.15  # intro has a music bed under the voice
GAP_BETWEEN_PARTS = 0.6
INTRO_OPENING_OVERLAP = 0.7  # intro music tail overlaps the opening riser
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


def find_pauses(audio, name):
    """Return [(s, e)] source-second spans to REMOVE from long pauses."""
    if name not in PAUSE_RANGES:
        return []
    mono = audio.mean(axis=1)
    hop = int(0.02 * SR)
    rms = np.sqrt(np.convolve(mono ** 2, np.ones(hop) / hop, "same")[::hop])
    db = 20 * np.log10(rms + 1e-9)
    # quiet only if the whole surrounding 100 ms is quiet
    db_s = np.array([db[max(0, i - 2):i + 3].max() for i in range(len(db))])
    cuts = []
    for a, b in PAUSE_RANGES[name]:
        ia, ib = int(a / 0.02), int(b / 0.02)
        floor = np.percentile(db[ia:ib], 10)
        quiet = db_s[ia:ib] < floor + SILENCE_MARGIN_DB
        i = 0
        while i < len(quiet):
            if quiet[i]:
                j = i
                while j < len(quiet) and quiet[j]:
                    j += 1
                ps, pe = (ia + i) * 0.02, (ia + j) * 0.02
                if pe - ps > MAX_PAUSE:
                    pad = KEEP_PAUSE / 2
                    cuts.append((ps + pad, pe - pad))
                i = j
            else:
                i += 1
    return cuts


def subtract(segs, cuts):
    out = []
    for s, e in segs:
        pieces = [(s, e, False)]
        for cs, ce in cuts:
            nxt = []
            for ps, pe, _ in pieces:
                if ce <= ps or cs >= pe:
                    nxt.append((ps, pe, _))
                else:
                    if cs > ps:
                        nxt.append((ps, cs, _))
                    if ce < pe:
                        nxt.append((ce, pe, True))
            pieces = nxt
        out.extend(pieces)
    return out


def build_part(name):
    """Returns (audio, chunks) where chunks = [(src_s, src_e, out_s)]."""
    audio = load(os.path.join(SRC, name))
    pauses = find_pauses(audio, name)
    pieces = subtract(EDL[name], pauses)
    saved = sum(e - s for s, e in pauses)
    print(f"  {name}: tightened {len(pauses)} pauses, saved {saved:.1f}s")

    # index of the EDL segment each piece came from, to pick crossfades
    def edl_index(t):
        for i, (s, e) in enumerate(EDL[name]):
            if s <= t < e:
                return i
        return -1

    out, chunks = None, []
    for k, (s, e, after_pause) in enumerate(pieces):
        seg = audio[int(s * SR):int(e * SR)]
        if out is None:
            out = seg
            chunks.append((s, e, 0.0))
            continue
        if after_pause:
            xf = XF_PAUSE
        elif (name, edl_index(s)) in TIGHT_JOINS:
            xf = XF_TIGHT
        elif name == INTRO:
            xf = XF_MUSIC
        else:
            xf = XF_DEFAULT
        n = min(int(xf * SR), len(out), len(seg))
        chunks.append((s, e, (len(out) - n) / SR))
        out = crossfade(out, seg, xf)
    fin = {START: 0.3, INTERVIEW: 0.02}.get(name, 0.05)
    fout = {INTRO: 0.3, START: 0.6, INTERVIEW: 0.25}.get(name, 0.8)
    out = fade(out, fin=fin, fout=fout)

    for f, t, fx, gain, align in SFX:
        if f == name:
            mix_sfx(out, map_time(chunks, t), fx, gain, align)
    return out


def map_time(chunks, t):
    for s, e, o in chunks:
        if s <= t < e:
            return o + (t - s)
    for s, e, o in chunks:  # time was cut out: snap to next kept audio
        if s >= t:
            return o
    return chunks[-1][2] + chunks[-1][1] - chunks[-1][0]


def mix_sfx(buf, t, fx, gain_db, align):
    x = EFFECTS[fx]() * (10 ** (gain_db / 20))
    n = len(x)
    start = int(t * SR) - {"start": 0, "end": n, "center": n // 2}[align]
    a, b = max(0, start), min(len(buf), start + n)
    if b > a:
        buf[a:b] += x[a - start:b - start]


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
    for label, name in [("1_intro", INTRO), ("2_opening", START),
                        ("3_interview", INTERVIEW), ("4_outro", OUTRO)]:
        raw_path = os.path.join(tmp, label + ".wav")
        write_wav(build_part(name), raw_path)
        # level-match each part on its own so the joins don't jump in volume
        norm_path = os.path.join(OUT, label + ".wav")
        loudnorm(raw_path, norm_path, ["-c:a", "pcm_s24le"])
        parts.append(load(norm_path))
        print(f"{label}: {len(parts[-1]) / SR:.1f}s")

    gap = np.zeros((int(GAP_BETWEEN_PARTS * SR), 2), np.float32)
    ov = int(INTRO_OPENING_OVERLAP * SR)
    head = np.concatenate([parts[0], np.zeros((len(parts[1]) - ov, 2), np.float32)])
    head[len(parts[0]) - ov:] += parts[1]
    full = np.concatenate([head, gap, parts[2], gap, parts[3]])
    # whooshes bridging opening -> interview and interview -> outro
    j1 = len(head) + len(gap) / 2
    j2 = len(head) + len(gap) + len(parts[2]) + len(gap) / 2
    for j in (j1, j2):
        mix_sfx(full, j / SR, "whoosh", JUNCTION_SFX_DB, "center")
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
