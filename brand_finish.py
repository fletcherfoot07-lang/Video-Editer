#!/usr/bin/env python3
"""
Add smooth transitions between clips plus an animated logo intro and outro.

  # several clips -> joined with transitions
  python3 brand_finish.py clips/a.mp4 clips/b.mp4 clips/c.mp4 --logo logo.png -o out.mp4

  # one finished video -> split at its hard cuts, rejoined with transitions
  python3 brand_finish.py output/edit1.mp4 --split --logo logo.png -o out.mp4

Intro: the logo eases in over a blurred, darkened still of the first shot
(slight overshoot, soft glow, slow push), then dissolves into the footage.
Outro: the last shot dissolves into the logo again, with an optional
call-to-action line under it (e.g. "@yourhandle" or a website).

Note: an MP4 can't hold clickable links. The CTA text is the "interactive"
part inside the video; a clickable end card needs a web player around it.
"""
import argparse, json, os, subprocess, tempfile

TRANSITIONS = ["fade", "smoothleft", "zoomin", "smoothright", "fadeblack",
               "smoothup", "circleopen", "dissolve"]
FONT = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"


def run(cmd):
    subprocess.run(cmd, check=True)


def probe(path):
    j = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,r_frame_rate:format=duration",
        "-of", "json", path]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    n, d = v["r_frame_rate"].split("/")
    return dict(w=v["width"], h=v["height"], fps=float(n) / float(d),
                dur=float(j["format"]["duration"]),
                audio=any(s["codec_type"] == "audio" for s in j["streams"]))


def detect_cuts(path, threshold):
    """Times (s) of hard cuts, via ffmpeg's scene score."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", path, "-vf",
         f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    return [float(l.split("pts_time:")[1].split()[0])
            for l in out.splitlines() if "pts_time:" in l]


def normalize(src, dst, W, H, fps, start=None, end=None):
    """Re-encode a segment to a common size/fps with a silent track if needed."""
    info = probe(src)
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}", "-to", f"{end:.3f}"]
    cmd += ["-i", src]
    if not info["audio"]:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                   f"crop={W}:{H},fps={fps},setsar=1,format=yuv420p",
            "-af", "aresample=48000,aformat=channel_layouts=stereo",
            "-shortest", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
            "-c:a", "aac", "-b:a", "192k", dst]
    run(cmd)


def logo_card(still, logo, dst, W, H, fps, dur, cta=None, outro=False):
    """Animated logo over a blurred still. Logo pops in with ease-out-back."""
    lw = int(W * 0.55)
    a = 0.7  # animation length (s)
    # ease-out-back scale 0.6 -> 1.0, then a slow 4% push for the rest
    s = (f"if(lt(t,{a}),0.6+0.4*(1+2.70158*pow(t/{a}-1,3)+1.70158*pow(t/{a}-1,2)),"
         f"1+0.04*(t-{a})/{dur})")
    f = [
        f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
        f"gblur=sigma=40,eq=brightness=-0.25:saturation=0.6,"
        f"zoompan=z='1+0.0006*on':d={int(dur*fps)}:s={W}x{H}:fps={fps}[bg]",
        f"[1:v]format=rgba,scale={lw}:-1,split[l1][l2]",
        f"[l2]gblur=sigma=18,colorchannelmixer=aa=0.55[glow]",
        f"[glow][l1]overlay=0:0:format=auto[lg]",
        f"[lg]loop=-1:1,fps={fps},trim=duration={dur},"
        f"scale=w='trunc({lw}*({s})/2)*2':h=-2:eval=frame,"
        f"fade=in:st=0:d=0.35:alpha=1[logo]",
        f"[bg][logo]overlay=(W-w)/2:(H-h)/2-{int(H*0.03)}:format=auto:shortest=1[v0]",
    ]
    last = "v0"
    if cta:
        txt = cta.replace(":", r"\:").replace("'", r"\'")
        f.append(f"[v0]drawtext=fontfile={FONT}:text='{txt}':fontsize={int(W*0.045)}:"
                 f"fontcolor=white:x=(w-tw)/2:y=h*0.5+{int(lw*0.45)}+20*max(0\\,1-(t-0.6)/0.4):"
                 f"alpha='clip((t-0.6)/0.4,0,1)'[v1]")
        last = "v1"
    if outro:
        f.append(f"[{last}]fade=out:st={dur-0.6}:d=0.6[vout]")
    else:
        f.append(f"[{last}]null[vout]")
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", still, "-loop", "1", "-i", logo,
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-filter_complex", ";".join(f), "-map", "[vout]", "-map", "2:a",
         "-t", f"{dur}", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
         "-pix_fmt", "yuv420p", "-c:a", "aac", dst])


def grab_frame(src, t, dst):
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(t,0):.3f}", "-i", src,
         "-frames:v", "1", dst])


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="+")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--logo", help="PNG (transparent background works best)")
    p.add_argument("--cta", help="text under the outro logo, e.g. @handle")
    p.add_argument("--split", action="store_true",
                   help="split a single video at its hard cuts first")
    p.add_argument("--scene", type=float, default=0.35, help="cut-detection threshold")
    p.add_argument("--min-shot", type=float, default=1.2,
                   help="merge detected shots shorter than this (s)")
    p.add_argument("--td", type=float, default=0.5, help="transition length (s)")
    p.add_argument("--transitions", default=",".join(TRANSITIONS))
    p.add_argument("--intro", type=float, default=2.5)
    p.add_argument("--outro", type=float, default=3.0)
    p.add_argument("--audio", help="replace audio with this track")
    a = p.parse_args()

    first = probe(a.inputs[0])
    W, H, fps = first["w"] // 2 * 2, first["h"] // 2 * 2, round(first["fps"]) or 30
    tmp = tempfile.mkdtemp(prefix="brand_")
    segs = []

    if a.split:
        src = a.inputs[0]
        cuts = [c for c in detect_cuts(src, a.scene)]
        bounds, prev = [0.0], 0.0
        for c in cuts:
            if c - prev >= a.min_shot:
                bounds.append(c); prev = c
        if first["dur"] - bounds[-1] < a.min_shot and len(bounds) > 1:
            bounds.pop()
        bounds.append(first["dur"])
        print(f"found {len(bounds)-1} shots")
        for i in range(len(bounds) - 1):
            d = os.path.join(tmp, f"s{i:03d}.mp4")
            normalize(src, d, W, H, fps, bounds[i], bounds[i + 1])
            segs.append(d)
    else:
        for i, src in enumerate(a.inputs):
            d = os.path.join(tmp, f"s{i:03d}.mp4")
            normalize(src, d, W, H, fps)
            segs.append(d)

    td = a.td
    kinds = a.transitions.split(",")
    trans = [kinds[i % len(kinds)] for i in range(len(segs) - 1)]

    if a.logo:
        s0, s1 = os.path.join(tmp, "first.png"), os.path.join(tmp, "last.png")
        grab_frame(segs[0], 0.1, s0)
        grab_frame(segs[-1], probe(segs[-1])["dur"] - 0.2, s1)
        intro, outro = os.path.join(tmp, "intro.mp4"), os.path.join(tmp, "outro.mp4")
        logo_card(s0, a.logo, intro, W, H, fps, a.intro)
        logo_card(s1, a.logo, outro, W, H, fps, a.outro, cta=a.cta, outro=True)
        segs = [intro] + segs + [outro]
        trans = ["fade"] + trans + ["fade"]
        tds = [0.8] + [td] * (len(trans) - 2) + [0.8]
    else:
        tds = [td] * len(trans)

    durs = [probe(s)["dur"] for s in segs]
    for s, d in zip(segs, durs):
        if d <= 2 * td + 0.05:
            raise SystemExit(f"{s} is {d:.2f}s, too short for {td}s transitions; lower --td")

    inputs, f = [], []
    for s in segs:
        inputs += ["-i", s]
    v, au, off = "0:v", "0:a", 0.0
    for i, (t, d) in enumerate(zip(trans, tds)):
        off += durs[i] - d
        f.append(f"[{v}][{i+1}:v]xfade=transition={t}:duration={d}:offset={off:.3f}[v{i}]")
        f.append(f"[{au}][{i+1}:a]acrossfade=d={d}:c1=tri:c2=tri[a{i}]")
        v, au = f"v{i}", f"a{i}"
    total = sum(durs) - sum(tds)
    cmd = ["ffmpeg", "-v", "error", "-y"] + inputs
    amap = f"[{au}]"
    if a.audio:
        cmd += ["-i", a.audio]
        f.append(f"[{len(segs)}:a]atrim=0:{total:.3f},afade=out:st={total-1.5:.3f}:d=1.5[am]")
        amap = "[am]"
    if f:
        cmd += ["-filter_complex", ";".join(f), "-map", f"[{v}]", "-map", amap]
    cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", a.output]
    run(cmd)
    print(f"wrote {a.output} ({total:.1f}s, {len(segs)} segments)")


if __name__ == "__main__":
    main()
