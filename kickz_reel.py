#!/usr/bin/env python3
"""
1st Touch Football Kickz: 14.5 s vertical reel (1080x1920, 30 fps).

Cut to the original house track from music_gen.py (124 BPM, drop at 7.742 s):
  0.00  intro: group shot with hook text
  1.94  build: four quick photo shots, two beats each, one caption per shot
  5.81  "READY TO PLAY?" over the riser
  7.74  drop: INSPIRE / DEVELOP / ACHIEVE photo cards, two beats each
 10.65  bottle shot "JOIN THE SQUAD"
 11.61  outro: logo, tagline, programmes, book now + website

Usage: python3 kickz_reel.py [-o output/kickz_reel.mp4]
"""
import argparse, math, random, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
A = "assets/kickz/"
AUDIO = "audio/generated/kickz_house.wav"
LENGTH = 14.5
BEAT = 60 / 124
GREEN = (84, 255, 26)
BLACK = (10, 10, 10)
# Montserrat (SIL OFL) stands in for the brand font, Filson Pro Heavy.
# Drop the Filson .otf files in assets/fonts and point these at them to switch.
F_HEAD = "assets/fonts/Montserrat-BlackItalic.ttf"
F_BOLD = "assets/fonts/Montserrat-ExtraBold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def ease_out(x):
    x = min(max(x, 0), 1)
    return 1 - (1 - x) ** 3


def ease_back(x, s=1.9):
    x = min(max(x, 0), 1) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


# ------------------------------------------------------------------ images
def cover(img, fx=0.5, fy=0.5, scale=1.25):
    """Crop img to 9:16 around focal point and resize to scale*W wide."""
    iw, ih = img.size
    if iw / ih > W / H:
        cw, ch = ih * W / H, ih
    else:
        cw, ch = iw, iw * H / W
    x0 = min(max(fx * iw - cw / 2, 0), iw - cw)
    y0 = min(max(fy * ih - ch / 2, 0), ih - ch)
    crop = img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    return crop.resize((int(W * scale), int(H * scale)), Image.LANCZOS)


def grade(img):
    a = np.asarray(img).astype(np.float32) / 255
    a = np.clip((a - 0.5) * 1.08 + 0.5, 0, 1)                     # contrast
    g = a.mean(2, keepdims=True)
    a = np.clip(g + (a - g) * 1.12, 0, 1)                          # saturation
    return Image.fromarray((a * 255).astype(np.uint8))


def view(big, zoom, cx=0.5, cy=0.5, dx=0, dy=0):
    """Return the W x H window of `big` at zoom (1 = full frame), centered at cx,cy."""
    bw, bh = big.size
    s = bw / W                       # big pixels per output pixel at zoom 1
    vw, vh = W * s / zoom, H * s / zoom
    x0 = min(max(cx * bw - vw / 2, 0), bw - vw) - dx * s / zoom
    y0 = min(max(cy * bh - vh / 2, 0), bh - vh) - dy * s / zoom
    return big.transform((W, H), Image.AFFINE,
                         (vw / W, 0, x0, 0, vh / H, y0), resample=Image.BILINEAR)


def vignette():
    y, x = np.mgrid[0:H, 0:W]
    r = np.sqrt(((x - W / 2) / (W * 0.75)) ** 2 + ((y - H / 2) / (H * 0.7)) ** 2)
    v = np.clip(1 - 0.55 * np.clip(r - 0.45, 0, 1) ** 1.5, 0, 1)
    return v[..., None]


VIG = vignette()


def apply_vig(img):
    return Image.fromarray((np.asarray(img).astype(np.float32) * VIG).astype(np.uint8))


# ------------------------------------------------------------------ type
def brush_box(w, h, seed):
    """Green paint-stroke slab with ragged ends, like the brand graphics."""
    rnd = random.Random(seed)
    pad = 60
    im = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    skew = h * 0.12
    pts = []
    n = 14
    for i in range(n + 1):                                    # top edge
        pts.append((pad + w * i / n + skew, pad + rnd.uniform(-6, 6)))
    for i in range(7):                                        # ragged right end
        pts.append((pad + w + skew * (1 - i / 6) + rnd.uniform(5, 45), pad + h * i / 6))
    for i in range(n, -1, -1):                                # bottom edge
        pts.append((pad + w * i / n - skew, pad + h + rnd.uniform(-6, 6)))
    for i in range(6, -1, -1):                                # ragged left end
        pts.append((pad - skew * (1 - i / 6) - rnd.uniform(5, 45), pad + h * i / 6))
    d.polygon(pts, fill=GREEN + (255,))
    for _ in range(10):                                       # dry-brush streaks
        y = pad + rnd.uniform(0, h)
        x1 = pad + w + rnd.uniform(10, 70)
        d.line([(x1 - rnd.uniform(40, 120), y), (x1, y + rnd.uniform(-3, 3))],
               fill=GREEN + (255,), width=rnd.randint(2, 6))
    return im, pad


def fit(text, path, size, max_w):
    """Largest font size <= size whose rendered text fits in max_w pixels."""
    while size > 20 and font(path, size).getlength(text) > max_w:
        size -= 2
    return font(path, size)


def caption(text, size=150, seed=0, max_w=880):
    f = fit(text, F_HEAD, size, max_w)
    l, t, r, b = f.getbbox(text)
    tw, th = r - l, b - t
    box, pad = brush_box(tw + 70, int(th * 1.45), seed)
    d = ImageDraw.Draw(box)
    d.text((pad + 35 - l, pad + int(th * 0.225) - t), text, font=f, fill=BLACK)
    return box


def text_img(text, f, fill, spacing=0, shadow=True):
    l, t, r, b = f.getbbox(text)
    w = r - l + spacing * max(len(text) - 1, 0)
    im = Image.new("RGBA", (int(w) + 40, b - t + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 20
    for ch in text:
        if isinstance(fill, list):
            col = fill.pop(0)
        else:
            col = fill
        if shadow:
            d.text((x - l + 3, 20 - t + 4), ch, font=f, fill=(0, 0, 0, 160))
        d.text((x - l, 20 - t), ch, font=f, fill=col)
        x += f.getlength(ch) + spacing
    if shadow:
        im = Image.alpha_composite(im.filter(ImageFilter.GaussianBlur(0)), im)
    return im


def paste_scaled(frame, layer, cx, cy, scale=1.0, alpha=1.0, rot=0, clip_w=1.0):
    if alpha <= 0.01 or scale <= 0.01:
        return
    lw, lh = layer.size
    if clip_w < 1:
        layer = layer.crop((0, 0, max(1, int(lw * clip_w)), lh))
        lyr = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        lyr.paste(layer, (0, 0))
        layer = lyr
    if scale != 1:
        layer = layer.resize((max(1, int(lw * scale)), max(1, int(lh * scale))), Image.BILINEAR)
    if rot:
        layer = layer.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 1:
        a = layer.getchannel("A").point(lambda v: int(v * alpha))
        layer.putalpha(a)
    frame.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


# ------------------------------------------------------------------ timeline
def beats(n):
    return round(n * BEAT, 3)


DROP = beats(16)

# (start, end, image, focal x, focal y, zoom from, zoom to, caption, caption y)
SHOTS = [
    (beats(4), beats(6), "keeper_smile.jpg", 0.5, 0.42, 1.10, 1.02, "SMILES", 1450),
    (beats(6), beats(8), "coach_laces.jpg", 0.55, 0.5, 1.02, 1.12, "SUPPORT", 1500),
    (beats(8), beats(10), "hoop.jpg", 0.5, 0.42, 1.12, 1.03, "FUN", 1450),
    (beats(10), beats(12), "group.jpg", 0.78, 0.5, 1.03, 1.12, "TEAMWORK", 1450),
]
READY = (beats(12), DROP)                    # build-up text card under the riser
# (start, end, image, focal x, focal y, word)
CARDS = [
    (DROP, beats(18), "coach_cheer.jpg", 0.5, 0.45, "INSPIRE"),
    (beats(18), beats(20), "kick.jpg", 0.55, 0.5, "DEVELOP"),
    (beats(20), beats(22), "boy_nine.jpg", 0.5, 0.4, "ACHIEVE"),
]
BOTTLE = (beats(22), beats(24), "bottle_hand.jpg")
OUTRO = beats(24)


class Reel:
    def __init__(self):
        load = lambda n: grade(Image.open(A + n).convert("RGB"))
        self.logo = Image.open(A + "logo_white.png").convert("RGBA")
        self.banner = cover(load("group.jpg"), 0.45, 0.5, 1.6)
        self.shots = [(s, e, cover(load(n), fx, fy, 1.3), z0, z1, caption(c, 150, i), cy)
                      for i, (s, e, n, fx, fy, z0, z1, c, cy) in enumerate(SHOTS)]
        self.cards = []
        ft = fit("INSPIRE.  DEVELOP.  ACHIEVE.", F_HEAD, 46, 860)
        words = ["INSPIRE.", "DEVELOP.", "ACHIEVE."]
        for i, (st, e, n, fx, fy, word) in enumerate(CARDS):
            line = "  ".join(words)
            cols, pos = [], 0
            for j, w_ in enumerate(words):
                cols += [GREEN if j == i else (255, 255, 255)] * len(w_)
                if j < 2:
                    cols += [(255, 255, 255)] * 2
            tag = text_img(line, ft, cols, spacing=8)
            self.cards.append((st, e, cover(load(n), fx, fy, 1.3), caption(word, 190, 20 + i, max_w=780), tag))
        g = np.zeros((H, W, 4), np.uint8)                   # bottom fade for the tagline
        g[..., 3] = (np.clip((np.linspace(0, 1, H) - 0.62) / 0.38, 0, 1) ** 1.4 * 200).astype(np.uint8)[:, None]
        self.bottom_fade = Image.fromarray(g)
        self.bottle = cover(load(BOTTLE[2]), 0.5, 0.5, 1.3)
        self.bottle_cap = caption("JOIN THE SQUAD", 120, 9)
        # intro hook
        f = fit("PLAYERS FALL IN", F_HEAD, 104, 960)
        self.hook = [text_img("WHERE YOUNG", f, (255, 255, 255)),
                     text_img("PLAYERS FALL IN", f, (255, 255, 255)),
                     caption("LOVE WITH FOOTBALL", 82, 3)]
        self.small_logo = self.logo.resize((330, int(330 * self.logo.height / self.logo.width)), Image.LANCZOS)
        # outro
        og = load("group.jpg")
        bg = cover(og, 0.55, 0.5, 1.0).filter(ImageFilter.GaussianBlur(30))
        a = np.asarray(bg).astype(np.float32) * 0.18
        y = np.linspace(0, 1, H)[:, None, None]
        glow = np.exp(-((y - 0.42) ** 2) / 0.02) * np.array(GREEN) * 0.10
        self.outro_bg = Image.fromarray(np.clip(a + glow, 0, 255).astype(np.uint8)).convert("RGBA")
        self.ready = [text_img("READY TO", fit("READY TO", F_HEAD, 150, 900), (255, 255, 255)),
                      caption("PLAY?", 230, 40, max_w=640)]
        self.out_logo = self.logo.resize((940, int(940 * self.logo.height / self.logo.width)), Image.LANCZOS)
        ft = fit("INSPIRE.  DEVELOP.  ACHIEVE.", F_HEAD, 48, 780)
        self.tag = text_img("INSPIRE.  DEVELOP.  ACHIEVE.", ft, (255, 255, 255), spacing=6)
        fp = fit("MEGA KICKZ", F_HEAD, 50, 380)
        self.pills = []
        for t in ["MINI KICKZ", "MEGA KICKZ", "DAY CAMPS", "PARTIES"]:
            l, tp, r, b = fp.getbbox(t)
            pw, ph = 440, 104
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((3, 3, pw - 4, ph - 4), radius=52, outline=GREEN + (255,), width=5,
                                fill=(255, 255, 255, 18))
            d.text(((pw - (r - l)) / 2 - l, (ph - (b - tp)) / 2 - tp), t, font=fp, fill=(255, 255, 255))
            self.pills.append(im)
        fb = fit("BOOK NOW", F_HEAD, 84, 600)
        l, tp, r, b = fb.getbbox("BOOK NOW")
        bw, bh = r - l + 140, 150
        im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=75, fill=GREEN + (255,))
        d.text(((bw - (r - l)) / 2 - l, (bh - (b - tp)) / 2 - tp), "BOOK NOW", font=fb, fill=BLACK)
        self.book = im
        self.web = text_img("www.1sttouchfootballkickz.co.uk", fit("www.1sttouchfootballkickz.co.uk", F_BOLD, 46, 940), (255, 255, 255))

    # ------------------------------------------------------------ sections
    def intro(self, t):
        z = 1.0 + 0.22 * ease_out(t / DROP * 3.2)          # slow push into the group
        fr = apply_vig(view(self.banner, z, 0.5, 0.53)).convert("RGBA")
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))       # darken top for the hook
        g = np.zeros((H, W, 4), np.uint8)
        g[..., 3] = (np.clip(1 - np.linspace(0, 1, H) / 0.45, 0, 1) ** 1.5 * 170).astype(np.uint8)[:, None]
        fr.alpha_composite(Image.fromarray(g))
        for i, layer in enumerate(self.hook):
            k = (t - 0.15 - i * beats(1)) / 0.25
            if k <= 0:
                continue
            y = [300, 420, 570][i]
            if i < 2:
                paste_scaled(fr, layer, W / 2 + (1 - ease_out(k)) * -120, y, alpha=ease_out(k))
            else:
                paste_scaled(fr, layer, W / 2, y, scale=0.85 + 0.15 * ease_back(k), clip_w=ease_out(k * 1.6))
        return fr

    def shot(self, s, e, big, z0, z1, cap, cy, t, i):
        p = (t - s) / (e - s)
        punch = 0.06 * (1 - ease_out((t - s) / 0.2))      # punch-in on every cut
        z = z0 + (z1 - z0) * p + punch
        fr = apply_vig(view(big, z)).convert("RGBA")
        k = (t - s - 0.03) / 0.22
        if k > 0:
            paste_scaled(fr, cap, W / 2, cy, scale=0.8 + 0.2 * ease_back(k),
                         clip_w=ease_out(k * 1.5), rot=4 if i % 2 else -3)
        fr.alpha_composite(self.small_logo, ((W - self.small_logo.width) // 2, 150))
        return fr

    def card(self, s, e, big, cap, tag, t, idx):
        lt = t - s
        z = 1.0 + 0.16 * (1 - ease_out(lt / 0.3)) + 0.05 * (lt / (e - s))
        shake = 22 * math.exp(-lt * 9) if idx == 0 else 10 * math.exp(-lt * 12)
        fr = apply_vig(view(big, z, dx=shake * math.sin(lt * 90), dy=shake * math.cos(lt * 70))).convert("RGBA")
        fr.alpha_composite(self.bottom_fade)
        fr.alpha_composite(self.small_logo, ((W - self.small_logo.width) // 2, 150))
        k = (lt - 0.02) / 0.2
        paste_scaled(fr, cap, W / 2, 1180, scale=0.75 + 0.25 * ease_back(k), clip_w=ease_out(k * 1.5),
                     rot=(-4, 3, -3)[idx])
        y = 1560
        paste_scaled(fr, tag, W / 2, y)
        fl = max(0, 1 - lt / (0.12 if idx == 0 else 0.07))  # flash on the hit
        if fl > 0:
            fr = Image.blend(fr, Image.new("RGBA", (W, H), (255, 255, 255, 255)), fl * (0.9 if idx == 0 else 0.5))
        return fr

    def ready_card(self, t):
        s, e = READY
        p = (t - s) / (e - s)
        fr = self.outro_bg.copy()
        sc = 0.92 + 0.16 * p                                  # grows with the riser
        k = (t - s) / 0.2
        paste_scaled(fr, self.ready[0], W / 2, 820, scale=sc * (0.8 + 0.2 * ease_back(k)), alpha=ease_out(k))
        k = (t - s - beats(1)) / 0.2
        if k > 0:
            paste_scaled(fr, self.ready[1], W / 2, 1040, scale=sc * (0.75 + 0.25 * ease_back(k)),
                         clip_w=ease_out(k * 1.5), rot=-4)
        fr.alpha_composite(self.small_logo, ((W - self.small_logo.width) // 2, 150))
        return fr

    def bottle_shot(self, t):
        s, e, _ = BOTTLE
        p = (t - s) / (e - s)
        z = 1.12 - 0.08 * p + 0.06 * (1 - ease_out((t - s) / 0.2))
        fr = apply_vig(view(self.bottle, z, 0.5, 0.52)).convert("RGBA")
        k = (t - s - 0.03) / 0.22
        if k > 0:
            paste_scaled(fr, self.bottle_cap, W / 2, 1520, scale=0.8 + 0.2 * ease_back(k),
                         clip_w=ease_out(k * 1.5), rot=-3)
        return fr

    def outro(self, t):
        lt = t - OUTRO
        fr = self.outro_bg.copy()
        k = lt / 0.4
        paste_scaled(fr, self.out_logo, W / 2, 640, scale=0.6 + 0.4 * ease_back(k), alpha=ease_out(k * 2))
        k = (lt - 0.3) / 0.3
        if k > 0:
            paste_scaled(fr, self.tag, W / 2, 900 + 30 * (1 - ease_out(k)), alpha=ease_out(k))
            d = ImageDraw.Draw(fr)
            L = max(0, min(150, (W - self.tag.width) / 2 - 50)) * ease_out(k)
            for side in (-1, 1):
                x = W / 2 + side * (self.tag.width / 2 + 10)
                d.line([(x, 902), (x + side * L, 902)], fill=GREEN, width=5)
        for i, pill in enumerate(self.pills):
            k = (lt - 0.55 - i * 0.12) / 0.25
            if k > 0:
                cx = W / 2 + (-240 if i % 2 == 0 else 240)
                cy = 1060 + (i // 2) * 130
                paste_scaled(fr, pill, cx, cy, scale=0.7 + 0.3 * ease_back(k), alpha=ease_out(k * 2))
        k = (lt - 1.2) / 0.3
        if k > 0:
            pulse = 1 + 0.035 * math.sin(max(0, lt - 1.5) * 2 * math.pi / (BEAT * 2))
            paste_scaled(fr, self.book, W / 2, 1380, scale=(0.6 + 0.4 * ease_back(k)) * pulse,
                         alpha=ease_out(k * 2))
            paste_scaled(fr, self.web, W / 2, 1525, alpha=ease_out((lt - 1.4) / 0.3))
        return fr

    def frame(self, t):
        if t < SHOTS[0][0]:
            return self.intro(t)
        for i, (s, e, big, z0, z1, cap, cy) in enumerate(self.shots):
            if s <= t < e:
                return self.shot(s, e, big, z0, z1, cap, cy, t, i)
        if READY[0] <= t < READY[1]:
            return self.ready_card(t)
        for i, (s, e, big, cap, tag) in enumerate(self.cards):
            if s <= t < e:
                return self.card(s, e, big, cap, tag, t, i)
        if BOTTLE[0] <= t < BOTTLE[1]:
            return self.bottle_shot(t)
        return self.outro(t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="output/kickz_reel_v3.mp4")
    ap.add_argument("--still", type=float, nargs="*", help="write PNG stills at these times instead")
    a = ap.parse_args()
    reel = Reel()
    if a.still:
        for t in a.still:
            reel.frame(t).convert("RGB").save(f"output/still_{t:05.2f}.png")
        return
    n = int(LENGTH * FPS)
    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", AUDIO, "-map", "0:v", "-map", "1:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", a.out],
        stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(reel.frame(i / FPS).convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
