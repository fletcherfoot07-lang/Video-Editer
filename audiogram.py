#!/usr/bin/env python3
"""
Podcast audiogram renderer: logo + animated waveform synced to the audio -> MP4.

Layout: blurred, darkened copy of the logo fills the background; the logo sits
centred in a rounded card and pulses gently with loudness; a mirrored bar
spectrum animates under it; a thin progress bar runs along the bottom.
Optional title / subtitle text above the logo.

Usage:
  python3 audiogram.py episode.mp3 logo.png -o output/audiogram.mp4
  python3 audiogram.py ep.wav logo.png -o out.mp4 --format vertical \
      --title "Episode 12" --subtitle "With a guest" --start 60 --duration 45
  --format   square (1080x1080, default) | vertical (1080x1920) | landscape (1920x1080)
  --color    bar colour as hex (default: picked from the logo)
"""
import argparse, colorsys, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 30
SR = 44100
SIZES = {"square": (1080, 1080), "vertical": (1080, 1920), "landscape": (1920, 1080)}
FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"


def load_audio(path, start, duration):
    cmd = ["ffmpeg", "-v", "error"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.check_output(cmd), dtype=np.float32)


def bar_levels(audio, n_bars):
    """Per-video-frame bar heights in 0..1, log-spaced 70 Hz - 5 kHz bands (the speech range),
    with fast attack / slow release so the bars move like a real meter."""
    hop = SR / FPS
    n_frames = int(len(audio) / hop)
    win = 2048
    window = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, 1 / SR)
    edges = np.geomspace(70, 5000, n_bars + 1)
    idx = [(np.searchsorted(freqs, lo), max(np.searchsorted(freqs, hi), np.searchsorted(freqs, lo) + 1))
           for lo, hi in zip(edges[:-1], edges[1:])]
    padded = np.concatenate([np.zeros(win // 2, np.float32), audio, np.zeros(win, np.float32)])
    raw = np.zeros((n_frames, n_bars), np.float32)
    loud = np.zeros(n_frames, np.float32)
    for f in range(n_frames):
        s = int(f * hop)
        chunk = padded[s:s + win] * window
        mag = np.abs(np.fft.rfft(chunk))
        raw[f] = [mag[a:b].mean() for a, b in idx]
        loud[f] = np.sqrt(np.mean(chunk ** 2))
    db = 20 * np.log10(raw + 1e-6)
    # Normalise against the loud end of the episode so quiet stretches still move.
    top = np.percentile(db, 99.5)
    lv = np.clip((db - (top - 45)) / 45, 0, 1)
    # Gentle tilt so highs (naturally weaker in speech) are still visible.
    lv = np.clip(lv * np.linspace(0.9, 1.25, n_bars), 0, 1)
    out = np.zeros_like(lv)
    prev = np.zeros(n_bars, np.float32)
    for f in range(n_frames):
        cur = lv[f]
        prev = np.where(cur > prev, prev + (cur - prev) * 0.75, prev * 0.82 + cur * 0.18)
        out[f] = prev
    loud = loud / (np.percentile(loud, 99) + 1e-6)
    loud_s = np.zeros_like(loud)
    p = 0.0
    for f in range(n_frames):
        p = p + (min(loud[f], 1.2) - p) * (0.5 if loud[f] > p else 0.12)
        loud_s[f] = p
    return out, loud_s


def accent_colour(logo):
    """Most saturated common colour in the logo, brightened for contrast on dark bg."""
    small = logo.convert("RGBA").resize((64, 64))
    best, score = (255, 255, 255), -1
    counts = {}
    for r, g, b, a in np.asarray(small).reshape(-1, 4).tolist():
        if a < 128:
            continue
        key = (r // 24 * 24, g // 24 * 24, b // 24 * 24)
        counts[key] = counts.get(key, 0) + 1
    for (r, g, b), c in counts.items():
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        sc = np.sqrt(c) * (s ** 2) * (1 - abs(l - 0.5) * 2)
        if sc > score:
            best, score = (r, g, b), sc
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in best))
    if s < 0.15:
        return (255, 255, 255)
    r, g, b = colorsys.hls_to_rgb(h, max(0.55, min(l, 0.7)), max(s, 0.6))
    return (int(r * 255), int(g * 255), int(b * 255))


def hex_colour(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def fit_text(draw, text, path, max_w, size):
    while size > 20:
        font = ImageFont.truetype(path, size)
        if draw.textlength(text, font=font) <= max_w:
            return font
        size -= 4
    return ImageFont.truetype(path, size)


def wordmark_white(path, crop_left=0.0, colour=(255, 255, 255)):
    """Dark-on-light wordmark -> white-on-transparent RGBA, trimmed to its ink.
    crop_left drops the left fraction of the image (e.g. a logo mark beside the text)."""
    im = Image.open(path).convert("L")
    im = im.crop((int(im.width * crop_left), 0, im.width, im.height))
    alpha = Image.eval(im, lambda v: 255 - v)
    out = Image.new("RGBA", im.size, (*colour, 0))
    out.putalpha(alpha)
    return out.crop(alpha.point(lambda v: 255 if v > 40 else 0).getbbox())


def build_background(logo, W, H, title, subtitle, title_img=None, bg_colour=None, text_colour=(255, 255, 255)):
    """Static layer: blurred logo fill (or a radial gradient of bg_colour) + text."""
    if bg_colour:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.42) / H) ** 2) / 0.75
        light = sum(bg_colour) / 3 > 160
        # Light backgrounds get only a faint edge falloff so they still read as the colour.
        k = ((1.0 - 0.06 * np.clip(r, 0, 1) ** 2) if light else (1.45 - 0.9 * np.clip(r, 0, 1)))[..., None]
        bg = Image.fromarray(np.clip(np.array(bg_colour, np.float32) * k, 0, 255).astype(np.uint8))
        return draw_titles(bg, W, H, title, subtitle, title_img, text_colour)
    lg = logo.convert("RGB")
    scale = max(W / lg.width, H / lg.height) * 1.15
    bg = lg.resize((int(lg.width * scale), int(lg.height * scale)), Image.LANCZOS)
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2,
                  (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(60))
    shade = np.linspace(0.42, 0.22, H)[:, None, None]
    bg = Image.fromarray((np.asarray(bg, np.float32) * shade).astype(np.uint8))
    return draw_titles(bg, W, H, title, subtitle, title_img, text_colour)


def draw_titles(bg, W, H, title, subtitle, title_img, text_colour=(255, 255, 255)):
    d = ImageDraw.Draw(bg)
    y = int(H * (0.07 if H > W else 0.06))
    if title_img is not None:
        ti = title_img.copy()
        ti.thumbnail((int(W * 0.62), int(H * 0.13)), Image.LANCZOS)
        bg.paste(ti, ((W - ti.width) // 2, y), ti)
        y += ti.height + int(min(W, H) * 0.02)
    if title:
        f = fit_text(d, title, FONT_BOLD, W * 0.88, int(min(W, H) * 0.065))
        d.text((W / 2, y), title, font=f, fill=text_colour, anchor="ma")
        y += f.size * 1.3
    if subtitle:
        f = fit_text(d, subtitle, FONT_REG, W * 0.88, int(min(W, H) * 0.04))
        d.text((W / 2, y), subtitle, font=f, fill=text_colour, anchor="ma")
    return bg


def logo_card(logo, size):
    """Logo on a rounded card with a soft shadow, as RGBA of side `size`."""
    lg = logo.convert("RGBA")
    lg.thumbnail((size, size), Image.LANCZOS)
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    card.paste(lg, ((size - lg.width) // 2, (size - lg.height) // 2), lg)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 14, fill=255)
    # Only round the corners if the logo fills its square (not for transparent logos).
    if lg.width == size and lg.height == size and lg.getextrema()[3][0] == 255:
        card.putalpha(mask)
        ImageDraw.Draw(card).rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 14,
                                               outline=(255, 255, 255, 70), width=max(2, size // 250))
    pad = size // 5                                       # room for the blur to fade out fully
    off, blur = size // 30, size // 20
    shadow = Image.new("RGBA", (size + 2 * pad, size + 2 * pad), (0, 0, 0, 0))
    sm = Image.new("L", shadow.size, 0)
    ImageDraw.Draw(sm).rounded_rectangle((pad, pad + off, pad + size, pad + size + off),
                                         radius=size // 14, fill=150)
    shadow.putalpha(sm.filter(ImageFilter.GaussianBlur(blur)))
    shadow.alpha_composite(card, (pad, pad))
    return shadow, pad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio")
    ap.add_argument("logo")
    ap.add_argument("-o", "--out", default="output/audiogram.mp4")
    ap.add_argument("--format", choices=SIZES, default="square")
    ap.add_argument("--title", default="")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--title-image", default="", help="dark-on-light wordmark shown in white as the title")
    ap.add_argument("--title-image-crop", type=float, default=0.0,
                    help="fraction of the title image's left side to drop (e.g. a logo beside the text)")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--duration", type=float, default=0)
    ap.add_argument("--bars", type=int, default=48)
    ap.add_argument("--color", default="")
    ap.add_argument("--music", default="", help="background music, looped and ducked under the voice")
    ap.add_argument("--music-db", type=float, default=-21,
                    help="music level in dB relative to its file (default -21); voice is normalised to -16 LUFS")
    ap.add_argument("--text-color", default="FFFFFF", help="title / wordmark colour as hex (default white)")
    ap.add_argument("--bg", default="", help="background colour as hex (default: blurred logo)")
    a = ap.parse_args()

    W, H = SIZES[a.format]
    logo = Image.open(a.logo)
    colour = hex_colour(a.color) if a.color else accent_colour(logo)
    print(f"bar colour {colour}", file=sys.stderr)

    audio = load_audio(a.audio, a.start, a.duration)
    levels, loud = bar_levels(audio, a.bars)
    n_frames = len(levels)
    print(f"{n_frames} frames ({n_frames / FPS:.1f}s)", file=sys.stderr)

    title_img = wordmark_white(a.title_image, a.title_image_crop, hex_colour(a.text_color)) if a.title_image else None
    bg = build_background(logo, W, H, a.title, a.subtitle, title_img,
                          hex_colour(a.bg) if a.bg else None, hex_colour(a.text_color))
    side = min(W, H)
    has_text = bool(a.title or a.subtitle or title_img)
    if a.format == "vertical":
        logo_size, logo_cy = int(W * 0.64), int(H * (0.42 if has_text else 0.37))
        wave_cy, wave_h, wave_w = int(H * 0.73), int(H * 0.12), int(W * 0.82)
    else:
        logo_size, logo_cy = int(side * 0.44), int(H * (0.445 if has_text else 0.39))
        wave_cy, wave_h = int(H * 0.81), int(H * 0.15)
        wave_w = int(W * (0.80 if a.format == "square" else 0.55))
    card, pad = logo_card(logo, logo_size)
    slot = wave_w / a.bars
    bar_w = max(3, int(slot * 0.62))
    x0 = (W - wave_w) / 2
    # Quiet bars and the progress track are the bar colour faded toward the background.
    base = hex_colour(a.bg) if a.bg else (20, 20, 20)
    dim = tuple(int(c + (b - c) * 0.45) for c, b in zip(colour, base))
    track = tuple(int(c + (b - c) * 0.75) for c, b in zip(colour, base))

    enc = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-ss", str(a.start), *(["-t", str(a.duration)] if a.duration else []), "-i", a.audio,
        *(["-stream_loop", "-1", "-i", a.music,
           "-filter_complex",
           "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,asplit[v][sc];"
           f"[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={a.music_db}dB,"
           f"atrim=0:{n_frames / FPS:.3f},"
           f"afade=t=out:st={max(0, n_frames / FPS - 3):.2f}:d=3[m];"
           "[m][sc]sidechaincompress=threshold=0.05:ratio=3:attack=30:release=600[md];"
           "[v][md]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.89[a]",
           "-map", "0:v", "-map", "[a]"] if a.music else ["-map", "0:v", "-map", "1:a"]),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", a.out,
    ], stdin=subprocess.PIPE)

    cache = {}
    for f in range(n_frames):
        frame = bg.copy()
        # Logo pulse: up to +4% scale with loudness. Quantise to reuse resized cards.
        s = round(1 + 0.04 * min(loud[f], 1.0), 3)
        if s not in cache:
            cache[s] = card.resize((int(card.width * s), int(card.height * s)), Image.BILINEAR)
        c = cache[s]
        frame.paste(c, (W // 2 - c.width // 2, logo_cy - c.height // 2), c)

        d = ImageDraw.Draw(frame)
        for i, v in enumerate(levels[f]):
            h = max(bar_w, int(v * wave_h / 2) * 2)
            x = int(x0 + i * slot + (slot - bar_w) / 2)
            fill = colour if v > 0.08 else dim
            d.rounded_rectangle((x, wave_cy - h // 2, x + bar_w, wave_cy + h // 2),
                                radius=bar_w // 2, fill=fill)
        # Progress bar along the bottom.
        py = H - int(side * 0.045)
        px0, px1 = int(W * 0.08), int(W * 0.92)
        d.rounded_rectangle((px0, py - 3, px1, py + 3), radius=3, fill=track)
        d.rounded_rectangle((px0, py - 3, px0 + int((px1 - px0) * (f + 1) / n_frames), py + 3),
                            radius=3, fill=colour)
        enc.stdin.write(frame.tobytes())
        if f % (FPS * 30) == 0:
            print(f"  {f / FPS:.0f}s", file=sys.stderr)
    enc.stdin.close()
    sys.exit(enc.wait())


if __name__ == "__main__":
    main()
