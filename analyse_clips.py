#!/usr/bin/env python3
"""Per-frame sharpness (Laplacian variance) and camera shift (phase correlation)
for every clip, used by choir_promo.py to pick the steadiest, sharpest window.

  python3 analyse_clips.py proxy/ analysis.json
"""
import cv2, numpy as np, json, glob, os, sys
out={}
for p in sorted(glob.glob(sys.argv[1]+'/C????.mp4')):
    cap=cv2.VideoCapture(p); fps=cap.get(5); prev=None; sh=[]; mv=[]
    while True:
        ok,f=cap.read()
        if not ok: break
        g=cv2.cvtColor(cv2.resize(f,(480,270)),cv2.COLOR_BGR2GRAY).astype(np.float32)
        sh.append(float(cv2.Laplacian(g,cv2.CV_32F).var()))
        if prev is not None:
            (dx,dy),_=cv2.phaseCorrelate(prev,g); mv.append(float(np.hypot(dx,dy)))
        else: mv.append(0.0)
        prev=g
    out[os.path.basename(p)[:-4]]={'fps':fps,'sharp':sh,'shift':mv}
    print(os.path.basename(p), len(sh), round(np.median(sh)), round(np.median(mv),2), flush=True)
json.dump(out,open(sys.argv[2],'w'))
