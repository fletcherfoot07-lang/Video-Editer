#!/usr/bin/env python3
"""Clean up and tighten a spoken-word recording so it plays seamlessly.

Pipeline:
  1. Repair: high-pass (rumble), low-pass (ultrasonic whine), FFT denoise,
     light de-click.
  2. Tighten: find pauses longer than --max-pause and shorten them to
     --target-pause, joining with short equal-power crossfades inside the
     room tone so the edits are inaudible. Silent head/tail is trimmed.
  3. Polish: voice EQ, de-ess, gentle compression, then two-pass loudness
     normalisation to --lufs with a true-peak ceiling.

Usage:
  python3 clean_voice.py input.wav -o output/voice_clean.wav [--mp3]
"""
import argparse, json, subprocess, sys
import numpy as np

SR = 48000


def ff_read(path, af=None):
    cmd = ["ffmpeg", "-v", "error", "-i", path]
    if af:
        cmd += ["-af", af]
    cmd += ["-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def ff_write(x, path, af=None, extra=()):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]
    if af:
        cmd += ["-af", af]
    cmd += list(extra) + [path]
    subprocess.run(cmd, input=x.astype(np.float32).tobytes(), check=True)


def frame_db(x, hop):
    m = x.mean(1)
    n = len(m) // hop
    f = m[: n * hop].reshape(n, hop)
    return 10 * np.log10((f ** 2).mean(1) + 1e-12)


def find_pauses(x, thresh_db, min_len, hop):
    """Return (start, end) sample ranges where the signal stays below thresh."""
    db = frame_db(x, hop)
    # smooth over 3 frames so single quiet frames inside words don't count
    db = np.convolve(db, np.ones(3) / 3, mode="same")
    quiet = db < thresh_db
    out, start = [], None
    for i, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = i
        elif not q and start is not None:
            if (i - start) * hop >= min_len * SR:
                out.append((start * hop, i * hop))
            start = None
    return out


def tighten(x, pauses, target, keep_edge, fade):
    """Cut the middle of each long pause, leaving `target` seconds total."""
    fl = int(fade * SR)
    t = np.linspace(0, np.pi / 2, fl)
    fo, fi = np.cos(t)[:, None], np.sin(t)[:, None]
    pieces, cursor, removed = [], 0, 0
    for s, e in pauses:
        length = e - s
        keep = int(target * SR)
        if length <= keep + fl:
            continue
        head = min(int(keep_edge * SR), keep // 2)
        cut_a = s + head                 # end of kept part after speech
        cut_b = e - (keep - head) - fl   # start of kept part before speech
        if cut_b <= cut_a:
            continue
        pieces.append(x[cursor:cut_a])
        cursor = cut_b
        removed += cut_b - cut_a
    pieces.append(x[cursor:])
    # join with equal-power crossfades
    out = pieces[0]
    for p in pieces[1:]:
        if len(out) < fl or len(p) < fl:
            out = np.concatenate([out, p])
            continue
        xf = out[-fl:] * fo + p[:fl] * fi
        out = np.concatenate([out[:-fl], xf, p[fl:]])
    return out, removed / SR


def trim_ends(x, thresh_db, hop, pad):
    db = frame_db(x, hop)
    idx = np.where(db > thresh_db)[0]
    if not len(idx):
        return x
    a = max(0, idx[0] * hop - int(pad * SR))
    b = min(len(x), (idx[-1] + 1) * hop + int(pad * SR))
    y = x[a:b].copy()
    f = int(0.05 * SR)
    ramp = np.linspace(0, 1, f)[:, None]
    y[:f] *= ramp
    y[-f:] *= ramp[::-1]
    return y


def loudnorm_af(x, lufs, tp, tmp):
    ff_write(x, tmp)
    meas = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", tmp, "-af",
         f"loudnorm=I={lufs}:TP={tp}:LRA=7:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    j = json.loads(meas[meas.rindex("{"): meas.rindex("}") + 1])
    return (f"loudnorm=I={lufs}:TP={tp}:LRA=7:measured_I={j['input_i']}:"
            f"measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
            f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:"
            "linear=true")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output", default="output/voice_clean.wav")
    ap.add_argument("--max-pause", type=float, default=0.55, help="pauses longer than this get shortened (s)")
    ap.add_argument("--target-pause", type=float, default=0.42, help="length to shorten long pauses to (s)")
    ap.add_argument("--silence-db", type=float, default=None, help="pause threshold in dBFS (default: auto from noise floor)")
    ap.add_argument("--denoise", type=float, default=14, help="noise reduction amount in dB")
    ap.add_argument("--lufs", type=float, default=-16, help="target integrated loudness")
    ap.add_argument("--mp3", action="store_true", help="also write a 320k MP3 next to the WAV")
    a = ap.parse_args()

    repair = ",".join([
        "highpass=f=75:poles=2",
        "lowpass=f=16000",
        f"afftdn=nr={a.denoise}:nf=-52:tn=1",
        "adeclick=w=55:o=75",
    ])
    print("1/3 repairing (filter + denoise)...", file=sys.stderr)
    x = ff_read(a.input, repair)
    dur_in = len(x) / SR

    hop = SR // 100
    db = frame_db(x, hop)
    floor = np.percentile(db[db > -100], 5)  # ignore digital silence
    thresh = a.silence_db if a.silence_db is not None else floor + 18
    print(f"   noise floor {floor:.1f} dBFS, pause threshold {thresh:.1f} dBFS", file=sys.stderr)

    print("2/3 tightening pauses...", file=sys.stderr)
    x = trim_ends(x, thresh, hop, pad=0.25)
    pauses = find_pauses(x, thresh, a.max_pause, hop)
    x, removed = tighten(x, pauses, a.target_pause, keep_edge=0.2, fade=0.025)
    print(f"   shortened {len(pauses)} pauses, removed {removed:.1f}s", file=sys.stderr)

    print("3/3 polishing (EQ, de-ess, compression, loudness)...", file=sys.stderr)
    polish = ",".join([
        "equalizer=f=180:t=q:w=1.0:g=-1.5",    # reduce boxiness
        "equalizer=f=3200:t=q:w=1.2:g=2.0",    # presence / clarity
        "highshelf=f=9000:g=1.5",              # air
        "deesser=i=0.35:m=0.5:f=0.5:s=o",
        "acompressor=threshold=-22dB:ratio=3:attack=8:release=120:makeup=4:knee=4",
    ])
    tmp = a.output + ".tmp.wav"
    ff_write(x, tmp, polish, extra=["-c:a", "pcm_f32le"])
    x = ff_read(tmp)
    ln = loudnorm_af(x, a.lufs, -1.5, tmp)
    ff_write(x, a.output, ln + f",aresample={SR}", extra=["-c:a", "pcm_s24le"])
    subprocess.run(["rm", "-f", tmp])
    if a.mp3:
        mp3 = a.output.rsplit(".", 1)[0] + ".mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.output, "-c:a", "libmp3lame", "-b:a", "320k", mp3], check=True)
        print(f"   wrote {mp3}", file=sys.stderr)
    dur_out = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.output],
                                   capture_output=True, text=True).stdout)
    print(f"done: {a.output}  {dur_in:.1f}s -> {dur_out:.1f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
