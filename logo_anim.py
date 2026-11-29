#!/usr/bin/env python3
"""
Render animated logo overlays (transparent .mov) from a white-on-black logo.

  python3 logo_anim.py logo.png --mode intro --dur 5.6 --beats 0.6,1.2,... -o intro_logo.mov
  python3 logo_anim.py logo.png --mode end   --dur 6.0 --beats ...          -o end_logo.mov

intro: logo pops in (overshoot), web address slides up, light sweep across the
       logo, glow pulses on the beat, then the logo pushes out and fades.
end:   same entrance, holds with beat pulses and a second light sweep.
--split-y is the row in the source logo between the mark and the web address.
"""
import argparse, math, os, shutil, subprocess, tempfile
import numpy as np
from PIL import Image, ImageFilter

W, H, FPS = 1920, 1080, 30


def ease_out_back(x, s=1.9):
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def ease_out_cubic(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def ease_in_cubic(x):
    x = min(max(x, 0.0), 1.0)
    return x ** 3


def to_rgba(gray, scale):
    """White logo with alpha taken from the brightness of a white-on-black image."""
    al = np.clip((gray.astype(np.float32) - 15) / 200, 0, 1)
    im = Image.fromarray((al * 255).astype(np.uint8), "L")
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    a = np.array(im)
    rgba = np.zeros(a.shape + (4,), np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = a
    return Image.fromarray(rgba, "RGBA")


def shine(img, pos):
    """Bright diagonal band at horizontal position pos (0..1) masked by the logo."""
    w, h = img.size
    x = np.arange(w)[None, :] + 0.45 * np.arange(h)[:, None]
    centre = -0.3 * w + pos * 1.9 * w
    band = np.exp(-((x - centre) / (0.07 * w)) ** 2)
    a = np.array(img).astype(np.float32)
    # tint the band slightly warm gold so it reads as light, not just white
    glow = np.stack([255 * band, 225 * band, 160 * band], -1)
    a[..., :3] = np.clip(a[..., :3] * (1 - 0.6 * band[..., None]) + glow * 0.6, 0, 255)
    return Image.fromarray(a.astype(np.uint8), "RGBA")


def paste(canvas, img, cx, cy, scale, alpha):
    if alpha <= 0.003 or scale <= 0.01:
        return
    w, h = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    im = img.resize((w, h), Image.BICUBIC)
    if alpha < 1:
        a = np.array(im)
        a[..., 3] = (a[..., 3] * alpha).astype(np.uint8)
        im = Image.fromarray(a, "RGBA")
    canvas.alpha_composite(im, (round(cx - w / 2), round(cy - h / 2)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logo")
    ap.add_argument("--mode", choices=["intro", "end"], required=True)
    ap.add_argument("--dur", type=float, required=True)
    ap.add_argument("--beats", default="", help="comma list of beat times relative to overlay start")
    ap.add_argument("--split-y", type=int, default=290)
    ap.add_argument("--crop", type=int, nargs=4, default=(40, 120, 417, 323), help="x0 y0 x1 y1")
    ap.add_argument("--width", type=int, default=980, help="logo width on screen")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    g = np.array(Image.open(a.logo).convert("L"))
    x0, y0, x1, y1 = a.crop
    sc = a.width / (x1 - x0)
    mark = to_rgba(g[y0:a.split_y, x0:x1], sc)
    url = to_rgba(g[a.split_y:y1, x0:x1], sc)
    beats = [float(b) for b in a.beats.split(",") if b]

    total_h = mark.height + url.height
    mark_cy = H / 2 - total_h / 2 + mark.height / 2
    url_cy = mark_cy + mark.height / 2 + url.height / 2 + 6

    tmp = tempfile.mkdtemp()
    n = round(a.dur * FPS)
    for i in range(n):
        t = i / FPS
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        t0 = 0.0 if a.mode == "intro" else 0.35
        # entrance
        s = 0.55 + 0.45 * ease_out_back((t - t0) / 0.75)
        al = ease_out_cubic((t - t0) / 0.4)
        # beat pulse: tiny scale bump that decays
        pulse = sum(math.exp(-(t - b) / 0.12) for b in beats if 0 <= t - b < 0.6 and b > t0 + 0.75)
        s *= 1 + 0.025 * min(pulse, 1.5)
        # exit (intro only)
        if a.mode == "intro":
            e = ease_in_cubic((t - (a.dur - 0.7)) / 0.7)
            s *= 1 + 0.25 * e
            al *= 1 - e
        # light sweeps
        m = mark
        for st in ((1.0, 3.2) if a.mode == "intro" else (1.3, 3.8)):
            if st <= t < st + 0.9:
                m = shine(mark, (t - st) / 0.9)
        # glow layer (blurred copy) brightens on beats
        glow_a = al * (0.35 + 0.4 * min(pulse, 1.0))
        gl = m.resize((m.width // 4, m.height // 4)).filter(ImageFilter.GaussianBlur(6))
        gl = gl.resize(m.size, Image.BICUBIC)
        paste(c, gl, W / 2, mark_cy, s * 1.04, glow_a)
        paste(c, m, W / 2, mark_cy, s, al)
        # web address slides up a beat after the mark
        u = ease_out_cubic((t - t0 - 0.5) / 0.6)
        ua = u * (al if a.mode == "intro" else 1)
        paste(c, url, W / 2, url_cy + (1 - u) * 40 + (s - 1) * mark.height * 0.6, 1.0 + (s - 1) * 0.5, ua)
        c.save(os.path.join(tmp, f"f{i:04d}.png"))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i",
                    os.path.join(tmp, "f%04d.png"), "-c:v", "qtrle", "-pix_fmt", "argb", a.out],
                   check=True)
    shutil.rmtree(tmp)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
