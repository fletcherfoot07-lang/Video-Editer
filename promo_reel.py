#!/usr/bin/env python3
"""
Kinetic-text promo reel (motion graphics, no footage needed).

Built for: Jesters Nightclub Christmas party, Friday 11th December.
  * 9:16 vertical, 1080x1920, 30 fps, 15 s
  * cut on every beat of an original 124 BPM house track (music_gen.py)
  * words slam in with a zoom punch, club light beams, snowfall, strobe
  * riser + stop into the drop at ~7.7 s, then the hero title card
  * info / call-to-action end card

Usage:
  python3 music_gen.py house audio/generated/xmas_house.wav --length 15
  python3 promo_reel.py -o output/jesters_xmas_reel.mp4 --audio audio/generated/xmas_house.wav
"""
import argparse, math, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
LENGTH = 15.0
BPM = 124
BEAT = 60 / BPM
DROP = 16 * BEAT                      # hero / drop time in the house track (7.742 s)

FONT = "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf"
FONT_I = "/usr/share/fonts/opentype/inter/InterDisplay-BlackItalic.otf"
FONT_M = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"

RED = (214, 22, 44)
GREEN = (10, 120, 60)
GOLD = (255, 196, 64)
WHITE = (255, 255, 255)
NIGHT = (8, 6, 22)

rng = np.random.default_rng(11)
_font_cache = {}


def font(path, size):
    k = (path, size)
    if k not in _font_cache:
        _font_cache[k] = ImageFont.truetype(path, size)
    return _font_cache[k]


def ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


# ------------------------------------------------------------ backgrounds
YY = np.linspace(0, 1, H)[:, None, None]


def gradient(top, bottom):
    top, bottom = np.array(top, float), np.array(bottom, float)
    g = top * (1 - YY) + bottom * YY
    return np.broadcast_to(g, (H, W, 3)).astype(np.float32)


BG = {
    "night": gradient((20, 8, 40), NIGHT),
    "red": gradient((150, 0, 20), (40, 0, 8)),
    "green": gradient((0, 90, 45), (0, 20, 12)),
    "gold": gradient((120, 70, 0), (30, 12, 0)),
    "black": np.zeros((H, W, 3), np.float32),
}


def beams(t, colors, strength=1.0):
    """Sweeping club light beams from the top, drawn at 1/4 res then upscaled."""
    s = 4
    img = Image.new("RGB", (W // s, H // s))
    d = ImageDraw.Draw(img)
    n = len(colors)
    for i, c in enumerate(colors):
        ox = (i + 0.5) / n * W / s
        ang = math.sin(t * 1.6 + i * 1.9) * 0.55 + (i - (n - 1) / 2) * 0.18
        L = H / s * 1.4
        spread = 0.07
        p1 = (ox + math.sin(ang - spread) * L, math.cos(ang - spread) * L)
        p2 = (ox + math.sin(ang + spread) * L, math.cos(ang + spread) * L)
        d.polygon([(ox, -5), p1, p2], fill=tuple(int(v * 0.55 * strength) for v in c))
    img = img.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BILINEAR)
    return np.asarray(img, np.float32)


SNOW = np.column_stack([rng.uniform(0, W, 160), rng.uniform(0, H, 160),
                        rng.uniform(2, 9, 160), rng.uniform(60, 220, 160),
                        rng.uniform(0, 6.28, 160)])
BOKEH = np.column_stack([rng.uniform(0, W, 26), rng.uniform(0, H, 26),
                         rng.uniform(30, 90, 26), rng.integers(0, 3, 26)])


def snow_layer(t, img, amount=1.0):
    d = ImageDraw.Draw(img, "RGBA")
    for x, y, r, v, ph in SNOW[: int(len(SNOW) * amount)]:
        yy = (y + v * t) % (H + 40) - 20
        xx = x + math.sin(t * 1.3 + ph) * 25
        a = int(140 + 100 * (r / 9))
        d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 255, 255, a))


def bokeh_layer(t, size_scale=1.0):
    img = Image.new("RGB", (W // 4, H // 4))
    d = ImageDraw.Draw(img)
    cols = [RED, GOLD, GREEN]
    for x, y, r, ci in BOKEH:
        yy = (y - 30 * t) % H
        rr = r * size_scale / 4
        c = tuple(int(v * 0.45) for v in cols[int(ci)])
        d.ellipse([x / 4 - rr, yy / 4 - rr, x / 4 + rr, yy / 4 + rr], fill=c)
    img = img.filter(ImageFilter.GaussianBlur(5)).resize((W, H), Image.BILINEAR)
    return np.asarray(img, np.float32)


# ------------------------------------------------------------ text
def text_img(txt, size, fill=WHITE, path=FONT, stroke=0, stroke_fill=(0, 0, 0), tracking=0):
    f = font(path, size)
    if tracking:
        widths = [f.getbbox(ch)[2] - f.getbbox(ch)[0] if ch != " " else size * 0.3 for ch in txt]
        tw = int(sum(widths) + tracking * (len(txt) - 1)) + stroke * 2 + 10
    else:
        b = f.getbbox(txt, stroke_width=stroke)
        tw = b[2] - b[0] + 10
    th = int(size * 1.3) + stroke * 2
    img = Image.new("RGBA", (max(tw, 1), th))
    d = ImageDraw.Draw(img)
    if tracking:
        x = stroke + 5
        for ch, w in zip(txt, widths):
            if ch != " ":
                bx = f.getbbox(ch)[0]
                d.text((x - bx, stroke), ch, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            x += w + tracking
    else:
        b = f.getbbox(txt, stroke_width=stroke)
        d.text((-b[0] + 5, stroke), txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    return img.crop(img.getbbox() or (0, 0, 1, 1))


def fit(txt, path, max_w, max_size):
    size = max_size
    while size > 20:
        b = font(path, size).getbbox(txt)
        if b[2] - b[0] <= max_w:
            return size
        size -= 6
    return size


def place(canvas, timg, cx, cy, scale=1.0, alpha=1.0, glow=None, rot=0.0):
    if scale != 1.0:
        timg = timg.resize((max(1, int(timg.width * scale)), max(1, int(timg.height * scale))), Image.BICUBIC)
    if rot:
        timg = timg.rotate(rot, Image.BICUBIC, expand=True)
    if alpha < 1.0:
        a = timg.getchannel("A").point(lambda v: int(v * alpha))
        timg.putalpha(a)
    x, y = int(cx - timg.width / 2), int(cy - timg.height / 2)
    if glow:
        g = Image.new("RGBA", timg.size, glow + (0,))
        g.putalpha(timg.getchannel("A"))
        small = g.resize((max(1, g.width // 4), max(1, g.height // 4))).filter(ImageFilter.GaussianBlur(6))
        small = small.resize(g.size, Image.BILINEAR)
        for _ in range(2):
            canvas.paste(small, (x, y), small)
    canvas.paste(timg, (x, y), timg)


def punch(t, start, amount=0.35, dur=0.18):
    """Zoom punch: starts big and snaps to 1.0."""
    return 1 + amount * (1 - ease_out((t - start) / dur))


# ------------------------------------------------------------ timeline
# Beat-synced word slams before the drop: (beat index, text, bg, colour)
WORDS = [
    (0, "JESTERS", "black", WHITE),
    (1, "PRESENTS", "black", GOLD),
    (2, "THE", "red", WHITE),
    (3, "BIGGEST", "green", WHITE),
    (4, "PARTY", "red", WHITE),
    (5, "OF THE", "night", GOLD),
    (6, "YEAR", "green", WHITE),
    (7, "❄", "night", WHITE),
    (8, "FRIDAY", "red", WHITE),
    (9, "11TH", "gold", WHITE),
    (10, "DEC", "green", WHITE),
    (11, "11.12", "red", GOLD),
    (12, "GET", "night", WHITE),
    (13, "READY", "night", WHITE),
    (14, "3", "black", RED),
    (15, "2", "black", GREEN),
]
# beat 15.5 -> 16 is the track's stop: "1" then black before the drop.

INFO_START = DROP + 9 * BEAT          # ~12.1 s: end card


def frame(t):
    beat_i = int(t / BEAT)
    since_beat = t - beat_i * BEAT
    canvas_bg = None

    if t < DROP:
        # ---------------------------------------------- quick word slams
        idx = min(beat_i, 15)
        _, word, bg, col = WORDS[idx]
        stop = t >= DROP - BEAT / 2
        if stop:
            word, bg, col = "1", "black", GOLD
            since_beat = t - (DROP - BEAT / 2)
        base = BG[bg].copy()
        if bg != "black":
            base += beams(t, [RED, GOLD, GREEN, WHITE], 0.8)
        canvas = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")
        if bg != "black":
            snow_layer(t, canvas, 0.6)
        if word == "❄":
            timg = text_img("❄", 700, WHITE, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
            place(canvas, timg, W / 2, H / 2, punch(t, beat_i * BEAT, 0.5), rot=since_beat * 90, glow=GOLD)
        else:
            path = FONT_I if idx % 3 == 1 else FONT
            size = fit(word, path, W - 120, 520 if len(word) <= 4 else 380)
            timg = text_img(word, size, col, path)
            sc = punch(t, t - since_beat, 0.45)
            shake = (rng.uniform(-14, 14), rng.uniform(-14, 14)) if since_beat < 0.08 else (0, 0)
            place(canvas, timg, W / 2 + shake[0], H / 2 + shake[1], sc, glow=col if col != WHITE else RED)
            if word in ("FRIDAY", "11TH", "DEC", "11.12"):
                sub = text_img("JESTERS XMAS PARTY", 54, WHITE, FONT_M, tracking=10)
                place(canvas, sub, W / 2, H / 2 + size * 0.75, alpha=0.9)
        # strobe flash on every beat
        flash = max(0.0, 1 - since_beat / 0.06) * (0.55 if not stop else 0.0)
        out = np.asarray(canvas.convert("RGB"), np.float32)
        if flash:
            out = out * (1 - flash) + 255 * flash
        # darken into the stop
        if stop:
            out *= max(0.0, 1 - (t - (DROP - BEAT / 2)) / (BEAT / 2)) ** 0.5
        return np.clip(out, 0, 255).astype(np.uint8)

    # -------------------------------------------------- after the drop
    td = t - DROP
    pulse = max(0.0, 1 - since_beat / 0.25)            # brightness pump on each beat
    base = BG["night"] * (0.85 + 0.25 * pulse)
    base = base + bokeh_layer(t, 1 + 0.15 * pulse) + beams(t, [RED, GOLD, GREEN, GOLD, RED], 0.9 + 0.4 * pulse)
    canvas = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")
    snow_layer(t, canvas, 1.0)

    if t < INFO_START:
        # ---------------------------------------------- hero title card
        s_j = 1 + 0.6 * (1 - ease_out(td / 0.35))
        j = text_img("JESTERS", fit("JESTERS", FONT, W - 100, 300), WHITE, FONT,
                     stroke=6, stroke_fill=RED)
        place(canvas, j, W / 2, 640, s_j * (1 + 0.03 * pulse), glow=RED)

        if td > BEAT:
            x = text_img("XMAS", 330, GOLD, FONT_I)
            a = ease_out((td - BEAT) / 0.3)
            place(canvas, x, W / 2 - (1 - a) * 600, 960, alpha=a, glow=GOLD)
        if td > 2 * BEAT:
            p = text_img("PARTY", 330, WHITE, FONT_I, stroke=5, stroke_fill=GREEN)
            a = ease_out((td - 2 * BEAT) / 0.3)
            place(canvas, p, W / 2 + (1 - a) * 600, 1260, alpha=a, glow=GREEN)
        if td > 4 * BEAT:
            a = ease_out((td - 4 * BEAT) / 0.3)
            d = text_img("FRIDAY 11TH DECEMBER", 64, WHITE, FONT_M, tracking=8)
            place(canvas, d, W / 2, 1530 + (1 - a) * 60, alpha=a)
        out = np.asarray(canvas.convert("RGB"), np.float32)
        flash = max(0.0, 1 - td / 0.25)                  # big white flash on the drop
        out = out * (1 - flash) + 255 * flash
        return np.clip(out, 0, 255).astype(np.uint8)

    # -------------------------------------------------- end card / CTA
    ti = t - INFO_START
    a1 = ease_out(ti / 0.3)
    top = text_img("JESTERS NIGHTCLUB", fit("JESTERS NIGHTCLUB", FONT, W - 140, 120), WHITE, FONT,
                   stroke=3, stroke_fill=RED)
    place(canvas, top, W / 2, 470, punch(t, INFO_START, 0.3), alpha=a1, glow=RED)
    xp = text_img("XMAS PARTY", fit("XMAS PARTY", FONT_I, W - 160, 200), GOLD, FONT_I)
    place(canvas, xp, W / 2, 680, alpha=a1, glow=GOLD)

    # date badge
    if ti > BEAT:
        a2 = ease_out((ti - BEAT) / 0.3)
        badge = Image.new("RGBA", (620, 420))
        bd = ImageDraw.Draw(badge)
        bd.rounded_rectangle([0, 0, 619, 419], 48, fill=RED + (235,), outline=GOLD + (255,), width=8)
        f1 = text_img("FRIDAY", 80, WHITE, FONT_M, tracking=12)
        f2 = text_img("11", 250, WHITE, FONT)
        f3 = text_img("DECEMBER", 70, GOLD, FONT_M, tracking=12)
        badge.paste(f1, ((620 - f1.width) // 2, 34), f1)
        badge.paste(f2, ((620 - f2.width) // 2, 135), f2)
        badge.paste(f3, ((620 - f3.width) // 2, 420 - 34 - f3.height), f3)
        place(canvas, badge, W / 2, 1080, 0.7 + 0.3 * a2 + 0.02 * pulse, alpha=a2)

    if ti > 2 * BEAT:
        a3 = ease_out((ti - 2 * BEAT) / 0.3)
        cta = text_img("BOOK YOUR TABLE NOW", 66, WHITE, FONT, tracking=4)
        place(canvas, cta, W / 2, 1430 + (1 - a3) * 50, alpha=a3)
        lib = text_img("TICKETS • LINK IN BIO", 50, GOLD, FONT_M, tracking=8)
        place(canvas, lib, W / 2, 1530 + (1 - a3) * 50, alpha=a3)

    out = np.asarray(canvas.convert("RGB"), np.float32)
    fade = min(1.0, max(0.0, (LENGTH - t) / 0.6))     # fade to black at the end
    return np.clip(out * fade, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--audio")
    ap.add_argument("--still", type=float, help="render one frame at this time to a PNG instead")
    a = ap.parse_args()

    if a.still is not None:
        Image.fromarray(frame(a.still)).save(a.out)
        return

    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if a.audio:
        cmd += ["-i", a.audio, "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", a.out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(LENGTH * FPS)
    for i in range(n):
        p.stdin.write(frame(i / FPS).tobytes())
    p.stdin.close()
    p.wait()
    print(f"wrote {a.out} ({n} frames, {LENGTH:.0f}s)")


if __name__ == "__main__":
    main()
