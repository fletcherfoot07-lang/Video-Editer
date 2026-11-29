#!/usr/bin/env python3
"""Per-clip white-balance gains (partial grey-world) for choir_promo.py.

  python3 clip_wb.py proxy/ wb.json [strength=0.6]
"""
import glob, json, os, subprocess, sys
import numpy as np

src, out = sys.argv[1], sys.argv[2]
k = float(sys.argv[3]) if len(sys.argv) > 3 else 0.6
res = {}
for p in sorted(glob.glob(os.path.join(src, "C????.mp4"))):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", p, "-vf", "fps=2,scale=160:90",
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
    a = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.float32)
    lum = a.mean(1)
    chroma = a.max(1) - a.min(1)
    # estimate from near-neutral pixels only (walls, greys) so a red wall
    # or a purple jumper isn't mistaken for a colour cast
    sel = (lum > 40) & (lum < 235) & (chroma < 0.35 * lum)
    m = (a[sel] if sel.sum() > 500 else a).mean(0)
    g = (m.mean() / m) ** k                    # partial correction toward neutral grey
    g = np.clip(g / g.max(), 0.84, 1.0)        # never push a channel above 1, cap the shift
    res[os.path.basename(p)[:-4]] = [round(float(x), 4) for x in g]
    print(os.path.basename(p), np.round(m), res[os.path.basename(p)[:-4]], flush=True)
json.dump(res, open(out, "w"), indent=0)
