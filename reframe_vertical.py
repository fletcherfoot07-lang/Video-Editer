#!/usr/bin/env python3
"""
Reframe a 16:9 edit to 9:16 (Reels / TikTok / Shorts), one fixed crop per shot,
placed over the people in that shot (faces weighted most, then bodies).

  python3 reframe_vertical.py source_4k.mp4 -o vertical.mp4 [--crops crops.json]

Writes the chosen crops next to the output (<output>.crops.json). Edit the
"x" values (0 = left edge, 1 = right edge, crop centre) and pass the file back
with --crops to re-render with your own framing.
"""
import argparse, json, subprocess
import numpy as np
import cv2


def probe(path):
    j = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:format=duration", "-of", "json", path]))
    s = j["streams"][0]
    return s["width"], s["height"], float(j["format"]["duration"])


def detect_cuts(path, thr):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf",
                          f"scale=480:-2,select='gt(scene,{thr})',metadata=print:file=-",
                          "-an", "-f", "null", "-"], capture_output=True, text=True).stdout
    return [float(l.split("pts_time:")[1].split()[0]) for l in out.splitlines() if "pts_time:" in l]


def frame_at(path, t, w=960):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path,
                                   "-frames:v", "1", "-vf", f"scale={w}:-2", "-f", "rawvideo",
                                   "-pix_fmt", "bgr24", "-"])
    h = len(raw) // (w * 3)
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3)


FACE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
PROF = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
HOG = cv2.HOGDescriptor(); HOG.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())


def interest(img):
    """Column weight profile (len = width) of where people are."""
    H, W = img.shape[:2]
    g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    prof = np.zeros(W)
    faces = list(FACE.detectMultiScale(g, 1.1, 6, minSize=(24, 24)))
    faces += list(PROF.detectMultiScale(g, 1.1, 6, minSize=(24, 24)))
    fl = cv2.flip(g, 1)
    for (x, y, w, h) in PROF.detectMultiScale(fl, 1.1, 6, minSize=(24, 24)):
        faces.append((W - x - w, y, w, h))
    for (x, y, w, h) in faces:
        prof[x:x + w] += 4.0 * (w / W) ** 0.5 * 10
    rects, ws = HOG.detectMultiScale(g, winStride=(8, 8), scale=1.05)
    for (x, y, w, h), s in zip(rects, np.ravel(ws) if len(rects) else []):
        if s > 0.4:
            prof[x:x + w] += 1.0 * (h / H)
    return prof, len(faces), len(rects)


def best_x(prof, win):
    """Centre (0..1) of the window of width win (px) that captures most interest."""
    W = len(prof)
    if prof.sum() < 1e-6:
        return 0.5
    c = np.concatenate([[0], np.cumsum(prof)])
    sums = c[win:] - c[:-win]
    # mild bias towards the middle so ties don't hug the edge
    pos = np.arange(len(sums))
    centre = (pos + win / 2) / W
    sums = sums * (1 - 0.15 * np.abs(centre - 0.5))
    return float(centre[int(np.argmax(sums))])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src"); p.add_argument("-o", "--output", required=True)
    p.add_argument("--crops", help="JSON from an earlier run, to reuse/edit framing")
    p.add_argument("--scene", type=float, default=0.2)
    p.add_argument("--size", default="1080:1920")
    p.add_argument("--analyse", help="lower-res copy to analyse (faster); defaults to src")
    a = p.parse_args()

    W, H, dur = probe(a.src)
    ana = a.analyse or a.src
    if a.crops:
        shots = json.load(open(a.crops))
    else:
        bounds = [0.0] + detect_cuts(ana, a.scene) + [dur]
        shots = []
        for s, e in zip(bounds, bounds[1:]):
            prof = None; nf = nb = 0
            for k in (0.2, 0.5, 0.8):
                img = frame_at(ana, s + (e - s) * k)
                pr, f, b = interest(img)
                prof = pr if prof is None else prof + pr
                nf += f; nb += b
            win = int(round(len(prof) * (H * 9 / 16) / W))
            x = best_x(prof, win)
            shots.append({"start": round(s, 4), "end": round(e, 4), "x": round(x, 3),
                          "faces": nf, "bodies": nb})
            print(f"{s:6.2f}-{e:6.2f}  x={x:.2f}  faces={nf} bodies={nb}", flush=True)
        json.dump(shots, open(a.output + ".crops.json", "w"), indent=1)

    cw = int(H * 9 / 16) // 2 * 2
    xs = [min(max(int(sh["x"] * W - cw / 2), 0), W - cw) for sh in shots]
    expr = str(xs[-1])
    for sh, x in reversed(list(zip(shots[:-1], xs[:-1]))):
        expr = f"if(lt(t\\,{sh['end']})\\,{x}\\,{expr})"
    OW, OH = a.size.split(":")
    subprocess.run(["ffmpeg", "-v", "error", "-stats", "-y", "-i", a.src, "-vf",
                    f"crop={cw}:{H}:x='{expr}':y=0,scale={OW}:{OH}:flags=lanczos,setsar=1",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "10", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", a.output], check=True)
    print("wrote", a.output)


if __name__ == "__main__":
    main()
