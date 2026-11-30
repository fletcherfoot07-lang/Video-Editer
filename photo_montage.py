#!/usr/bin/env python3
"""Landscape YouTube photo montage (1920x1080, 30 fps, H.264 + AAC).

Each photo gets a slow Ken Burns push/pan, photos crossfade into each other,
and portrait/square photos sit on a blurred fill of themselves instead of
black bars. Photo changes land on the beat when a BPM is given.

  python3 photo_montage.py photos/ -o output/montage.mp4
  python3 photo_montage.py photos/*.jpg --audio audio/generated/cinematic.wav --bpm 96
  python3 photo_montage.py photos/ --title "Summer 2026" --seconds 4 --shuffle
"""
import argparse, glob, os, random, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H, FPS = 1920, 1080, 30
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def collect(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += sorted(f for f in glob.glob(os.path.join(p, "*")) if os.path.splitext(f)[1].lower() in EXTS)
        elif os.path.splitext(p)[1].lower() in EXTS:
            out.append(p)
        else:
            print(f"skipping {p} (unsupported type)", file=sys.stderr)
    return out


def canvas(path, margin):
    """Photo composed onto a (W*margin x H*margin) 16:9 canvas, blurred fill behind."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    cw, ch = int(W * margin), int(H * margin)
    r = img.width / img.height
    if abs(r - W / H) < 0.12:  # near-16:9: just cover-crop
        return ImageOps.fit(img, (cw, ch), Image.LANCZOS)
    bg = ImageOps.fit(img, (cw // 8, ch // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
    bg = bg.resize((cw, ch), Image.BICUBIC)
    bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.35)
    if r > W / H:  # wider than 16:9 (panorama): fit width
        fg = img.resize((cw, round(cw / r)), Image.LANCZOS)
    else:  # portrait / square: fit height
        fg = img.resize((round(ch * r), ch), Image.LANCZOS)
    bg.paste(fg, ((cw - fg.width) // 2, (ch - fg.height) // 2))
    return bg


def motion(i, rng):
    """Start/end crop boxes (fractions of canvas) for a varied Ken Burns move."""
    z0, z1 = (1.0, 0.86) if i % 2 == 0 else (0.86, 1.0)  # alternate push-in / pull-out
    dx, dy = rng.uniform(-1, 1), rng.uniform(-0.6, 0.6)
    def box(z, s):
        cx = 0.5 + s * dx * (1 - z) / 2
        cy = 0.5 + s * dy * (1 - z) / 2
        return cx - z / 2, cy - z / 2, cx + z / 2, cy + z / 2
    return box(z0, -1), box(z1, 1)


def ease(t):
    return t * t * (3 - 2 * t)


def frame(cv, a, b, t):
    t = ease(t)
    x0, y0, x1, y1 = (a[k] + (b[k] - a[k]) * t for k in range(4))
    cw, ch = cv.size
    return cv.transform((W, H), Image.EXTENT, (x0 * cw, y0 * ch, x1 * cw, y1 * ch), Image.BICUBIC)


def title_card(text, base):
    img = base.copy()
    d = ImageDraw.Draw(img)
    size = 120
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(f, size); break
        except OSError:
            font = ImageFont.load_default()
    while d.textlength(text, font=font) > W * 0.85 and size > 40:
        size -= 8; font = font.font_variant(size=size)
    d.text((W // 2 + 4, H // 2 + 4), text, font=font, fill=(0, 0, 0), anchor="mm")
    d.text((W // 2, H // 2), text, font=font, fill=(255, 255, 255), anchor="mm")
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photos", nargs="+", help="image files and/or folders")
    ap.add_argument("-o", "--out", default="output/photo_montage.mp4")
    ap.add_argument("--seconds", type=float, default=3.0, help="time each photo is on screen")
    ap.add_argument("--fade", type=float, default=0.6, help="crossfade length (s)")
    ap.add_argument("--bpm", type=float, help="snap photo length to whole bars at this tempo")
    ap.add_argument("--audio", help="music track; looped to fit and faded out")
    ap.add_argument("--title", help="text over the first photo")
    ap.add_argument("--shuffle", action="store_true")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    photos = collect(a.photos)
    if not photos:
        sys.exit("no photos found")
    rng = random.Random(a.seed)
    if a.shuffle:
        rng.shuffle(photos)

    hold = a.seconds
    if a.bpm:  # whole bars (4 beats) closest to requested length
        bar = 240 / a.bpm
        hold = max(1, round(hold / bar)) * bar
    fade = min(a.fade, hold / 2)
    seg = round(hold * FPS)       # frames between photo starts
    xf = round(fade * FPS)        # overlap frames
    clip = seg + xf               # frames each photo is drawn
    total = seg * len(photos) + xf
    dur = total / FPS
    print(f"{len(photos)} photos, {hold:.2f}s each, {dur:.1f}s total -> {a.out}")

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if a.audio:
        cmd += ["-stream_loop", "-1", "-i", a.audio, "-map", "0:v", "-map", "1:a",
                "-af", f"afade=t=in:d=0.3,afade=t=out:st={max(0, dur - 2):.2f}:d=2",
                "-c:a", "aac", "-b:a", "192k", "-t", f"{dur:.3f}"]
    cmd += ["-vf", f"fade=t=in:d=0.5,fade=t=out:st={max(0, dur - 1):.2f}:d=1",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    margin = 1.0  # canvas is exactly 16:9; motion crops inside it
    cur = None    # (canvas, start, end) for photo i
    for i in range(len(photos)):
        if cur is None:
            cur = (canvas(photos[i], margin), *motion(i, rng))
        nxt = (canvas(photos[i + 1], margin), *motion(i + 1, rng)) if i + 1 < len(photos) else None
        last = nxt is None
        start = 0 if i == 0 else xf  # first xf frames were written during the previous blend
        for f in range(start, clip if last else seg):
            img = frame(cur[0], cur[1], cur[2], f / (clip - 1))
            if i == 0 and a.title and f < seg:
                img = title_card(a.title, img)
            ff.stdin.write(img.tobytes())
        if not last:
            for f in range(xf):  # crossfade: tail of cur over head of nxt
                img = Image.blend(frame(cur[0], cur[1], cur[2], (seg + f) / (clip - 1)),
                                  frame(nxt[0], nxt[1], nxt[2], f / (clip - 1)), (f + 1) / (xf + 1))
                ff.stdin.write(img.tobytes())
        cur = nxt
        print(f"  [{i + 1}/{len(photos)}] {os.path.basename(photos[i])}", flush=True)
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")


if __name__ == "__main__":
    main()
