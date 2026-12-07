#!/usr/bin/env python3
"""Cut each EDL entry out of the 4K camera files into a 1080x1920 30fps
intermediate (rotation from the camera metadata is applied by ffmpeg)."""
import os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from edl import EDL


def cut(args):
    i, (clip, a, b), footage, out = args
    dst = f"{out}/seg{i}.mp4"
    if os.path.exists(dst):
        return dst
    subprocess.check_call([
        "ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{b - a + 0.1:.3f}",
        "-i", f"{footage}/{clip}.MP4", "-an",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps=30",
        "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", dst + ".tmp.mp4"])
    os.rename(dst + ".tmp.mp4", dst)
    return dst


if __name__ == "__main__":
    footage, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    with ThreadPoolExecutor(2) as ex:
        for d in ex.map(cut, [(i, e, footage, out) for i, e in enumerate(EDL)]):
            print(d, flush=True)
