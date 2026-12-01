#!/usr/bin/env python3
"""Cut reusable pieces (logo, gold card, photos, socials row) out of the
Jesters reference graphics, keying out the navy background + dot grid."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

R = "assets/jesters/"


def key(img, box, thresh=(18, 70), fill_holes=False, dots=True):
    im = np.asarray(img.convert("RGB").crop(box), np.float32)
    border = np.concatenate([im[0], im[-1], im[:, 0], im[:, -1]])
    bg = np.median(border, 0)
    dist = np.abs(im - bg).max(2)
    a = np.clip((dist - thresh[0]) / (thresh[1] - thresh[0]), 0, 1)
    # drop the dot grid: keep only pixels near substantial shapes
    if dots:
        m = Image.fromarray((a * 255).astype(np.uint8))
        big = m.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(31))
        a *= np.asarray(big, np.float32) / 255
    if fill_holes:      # solid object: everything not reachable from outside is opaque
        b = Image.fromarray(((a > 0.5) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
        b = b.point(lambda v: 255 if v else 0).convert("L")
        ImageDraw.floodfill(b, (0, 0), 128)
        inside = np.asarray(b) != 128
        a = np.maximum(a, inside.astype(np.float32))
    rgb = (im - bg[None, None] * (1 - a[..., None])) / np.maximum(a[..., None], 1e-3)
    out = np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8)
    o = Image.fromarray(out, "RGBA")
    return o.crop(o.getbbox())


story = Image.open(R + "ref_book_now_story.png")
gold = Image.open(R + "ref_gold_card.png")
ww = Image.open(R + "ref_winter_wonderland.png")

# club's own logo file (black background) - keyed, keeps the small NIGHTCLUB / EST. 1987 text
# Club logo (black background). The masks keep their black outlines (holes
# filled); the lettering is keyed so its counters stay see-through.
src = np.asarray(Image.open(R + "logo_original.png").convert("RGB"), np.float32)
alpha = np.clip((src.max(2) - 20) / 40, 0, 1)
fill = Image.fromarray(((alpha > 0.5) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
ImageDraw.floodfill(fill, (0, 0), 128)
inside = (np.asarray(fill) != 128).astype(np.float32)
inside[150:] = 0                                   # masks only, not the lettering
alpha = np.maximum(alpha, inside)
rgb = src / np.maximum(alpha[..., None], 1e-3)     # un-premultiply against black
logo = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")
logo.crop(logo.getbbox()).save(R + "logo.png")
key(gold, (250, 570, 830, 958), (20, 80), fill_holes=True).save(R + "gold_card.png")
ww.convert("RGB").crop((90, 492, 990, 852)).save(R + "photo_santa.png")
ww.convert("RGB").crop((82, 910, 512, 1142)).save(R + "photo_grotto.png")
ww.convert("RGB").crop((570, 910, 998, 1142)).save(R + "photo_bar.png")
print("ok")
