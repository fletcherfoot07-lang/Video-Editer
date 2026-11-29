#!/usr/bin/env python3
"""
Beat-synced choir promo editor (v2).

  python3 choir_promo.py shots.json --clips proxy/ --analysis analysis.json \
      --audio promo_audio.wav --beats beats.json \
      --intro-logo intro_logo.mov --intro-at 1.259 \
      --end-logo end_logo.mov --mark logo_mark.png -o promo.mp4

shots.json is a list of shots laid end to end on the beat grid:
  {"clip": "C8656", "beats": 8,            # length in beats
   "tr": "zoomin", "td": 0.4,             # transition INTO this shot (xfade name, seconds)
                                          #   "cut" = hard cut with a zoom punch
   "zoom": "in"|"out",                    # slow push-in / pull-out over the shot
   "speed": 1.0,                          # <1 = slow motion
   "endcard": true}                       # last entry only: blurred background to the end
Transitions are centred on the beat, so each shot is rendered with handles.
The steadiest, sharpest window of every clip is chosen automatically from
analysis.json (per-frame sharpness + camera shift, see analyse_clips.py).
"""
import argparse, json, math, os, subprocess, tempfile

W, H, FPS = 1920, 1080, 30

# vibrant grade: neutralise the tungsten cast, lift colour, gentle S-curve
# (per-clip white balance from clip_wb.py is applied first)
GRADE = ("eq=contrast=1.1:saturation=1.2:brightness=0.01:gamma=1.03,"
         "vibrance=intensity=0.35,"
         "colorbalance=rs=-0.03:bs=0.04:rh=0.02:bh=-0.01,"
         "curves=master='0/0.03 0.25/0.22 0.5/0.52 0.75/0.8 1/0.98',"
         "unsharp=5:5:0.5")


def run(cmd):
    subprocess.run(cmd, check=True)


def duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", path]))


def best_window(info, need, clip_len, fps=FPS):
    """Start time of the window of length `need` with the sharpest, steadiest
    footage. Skips the first few frames (camera settling after record)."""
    sharp, shift = info["sharp"], info["shift"]
    n = len(sharp)
    w = max(1, int(round(need * fps)))
    lo = min(6, max(0, n - w))
    best, best_s = lo, -1e9
    for s in range(lo, max(lo, n - w) + 1):
        win_sh = sharp[s:s + w]
        win_mv = shift[s + 1:s + w] or [0]
        score = (sum(math.log(x + 1) for x in win_sh) / len(win_sh)
                 - 0.08 * sum(win_mv) / len(win_mv)
                 - 0.04 * max(0, max(win_mv) - 6))
        if score > best_s:
            best, best_s = s, score
    return min(best / fps, max(0.0, clip_len - need))


def wb_filter(gains):
    """Channel gains normalised so overall brightness is unchanged."""
    r, g, b = gains
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    return f"colorchannelmixer=rr={r / lum:.4f}:gg={g / lum:.4f}:bb={b / lum:.4f},"


ZOOM_FRAMES = 7     # length of the zoom-through ramp either side of a "zoom" cut


def render_shot(src, t_in, length, speed, zoom, punch, blur, out, wb="",
                zoom_in_from=False, zoom_out_to=False):
    nframes = round(length * FPS)
    z0, z1 = {"in": (1.0, 1.07), "out": (1.07, 1.0)}[zoom]
    N = max(nframes - 1, 1)
    # ease the drift, add a decaying punch for hard cuts
    z = f"({z0}+({z1}-{z0})*(1-pow(1-on/{N},2)))"
    if punch:
        z += "+0.10*exp(-on/4)"
    if zoom_in_from:      # land zoomed-in and settle fast (second half of a zoom-through)
        z += f"+0.45*pow(max(0,1-on/{ZOOM_FRAMES * 2}),3)"
    if zoom_out_to:       # rush forward into the cut (first half of a zoom-through)
        z += f"+0.45*pow(max(0,(on-{N - ZOOM_FRAMES})/{ZOOM_FRAMES}),2)"
    vf = (f"setpts=PTS/{speed},fps={FPS},{wb}{GRADE},"
          f"scale={2 * W}:{2 * H}:flags=bicubic,"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS},"
          "setsar=1")
    if blur:
        vf += ",gblur=sigma=28,eq=brightness=-0.18:saturation=0.8"
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t_in:.3f}", "-t", f"{length * speed + 0.5:.3f}",
         "-i", src, "-vf", vf, "-frames:v", str(nframes), "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", out])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shots")
    ap.add_argument("--clips", required=True)
    ap.add_argument("--analysis", required=True)
    ap.add_argument("--wb", help="per-clip white balance gains from clip_wb.py")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--beats", required=True)
    ap.add_argument("--intro-logo", required=True)
    ap.add_argument("--intro-at", type=float, default=1.259)
    ap.add_argument("--end-logo", required=True)
    ap.add_argument("--mark", required=True, help="small logo for the corner watermark")
    ap.add_argument("--work", default=None)
    ap.add_argument("--skip-shots", action="store_true", help="reuse rendered shots")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    shots = json.load(open(a.shots))
    beats = json.load(open(a.beats))
    info = json.load(open(a.analysis))
    wbs = json.load(open(a.wb)) if a.wb else {}
    total = duration(a.audio)
    work = os.path.abspath(a.work or tempfile.mkdtemp())
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)

    # cut points on the beat grid (frame-quantised)
    cuts, k = [0.0], 0
    for s in shots[:-1]:
        k += s["beats"]
        cuts.append(round(beats[k] * FPS) / FPS)
    cuts.append(round(total * FPS) / FPS)
    hard = ("cut", "zoom")
    td = [0.0] + [(2 / FPS if s.get("tr", "cut") in hard else s.get("td", 0.4))
                  for s in shots[1:]] + [0.0]
    td = [2 * round(d * FPS / 2) / FPS for d in td]     # even frame counts: centred handles

    # 1. render each shot with half-transition handles on both sides
    parts, starts = [], []
    for i, s in enumerate(shots):
        st = cuts[i] - td[i] / 2
        en = cuts[i + 1] + td[i + 1] / 2
        length = en - st
        src = os.path.join(a.clips, s["clip"] + ".mp4")
        clip_len = duration(src) - 0.05
        speed = s.get("speed", 1.0)
        if length * speed > clip_len:
            speed = clip_len / length
        need = length * speed
        t_in = s["in"] if "in" in s else best_window(info[s["clip"]], need, clip_len)
        out = os.path.join(work, f"shot{i:03d}.mp4")
        if not (a.skip_shots and os.path.exists(out)):
            nxt = shots[i + 1].get("tr") if i + 1 < len(shots) else None
            render_shot(src, t_in, length, speed, s.get("zoom", "in"),
                        s.get("tr", "cut") == "cut" and i > 0, s.get("endcard", False), out,
                        wb=wb_filter(wbs[s["clip"]]) if s["clip"] in wbs else "",
                        zoom_in_from=s.get("tr") == "zoom", zoom_out_to=nxt == "zoom")
        parts.append(out)
        starts.append(st)
        print(f"{i:3d} {cuts[i]:7.2f}-{cuts[i+1]:7.2f} {s['clip']} in={t_in:.2f} "
              f"speed={speed:.2f} tr={s.get('tr', '-')}", flush=True)

    # 2. chain the shots with xfade transitions centred on each cut
    ins, fc, prev = [], [], "0:v"
    for p in parts:
        ins += ["-i", p]
    for i in range(1, len(parts)):
        tr = shots[i].get("tr", "cut")
        name = "fade" if tr in hard else tr
        off = cuts[i] - td[i] / 2
        lab = f"x{i}"
        fc.append(f"[{prev}][{i}:v]xfade=transition={name}:duration={td[i]:.4f}:offset={off:.4f}[{lab}]")
        prev = lab
    body = os.path.join(work, "body.mp4")
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc),
         "-map", f"[{prev}]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
         "-pix_fmt", "yuv420p", body])

    # 3. animated logos, watermark, fades, music
    ec = cuts[-2]                      # end card starts with the last (blurred) shot
    w0, w1 = a.intro_at + duration(a.intro_logo) - 0.3, ec - 0.6
    # watermark slides in from the right with an ease-out, slides back out before the end card
    wx = (f"if(lt(t,{w0}),W,"
          f"if(lt(t,{w1}),W-w-44+(w+60)*pow(max(0,1-(t-{w0})/0.6),3),"
          f"W-w-44+(w+60)*pow(min(1,(t-{w1})/0.5),3)))")
    fc = (
        f"[1:v]setpts=PTS+{a.intro_at}/TB[il];"
        f"[0:v][il]overlay=0:0:eof_action=pass[v1];"
        f"[2:v]scale=210:-1,format=rgba,colorchannelmixer=aa=0.85[mk];"
        f"[v1][mk]overlay=x='{wx}':y=40:eval=frame[v2];"
        f"[3:v]setpts=PTS+{ec}/TB[el];"
        f"[v2][el]overlay=0:0:eof_action=pass,"
        f"fade=t=in:st=0:d=0.8,fade=t=out:st={total - 0.7:.3f}:d=0.7,format=yuv420p[vo]"
    )
    run(["ffmpeg", "-v", "error", "-y", "-i", body,
         "-i", a.intro_logo,
         "-loop", "1", "-framerate", str(FPS), "-t", f"{total}", "-i", a.mark,
         "-i", a.end_logo, "-i", a.audio,
         "-filter_complex", fc, "-map", "[vo]", "-map", "4:a",
         "-c:v", "libx264", "-preset", "slow", "-crf", "17", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", "-t", f"{total}", a.out])
    print("wrote", a.out, duration(a.out))


if __name__ == "__main__":
    main()
