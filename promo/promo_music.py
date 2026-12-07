#!/usr/bin/env python3
"""Original music bed + sound design for the podcast promo, built from the
synth parts in ../music_gen.py, then mixed under the dialogue with ducking.

Arrangement (times on the output timeline):
  0      - DROP   "the 9-5": ticking clock, a dull mechanical pulse, riser
  DROP   - BREAK  full beat (kick/snare/hats, 808, bell melody)
  BREAK  - TITLE  drums out, pad + riser
  TITLE  - end    impact + braam under the title card, fade out
"""
import os, sys, wave
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from music_gen import (SR, Track, kick, snare, clap, hat, bass808, bell, pad,
                       riser, impact, braam, lowpass, highpass, t_, rng)

BPM = 96


def tick(dur=0.05, f=3200):
    t = t_(dur)
    return np.sin(2 * np.pi * f * t) * np.exp(-t * 90) * 0.5


def whoosh(dur=0.45):
    t = t_(dur)
    n = rng.standard_normal(len(t))
    x = lowpass(n, 900) * (1 - t / dur) + highpass(n, 2500) * (t / dur)
    env = np.sin(np.pi * t / dur) ** 2
    return x * env * 0.35


def build(length, drop, brk, title, slams):
    T = Track(BPM, length)
    beat, bar = T.beat, T.beat * 4
    off = drop % bar                       # put a downbeat exactly on the drop
    root = 41                              # F
    mel = [12, None, 15, None, 19, None, 17, 15, 12, None, 10, None, 15, None, 12, None]
    chords = [[0, 3, 7], [-4, 0, 3], [-2, 2, 5], [-5, -2, 3]]

    # --- intro: clock ticks on every beat + a muted pulse ----------------
    t = 0.0
    while t < drop - beat * 0.5:
        T.add("fx", tick(f=3200 if int(round(t / beat)) % 2 else 2400), t, 0.7)
        t += beat / 2 if t > drop - bar else beat
    for k in range(int(drop / beat) + 1):
        T.add("bass", lowpass(kick(0.5, 0.4), 300), k * beat, 0.5)
    T.add("music", pad([root + 12, root + 15, root + 19], drop, 700, 0.8), 0, 0.6)
    T.add("fx", riser(bar), drop - bar, 0.9)

    # --- main beat ------------------------------------------------------
    for at, s in T.steps(drop, brk):
        at_bar = int((at - off) / bar)
        ch = chords[at_bar % 4]
        if s in (0, 7, 10):
            T.add("drums", kick(1.3), at)
        if s in (4, 12):
            T.add("drums", snare(), at, 0.8)
            T.add("drums", clap(), at, 0.5)
        if s % 2 == 0:
            T.add("drums", hat(), at, 0.6 if s % 4 else 0.8)
        if s == 14 and at_bar % 2:
            for k in range(3):
                T.add("drums", hat(), at + k * T.step * 2 / 3, 0.5)
        if mel[s] is not None:
            T.add("music", bell(root + 24 + mel[s] + ch[0], 0.7), at, 0.45)
        if s in (0, 10):
            T.add("bass", bass808(root - 12 + ch[0], T.step * 6, drive=3), at)
    for b in range(int((brk - drop) / bar) + 1):
        ch = chords[b % 4]
        T.add("music", pad([root + 12 + n for n in ch], bar, 1100), drop + b * bar, 0.6)

    # --- break into title -------------------------------------------------
    T.add("music", pad([root + 12, root + 15, root + 19, root + 24], title - brk + 0.3, 900, 0.2), brk, 0.8)
    T.add("fx", riser(title - brk), brk, 0.8)
    T.add("fx", impact(3.0), title, 1.0)
    T.add("bass", braam([root - 12, root, root + 7], length - title), title, 0.8)
    T.add("music", pad([root + 12, root + 15, root + 19, root + 24], length - title, 1600, 0.4), title, 0.7)

    T.add("fx", impact(2.0), drop, 0.7)
    for s in slams:                         # whooshes under the text slams
        T.add("fx", whoosh(), s - 0.2, 0.35)
    return T


def render_bus(T, length):
    d = T.bus
    from music_gen import reverb
    music = reverb(d["music"], 1.8, 0.45, 0.3)
    x = d["drums"] + d["bass"] * 0.9 + music + d["fx"]
    x = highpass(x, 30, 2)[: int(length * SR)]
    x = np.tanh(x / (np.abs(x).max() + 1e-9) * 1.5)
    return x / np.abs(x).max()


def load_mono(path):
    with wave.open(path) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    if sr != SR:                                   # linear resample to 44.1k
        n = int(len(x) * SR / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x


def mix(speech_path, out, length, drop, brk, title, slams):
    sp = load_mono(speech_path)
    n = int(length * SR)
    sp = np.pad(sp, (0, max(0, n - len(sp))))[:n]
    sp = sp / (np.abs(sp).max() + 1e-9) * 0.9
    # speech envelope -> ducking gain for the music
    win = int(0.05 * SR)
    env = np.sqrt(np.convolve(sp ** 2, np.ones(win) / win, "same"))
    talk = (env > 0.02).astype(float)
    k = int(0.25 * SR)
    talk = np.convolve(talk, np.ones(k) / k, "same").clip(0, 1)   # smooth attack/release
    mus = render_bus(build(length, drop, brk, title, slams), length)
    duck = 0.30 - 0.18 * talk                                     # 0.30 open, 0.12 under voice
    t = np.arange(n) / SR
    duck = np.where(t >= title, 0.30 - 0.12 * talk, duck)         # bigger under the title card
    y = sp + mus * duck
    fade = int(1.2 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    y = np.tanh(y * 1.1) / np.tanh(1.1)
    y = np.stack([y, y], 1)
    with wave.open(out, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((y.clip(-1, 1) * 32767).astype(np.int16).tobytes())
