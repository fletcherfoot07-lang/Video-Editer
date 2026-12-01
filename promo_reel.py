#!/usr/bin/env python3
"""
Jesters Nightclub Christmas party reel (motion graphics, styled on the club's
own promo graphics in assets/jesters/ref_*.png).

  * 9:16 vertical, 1080x1920, 30 fps, 15 s, original 124 BPM house track
  * one continuous navy dot-grid background with drifting snowflakes; the
    logo and socials stay on screen, so scenes flow into each other
  * text animates in with masked rises, letter staggers, a neon write-on
    and unfolding gold ribbons
  * interactive feel: beat zoom-punches, drop shake, whip-pan transitions,
    audio-reactive equaliser, and Instagram-style moments (a poll that gets
    voted on, a tap on the gold card that bursts sparkles, BOOK NOW pressed)

Scenes (beats of 0.484 s, drop at 7.74 s):
  0.0  Christmas Party - Friday 11th December - Deck the Balls
  3.9  A Winter Wonderland awaits (venue photos)
  7.7  Up for grabs: 100 Gold Card giveaway (drop)
  11.6 Don't miss out - BOOK NOW

Usage:
  python3 extract_assets.py          # once: cut logo/card/photos from the refs
  python3 promo_reel.py -o output/jesters_xmas_reel.mp4 --audio audio/generated/xmas_house.wav
  python3 promo_reel.py --still 9.0 -o frame.png
"""
import argparse, math, subprocess
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
LENGTH = 15.0
BEAT = 60 / 124
DROP = 16 * BEAT                                 # 7.742 s

A = "assets/"
ANTON = A + "fonts/Anton-Regular.ttf"
BEBAS = A + "fonts/BebasNeue-Regular.ttf"
SCRIPT = A + "fonts/GreatVibes-Regular.ttf"
MONT = A + "fonts/Montserrat.ttf"

WHITE = (255, 255, 255)
BLUE = (110, 170, 245)
RED = (240, 40, 50)
GOLD_TOP = (255, 236, 178)
GOLD_BOT = (196, 132, 30)
BROWN = (40, 22, 6)

rng = np.random.default_rng(5)


# ------------------------------------------------------------------ easing
def clamp(x):
    return min(max(x, 0.0), 1.0)


def ease_out(x):
    return 1 - (1 - clamp(x)) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def ease_back(x):
    x = clamp(x)
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


# ------------------------------------------------------------------ fonts / sprites
@lru_cache(None)
def font(path, size, weight=None):
    f = ImageFont.truetype(path, size)
    if weight:
        f.set_variation_by_name(weight)
    return f


def with_alpha(img, a):
    if a >= 0.999:
        return img
    img = img.copy()
    img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
    return img


def add_glow(img, color, radius, strength=1.0):
    """Pad the sprite and put a soft coloured glow underneath it."""
    pad = radius * 2
    out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad))
    g = Image.new("RGBA", out.size, color + (0,))
    a = Image.new("L", out.size)
    a.paste(img.getchannel("A"), (pad, pad))
    a = a.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * 1.6 * strength)))
    g.putalpha(a)
    out.alpha_composite(g)
    out.alpha_composite(img, (pad, pad))
    return out


def gradient_fill(mask, top, bottom):
    h = mask.height
    y = np.linspace(0, 1, h)[:, None, None]
    rgb = np.array(top, float) * (1 - y) + np.array(bottom, float) * y
    rgb = np.broadcast_to(rgb, (h, mask.width, 3)).astype(np.uint8)
    img = Image.fromarray(np.ascontiguousarray(rgb), "RGB").convert("RGBA")
    img.putalpha(mask)
    return img


@lru_cache(None)
def text(txt, path, size, fill=WHITE, weight=None, tracking=0, gold=False,
         glow=None, glow_r=0, glow_s=1.0):
    f = font(path, size, weight)
    asc, desc = f.getmetrics()
    chars = list(txt) if tracking else [txt]
    widths = [f.getlength(c) for c in chars]
    tw = int(sum(widths) + tracking * (len(chars) - 1)) + 40
    mask = Image.new("L", (tw, asc + desc + 40))
    d = ImageDraw.Draw(mask)
    x = 20
    for c, w in zip(chars, widths):
        d.text((x, 20), c, font=f, fill=255)
        x += w + tracking
    mask = mask.crop(mask.getbbox())
    if gold:
        img = gradient_fill(mask, GOLD_TOP, GOLD_BOT)
    else:
        img = Image.new("RGBA", mask.size, fill + (0,))
        img.putalpha(mask)
    if glow:
        img = add_glow(img, glow, glow_r, glow_s)
    return img


def shine(img, p, width=0.18, strength=0.75):
    """Diagonal light sweep across a sprite; p runs 0..1 across it."""
    a = np.asarray(img, np.float32).copy()
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    u = (xx + yy * 0.5) / (w + h * 0.5)
    band = np.exp(-((u - (p * 1.4 - 0.2)) / width) ** 2 * 4) * strength
    a[..., :3] += (255 - a[..., :3]) * band[..., None]
    return Image.fromarray(a.astype(np.uint8), "RGBA")


@lru_cache(None)
def ribbon(label, w, h=128, size=112):
    notch = 46
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).polygon(
        [(0, 0), (w, 0), (w - notch, h / 2), (w, h), (0, h), (notch, h / 2)], fill=255)
    img = gradient_fill(mask, (250, 214, 120), (186, 128, 34))
    # darker ends like a folded ribbon
    a = np.asarray(img, np.float32).copy()
    x = np.abs(np.linspace(-1, 1, w))[None, :, None]
    a[..., :3] *= 1 - 0.25 * x ** 6
    img = Image.fromarray(a.astype(np.uint8), "RGBA")
    t = text(label, BEBAS, size, BROWN)
    img.alpha_composite(t, ((w - t.width) // 2, (h - t.height) // 2 + 2))
    return add_glow(img, (255, 190, 70), 18, 0.5)


@lru_cache(None)
def asset(name):
    return Image.open(A + "jesters/" + name).convert("RGBA")


@lru_cache(None)
def logo(width):
    im = asset("logo.png")
    return im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)


def photo(name, w, h, zoom):
    """Rounded photo with gold border + glow; zoom gives a slow Ken Burns push."""
    src = asset(name).convert("RGB")
    s = max(w / src.width, h / src.height) * zoom
    r = src.resize((int(src.width * s) + 1, int(src.height * s) + 1), Image.BILINEAR)
    x0, y0 = (r.width - w) // 2, (r.height - h) // 2
    r = r.crop((x0, y0, x0 + w, y0 + h)).convert("RGBA")
    m = Image.new("L", (w, h))
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], 30, fill=255)
    r.putalpha(m)
    ImageDraw.Draw(r).rounded_rectangle([0, 0, w - 1, h - 1], 30, outline=(250, 206, 96), width=7)
    return add_glow(r, (255, 190, 70), 22, 0.6)


@lru_cache(None)
def snowflake(size, color):
    s = size * 3
    img = Image.new("RGBA", (s, s))
    d = ImageDraw.Draw(img)
    c, lw = s / 2, max(3, s // 14)
    for k in range(6):
        a = k * math.pi / 3
        ex, ey = c + math.cos(a) * c * 0.92, c + math.sin(a) * c * 0.92
        d.line([(c, c), (ex, ey)], fill=color, width=lw)
        for f in (0.45, 0.7):
            bx, by = c + math.cos(a) * c * f, c + math.sin(a) * c * f
            for side in (-1, 1):
                b = a + side * 0.75
                L = c * (0.32 if f < 0.6 else 0.24)
                d.line([(bx, by), (bx + math.cos(b) * L, by + math.sin(b) * L)], fill=color, width=lw)
    return img.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------------ background
def make_bg():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.42) / H) ** 2 * 0.6)
    k = np.clip(r / 0.75, 0, 1)[..., None]
    bg = np.array((20, 30, 72), np.float32) * (1 - k) + np.array((4, 6, 16), np.float32) * k
    img = Image.fromarray(bg.astype(np.uint8)).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(18, H, 48):                     # dot grid like the posters
        for x in range(18, W, 48):
            d.ellipse([x - 1.6, y - 1.6, x + 1.6, y + 1.6], fill=(200, 210, 235, 90))
    return img


BG = None
FLAKES = [  # x, y, size, colour, phase
    (95, 300, 84, BLUE, 0.0), (985, 260, 70, WHITE, 1.3), (1005, 1545, 80, BLUE, 2.1),
    (75, 1520, 60, WHITE, 3.2), (150, 1750, 50, BLUE, 4.0), (950, 1860, 56, WHITE, 5.1)]
SNOW = np.column_stack([rng.uniform(0, W, 70), rng.uniform(0, H, 70),
                        rng.uniform(1.5, 4.5, 70), rng.uniform(40, 110, 70), rng.uniform(0, 6.3, 70)])


def background(t):
    img = BG.copy()
    bounce = 1 + (0.22 if t >= DROP else 0.1) * max(0.0, 1 - ((t / BEAT) % 1) / 0.4)
    for x, y, s, c, ph in FLAKES:
        f = snowflake(s, c).rotate(t * 12 + ph * 40, Image.BICUBIC)
        f = f.resize((int(f.width * bounce), int(f.height * bounce)), Image.BILINEAR)
        img.alpha_composite(f, (int(x - f.width / 2), int(y - f.height / 2 + math.sin(t * 1.2 + ph) * 12)))
    d = ImageDraw.Draw(img, "RGBA")
    for x, y, r, v, ph in SNOW:
        yy = (y + v * t) % (H + 20) - 10
        xx = x + math.sin(t + ph) * 18
        d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 255, 255, 110))
    return img


# ------------------------------------------------------------------ animation
def show(canvas, spr, cx, cy, t, t_in, t_out=None, anim="rise", dur=0.45, out_dur=0.3, scale=1.0):
    """Place a sprite centred on (cx, cy), animated in at t_in and out at t_out."""
    if t < t_in or spr is None:
        return
    p = (t - t_in) / dur
    q = ease_in_out((t - t_out) / out_dur) if t_out is not None and t > t_out else 0.0
    if q >= 1:
        return
    e = ease_out(p)
    alpha, dy = 1 - q, -50 * q
    if scale != 1.0:
        spr = spr.resize((int(spr.width * scale), int(spr.height * scale)), Image.LANCZOS)
    w, h = spr.size
    x0, y0 = cx - w / 2, cy - h / 2 + dy
    if anim == "rise":                            # slides up from behind a mask line
        off = int((1 - e) * h * 0.9)
        if off >= h:
            return
        spr = spr.crop((0, 0, w, h - off))
        y0 += off
        alpha *= clamp(p * 2.5)
    elif anim == "fade":
        alpha *= e
        y0 += (1 - e) * 40
    elif anim == "pop":
        s = 0.55 + 0.45 * ease_back(p)
        spr = spr.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
        x0, y0 = cx - spr.width / 2, cy - spr.height / 2 + dy
        alpha *= clamp(p * 3)
    elif anim == "wipe":                          # neon write-on, left to right
        cut = int(w * ease_in_out(p))
        if cut <= 0:
            return
        spr = spr.crop((0, 0, cut, h))
        if p < 1.2:                               # neon flicker as it powers up
            alpha *= 0.55 + 0.45 * (math.sin(t * 90) > -0.3)
    elif anim == "unfold":
        sx = max(0.02, ease_out(p))
        spr = spr.resize((max(1, int(w * sx)), h), Image.LANCZOS)
        x0 = cx - spr.width / 2
        alpha *= clamp(p * 3)
    spr = with_alpha(spr, alpha)
    canvas.paste(spr, (int(x0), int(y0)), spr)


def stagger(canvas, txt, path, size, color, weight, tracking, cy, t, t_in, t_out=None, step=0.035):
    """Letters drop in one after another (the blue tracked headings)."""
    f = font(path, size, weight)
    widths = [f.getlength(c) for c in txt]
    total = sum(widths) + tracking * (len(txt) - 1)
    x = W / 2 - total / 2
    for i, (c, w) in enumerate(zip(txt, widths)):
        if c != " ":
            spr = text(c, path, size, color, weight)
            ci = t_in + i * step
            if t >= ci:
                e = ease_out((t - ci) / 0.35)
                q = ease_in_out((t - t_out) / 0.3) if t_out is not None and t > t_out else 0
                a = clamp((t - ci) / 0.2) * (1 - q)
                y = cy - spr.height / 2 - (1 - e) * 30 - 50 * q
                if a > 0:
                    s = with_alpha(spr, a)
                    canvas.paste(s, (int(x + (w - spr.width) / 2), int(y)), s)
        x += w + tracking


def socials(canvas, t, cy=1650):
    a = ease_out((t - 0.8) / 0.6)
    if a <= 0:
        return
    if t > LENGTH - 0.6:
        a *= clamp((LENGTH - t) / 0.6)
    ig = text("@clownsandjestersnightclub", MONT, 29, WHITE, "SemiBold")
    tk = text("@jestersnightclub87", MONT, 29, WHITE, "SemiBold")
    icon = 32
    row = Image.new("RGBA", (icon + 12 + ig.width + 44 + icon + 12 + tk.width, 60))
    d = ImageDraw.Draw(row)
    y0 = (60 - icon) // 2
    d.rounded_rectangle([1, y0, icon - 1, y0 + icon - 2], 11, outline=WHITE, width=4)
    d.ellipse([icon / 2 - 9, y0 + icon / 2 - 10, icon / 2 + 9, y0 + icon / 2 + 8], outline=WHITE, width=4)
    d.ellipse([icon - 12, y0 + 5, icon - 7, y0 + 10], fill=WHITE)
    row.alpha_composite(ig, (icon + 12, (60 - ig.height) // 2))
    x = icon + 12 + ig.width + 44
    note = text("♪", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
    row.alpha_composite(note, (x + (icon - note.width) // 2, (60 - note.height) // 2))
    row.alpha_composite(tk, (x + icon + 12, (60 - tk.height) // 2))
    if row.width > W - 160:
        row = row.resize((W - 160, int(row.height * (W - 160) / row.width)), Image.LANCZOS)
    row = with_alpha(row, a)
    canvas.paste(row, (int(W / 2 - row.width / 2), int(cy - row.height / 2 + (1 - a) * 30)), row)


# ------------------------------------------------------------------ interactive layer
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
NAVY = (20, 30, 72)
EQ = None                                         # per-frame spectrum, filled in main()


def beat_pulse(t, width=0.45):
    return max(0.0, 1 - ((t / BEAT) % 1) / width)


@lru_cache(None)
def emoji(ch, size):
    f = ImageFont.truetype(EMOJI, 109)
    img = Image.new("RGBA", (160, 160))
    ImageDraw.Draw(img).text((10, 10), ch, font=f, embedded_color=True)
    img = img.crop(img.getbbox())
    return img.resize((size, int(img.height * size / img.width)), Image.LANCZOS)


def spring(d, amount, start=-1):
    """Press/pop spring: start=-1 dips first (button press), start=1 pops first."""
    if d < 0 or d > 1.0:
        return 1.0
    return 1 + start * amount * math.exp(-d * 7) * math.cos(d * 17)


def tap(canvas, x, y, t, tt):
    """A finger-tap indicator: glides in, presses, sends out ripples."""
    d = t - tt
    if d < -0.45 or d > 0.7:
        return
    ov = Image.new("RGBA", canvas.size)
    dr = ImageDraw.Draw(ov)
    if d < 0:
        e = ease_out((d + 0.45) / 0.45)
        cx, cy, r, a = x + (1 - e) * 140, y + (1 - e) * 190, 36, e
    else:
        cx, cy = x, y
        r = 36 - 10 * clamp(d / 0.08) + 10 * clamp((d - 0.08) / 0.15)
        a = 1 - clamp((d - 0.3) / 0.4)
        for k in range(2):                       # ripples
            rd = d - k * 0.12
            if 0 < rd < 0.55:
                rr = 36 + rd / 0.55 * 150
                dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(255, 255, 255, int(200 * (1 - rd / 0.55))), width=6)
    dr.ellipse([cx - r - 6, cy - r - 6, cx + r + 6, cy + r + 6], fill=(255, 255, 255, int(70 * a)))
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, int(210 * a)))
    canvas.alpha_composite(ov)


def sparkles(canvas, x, y, t, tt, n=40, seed=0):
    d = t - tt
    if d < 0 or d > 1.1:
        return
    r = np.random.default_rng(seed)
    ang, sp = r.uniform(0, 2 * math.pi, n), r.uniform(350, 1100, n)
    size, spin = r.uniform(8, 22, n), r.uniform(-8, 8, n)
    col = [(255, 220, 120), WHITE, (255, 190, 70), BLUE]
    cidx = r.integers(0, 4, n)
    ov = Image.new("RGBA", canvas.size)
    dr = ImageDraw.Draw(ov)
    drag = (1 - math.exp(-d * 3.5)) / 3.5
    a = int(255 * (1 - d / 1.1) ** 1.3)
    for i in range(n):
        px = x + math.cos(ang[i]) * sp[i] * drag
        py = y + math.sin(ang[i]) * sp[i] * drag + 500 * d * d
        s, rot = size[i] * (1 - 0.5 * d), spin[i] * d
        pts = []
        for k in range(8):                        # 4-point star
            rr = s if k % 2 == 0 else s * 0.3
            th = rot + k * math.pi / 4
            pts.append((px + math.cos(th) * rr, py + math.sin(th) * rr))
        dr.polygon(pts, fill=col[cidx[i]] + (a,))
    canvas.alpha_composite(ov)


def poll(f):
    """Instagram-style poll sticker; f is the vote animation 0..1 after the tap."""
    w, h = 680, 330
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], 40, fill=(255, 255, 255, 250))
    title = text("WHO’S COMING?", MONT, 46, NAVY, "ExtraBold")
    img.alpha_composite(title, ((w - title.width) // 2, 34))
    opts = [("JUST ME", "\U0001F64B", 0.28), ("THE WHOLE SQUAD", "\U0001F389", 1.0)]
    for i, (label, em, share) in enumerate(opts):
        y0 = 120 + i * 100
        d.rounded_rectangle([30, y0, w - 30, y0 + 80], 40, fill=(234, 237, 246))
        fw = int((w - 60) * share * ease_out(f))
        if fw > 80:
            bar = gradient_fill(Image.new("L", (fw, 80), 255), (255, 226, 140), (220, 160, 50)) if i else \
                gradient_fill(Image.new("L", (fw, 80), 255), (190, 215, 250), (130, 175, 240))
            m = Image.new("L", (fw, 80))
            ImageDraw.Draw(m).rounded_rectangle([0, 0, fw - 1, 79], 40, fill=255)
            bar.putalpha(m)
            img.alpha_composite(bar, (30, y0))
        lt = text(label, MONT, 36, NAVY, "Bold")
        e = emoji(em, 46)
        img.alpha_composite(e, (60, y0 + (80 - e.height) // 2))
        img.alpha_composite(lt, (124, y0 + (80 - lt.height) // 2))
        if i == 1 and f > 0.6:
            ck = text("✓", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 52, NAVY)
            ck = with_alpha(ck, clamp((f - 0.6) / 0.3))
            img.alpha_composite(ck, (w - 30 - 30 - ck.width, y0 + (80 - ck.height) // 2))
    shadow = Image.new("RGBA", (w + 80, h + 80))
    sa = Image.new("L", shadow.size)
    ImageDraw.Draw(sa).rounded_rectangle([40, 52, w + 40, h + 52], 40, fill=150)
    shadow.putalpha(sa.filter(ImageFilter.GaussianBlur(18)))
    shadow.alpha_composite(img, (40, 40))
    return shadow


def eq_bars(canvas, t):
    """Audio-reactive equaliser along the bottom edge, driven by the actual track."""
    if EQ is None:
        return
    i = min(int(t * FPS), len(EQ) - 1)
    bands = EQ[i]
    n = len(bands)
    bw, gap = 20, 10
    x0 = (W - (n * bw + (n - 1) * gap)) / 2
    ov = Image.new("RGBA", canvas.size)
    dr = ImageDraw.Draw(ov)
    fade = clamp(t / 0.6) * (clamp((LENGTH - t) / 0.6) if t > LENGTH - 0.6 else 1)
    for k, v in enumerate(bands):
        hgt = 8 + v * 120
        x = x0 + k * (bw + gap)
        c = GOLD_TOP if k % 2 == 0 else BLUE
        dr.rounded_rectangle([x, 1905 - hgt, x + bw, 1905], 8, fill=c + (int(150 * fade),))
    canvas.alpha_composite(ov)


def load_eq(path, n_bands=26):
    import wave
    with wave.open(path) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    x = x.reshape(-1, ch).mean(1)
    edges = np.geomspace(40, 12000, n_bands + 1)
    freqs = np.fft.rfftfreq(2048, 1 / sr)
    win = np.hanning(2048)
    rows = []
    for i in range(int(LENGTH * FPS)):
        c = int(i / FPS * sr)
        seg = x[max(0, c - 1024): c + 1024]
        seg = np.pad(seg, (0, 2048 - len(seg)))
        mag = np.abs(np.fft.rfft(seg * win))
        rows.append([mag[(freqs >= a) & (freqs < b)].mean() if np.any((freqs >= a) & (freqs < b)) else 0
                     for a, b in zip(edges[:-1], edges[1:])])
    m = np.log1p(np.array(rows))
    m = (m - np.percentile(m, 20, 0)) / (np.percentile(m, 99, 0) - np.percentile(m, 20, 0) + 1e-6)
    return np.clip(m, 0, 1)


def camera(img, t):
    """Beat zoom-punches, a shake on the drop, and whip-pan transitions."""
    s = 1 + 0.018 * beat_pulse(t, 0.3) * (t > 1.3) + (0.022 * beat_pulse(t, 0.3) if t >= DROP else 0)
    if 0 <= t - DROP < 0.6:
        s += 0.09 * math.exp(-(t - DROP) * 6)
    dx = dy = 0
    if 0 <= t - DROP < 0.35:
        k = 1 - (t - DROP) / 0.35
        dx, dy = math.sin(t * 95) * 22 * k, math.cos(t * 80) * 22 * k
    if s > 1.001 or dx or dy:
        cw, ch = W / s, H / s
        x0, y0 = (W - cw) / 2 - dx, (H - ch) / 2 - dy
        img = img.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
    a = np.asarray(img, np.float32)
    for S in (S2, S4):                            # whip pans between scenes
        u = (t - S) / 0.16
        if -1 <= u <= 1:
            shift = int(-W * 0.55 * (1 + u) ** 2) if u < 0 else int(W * 0.55 * (1 - u) ** 2)
            a = np.roll(a, shift, axis=1)
            k = int(10 + 150 * (1 - abs(u)))
            c = np.cumsum(np.pad(a, ((0, 0), (k, 0), (0, 0)), mode="edge"), axis=1)
            a = (c[:, k:] - c[:, :-k]) / k
    return a


# ------------------------------------------------------------------ scenes
S2 = 8 * BEAT          # 3.87  winter wonderland
S3 = DROP              # 7.74  gold card
S4 = 24 * BEAT         # 11.61 book now
T_POLL = S2 + 2.75     # tap the poll
T_CARD = S3 + 2.3      # tap the gold card
T_BOOK = S4 + 2.0      # tap BOOK NOW


def frame(t):
    canvas = background(t)
    pulse = beat_pulse(t)
    big = pulse if t >= DROP else 0.4 * pulse

    # logo: pops in big in the middle, glides up to the header and bounces on the beat
    e = ease_in_out((t - 0.7) / 0.7)
    lw = int(330 - 100 * e + 10 * big)
    ly = 760 - (760 - 290) * e
    show(canvas, logo(lw), W / 2, ly, t, 0.05, None, "pop", dur=0.5)

    # --- scene 1: Christmas Party (whips out at S2)
    if t < S2:
        stagger(canvas, "FRIDAY 11TH DECEMBER", MONT, 44, BLUE, "ExtraBold", 14, 520, t, 1.0)
        show(canvas, text("CHRISTMAS", ANTON, 220), W / 2, 720, t, 1.3, scale=1 + 0.02 * big)
        show(canvas, text("PARTY", ANTON, 220), W / 2, 950, t, 1.5, scale=1 + 0.02 * big)
        show(canvas, text("Deck the Balls", SCRIPT, 175, RED, glow=RED, glow_r=16, glow_s=1.1 + 0.5 * pulse),
             W / 2, 1220, t, 2.0, None, "wipe", dur=0.8)
        show(canvas, text("Santa’s Grotto · 100 Gold Card Giveaway · Goodies", MONT, 36, WHITE, "Bold"),
             W / 2, 1410, t, 2.9, None, "fade")

    # --- scene 2: Winter Wonderland + poll sticker (fades into the stop before the drop)
    if S2 <= t < S3:
        o = S3 - 0.45
        show(canvas, text("A WINTER WONDERLAND", ANTON, 108), W / 2, 520, t, S2 + 0.05, o)
        show(canvas, text("awaits", SCRIPT, 165, RED, glow=RED, glow_r=14, glow_s=1.1 + 0.5 * pulse),
             W / 2, 655, t, S2 + 0.35, o, "wipe", dur=0.6)
        z = 1 + 0.06 * (t - S2)
        show(canvas, photo("photo_santa.png", 920, 368, z), W / 2, 950, t, S2 + 0.5, o, "pop", dur=0.5)
        show(canvas, photo("photo_grotto.png", 440, 236, z), 300, 1290, t, S2 + 0.9, o + 0.05, "pop", dur=0.5)
        show(canvas, photo("photo_bar.png", 440, 236, z), 780, 1290, t, S2 + 1.15, o + 0.1, "pop", dur=0.5)
        if t >= S2 + 2.1:
            p = poll(clamp((t - T_POLL) / 0.45)).rotate(3, Image.BICUBIC, expand=True)
            show(canvas, p, W / 2, 1390, t, S2 + 2.1, o + 0.1, "pop", dur=0.4,
                 scale=spring(t - T_POLL, 0.06))
        tap(canvas, W / 2 + 120, 1500, t, T_POLL)

    # --- scene 3 (drop): 100 Gold Card giveaway, card gets tapped (whips out at S4)
    if S3 <= t < S4:
        stagger(canvas, "UP FOR GRABS", MONT, 54, BLUE, "ExtraBold", 22, 510, t, S3)
        n = int(round(100 * ease_out((t - S3 - 0.1) / 0.8)))
        num = text(str(n), ANTON, 300, gold=True, glow=(255, 180, 60), glow_r=20, glow_s=0.5)
        show(canvas, num, W / 2, 740, t, S3, None, "pop", dur=0.4, scale=1 + 0.05 * pulse)
        card = asset("gold_card.png")
        cp = ease_out((t - S3 - 0.3) / 0.7)
        sweep = ((t - S3 - 1.0) % (4 * BEAT)) / (4 * BEAT * 0.6)
        if 0 <= t - T_CARD < 0.5:
            sweep = (t - T_CARD) / 0.5                # tap triggers a shine
        c = shine(card, sweep, strength=0.9) if 0 < sweep < 1 else card
        c = c.rotate((1 - cp) * 25 + math.sin(t * 2) * 1.5, Image.BICUBIC, expand=True)
        show(canvas, c, W / 2 + (1 - cp) * 500, 1090 + math.sin(t * 2.4) * 8, t, S3 + 0.3, None, "fade", dur=0.5,
             scale=spring(t - T_CARD, 0.12, start=1) * (1 + 0.02 * pulse))
        show(canvas, ribbon("GOLD CARD GIVEAWAY", 820), W / 2, 1420, t, S3 + 1.4, None, "unfold", dur=0.5)
        tap(canvas, W / 2 + 80, 1110, t, T_CARD)
        sparkles(canvas, W / 2 + 80, 1100, t, T_CARD, 46, seed=1)

    # --- scene 4: Book now, gets pressed
    if t >= S4:
        stagger(canvas, "DON’T MISS OUT", MONT, 54, BLUE, "ExtraBold", 22, 500, t, S4 + 0.05)
        sw = ((t - S4 - 0.6) % (4 * BEAT)) / (4 * BEAT * 0.6)
        press = spring(t - T_BOOK, 0.1)
        for word, y, d in (("BOOK", 715, 0.15), ("NOW", 960, 0.3)):
            spr = text(word, ANTON, 280, gold=True, glow=(255, 180, 60), glow_r=20, glow_s=0.45 + 0.4 * pulse)
            if 0 < sw < 1:
                spr = shine(spr, sw)
            yy = 838 + (y - 838) * press
            show(canvas, spr, W / 2, yy, t, S4 + d, None, "rise", scale=(1 + 0.03 * pulse) * press)
        show(canvas, text("Christmas Party", MONT, 64, WHITE, "Bold"), W / 2, 1160, t, S4 + 0.6, None, "fade")
        show(canvas, text("Friday 11th December", MONT, 68, BLUE, "Bold"), W / 2, 1245, t, S4 + 0.75, None, "fade")
        show(canvas, ribbon("100 GOLD CARD GIVEAWAY", 960, size=100), W / 2, 1390, t, S4 + 1.0, None, "unfold",
             dur=0.5, scale=1 + 0.015 * pulse)
        show(canvas, text("+ goodies for everyone with shots & cocktails", MONT, 34, WHITE, "SemiBold"),
             W / 2, 1515, t, S4 + 1.3, None, "fade")
        tap(canvas, W / 2 + 40, 860, t, T_BOOK)
        sparkles(canvas, W / 2, 840, t, T_BOOK + 0.05, 60, seed=2)

    socials(canvas, t)
    eq_bars(canvas, t)

    out = camera(canvas.convert("RGB"), t)
    if t >= DROP:                                 # soft gold flash on the drop
        f = max(0.0, 1 - (t - DROP) / 0.35) * 0.6
        out = out * (1 - f) + np.array((255, 236, 190)) * f
    if DROP - 0.25 < t < DROP:                    # dip into the stop before the drop
        out *= 0.55 + 0.45 * (DROP - t) / 0.25
    out *= clamp((LENGTH - t) / 0.6) if t > LENGTH - 0.6 else 1.0
    out *= clamp(t / 0.25)                        # fade up from black
    return np.clip(out, 0, 255).astype(np.uint8)


def main():
    global BG, EQ
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--audio")
    ap.add_argument("--still", type=float, help="render one frame at this time to a PNG instead")
    a = ap.parse_args()
    BG = make_bg()
    if a.audio:
        EQ = load_eq(a.audio)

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
