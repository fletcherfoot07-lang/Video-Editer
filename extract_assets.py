#!/usr/bin/env python3
"""Cut reusable pieces (logo, gold card, photos, socials row) out of the
Jesters reference graphics, keying out the navy background + dot grid."""
import numpy as np
from PIL import Image, ImageFilter

R = "assets/jesters/"


def key(img, box, thresh=(18, 70), fill_holes=False):
    im = np.asarray(img.convert("RGB").crop(box), np.float32)
    border = np.concatenate([im[0], im[-1], im[:, 0], im[:, -1]])
    bg = np.median(border, 0)
    dist = np.abs(im - bg).max(2)
    a = np.clip((dist - thresh[0]) / (thresh[1] - thresh[0]), 0, 1)
    # drop the dot grid: keep only pixels near substantial shapes
    m = Image.fromarray((a * 255).astype(np.uint8))
    big = m.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(31))
    a *= np.asarray(big, np.float32) / 255
    if fill_holes:      # solid object: everything not reachable from outside is opaque
        from PIL import ImageDraw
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

key(story, (400, 195, 690, 475)).save(R + "logo.png")
key(gold, (250, 570, 830, 958), (20, 80), fill_holes=True).save(R + "gold_card.png")
ww.convert("RGB").crop((90, 492, 990, 852)).save(R + "photo_santa.png")
ww.convert("RGB").crop((82, 910, 512, 1142)).save(R + "photo_grotto.png")
ww.convert("RGB").crop((570, 910, 998, 1142)).save(R + "photo_bar.png")
print("ok")
