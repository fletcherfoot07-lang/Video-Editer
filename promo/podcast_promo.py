#!/usr/bin/env python3
"""
"Redefining the Blueprint" podcast promo reel: 1080x1920, 30 fps.

Pipeline:
  1. build_speech.py  cuts the dialogue from the EDL into one speech track
  2. prep_footage.py  cuts each EDL entry to a 1080x1920 30fps intermediate
  3. this script      renders the motion graphics over the footage frame by
                      frame, builds the music bed and muxes the final file

Usage:
  python3 podcast_promo.py SEGS_DIR SPEECH_WAV OUT.mp4 [--preview T0 T1]

Story / graphics:
  0.0  "Wake up, clock in, clock out, repeat" in a blueprint look (blue
       duotone, grid, technical labels, a running 09:00 -> 17:00 clock), the
       four steps stack up as a numbered spec list
  5.45 glitch + flash into full colour, music drops
  8.1  "is the 9-5 DEAD?": giant 9-5, struck through, DEAD? stamp
  9.7  kinetic captions + a checklist of what people are building
  15.4 "on this podcast...": captions + a line chart of the wins and downs
  24.5 title card: REDEFINING / THE BLUEPRINT / OUT SOON
"""
import argparse, os, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from edl import EDL, timeline
import promo_music

W, H, FPS = 1080, 1920, 30
HERE = os.path.dirname(os.path.abspath(__file__))

# palette: the studio's red walls + a "blueprint" blue
RED = (226, 20, 46)
BLUE = (36, 86, 255)
NAVY = (8, 26, 78)
PAPER = (214, 230, 255)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)

ANTON = os.path.join(HERE, "fonts", "Anton-Regular.ttf")
INTER = "/usr/share/fonts/opentype/inter/Inter-Black.otf"
INTER_B = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
MONO = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf"

STARTS, LENGTH = timeline()
DROP = STARTS[1]             # "But more and more..." -> colour + beat
TITLE = 24.56                # "redefining" -> title card + impact
BREAK = STARTS[5]            # music breaks down into the title
FOOTAGE_END = STARTS[5] + (EDL[5][2] - EDL[5][1])

# face position in each segment (zoom anchor), measured from stills
FACE = [(560, 720), (460, 820), (580, 680), (600, 660), (570, 620), (520, 700)]

_fonts = {}


def font(path, size):
    k = (path, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(path, size)
    return _fonts[k]


# ------------------------------------------------------------------ easing
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(p):
    p = clamp(p)
    return 1 - (1 - p) ** 3


def ease_in_out(p):
    p = clamp(p)
    return 3 * p * p - 2 * p * p * p


def back_out(p, s=2.2):
    p = clamp(p)
    p -= 1
    return 1 + (s + 1) * p ** 3 + s * p ** 2


def prog(t, t0, dur):
    return clamp((t - t0) / dur)


# ------------------------------------------------------------- text sprites
_sprites = {}


def sprite(text, path, size, fill=WHITE, stroke=0, stroke_fill=BLACK, shadow=True):
    """Text rendered once to a tight RGBA image (with optional stroke and soft
    drop shadow); cached."""
    k = (text, path, size, fill, stroke, stroke_fill, shadow)
    if k in _sprites:
        return _sprites[k]
    f = font(path, size)
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    pad = 30
    w, h = r - l + 2 * pad, b - t + 2 * pad
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    d.text((pad - l, pad - t), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    if shadow:
        a = img.split()[3].filter(ImageFilter.GaussianBlur(10)).point(lambda v: v * 0.55)
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh.putalpha(a)
        sh = sh.transform((w, h), Image.AFFINE, (1, 0, -4, 0, 1, -8))
        img = Image.alpha_composite(sh, img)
    img.info["pad"] = pad
    _sprites[k] = img
    return img


def place(canvas, img, cx, cy, scale=1.0, alpha=1.0, angle=0.0, anchor="c"):
    """Paste an RGBA sprite centred (or left-anchored) at cx, cy."""
    if alpha <= 0.01 or scale <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BICUBIC)
    if angle:
        img = img.rotate(angle, Image.BICUBIC, expand=True)
    if alpha < 0.999:
        a = img.split()[3].point(lambda v: int(v * alpha))
        img = img.copy()
        img.putalpha(a)
    x = int(cx - (img.width / 2 if anchor == "c" else img.info.get("pad", 0) * scale))
    y = int(cy - img.height / 2)
    sx, sy = max(-x, 0), max(-y, 0)
    ex, ey = min(img.width, canvas.width - x), min(img.height, canvas.height - y)
    if ex <= sx or ey <= sy:
        return
    canvas.alpha_composite(img.crop((sx, sy, ex, ey)), (max(x, 0), max(y, 0)))


def text_width(text, path, size):
    l, _, r, _ = font(path, size).getbbox(text)
    return r - l


# ------------------------------------------------------------ captions
CAP_SIZE = 90
CAP_MAX_W = 940
CAP_Y = 1330
LINE_H = 118


def C(t_end, *lines):
    """A caption card. lines: list of [(word, t_appear, highlight), ...]"""
    return dict(end=t_end, lines=lines, start=min(w[1] for ln in lines for w in ln))


def w(text, t, hl=False):
    return (text, t, hl)


CAPTIONS = [
    C(5.40, [w("THAT'S", 3.18), w("THE", 3.38), w("BLUEPRINT", 3.50, True)],
            [w("WE'RE", 3.78), w("ALL", 4.34), w("SOLD", 4.56), w("ON.", 4.86)]),
    C(6.82, [w("BUT", 5.58), w("MORE", 5.68), w("AND", 5.92), w("MORE", 6.02)],
            [w("YOUNG", 6.18), w("PEOPLE", 6.36, True)]),
    C(8.08, [w("ARE", 6.84), w("REALLY", 7.32)], [w("ASKING...", 7.54, True)]),
    C(11.36, [w("PEOPLE", 9.76), w("MY", 10.14), w("AGE", 10.34, True)],
             [w("ARE", 10.64), w("STARTING", 10.84), w("THEIR", 11.22)]),
    C(12.18, [w("OWN", 11.38), w("BRANDS", 11.56, True)]),
    C(13.24, [w("STARTING", 12.20)], [w("SIDE", 12.66, True), w("HUSTLES", 12.92, True)]),
    C(14.10, [w("AND", 13.26), w("RUNNING", 13.50)], [w("BUSINESSES", 13.80, True)]),
    C(15.34, [w("FROM", 14.12), w("THEIR", 14.58), w("PHONE.", 14.82, True)]),
    C(16.08, [w("ON", 15.52), w("THIS", 15.64)], [w("PODCAST", 15.84, True)]),
    C(18.32, [w("I", 16.10), w("SIT", 16.56), w("DOWN", 16.78), w("WITH", 17.04)],
             [w("PEOPLE", 17.20), w("WHO", 17.50), w("HAVE", 17.80)],
             [w("DONE", 17.94, True), w("IT", 18.12, True)]),
    C(20.20, [w("TO", 18.34), w("TALK", 18.68), w("ABOUT", 18.92)],
             [w("THE", 19.20), w("WINS,", 19.36, True)]),
    C(20.60, [w("THE", 20.22), w("DOWNS", 20.28, True)]),
    C(21.86, [w("AND", 20.62), w("JUST", 20.96), w("THE", 21.12)],
             [w("REAL", 21.32, True), w("STORY", 21.50, True)]),
    C(23.00, [w("OF", 21.88), w("THEIR", 22.20)], [w("JOURNEY.", 22.44, True)]),
    C(24.50, [w("THIS", 23.96), w("IS...", 24.30)]),
]


def draw_caption(cv, t, cap, y_center=CAP_Y):
    if not (cap["start"] - 0.01 <= t < cap["end"]):
        return
    out = 1 - prog(t, cap["end"] - 0.07, 0.07)           # quick fade out
    n = len(cap["lines"])
    gap = 26
    for li, line in enumerate(cap["lines"]):
        y = y_center + (li - (n - 1) / 2) * LINE_H
        widths = [text_width(x[0], INTER, CAP_SIZE) for x in line]
        total = sum(widths) + gap * (len(line) - 1)
        fit = min(1.0, CAP_MAX_W / total)              # shrink long lines to fit
        widths = [ww * fit for ww in widths]
        total *= fit
        x = W / 2 - total / 2
        for (txt, ta, hl), ww in zip(line, widths):
            p = (t - ta) / 0.14
            if p >= 0:
                s = (0.55 + 0.45 * back_out(p)) * fit
                a = clamp(p * 3) * out
                cx = x + ww / 2
                if hl:
                    bp = ease_out(prog(t, ta, 0.12))
                    bw, bh = ww + 34 * fit, (CAP_SIZE + 22) * fit
                    box = Image.new("RGBA", (int(bw * bp) + 1, int(bh)), BLUE + (int(255 * a),))
                    cv.alpha_composite(box, (int(cx - bw / 2), int(y - bh / 2 + 4)))
                    spr = sprite(txt, INTER, CAP_SIZE, WHITE, 0, shadow=False)
                else:
                    spr = sprite(txt, INTER, CAP_SIZE, WHITE, 7, BLACK)
                place(cv, spr, cx, y, s, a)
            x += ww + gap * fit


# --------------------------------------------------------- blueprint look
def blueprint_grid(alpha=1.0, reveal=1.0):
    g = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(g)
    a1, a2 = int(55 * alpha), int(120 * alpha)
    for x in range(0, W + 1, 60):
        major = x % 300 == 0
        d.line([(x, 0), (x, int(H * reveal))], fill=PAPER + ((a2 if major else a1),), width=2 if major else 1)
    for y in range(0, H + 1, 60):
        major = y % 300 == 0
        d.line([(0, y), (int(W * reveal), y)], fill=PAPER + ((a2 if major else a1),), width=2 if major else 1)
    return g


GRID = None


def duotone(arr):
    """Blueprint duotone: luminance mapped from navy to pale blue."""
    lum = (arr[..., 0] * 0.3 + arr[..., 1] * 0.59 + arr[..., 2] * 0.11) / 255.0
    lum = np.clip((lum - 0.08) * 1.35, 0, 1)[..., None]
    lo, hi = np.array(NAVY, np.float32), np.array(PAPER, np.float32)
    return lo + (hi - lo) * lum


def corner_marks(d, box, length=46, width=5, fill=WHITE):
    x0, y0, x1, y1 = box
    for (x, y, sx, sy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        d.line([(x, y), (x + sx * length, y)], fill=fill, width=width)
        d.line([(x, y), (x, y + sy * length)], fill=fill, width=width)


INTRO_STEPS = [("WAKE UP", 0.00), ("CLOCK IN", 1.10), ("CLOCK OUT", 1.82), ("REPEAT", 2.42)]


def draw_intro(cv, t):
    d = ImageDraw.Draw(cv)
    out = 1 - prog(t, DROP - 0.12, 0.12)
    # frame + labels
    corner_marks(d, (50, 120, W - 50, H - 150), fill=PAPER + (int(230 * out),))
    lab = sprite("FIG.01 — THE STANDARD BLUEPRINT", MONO, 34, PAPER, shadow=False)
    place(cv, lab, 80, 190, 1, out * ease_out(prog(t, 0.1, 0.3)), anchor="l")
    # 09:00 -> 17:00 clock, accelerating
    p = clamp(t / (DROP - 0.3)) ** 1.6
    mins = 9 * 60 + int(p * 8 * 60)
    clock = sprite(f"{mins // 60:02d}:{mins % 60:02d}", MONO, 88, WHITE, shadow=False)
    place(cv, clock, W - 80 - clock.width + 30, 300, 1, out, anchor="l")
    place(cv, sprite("SHIFT", MONO, 30, PAPER, shadow=False), W - 80 - clock.width + 30, 235, 1, out, anchor="l")
    # time bar under the clock
    d.rectangle([W - 380, 360, W - 80, 368], fill=PAPER + (int(80 * out),))
    d.rectangle([W - 380, 360, W - 380 + int(300 * p), 368], fill=WHITE + (int(255 * out),))

    # numbered step list stacking up; slides away before the caption
    leave = ease_in_out(prog(t, 3.02, 0.22))
    if leave < 1:
        y0 = 1040
        for i, (txt, ta) in enumerate(INTRO_STEPS):
            if t < ta:
                break
            pp = (t - ta) / 0.16
            active = i == len([s for s in INTRO_STEPS if s[1] <= t]) - 1
            s = (1.35 - 0.35 * ease_out(pp)) if active else 1.0
            a = clamp(pp * 3) * (1.0 if active else 0.42)
            y = y0 + i * 165
            x = 90 - leave * 1100
            place(cv, sprite(f"0{i + 1}", MONO, 40, PAPER, shadow=False), x, y - 38, 1, a, anchor="l")
            spr = sprite(txt, ANTON, 150, WHITE, 0)
            place(cv, spr, x + 80 + (spr.width * (s - 1)) * 0.0, y, s, a, anchor="l")
            if txt == "REPEAT" and active:        # spinning loop arrow
                ang = -(t - ta) * 540
                r = 52
                cx, cy = x + 80 + spr.width - 30 + 70, y
                arc = Image.new("RGBA", (r * 2 + 20, r * 2 + 20))
                ad = ImageDraw.Draw(arc)
                ad.arc([10, 10, 10 + 2 * r, 10 + 2 * r], 30, 330, fill=WHITE, width=14)
                ad.polygon([(10 + 2 * r - 12, r + 10 - 34), (10 + 2 * r + 18, r + 10 - 34),
                            (10 + 2 * r + 3, r + 10 - 6)], fill=WHITE)
                place(cv, arc.rotate(ang, Image.BICUBIC), cx, cy, 1, a)


# ------------------------------------------------------------ 9-5 DEAD?
def draw_nine_five(cv, t):
    if not (8.10 <= t < STARTS[2] + 0.05):
        return
    out = 1 - prog(t, STARTS[2] - 0.08, 0.1)
    place(cv, sprite("IS THE", INTER, 76, WHITE, 6), W / 2, 1010, 0.6 + 0.4 * back_out((t - 8.14) / 0.14),
          clamp((t - 8.14) * 8) * out)
    if t >= 8.48:
        pp = (t - 8.48) / 0.18
        s = 1.6 - 0.6 * ease_out(pp)
        nf = sprite("9–5", ANTON, 430, WHITE, 0)
        place(cv, nf, W / 2, 1290, s, clamp(pp * 3) * out)
        if t >= 9.00:                                       # strike-through
            sp = ease_out(prog(t, 9.0, 0.14))
            d = ImageDraw.Draw(cv)
            hw = nf.width / 2 - 20
            d.line([(W / 2 - hw, 1330), (W / 2 - hw + 2 * hw * sp, 1330 - 70 * sp)],
                   fill=RED + (int(255 * out),), width=30)
    if t >= 9.00:
        pp = (t - 9.00) / 0.16
        s = 2.2 - 1.2 * ease_out(pp)
        st = Image.new("RGBA", (520, 190))
        sd = ImageDraw.Draw(st)
        sd.rectangle([0, 0, 519, 189], fill=RED)
        sd.rectangle([10, 10, 509, 179], outline=WHITE, width=6)
        txt = sprite("DEAD?", ANTON, 140, WHITE, 0, shadow=False)
        st.alpha_composite(txt, ((520 - txt.width) // 2, (190 - txt.height) // 2 - 4))
        place(cv, st, W / 2 + 40, 1600, s, clamp(pp * 4) * out, angle=7)


# --------------------------------------------------------- checklist chips
CHIPS = [("OWN BRAND", 11.56), ("SIDE HUSTLE", 12.66), ("BUSINESS", 13.80), ("ALL FROM A PHONE", 14.82)]


def draw_chips(cv, t):
    if not (11.5 <= t < STARTS[3]):
        return
    out = 1 - prog(t, STARTS[3] - 0.15, 0.15)
    for i, (txt, ta) in enumerate(CHIPS):
        if t < ta:
            continue
        p = ease_out((t - ta) / 0.22)
        f = font(MONO, 34)
        tw = text_width("✓ " + txt, MONO, 34)
        chip = Image.new("RGBA", (tw + 50, 66))
        cd = ImageDraw.Draw(chip)
        cd.rounded_rectangle([0, 0, tw + 49, 65], 33, fill=(255, 255, 255, 235))
        cd.rounded_rectangle([8, 8, 58, 57], 25, fill=BLUE)
        cd.text((20, 9), "✓", font=f, fill=WHITE)
        cd.text((70, 10), txt, font=f, fill=BLACK)
        x = W - 60 - chip.width + (1 - p) * 500
        place(cv, chip, x, 300 + i * 86, 1, p * out, anchor="l")


# --------------------------------------------------------- wins/downs chart
CHART = [(18.9, 0.25), (19.45, 0.75), (19.9, 0.62), (20.35, 0.08), (20.9, 0.3),
         (21.5, 0.55), (22.1, 0.5), (22.7, 0.95)]


def draw_chart(cv, t):
    if not (18.9 <= t < STARTS[5]):
        return
    out = 1 - prog(t, STARTS[5] - 0.2, 0.2)
    x0, x1, y0, y1 = 110, 970, 1760, 1530           # y0 bottom, y1 top
    pts = [(x0 + (x1 - x0) * i / (len(CHART) - 1), y0 + (y1 - y0) * v) for i, (_, v) in enumerate(CHART)]
    d = ImageDraw.Draw(cv)
    al = int(255 * out)
    shown = [pts[0]]
    for i in range(1, len(CHART)):
        ta, tb = CHART[i - 1][0], CHART[i][0]
        if t >= tb:
            shown.append(pts[i])
        elif t > ta:
            f = (t - ta) / (tb - ta)
            shown.append((pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * f,
                          pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * f))
            break
    if len(shown) > 1:
        d.line(shown, fill=(0, 0, 0, int(90 * out)), width=24, joint="curve")
        d.line(shown, fill=WHITE + (al,), width=18, joint="curve")
        d.line(shown, fill=BLUE + (al,), width=10, joint="curve")
    hx, hy = shown[-1]
    d.ellipse([hx - 14, hy - 14, hx + 14, hy + 14], fill=BLUE + (al,), outline=WHITE + (al,), width=4)
    for (lbl, idx, dy) in [("WINS ▲", 1, -60), ("DOWNS ▼", 3, 56), ("THE REAL STORY", 7, -60)]:
        if t >= CHART[idx][0]:
            px, py = pts[idx]
            p = ease_out((t - CHART[idx][0]) / 0.2)
            tw = text_width(lbl, MONO, 34)
            spr = Image.new("RGBA", (tw + 36, 58))
            ImageDraw.Draw(spr).rounded_rectangle([0, 0, tw + 35, 57], 10, fill=BLUE)
            ImageDraw.Draw(spr).text((18, 29), lbl, font=font(MONO, 34), fill=WHITE, anchor="lm")
            px = min(max(px, spr.width / 2), W - spr.width / 2)
            place(cv, spr, px, py + dy - 20 * (1 - p), 1, p * out)


# -------------------------------------------------------------- brand bug
def draw_bug(cv, t):
    if not (DROP + 0.1 <= t < TITLE - 0.1):
        return
    p = ease_out(prog(t, DROP + 0.1, 0.35))
    out = 1 - prog(t, TITLE - 0.3, 0.2)
    a = p * out
    x = 60 - (1 - p) * 300
    sq = Image.new("RGBA", (78, 78))
    sd = ImageDraw.Draw(sq)
    sd.rectangle([0, 0, 77, 77], fill=BLUE)
    for g in range(13, 78, 13):
        sd.line([(g, 0), (g, 77)], fill=(255, 255, 255, 60))
        sd.line([(0, g), (77, g)], fill=(255, 255, 255, 60))
    sd.text((39, 39), "RTB", font=font(MONO, 26), fill=WHITE, anchor="mm")
    place(cv, sq, x + 39, 150, 1, a)
    place(cv, sprite("REDEFINING THE BLUEPRINT", INTER, 30, WHITE, 0), x + 98, 133, 1, a, anchor="l")
    place(cv, sprite("THE PODCAST", MONO, 24, WHITE, 0), x + 98, 170, 1, a * 0.85, anchor="l")


# -------------------------------------------------------------- title card
def draw_title(cv, t):
    if t < TITLE - 0.02:
        return
    d = ImageDraw.Draw(cv)
    # dark gradient from the bottom so the title reads over the footage
    gp = ease_out(prog(t, TITLE - 0.02, 0.35))
    grad = np.linspace(0, 1, 900) ** 1.4 * 235 * gp
    g = Image.fromarray(np.repeat(grad[:, None], W, 1).astype(np.uint8), "L")
    shade = Image.new("RGBA", (W, 900), (0, 0, 0, 255))
    shade.putalpha(g)
    cv.alpha_composite(shade, (0, H - 900))

    # NEW PODCAST tag, typed on
    tag = "NEW PODCAST"
    n = int(clamp((t - TITLE) / 0.35) * len(tag))
    if n:
        place(cv, sprite(tag[:n], MONO, 40, WHITE, 0), 90, 1118, 1, 1, anchor="l")
    # REDEFINING: letters drop in one by one
    word = "REDEFINING"
    f = font(ANTON, 190)
    x = 90
    for i, ch in enumerate(word):
        ta = TITLE + 0.03 + i * 0.035
        sp = sprite(ch, ANTON, 190, WHITE, 0)
        adv = f.getlength(ch)
        if t >= ta:
            p = (t - ta) / 0.2
            place(cv, sp, x - sp.info["pad"], 1305 - 120 * (1 - ease_out(p)), 1, clamp(p * 3), anchor="l")
        x += adv + 2
    # THE BLUEPRINT panel wipes in on "blueprint"
    tb = 25.30
    if t >= tb:
        p = ease_out((t - tb) / 0.28)
        pw, ph = 900, 210
        panel = Image.new("RGBA", (pw, ph))
        pd = ImageDraw.Draw(panel)
        pd.rectangle([0, 0, pw - 1, ph - 1], fill=BLUE)
        for gx in range(0, pw, 30):
            pd.line([(gx, 0), (gx, ph)], fill=(255, 255, 255, 70 if gx % 150 else 130), width=1)
        for gy in range(0, ph, 30):
            pd.line([(0, gy), (pw, gy)], fill=(255, 255, 255, 70 if gy % 150 else 130), width=1)
        txt = sprite("THE BLUEPRINT", ANTON, 146, WHITE, 0)
        panel.alpha_composite(txt, ((pw - txt.width) // 2, (ph - txt.height) // 2 - 2))
        vis = panel.crop((0, 0, max(1, int(pw * p)), ph))
        cv.alpha_composite(vis, (90, 1395))
        corner_marks(d, (78, 1383, 90 + pw + 12, 1395 + ph + 12), 36, 5, WHITE + (int(255 * p),))
        dim = sprite("← 1:1 · FIG.02 — THE NEW BLUEPRINT →", MONO, 28, PAPER, 0)
        place(cv, dim, 90, 1650, 1, p, anchor="l")
    # OUT SOON stamp
    to = 25.80
    if t >= to:
        pp = (t - to) / 0.16
        s = 2.0 - 1.0 * ease_out(pp)
        st = Image.new("RGBA", (420, 120))
        sd = ImageDraw.Draw(st)
        sd.rectangle([0, 0, 419, 119], fill=WHITE)
        tx = sprite("OUT SOON", ANTON, 92, BLACK, 0, shadow=False)
        st.alpha_composite(tx, ((420 - tx.width) // 2, (120 - tx.height) // 2 - 2))
        place(cv, st, 90 + 210, 1760, s, clamp(pp * 4), angle=-3 * (1 - ease_out(pp)))


# ------------------------------------------------------------------ video
def seg_reader(path):
    p = subprocess.Popen(["ffmpeg", "-v", "quiet", "-i", path, "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    n = W * H * 3
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    p.wait()


def zoom_frame(img, z, anchor, shake=(0, 0)):
    if z <= 1.001 and shake == (0, 0):
        return img
    ax, ay = anchor
    cw, ch = W / z, H / z
    x0 = clamp(ax - (ax / W) * cw + shake[0], 0, W - cw)
    y0 = clamp(ay - (ay / H) * ch + shake[1], 0, H - ch)
    return img.transform((W, H), Image.EXTENT, (x0, y0, x0 + cw, y0 + ch), Image.BILINEAR)


# zoom punches: (time, amount) - a quick push that eases back out
PUNCH = [(s, 0.10) for s in STARTS[1:]] + [(9.00, 0.12), (11.56, 0.05), (19.36, 0.05),
                                           (20.28, 0.05), (TITLE, 0.08)]
STEP_ZOOM = [(0.0, 1.0), (1.10, 1.08), (1.82, 1.16), (2.42, 1.26), (3.18, 1.06)]
SHAKES = [DROP, 9.00, TITLE, 25.80]


def camera(t, seg):
    """Zoom level and shake offset at time t."""
    if seg == 0:
        z = [zv for ts, zv in STEP_ZOOM if ts <= t][-1]
    else:
        z = 1.0 + 0.06 * (t - STARTS[seg]) / (EDL[seg][2] - EDL[seg][1])   # slow push-in
    for ts, amt in PUNCH:
        if ts <= t < ts + 0.4:
            z += amt * (1 - ease_out((t - ts) / 0.35))
    for ts, amt in [(s, 0.06) for s, _ in STEP_ZOOM[1:4]]:
        if ts <= t < ts + 0.25:
            z += amt * (1 - ease_out((t - ts) / 0.2))
    sh = (0, 0)
    for ts in SHAKES:
        if ts <= t < ts + 0.25:
            k = (1 - (t - ts) / 0.25) * 22
            sh = (k * np.sin(t * 91), k * np.cos(t * 77))
    return z, sh


def glitch(arr, t, t0, dur=0.3):
    """RGB split + horizontal slice displacement + flash around a cut."""
    p = (t - t0) / dur
    if not (-0.35 <= p < 1):
        return arr
    k = 1 - abs(p) if p < 0 else 1 - p
    rng = np.random.default_rng(int(t * 1000))
    out = arr.copy()
    sh = int(40 * k)
    out[..., 0] = np.roll(arr[..., 0], sh, 1)
    out[..., 2] = np.roll(arr[..., 2], -sh, 1)
    for _ in range(int(10 * k)):
        y = rng.integers(0, H - 120)
        h = rng.integers(20, 120)
        out[y:y + h] = np.roll(out[y:y + h], int(rng.integers(-160, 160) * k), 1)
    if abs(t - t0) < 1.5 / FPS:                               # 2-frame flash
        out = (out * 0.25 + 255 * 0.75).astype(np.uint8)
    return out


# ------------------------------------------------------------------ main
def render(segs_dir, speech, out, t_range=None):
    global GRID
    GRID = blueprint_grid()
    n_frames = int(round(LENGTH * FPS))
    f0, f1 = (0, n_frames) if not t_range else (int(t_range[0] * FPS), int(t_range[1] * FPS))
    tmp = tempfile.mkdtemp()
    vid = os.path.join(tmp, "v.mp4")
    enc = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-vf", "eq=contrast=1.08:saturation=1.12:brightness=-0.01",
        "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", vid],
        stdin=subprocess.PIPE)

    readers = [None] * len(EDL)
    pos = [-1] * len(EDL)
    last = None
    for fi in range(n_frames):
        t = fi / FPS
        seg = max(i for i, s in enumerate(STARTS) if s <= t + 1e-6)
        local = int(round((t - STARTS[seg]) * FPS))
        if readers[seg] is None:
            readers[seg] = seg_reader(os.path.join(segs_dir, f"seg{seg}.mp4"))
        if t < FOOTAGE_END:
            r = readers[seg]
            while pos[seg] < local:
                try:
                    last = next(r)
                except StopIteration:
                    pass
                pos[seg] += 1
        if fi < f0:
            continue
        if fi >= f1:
            break

        frame = last
        if t < DROP:                                         # blueprint section
            frame = duotone(frame).astype(np.uint8)
        img = Image.fromarray(frame)
        z, sh = camera(min(t, FOOTAGE_END - 1 / FPS), seg)
        img = zoom_frame(img, z, FACE[seg], sh)
        if t >= FOOTAGE_END:                                 # end hold: blur + darken
            p = ease_out(prog(t, FOOTAGE_END, 0.5))
            small = img.resize((W // 8, H // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(2 + 3 * p))
            img = Image.blend(img, small.resize((W, H), Image.BILINEAR), p)
            img = Image.blend(img, Image.new("RGB", (W, H)), 0.35 * p)
        cv = img.convert("RGBA")
        if t < DROP:
            cv.alpha_composite(GRID)
            draw_intro(cv, t)
        for cap in CAPTIONS:
            draw_caption(cv, t, cap)
        draw_nine_five(cv, t)
        draw_chips(cv, t)
        draw_chart(cv, t)
        draw_bug(cv, t)
        draw_title(cv, t)
        arr = np.asarray(cv.convert("RGB"))
        arr = glitch(arr, t, DROP, 0.32)
        arr = glitch(arr, t, STARTS[2], 0.14)
        arr = glitch(arr, t, STARTS[5], 0.16)
        enc.stdin.write(np.ascontiguousarray(arr).tobytes())
        if fi % 60 == 0:
            print(f"  frame {fi}/{n_frames}", flush=True)
    enc.stdin.close()
    enc.wait()

    # audio: dialogue + music bed + sound design
    wav = os.path.join(tmp, "mix.wav")
    slams = [s for _, s in INTRO_STEPS[1:]] + [8.48, 9.00, 11.56, 12.66, 13.80, 25.30, 25.80]
    promo_music.mix(speech, wav, LENGTH, DROP, BREAK, TITLE, slams)
    a0 = f0 / FPS
    subprocess.check_call([
        "ffmpeg", "-v", "error", "-y", "-i", vid, "-ss", f"{a0:.3f}", "-i", wav,
        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
        "-af", "loudnorm=I=-14:TP=-1.0:LRA=9", "-ar", "48000", "-shortest",
        "-movflags", "+faststart", out])
    print("wrote", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("segs")
    ap.add_argument("speech")
    ap.add_argument("out")
    ap.add_argument("--preview", nargs=2, type=float, metavar=("T0", "T1"))
    a = ap.parse_args()
    render(a.segs, a.speech, a.out, a.preview)
