#!/usr/bin/env python3
"""
Finish an already-edited, music-synced video without moving any cut off the beat:

  * every hard cut (after the intro) becomes a smooth transition, centred on the
    original cut, so the total length and the music stay exactly in sync
    (each shot is held for half a transition at the join)
  * an animated logo (PNG frame sequence with alpha, see branding/) plays over a
    blurred, dimmed opening and closing

  python3 promo_finish.py source.mp4 -o out.mp4 \
      --intro-frames branding/intro --outro-frames branding/outro
"""
import argparse, json, os, subprocess, tempfile

PATTERN = [("fade", .5), ("smoothleft", .4), ("fade", .5), ("fade", .5),
           ("smoothup", .4), ("fade", .5), ("smoothright", .4), ("fade", .5)]


def probe(path):
    j = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,r_frame_rate",
         "-of", "json", path]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    n, d = v["r_frame_rate"].split("/")
    return float(j["format"]["duration"]), f"{n}/{d}"


def detect_cuts(path, thr):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf",
                          f"scale=480:-2,select='gt(scene,{thr})',metadata=print:file=-",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stdout
    return [float(l.split("pts_time:")[1].split()[0]) for l in out.splitlines() if "pts_time:" in l]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--intro-frames"); p.add_argument("--outro-frames")
    p.add_argument("--intro-len", type=float, default=3.4, help="blur layer length at the start")
    p.add_argument("--outro-at", type=float, help="when the closing blur starts (default: 5.6s before the end)")
    p.add_argument("--outro-logo-delay", type=float, default=0.6)
    p.add_argument("--outro-hold-end", type=float, default=0.6, help="logo fades out this long before the end")
    p.add_argument("--scene", type=float, default=0.2)
    p.add_argument("--min-shot", type=float, default=1.0)
    p.add_argument("--size", default="1920:1080")
    p.add_argument("--crf", default="17")
    p.add_argument("--joined", help="skip the transition stage and reuse this joined video")
    a = p.parse_args()

    dur, fps = probe(a.src)
    if a.joined:
        return finish(a, dur, fps, a.joined)
    cuts = [c for c in detect_cuts(a.src, a.scene) if a.intro_len + 0.5 < c < dur - 1]
    bounds = [0.0]
    for c in cuts:
        if c - bounds[-1] >= a.min_shot:
            bounds.append(c)
    bounds.append(dur)
    n = len(bounds) - 1
    trans = [PATTERN[i % len(PATTERN)] for i in range(n - 1)]
    print(f"{n} segments, {n-1} transitions")

    W, H = a.size.split(":")
    num, den = map(int, fps.split("/")); rate = num / den
    tmp = tempfile.mkdtemp(prefix="promo_")
    vf = f"scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p"
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "10", "-pix_fmt", "yuv420p",
           "-r", fps, "-an"]
    fr = lambda t: int(round(t * rate))
    total = fr(dur)
    cutf = [fr(b) for b in bounds[1:-1]]
    half = [int(round(d * rate / 2)) for _, d in trans]
    pieces = []

    def grab(f0, nframes, extra, out):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{f0/rate:.6f}", "-i", a.src,
                        "-vf", vf + extra, "-frames:v", str(nframes)] + enc + [out], check=True)

    prev = 0
    for j, c in enumerate(cutf):
        h = half[j]
        body = os.path.join(tmp, f"b{j:03d}.mp4"); grab(prev, c - h - prev, "", body); pieces.append(body)
        kind = trans[j][0]
        A = os.path.join(tmp, f"tA{j:03d}.mp4"); grab(c - h, 2 * h, f",trim=end_frame={h},tpad=stop_mode=clone:stop={h}", A)
        B = os.path.join(tmp, f"tB{j:03d}.mp4"); grab(c, 2 * h, f",trim=end_frame={h},setpts=PTS-STARTPTS,tpad=start_mode=clone:start={h}", B)
        T = os.path.join(tmp, f"t{j:03d}.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", A, "-i", B, "-filter_complex",
                        f"[0:v][1:v]xfade=transition={kind}:duration={2*h/rate:.6f}:offset=0",
                        "-frames:v", str(2 * h)] + enc + [T], check=True)
        pieces.append(T)
        prev = c + h
        print(f"  transition {j+1}/{len(cutf)} ({kind})", flush=True)
    last = os.path.join(tmp, "b_last.mp4"); grab(prev, total - prev, "", last); pieces.append(last)
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in pieces))
    joined = os.path.join(tmp, "joined.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", joined], check=True)
    jd, _ = probe(joined)
    print(f"joined {jd:.3f}s vs source {dur:.3f}s")
    if abs(jd - dur) > 0.1:
        raise SystemExit("joined length drifted from the source; aborting")

    finish(a, dur, fps, joined)


def finish(a, dur, fps, joined):
    """Blur layers + logo overlays + original audio, on top of the joined video."""
    outro_at = a.outro_at if a.outro_at is not None else dur - 5.6
    # separate reads of the same file for the blur layers (a split would buffer
    # the whole timeline in memory while waiting for the outro)
    cmd = ["ffmpeg", "-v", "error", "-stats", "-y", "-i", joined,
           "-t", f"{a.intro_len}", "-i", joined,
           "-ss", f"{outro_at:.3f}", "-i", joined]
    f = ["[0:v]setpts=PTS-STARTPTS[base]", "[1:v]setpts=PTS-STARTPTS[bi]",
         f"[2:v]setpts=PTS-STARTPTS[bo]"]
    k = 3
    # dimmed blur layers
    f.append(f"[bi]gblur=sigma=28,eq=brightness=-0.16:saturation=0.75,"
             f"format=yuva420p,fade=out:st={a.intro_len-0.8}:d=0.8:alpha=1[blin]")
    f.append(f"[bo]gblur=sigma=28,eq=brightness=-0.22:saturation=0.75,"
             f"format=yuva420p,fade=in:st=0:d=0.9:alpha=1,setpts=PTS+{outro_at:.3f}/TB[blout]")
    f.append("[base][blin]overlay=eof_action=pass:format=auto[v1]")
    f.append("[v1][blout]overlay=eof_action=pass:format=auto[v2]")
    last = "v2"
    if a.intro_frames:
        cmd += ["-framerate", fps, "-i", f"{a.intro_frames}/f%04d.png"]
        f.append(f"[{k}:v]format=rgba[li]"); k += 1
        f.append(f"[{last}][li]overlay=eof_action=pass:format=auto[v3]"); last = "v3"
    if a.outro_frames:
        cmd += ["-framerate", fps, "-i", f"{a.outro_frames}/f%04d.png"]
        st = outro_at + a.outro_logo_delay
        fade_st = dur - st - a.outro_hold_end - 0.6
        f.append(f"[{k}:v]format=rgba,tpad=stop_mode=clone:stop_duration=30,trim=0:{dur-st:.3f},"
                 f"fade=out:st={fade_st:.3f}:d=0.6:alpha=1,setpts=PTS+{st:.3f}/TB[lo]"); k += 1
        f.append(f"[{last}][lo]overlay=eof_action=pass:format=auto[v4]"); last = "v4"
    f.append(f"[{last}]format=yuv420p[vout]")
    cmd += ["-i", a.src]
    f.append(f"[{k}:a]afade=in:d=0.05,afade=out:st={dur-1.2:.3f}:d=1.2[aout]")
    cmd += ["-filter_complex", ";".join(f), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", a.crf, "-profile:v", "high",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
            "-t", f"{dur:.4f}", a.output]
    subprocess.run(cmd, check=True)
    print("wrote", a.output)


if __name__ == "__main__":
    main()
