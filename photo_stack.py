#!/usr/bin/env python3
"""Fast "photo pile" montage for landscape YouTube (1920x1080, 30 fps).

Each photo is a white-bordered print that drops onto a growing pile, slightly
rotated and offset, landing exactly on a beat. Photos land every 2 beats at
first, then every beat, so the edit speeds up; the finished pile holds at the end.

  python3 photo_stack.py photos/ --audio audio/generated/house.wav --bpm 124 --end 12.47
"""
import argparse, glob, math, os, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageOps

W, H, FPS = 1920, 1080, 30
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
DROP = 0.22  # seconds a photo takes to fall into place


def collect(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += sorted(f for f in glob.glob(os.path.join(p, "*")) if os.path.splitext(f)[1].lower() in EXTS)
        elif os.path.splitext(p)[1].lower() in EXTS:
            out.append(p)
    return out


def load(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def make_print(img, height, angle):
    """Photo with white border and soft drop shadow, rotated, as RGBA."""
    r = img.width / img.height
    ph = height
    pw = round(ph * r)
    if pw > W * 0.62:
        pw = round(W * 0.62); ph = round(pw / r)
    b = max(10, ph // 28)
    card = Image.new("RGB", (pw + 2 * b, ph + 2 * b), (250, 250, 247))
    card.paste(img.resize((pw, ph), Image.LANCZOS), (b, b))
    pad = 60
    out = Image.new("RGBA", (card.width + 2 * pad, card.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("L", out.size, 0)
    ImageDraw.Draw(sh).rectangle([pad + 10, pad + 16, pad + card.width + 10, pad + card.height + 16], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    out.putalpha(sh)
    out.paste(card, (pad, pad))
    return out.rotate(angle, resample=Image.BICUBIC, expand=True)


def schedule(n, beat, end, hold):
    """Landing times on beats: 2-beat gaps then 1-beat gaps, fitting before end-hold."""
    for two in range(n - 1, -1, -1):  # as many 2-beat gaps as fit
        gaps = [2] * two + [1] * (n - 1 - two)
        times = [beat]
        for g in gaps:
            times.append(times[-1] + g * beat)
        if times[-1] <= end - hold:
            return times
    sys.exit("too many photos for this track length; lower --hold or use a longer --end")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photos", nargs="+")
    ap.add_argument("-o", "--out", default="output/photo_stack.mp4")
    ap.add_argument("--audio")
    ap.add_argument("--bpm", type=float, default=124)
    ap.add_argument("--end", type=float, default=12.47, help="total length (s)")
    ap.add_argument("--hold", type=float, default=1.8, help="min time the full pile holds at the end")
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()

    photos = collect(a.photos)
    if not photos:
        sys.exit("no photos found")
    rng = random.Random(a.seed)
    beat = 60 / a.bpm
    lands = schedule(len(photos), beat, a.end, a.hold)
    total = round(a.end * FPS)
    print(f"{len(photos)} photos landing {lands[0]:.2f}s..{lands[-1]:.2f}s, {a.end:.2f}s total -> {a.out}")

    # background: darkened blur of the last photo
    bg = ImageOps.fit(load(photos[-1]), (W // 10, H // 10)).filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BICUBIC)
    bg = Image.blend(bg, Image.new("RGB", (W, H), (12, 12, 14)), 0.6).convert("RGBA")

    prints = []
    for i, p in enumerate(photos):
        last = i == len(photos) - 1
        ang = 0 if last else rng.uniform(-11, 11)
        pr = make_print(load(p), int(H * (0.74 if last else rng.uniform(0.6, 0.68))), ang)
        cx = W / 2 + (0 if last else rng.uniform(-330, 330))
        cy = H / 2 + (0 if last else rng.uniform(-90, 90))
        dx, dy = rng.choice([(-1, 0), (1, 0), (0, -1), (0, 1), (-0.7, -0.7), (0.7, -0.7)])
        prints.append((pr, cx, cy, dx, dy))

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if a.audio:
        cmd += ["-i", a.audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k",
                "-af", f"afade=t=out:st={a.end - 0.8:.2f}:d=0.8"]
    cmd += ["-vf", f"fade=t=out:st={a.end - 0.5:.2f}:d=0.5", "-t", f"{a.end:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    pile = bg.copy()
    settled = 0
    for f in range(total):
        t = f / FPS
        while settled < len(prints) and t >= lands[settled]:  # bake landed prints into the pile
            pr, cx, cy, *_ = prints[settled]
            pile.alpha_composite(pr, (round(cx - pr.width / 2), round(cy - pr.height / 2)))
            settled += 1
        frame = pile
        if settled < len(prints) and t >= lands[settled] - DROP:
            pr, cx, cy, dx, dy = prints[settled]
            u = 1 - (lands[settled] - t) / DROP          # 0 -> 1
            e = 1 - (1 - u) ** 3                         # ease-out
            s = 1.35 - 0.35 * e
            im = pr.resize((round(pr.width * s), round(pr.height * s)), Image.BILINEAR)
            if u < 0.5:
                im.putalpha(im.getchannel("A").point(lambda v: int(v * u * 2)))
            ox, oy = dx * 260 * (1 - e), dy * 260 * (1 - e)
            frame = pile.copy()
            frame.alpha_composite(im, (round(cx + ox - im.width / 2), round(cy + oy - im.height / 2)))
        # tiny punch on each landing
        since = min((t - l for l in lands if t >= l), default=9)
        if since < 0.1:
            z = 1 + 0.025 * (1 - since / 0.1)
            cw, ch = W / z, H / z
            frame = frame.transform((W, H), Image.EXTENT, ((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2), Image.BILINEAR)
        ff.stdin.write(frame.convert("RGB").tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")


if __name__ == "__main__":
    main()
