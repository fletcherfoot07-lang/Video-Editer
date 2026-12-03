#!/usr/bin/env python3
"""
FletchFmedia showcase reel: logo, portrait and portfolio work cut to an
original beat, with motion graphics (diagonal "slash" wipes taken from the
logo's F stroke, kinetic type, viewfinder UI, glitch hits, grain).

Usage:
  python3 showcase_reel.py                          # 16:9, photos only
  python3 showcase_reel.py --vertical               # 9:16 for Reels/TikTok
  python3 showcase_reel.py --clips output/*.mp4     # drop in portfolio videos
  python3 showcase_reel.py --photos shoot/*.jpg     # extra portfolio photos
  python3 showcase_reel.py --handle @fletchfmedia   # CTA on the end card

Every section lands on the 120 BPM track (one beat = 0.5 s):
  0-4   logo reveal          4-10  kinetic type / services
  10-16 the creator (photo)  16-26 portfolio montage
  26-32 end card + call to action
"""
import argparse, math, os, subprocess, sys
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import music_gen as mg

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = "/usr/share/fonts/opentype/inter/"
FPS, LENGTH, BPM = 30, 32.0, 120
BEAT = 60 / BPM
BG = (10, 10, 10)
SLASH = math.atan2(344, 432)          # angle of the logo's diagonal stroke

# --------------------------------------------------------------- music
def make_track(path):
    T = mg.Track(BPM, LENGTH)
    root = 38                                            # D minor
    prog = [0, 0, -4, -2]

    def stop(at, beats=1.0):
        a, b = int((at - beats * BEAT) * mg.SR), int(at * mg.SR)
        for k in ("drums", "bass", "music"):
            T.bus[k][a:b] *= np.linspace(1, 0, b - a) ** 4

    def hit(at, rise=4, gain=0.9):
        T.add("fx", mg.riser(rise * BEAT), at - rise * BEAT - 0.5 * BEAT, 0.8)
        T.add("fx", mg.impact(), at, gain)

    for b in range(int(LENGTH / (4 * BEAT)) + 1):        # pad bed throughout
        r = root + prog[b % 4]
        T.add("music", mg.pad([r + 12, r + 15, r + 19, r + 24], 4 * BEAT, 1100, 0.6),
              b * 4 * BEAT, 0.8)

    for at, s in T.steps(0, LENGTH):
        bar = int(at / (4 * BEAT))
        r = root + prog[bar % 4]
        if 4 <= at < 10:                                 # half-time groove
            if s in (0, 10) or (at >= 6 and s % 4 == 0):
                T.add("drums", mg.kick(1.4), at)
            if s == 8:
                T.add("drums", mg.clap(), at, 0.9)
            if s % 2 == 0:
                T.add("drums", mg.hat(), at, 0.7)
            if s in (0, 10):
                T.add("bass", mg.bass808(r - 12, BEAT * 1.4, drive=3), at)
        elif 10 <= at < 16:                              # cinematic, the creator
            if s % 2 == 0:
                n = r + 12 + (0, 12, 7, 12)[(s // 2) % 4]
                T.add("music", mg.pluck(n, BEAT / 2, 1800), at, 1.3)
            if s in (0, 6, 10):
                T.add("drums", mg.tom(38 if s == 0 else 45, 0.7), at, 0.9 if s == 0 else 0.5)
            if s == 8:
                T.add("drums", mg.snare(0.5), at, 0.6)
            if at > 14 and s % 2 == 0:
                T.add("drums", mg.tom(50, 0.3), at, 0.25 + 0.3 * (at - 14))
        elif 16 <= at < 26:                              # full drop, portfolio
            if s % 4 == 0:
                T.add("drums", mg.kick(2.0), at)
                T.add("bass", mg.bass808(r - 12, BEAT * 0.9, drive=4), at, 0.8)
            if s in (4, 12):
                T.add("drums", mg.clap(), at, 1.0)
            if s % 4 == 2:
                T.add("drums", mg.hat(True), at, 0.8)
            T.add("drums", mg.hat(), at, 0.6 if s % 2 else 0.9)
            if 22 <= at < 24 and s % 2 == 1:             # fast-cut flurry
                T.add("drums", mg.hat(), at, 0.9)
            if s in (0, 3, 6, 10, 12):
                T.add("music", mg.stab([r + 24, r + 27, r + 31], 0.25, 3200), at, 0.9)
    hit(4.0); hit(10.0, 3); hit(16.0); hit(26.0, 4, 1.0)
    stop(10.0, 0.5); stop(16.0, 1.0); stop(26.0, 1.0)
    T.add("bass", mg.braam([root - 12, root, root + 7], LENGTH - 26), 26.0, 0.9)
    T.mixdown(path)


# --------------------------------------------------------------- helpers
def ease_out(x):  # expo
    x = min(max(x, 0.0), 1.0)
    return 1 - 2 ** (-10 * x) if x < 1 else 1.0


def ease_io(x):   # cubic
    x = min(max(x, 0.0), 1.0)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def prog(t, a, b):
    return min(max((t - a) / (b - a), 0.0), 1.0)


_fonts = {}
def font(name, size):
    key = (name, int(size))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(FONT_DIR + name, int(size))
    return _fonts[key]


_texts = {}
def text_img(txt, size, name="InterDisplay-Black.otf", color=(255, 255, 255),
             track=0.0, max_w=None, outline=0):
    """RGBA image of a line of text with letter spacing (track, in em)."""
    key = (txt, int(size), name, color, track, max_w, outline)
    if key in _texts:
        return _texts[key]
    f = font(name, size)
    widths = [f.getlength(c) for c in txt]
    sp = track * size
    w = int(sum(widths) + sp * (len(txt) - 1) + 4 + 2 * outline)
    asc, desc = f.getmetrics()
    h = asc + desc + 2 * outline
    im = Image.new("RGBA", (max(w, 1), h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 2 + outline
    for c, cw in zip(txt, widths):
        if outline:
            d.text((x, outline), c, font=f, fill=(0, 0, 0, 0),
                   stroke_width=outline, stroke_fill=color + (255,))
        else:
            d.text((x, 0), c, font=f, fill=color + (255,))
        x += cw + sp
    bb = im.getbbox() or (0, 0, 1, 1)
    im = im.crop((bb[0], 0, bb[2], h))
    if max_w and im.width > max_w:
        im = im.resize((int(max_w), int(h * max_w / im.width)), Image.LANCZOS)
    _texts[key] = im
    return im


def with_alpha(im, a):
    if a >= 0.999:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * max(a, 0))))
    return im


def place(cv, im, cx, cy, scale=1.0, alpha=1.0, anchor="c"):
    if alpha <= 0.002 or scale <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))),
                       Image.BILINEAR)
    im = with_alpha(im, alpha)
    x = int(cx - im.width / 2) if anchor[0] == "c" else int(cx)
    y = int(cy - im.height / 2)
    cv.paste(im, (x, y), im)


def reveal_up(cv, im, x, y, p, anchor="l", alpha=1.0):
    """Text slides up into view from behind an invisible line (masked)."""
    p = ease_out(p)
    if p <= 0:
        return
    h = im.height
    off = int((1 - p) * h)
    part = im.crop((0, 0, im.width, h - off))
    if part.height < 1:
        return
    part = with_alpha(part, alpha)
    x0 = int(x - im.width / 2) if anchor == "c" else int(x)
    cv.paste(part, (x0, int(y - h / 2) + off), part)


def crop_fill(img, cx, cy, ch, w, h):
    """Crop a w:h region of height ch centred on (cx, cy), scaled to w x h."""
    iw, ih = img.size
    ch = min(ch, ih, iw * h / w)
    cw = ch * w / h
    x0 = min(max(cx - cw / 2, 0), iw - cw)
    y0 = min(max(cy - ch / 2, 0), ih - ch)
    return img.resize((w, h), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


def diag(w, h, ang=SLASH):
    """0..1 ramp across the frame along the slash direction (bottom-left -> top-right)."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = x * math.cos(ang) + (h - y) * math.sin(ang)
    return (d - d.min()) / (d.max() - d.min())


# --------------------------------------------------------------- the reel
class Reel:
    def __init__(self, W, H, clips, photos, handle):
        self.W, self.H = W, H
        self.V = H > W
        self.u = min(W, H) / 1080
        self.handle = handle
        u = self.u

        lg = np.asarray(Image.open(os.path.join(HERE, "assets/logo.png")).convert("L"))
        a = np.clip((235 - lg.astype(np.int16)) * 1.4, 0, 255).astype(np.uint8)
        ys, xs = np.nonzero(a > 20)
        a = a[ys.min() - 6: ys.max() + 6, xs.min() - 6: xs.max() + 6]
        lw = int(W * (0.72 if self.V else 0.42))
        lh = int(a.shape[0] * lw / a.shape[1])
        a = np.asarray(Image.fromarray(a).resize((lw, lh), Image.LANCZOS))
        self.logo = Image.merge("RGBA", [Image.new("L", (lw, lh), 255)] * 3 + [Image.fromarray(a)])
        glow = self.logo.filter(ImageFilter.GaussianBlur(18 * u))
        self.logo_glow = glow
        self.logo_ramp = diag(lw, lh)

        self.portrait = Image.open(os.path.join(HERE, "assets/portrait.jpg")).convert("RGB")
        self.photos = [Image.open(p).convert("RGB") for p in photos]
        self.clips = [self.load_clip(c) for c in clips]

        self.ramp = diag(W, H)
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.hypot((x - W / 2) / (W / 2), (y - H / 2) / (H / 2))
        self.vignette = np.clip(1.08 - 0.42 * r ** 2, 0.35, 1)[..., None].astype(np.float32)
        g = np.random.default_rng(3)
        self.grain = [g.normal(0, 7, (H // 2, W // 2)).astype(np.float32) for _ in range(6)]
        self.dust = g.random((70, 4))

        bg = np.zeros((H, W, 3), np.float32) + np.array(BG, np.float32)
        bg += (1 - np.hypot((x - W * 0.5) / W, (y - H * 0.45) / H)[..., None] * 2.2).clip(0) * 18
        self.bg = Image.fromarray(bg.clip(0, 255).astype(np.uint8))
        self.shots = self.build_montage()

    # ---------------------------------------------------------- assets
    def load_clip(self, path):
        """Grab ~1.2 s from the middle of a clip as frames that fill the screen."""
        W, H = self.W, self.H
        try:
            dur = float(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", path]).decode().strip())
        except Exception:
            dur = 4.0
        start = max(dur * 0.45 - 0.6, 0)
        vf = f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-i", path,
                              "-t", "1.2", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        n = len(raw) // (W * H * 3)
        frames = np.frombuffer(raw[: n * W * H * 3], np.uint8).reshape(n, H, W, 3)
        return [Image.fromarray(f) for f in frames] or [self.portrait.resize((W, H))]

    def build_montage(self):
        """Portfolio slots for 16-26 s: list of (start, dur, kind, source, label)."""
        vk = 1.7 if self.V else 1.0
        crops = [  # (cx, cy, crop height) in portrait pixels
            (680, 330, 470 * vk), (650, 700, 420 * vk), (590, 1120, 360 * vk),
            (680, 1640, 640 * vk), (700, 340, 300 * vk), (690, 480, 330 * vk),
            (770, 1730, 420 * vk), (666, 650, 760 * vk), (650, 1000, 2000)]
        sources = [("clip", c, "VIDEOGRAPHY") for c in self.clips]
        sources += [("photo", (p, (p.width / 2, p.height / 2, p.height)), "PHOTOGRAPHY")
                    for p in self.photos]
        sources += [("photo", (self.portrait, c), "PHOTOGRAPHY") for c in crops]
        # interleave videos and photos so the montage alternates
        vids = [s for s in sources if s[0] == "clip"]
        pics = [s for s in sources if s[0] != "clip"]
        order = []
        while vids or pics:
            if vids: order.append(vids.pop(0))
            if pics: order.append(pics.pop(0))
        durs = [1, 1, 1, 1, .5, .5, .5, .5, 1, 1]     # 8 s, then a 2 s triptych
        shots, t = [], 16.0
        for i, d in enumerate(durs):
            shots.append((t, d) + order[i % len(order)])
            t += d
        shots.append((t, 26.0 - t, "triptych", None, "PHOTOGRAPHY"))
        return shots

    # ---------------------------------------------------------- frame
    def frame(self, i):
        t = i / FPS
        W, H, u = self.W, self.H, self.u
        cv = self.bg.copy()
        if t < 4:
            self.sec_logo(cv, t)
        elif t < 10:
            self.sec_type(cv, t)
        elif t < 16:
            self.sec_creator(cv, t)
        elif t < 26:
            self.sec_montage(cv, t)
        else:
            self.sec_outro(cv, t)
        self.sec_transitions(cv, t)
        return self.finish(cv, t)

    def dust_layer(self, cv, t, alpha=1.0):
        d = ImageDraw.Draw(cv)
        for x, y, s, sp in self.dust:
            px = (x * self.W + t * 18 * (sp - 0.5) * self.u) % self.W
            py = (y * self.H - t * (12 + 30 * sp) * self.u) % self.H
            r = (0.8 + 2.2 * s) * self.u
            v = int(40 + 90 * s * alpha)
            d.ellipse((px - r, py - r, px + r, py + r), fill=(v, v, v))

    # 0-4 s: line draws on, logo wipes in along its own diagonal, glow builds
    def sec_logo(self, cv, t):
        W, H, u = self.W, self.H, self.u
        self.dust_layer(cv, t, prog(t, 0, 2))
        d = ImageDraw.Draw(cv)
        lp = ease_out(prog(t, 0.2, 1.6))
        ly = H * 0.5 + self.logo.height * 0.62
        hw = W * 0.3 * lp * (1 - ease_io(prog(t, 3.2, 3.8)))
        if hw > 1:
            d.rectangle((W / 2 - hw, ly, W / 2 + hw, ly + max(2, 2 * u)), fill=(200, 200, 200))
        p = ease_io(prog(t, 0.9, 2.9))
        if p > 0:
            m = np.clip((p * 1.15 - self.logo_ramp) / 0.08, 0, 1)
            edge = np.exp(-((p * 1.15 - self.logo_ramp - 0.02) / 0.025) ** 2) * (p < 1)
            lg = self.logo.copy()
            a = np.asarray(lg.getchannel("A")).astype(np.float32) / 255
            lg.putalpha(Image.fromarray((a * m * 255).astype(np.uint8)))
            gl = with_alpha(self.logo_glow, 0.35 + 0.5 * prog(t, 2.6, 3.9))
            s = 0.94 + 0.06 * ease_out(prog(t, 0.9, 3.5)) - 0.12 * ease_io(prog(t, 3.75, 4.0))
            place(cv, gl, W / 2, H / 2, s, p)
            place(cv, lg, W / 2, H / 2, s)
            # bright streak riding the wipe edge
            st = Image.fromarray((np.clip(edge * a * 255 * 1.3, 0, 255)).astype(np.uint8))
            streak = Image.merge("RGBA", [Image.new("L", st.size, 255)] * 3 + [st])
            place(cv, streak.filter(ImageFilter.GaussianBlur(3 * u)), W / 2, H / 2, s)
        tg = text_img("CREATIVE  STUDIO", 22 * u, "Inter-Medium.otf", (170, 170, 170), 0.5)
        place(cv, tg, W / 2, ly + 40 * u, 1, prog(t, 2.4, 3.0) * (1 - prog(t, 3.5, 3.8)))

    # 4-10 s: brand name, then a service word slammed on every beat
    def sec_type(self, cv, t):
        W, H, u = self.W, self.H, self.u
        if t < 6:
            self.stripes(cv, t, 40)
            k = t - 4
            mw = W * 0.86
            big = text_img("FLETCHF", (230 if not self.V else 210) * u, max_w=mw)
            out = text_img("MEDIA", (230 if not self.V else 210) * u, track=0.05,
                           outline=max(2, int(3 * u)), max_w=mw)
            sc = 1.06 - 0.06 * ease_out(prog(k, 0, 2))
            gap = big.height * 0.48
            ex = ease_out(prog(k, 0, 0.6))
            place(cv, big, W / 2 - (1 - ex) * W, H / 2 - gap, sc)
            ex2 = ease_out(prog(k, 0.12, 0.72))
            place(cv, out, W / 2 + (1 - ex2) * W, H / 2 + gap, sc)
            lab = text_img("VIDEO  ·  PHOTO  ·  EDIT", 26 * u, "Inter-SemiBold.otf",
                           (190, 190, 190), 0.35)
            reveal_up(cv, lab, W / 2, H / 2 + gap * 2.15, prog(k, 0.6, 1.2), "c")
            if k > 1.75:
                self.slash_wipe(cv, prog(k, 1.75, 2.0), (255, 255, 255))
        else:
            words = ["VIDEO", "PHOTO", "EDITING", "MOTION", "BRANDS", "ARTISTS", "EVENTS", "CONTENT"]
            n = int((t - 6) / BEAT)
            k = (t - 6) / BEAT - n
            inv = n % 2 == 0
            col = (10, 10, 10) if inv else (255, 255, 255)
            if inv:
                cv.paste((240, 240, 240), (0, 0, W, H))
            self.stripes(cv, t, 30, dark=inv)
            w = text_img(words[n], 300 * u, color=col, max_w=W * 0.88)
            s = 1.0 + 0.18 * (1 - ease_out(k * 2.2))
            place(cv, w, W / 2, H / 2, s)
            num = text_img(f"{n + 1:02d} / 08", 24 * u, "Inter-SemiBold.otf",
                           (120, 120, 120) if inv else (140, 140, 140), 0.2)
            place(cv, num, 60 * u, 60 * u, anchor="l")
            tag = text_img("WHAT WE DO", 24 * u, "Inter-SemiBold.otf",
                           (120, 120, 120) if inv else (140, 140, 140), 0.3)
            place(cv, tag, W - 60 * u - tag.width, 60 * u, anchor="l")

    def stripes(self, cv, t, alpha, dark=False):
        """Thin diagonal lines parallel to the logo slash, drifting."""
        W, H, u = self.W, self.H, self.u
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        c = (0, 0, 0, alpha) if dark else (255, 255, 255, alpha)
        sp = 120 * u
        dx = H / math.tan(SLASH)
        off = (t * 60 * u) % sp
        x = -dx - sp + off
        while x < W + sp:
            d.line((x, H, x + dx, 0), fill=c, width=max(1, int(2 * u)))
            x += sp
        cv.paste(ov, (0, 0), ov)

    def slash_wipe(self, cv, p, col):
        """A solid band sweeps across along the slash angle (used between sections)."""
        if p <= 0 or p >= 1:
            return
        a = ease_io(p) * 1.5 - 0.25
        m = ((self.ramp > a - 0.25) & (self.ramp < a)).astype(np.uint8) * 255
        cv.paste(col, (0, 0, self.W, self.H), Image.fromarray(m))

    # 10-16 s: the creator, portrait + staggered type
    def sec_creator(self, cv, t):
        W, H, u = self.W, self.H, self.u
        k = t - 10
        push = 1 - 0.1 * ease_io(prog(k, 0, 6))
        if self.V:
            ph = crop_fill(self.portrait, 666, 900, 2000 * push, W, H)
            pw_x = 0
        else:
            pw = int(W * 0.5)
            ph = crop_fill(self.portrait, 666, 720, 1440 * push, pw, H)
            pw_x = W - pw
        rv = ease_io(prog(k, 0, 0.7))                 # slash reveal of the photo
        rr = diag(ph.width, ph.height) if not hasattr(self, "_prr") else self._prr
        self._prr = rr
        m = Image.fromarray(((rr < rv * 1.3 - 0.15) * 255).astype(np.uint8))
        cv.paste(ph, (pw_x, 0), m)
        if self.V:   # gradient so the type reads over the photo
            g = np.linspace(0, 1, H)[:, None] ** 2.2 * 235
            gr = Image.fromarray(np.repeat(g, W, 1).astype(np.uint8))
            cv.paste(BG, (0, 0, W, H), gr)
        else:
            g = np.clip(1 - np.linspace(0, 1, int(W * 0.22)), 0, 1)[None, :] ** 1.2 * 255
            gr = Image.fromarray(np.repeat(g, H, 0).astype(np.uint8))
            cv.paste(BG, (pw_x, 0, pw_x + gr.width, H), gr)

        x0 = (70 if self.V else 140) * u
        y0 = H * (0.64 if self.V else 0.34)
        sm = text_img("THE CREATIVE", 26 * u, "Inter-SemiBold.otf", (160, 160, 160), 0.4)
        reveal_up(cv, sm, x0, y0, prog(k, 0.5, 1.0))
        size = 112 * u
        lines = ["BEHIND", "THE LENS."]
        for j, ln in enumerate(lines):
            im = text_img(ln, size, max_w=W * 0.8 if self.V else W * 0.42)
            reveal_up(cv, im, x0 - 4 * u, y0 + 70 * u + j * size * 1.02, prog(k, 0.75 + 0.15 * j, 1.4 + 0.15 * j))
        d = ImageDraw.Draw(cv)
        ly = y0 + 70 * u + 2 * size * 1.02 + 10 * u
        lw = ease_out(prog(k, 1.5, 2.4)) * 90 * u
        d.rectangle((x0, ly, x0 + lw, ly + 3 * u), fill=(255, 255, 255))
        bits = ["Videography", "Photography", "Editing & Motion Design"]
        for j, b in enumerate(bits):
            im = text_img(b, 30 * u, "Inter-Medium.otf", (200, 200, 200))
            reveal_up(cv, im, x0, ly + 50 * u + j * 46 * u, prog(k, 1.9 + 0.2 * j, 2.6 + 0.2 * j))
        tag = text_img("FOUNDER — FLETCHFMEDIA", 20 * u, "Inter-SemiBold.otf", (120, 120, 120), 0.35)
        reveal_up(cv, tag, x0, ly + 50 * u + 3 * 46 * u + 20 * u, prog(k, 2.8, 3.4))
        if k > 5.6:
            self.slash_wipe(cv, prog(k, 5.6, 6.0), (255, 255, 255))

    # 16-26 s: portfolio montage inside a viewfinder
    def shot_image(self, shot, t):
        W, H = self.W, self.H
        start, dur, kind, src, _ = shot
        k = (t - start) / dur
        if kind == "clip":
            return src[min(int((t - start) * FPS), len(src) - 1)]
        if kind == "triptych":
            cv = Image.new("RGB", (W, H), BG)
            crops = [(680, 330, 520), (650, 760, 560), (680, 1650, 640)]
            if self.V:
                crops = [(690, 320, 330), (650, 720, 360), (700, 1690, 380)]
            n = 3
            pw = W // n if not self.V else W
            ph = H if not self.V else H // n
            for j, (cx, cy, ch) in enumerate(crops):
                pk = ease_out(prog(t, start + 0.12 * j, start + 0.12 * j + 0.5))
                im = crop_fill(self.portrait, cx, cy + (1 - pk) * 60, ch * (1.08 - 0.08 * k), pw - 8, ph - 8)
                im = with_alpha(im.convert("RGBA"), pk)
                if self.V:
                    cv.paste(im, (4, j * ph + 4 + int((1 - pk) * 80)), im)
                else:
                    cv.paste(im, (j * pw + 4, 4 + int((1 - pk) * 80 * (1 if j % 2 else -1))), im)
            return cv
        img, (cx, cy, ch) = src
        z = 1.0 - 0.1 * k
        drift = (k - 0.5) * ch * 0.06
        return crop_fill(img, cx + drift, cy, ch * z, W, H)

    def sec_montage(self, cv, t):
        W, H, u = self.W, self.H, self.u
        idx = max(j for j, s in enumerate(self.shots) if s[0] <= t + 1e-6)
        shot = self.shots[idx]
        cv.paste(self.shot_image(shot, t), (0, 0))
        # diagonal slash transition from the previous shot
        k = t - shot[0]
        if idx > 0 and k < 0.2:
            prev = self.shot_image(self.shots[idx - 1], t)
            p = ease_out(k / 0.2)
            m = Image.fromarray(((self.ramp > p * 1.1 - 0.05) * 255).astype(np.uint8))
            cv.paste(prev, (0, 0), m)
        self.viewfinder(cv, t, shot[4], idx)

    def viewfinder(self, cv, t, label, idx):
        W, H, u = self.W, self.H, self.u
        d = ImageDraw.Draw(cv)
        m, L, th = 48 * u, 60 * u, max(2, int(3 * u))
        for sx, sy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            x = m if sx == 0 else W - m
            y = m if sy == 0 else H - m
            dx = L if sx == 0 else -L
            dy = L if sy == 0 else -L
            d.line((x, y, x + dx, y), fill=(255, 255, 255), width=th)
            d.line((x, y, x, y + dy), fill=(255, 255, 255), width=th)
        if int(t * 2) % 2 == 0:
            r = 9 * u
            d.ellipse((m + 30 * u - r, m + 44 * u - r, m + 30 * u + r, m + 44 * u + r), fill=(230, 40, 40))
        place(cv, text_img("REC", 22 * u, "Inter-Bold.otf", (255, 255, 255), 0.2), m + 50 * u, m + 44 * u, anchor="l")
        place(cv, text_img("PORTFOLIO", 22 * u, "Inter-Bold.otf", (255, 255, 255), 0.4),
              W - m - 30 * u - text_img("PORTFOLIO", 22 * u, "Inter-Bold.otf", (255, 255, 255), 0.4).width,
              m + 44 * u, anchor="l")
        f = int(t * FPS)
        tc = f"00:00:{f // FPS:02d}:{f % FPS:02d}"
        tci = text_img(tc, 22 * u, "Inter-Medium.otf", (230, 230, 230), 0.1)
        place(cv, tci, W - m - 30 * u - tci.width, H - m - 44 * u, anchor="l")
        lab = text_img(label, 44 * u, color=(255, 255, 255), track=0.08)
        reveal_up(cv, lab, m + 30 * u, H - m - 60 * u, prog(t, 16.1, 16.6))
        num = text_img(f"{min(idx + 1, 99):02d}", 22 * u, "Inter-Bold.otf", (255, 255, 255))
        place(cv, num, m + 30 * u, H - m - 18 * u, anchor="l")

    # 26-32 s: end card
    def sec_outro(self, cv, t):
        W, H, u = self.W, self.H, self.u
        k = t - 26
        self.dust_layer(cv, t, 0.7)
        self.stripes(cv, t, int(18 * (1 - prog(k, 4.5, 5.5))))
        s = 1.25 - 0.25 * ease_out(prog(k, 0, 0.9))
        place(cv, self.logo_glow, W / 2, H * 0.42, s, 0.55)
        place(cv, self.logo, W / 2, H * 0.42, s)
        base = H * 0.42 + self.logo.height * 0.62
        a = text_img("LET'S CREATE SOMETHING.", 46 * u, color=(255, 255, 255), track=0.04, max_w=W * 0.9)
        reveal_up(cv, a, W / 2, base + 30 * u, prog(k, 0.6, 1.2), "c")
        cta = self.handle or "BOOK YOUR SHOOT"
        b = text_img(cta.upper() if not cta.startswith("@") else cta, 28 * u, "Inter-Bold.otf",
                     (10, 10, 10), 0.18)
        bp = ease_out(prog(k, 1.1, 1.7))
        if bp > 0:
            pw, ph = b.width + 64 * u, b.height + 30 * u
            cx, cy = W / 2, base + 110 * u
            d = ImageDraw.Draw(cv)
            d.rectangle((cx - pw / 2 * bp, cy - ph / 2, cx + pw / 2 * bp, cy + ph / 2), fill=(255, 255, 255))
            place(cv, b, cx, cy, 1, prog(k, 1.4, 1.8))
        sub = text_img("VIDEO  ·  PHOTO  ·  EDITING  ·  MOTION", 20 * u, "Inter-Medium.otf", (140, 140, 140), 0.35)
        place(cv, sub, W / 2, base + 175 * u, 1, prog(k, 1.8, 2.4))

    def sec_transitions(self, cv, t):
        for hit in (4.0, 10.0, 16.0, 26.0):
            if hit - 0.18 < t < hit:
                self.slash_wipe(cv, prog(t, hit - 0.18, hit + 0.05), (255, 255, 255))

    # ---------------------------------------------------------- post
    def finish(self, cv, t):
        W, H, u = self.W, self.H, self.u
        f = np.asarray(cv).astype(np.float32)
        hits = (4.0, 10.0, 16.0, 26.0)
        beat_hits = [6.0 + j * BEAT for j in range(8)] + [s[0] for s in self.shots[1:]]
        dt = min([t - h for h in hits if t >= h] or [9])
        db = min([t - h for h in beat_hits if t >= h] or [9])
        # glitch / RGB split on hits and cuts
        ca = int((18 * math.exp(-dt * 14) + 6 * math.exp(-db * 25)) * u)
        if ca > 0:
            f[..., 0] = np.roll(f[..., 0], ca, 1)
            f[..., 2] = np.roll(f[..., 2], -ca, 1)
        # camera shake
        sh = 22 * u * math.exp(-dt * 9)
        if sh > 1:
            ox = int(sh * math.sin(t * 91)); oy = int(sh * math.cos(t * 77))
            f = np.roll(f, (oy, ox), (0, 1))
        # white flash on section hits
        fl = 0.85 * math.exp(-dt * 10)
        f = f * (1 - fl) + 255 * fl
        f *= self.vignette
        g = self.grain[int(t * FPS) % len(self.grain)]
        f += np.repeat(np.repeat(g, 2, 0), 2, 1)[:H, :W, None]
        if t > LENGTH - 0.8:
            f *= max(0.0, (LENGTH - t) / 0.8)
        if t < 0.3:
            f *= t / 0.3
        return np.clip(f, 0, 255).astype(np.uint8)


_reel = None
def _init(args):
    global _reel
    _reel = Reel(*args)


def _render(i):
    return _reel.frame(i).tobytes()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--vertical", action="store_true", help="1080x1920 for Reels / TikTok / Shorts")
    ap.add_argument("--clips", nargs="*", default=[], help="portfolio video clips")
    ap.add_argument("--photos", nargs="*", default=[], help="extra portfolio photos")
    ap.add_argument("--handle", default="", help="e.g. @fletchfmedia, shown on the end card")
    ap.add_argument("--preview", type=float, nargs="*", help="only save stills at these times")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    W, H = (1080, 1920) if a.vertical else (1920, 1080)
    out = a.out or os.path.join(HERE, "output", f"fletchfmedia_showcase_{'9x16' if a.vertical else '16x9'}.mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    args = (W, H, a.clips, a.photos, a.handle)

    if a.preview:
        r = Reel(*args)
        for t in a.preview:
            p = out.replace(".mp4", f"_t{t:05.2f}.jpg")
            Image.fromarray(r.frame(int(round(t * FPS)))).save(p, quality=88)
            print(p)
        return

    track = os.path.join(HERE, "audio/generated/showcase.wav")
    if not os.path.exists(track):
        print("generating music…", file=sys.stderr)
        make_track(track)
    n = int(LENGTH * FPS)
    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", track, "-map", "0:v", "-map", "1:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", out],
        stdin=subprocess.PIPE)
    with Pool(a.jobs, _init, (args,)) as pool:
        for j, buf in enumerate(pool.imap(_render, range(n), chunksize=4)):
            ff.stdin.write(buf)
            if j % 60 == 0:
                print(f"  {j}/{n}", file=sys.stderr)
    ff.stdin.close()
    ff.wait()
    print(out)


if __name__ == "__main__":
    main()
