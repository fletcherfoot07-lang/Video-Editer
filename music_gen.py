#!/usr/bin/env python3
"""
Original, copyright-free beat generator for the speed-ramp edits.

Every track has the same shape as the reference edit:
  * an energetic "quick cuts" section that ends on a bar line near 8 s,
  * a riser + short stop into an impact at the hero shot,
  * a heavier groove under the slow-mo hero shot, fading out at the end.

Usage:
  python3 music_gen.py <style> out.wav [--length 12.5]
  styles: phonk, house, trap, dnb, cinematic, podcast (lo-fi bed for speech)

It also prints JSON with the cut times (on the beat grid) and the hero time,
which speed_ramp_edit.py takes via --cuts / --end.
"""
import argparse, json, wave
import numpy as np

SR = 44100
rng = np.random.default_rng(7)


# ----------------------------------------------------------------- helpers
def t_(dur):
    return np.arange(int(dur * SR)) / SR


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def spec_filter(x, fn):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X * fn(f), len(x))


def lowpass(x, fc, order=4):
    return spec_filter(x, lambda f: 1 / np.sqrt(1 + (f / fc) ** (2 * order)))


def highpass(x, fc, order=4):
    return spec_filter(x, lambda f: 1 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * order)))


def bandpass(x, lo, hi):
    return highpass(lowpass(x, hi), lo)


def saw(freq, t):
    return 2 * ((freq * t) % 1.0) - 1


def reverb(x, size=1.6, decay=0.35, mix=0.25):
    ir_t = t_(size)
    ir = rng.standard_normal(len(ir_t)) * np.exp(-ir_t / decay)
    ir = lowpass(ir, 6000)
    ir /= np.sqrt((ir ** 2).sum())
    n = len(x) + len(ir)
    wet = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(ir, n), n)[:len(x)]
    return x * (1 - mix) + wet * mix * 3


# ----------------------------------------------------------------- drums
def kick(hard=1.0, dur=0.55):
    t = t_(dur)
    f = 44 + 120 * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-t * 5.5)
    x += 0.4 * np.exp(-t * 300) * rng.standard_normal(len(t))      # click
    return np.tanh(x * (1.5 + hard)) * 0.9


def snare(dur=0.3):
    t = t_(dur)
    n = highpass(rng.standard_normal(len(t)), 1500) * np.exp(-t * 16)
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28)
    return np.tanh((0.7 * n + 0.6 * tone) * 1.5) * 0.7


def clap(dur=0.35):
    t = t_(dur)
    env = np.zeros(len(t))
    for d in (0, 0.009, 0.018):
        s = int(d * SR)
        env[s:] += np.exp(-(t[: len(t) - s]) * 90)
    env += 0.5 * np.exp(-t * 11)
    return bandpass(rng.standard_normal(len(t)), 900, 6000) * env * 0.6


def hat(open_=False):
    dur = 0.35 if open_ else 0.06
    t = t_(dur)
    x = highpass(rng.standard_normal(len(t)), 7500) * np.exp(-t * (9 if open_ else 70))
    return x * (0.22 if open_ else 0.28)


def tom(note, dur=0.8):
    t = t_(dur)
    f = midi(note) * (1 + 0.6 * np.exp(-t * 20))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4)
    x += 0.3 * lowpass(rng.standard_normal(len(t)), 900) * np.exp(-t * 14)
    return np.tanh(x * 2) * 0.8


# ----------------------------------------------------------------- tonal
def bass808(note, dur, glide_from=None, drive=2.5):
    t = t_(dur)
    f = np.full(len(t), midi(note))
    if glide_from is not None:
        f = midi(note) + (midi(glide_from) - midi(note)) * np.exp(-t * 18)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR)
    env = np.minimum(t / 0.004, 1) * np.exp(-t * 1.2)
    env[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    return np.tanh(x * env * drive) * 0.75


def cowbell(note, dur=0.25):
    t = t_(dur)
    f = midi(note)
    x = np.sign(np.sin(2 * np.pi * f * t)) + np.sign(np.sin(2 * np.pi * f * 1.48 * t))
    x = bandpass(x, 400, 4000) * np.exp(-t * 9)
    return np.tanh(x * 3) * 0.28


def bell(note, dur=0.9):
    t = t_(dur)
    f = midi(note)
    x = (np.sin(2 * np.pi * f * t) * np.exp(-t * 3)
         + 0.5 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 5)
         + 0.25 * np.sin(2 * np.pi * f * 3.01 * t) * np.exp(-t * 8))
    return x * np.minimum(t / 0.002, 1) * 0.22


def pluck(note, dur=0.3, fc=2500):
    t = t_(dur)
    x = saw(midi(note), t) + saw(midi(note) * 1.007, t)
    return lowpass(x, fc) * np.exp(-t * 10) * 0.18


def pad(notes, dur, fc=1400, attack=0.3):
    t = t_(dur)
    x = np.zeros(len(t))
    for n in notes:
        for det in (-0.08, 0, 0.08):
            x += saw(midi(n + det), t + rng.random())
    x = lowpass(x, fc, 2)
    env = np.minimum(t / attack, 1) * np.minimum((dur - t) / 0.2, 1)
    return x * env * 0.05


def reese(note, dur, fc=700):
    t = t_(dur)
    x = saw(midi(note), t) + saw(midi(note) * 1.012, t) + 0.6 * np.sin(2 * np.pi * midi(note - 12) * t)
    x = lowpass(x, fc, 3)
    env = np.minimum(t / 0.01, 1) * np.minimum((dur - t) / 0.02, 1)
    return np.tanh(x * env * 1.5) * 0.35


def stab(notes, dur=0.25, fc=3000):
    t = t_(dur)
    x = sum(saw(midi(n), t) + saw(midi(n) * 1.005, t) for n in notes)
    return lowpass(x, fc) * np.exp(-t * 9) * 0.07


def riser(dur):
    t = t_(dur)
    n = rng.standard_normal(len(t))
    # crossfade from a dark to a bright filtered noise = upward sweep
    x = lowpass(n, 1200) * (1 - t / dur) + highpass(n, 3000) * (t / dur)
    sweep = np.sin(2 * np.pi * np.cumsum(200 * 2 ** (3 * t / dur)) / SR) * 0.15
    return (x * 0.5 + sweep) * (t / dur) ** 2 * 0.5


def impact(dur=2.5):
    t = t_(dur)
    f = 30 + 70 * np.exp(-t * 6)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.3)
    crash = highpass(rng.standard_normal(len(t)), 3000) * np.exp(-t * 2.5) * 0.25
    return reverb(np.tanh(boom * 2.5) * 0.9 + crash, 2.5, 0.6, 0.35)


def braam(notes, dur):
    t = t_(dur)
    x = sum(saw(midi(n), t) + saw(midi(n) * 1.01, t) for n in notes)
    x = lowpass(x, 1100, 3)
    env = np.minimum(t / 0.03, 1) * np.exp(-t * 0.8)
    return np.tanh(x * env * 1.2) * 0.4


# ----------------------------------------------------------------- arranger
class Track:
    def __init__(self, bpm, length):
        self.bpm, self.length = bpm, length
        self.beat = 60 / bpm
        self.step = self.beat / 4
        n = int((length + 3) * SR)
        self.bus = {k: np.zeros(n) for k in ("drums", "bass", "music", "fx")}
        bar = self.beat * 4
        self.hero = round(8.0 / bar) * bar                   # bar line nearest 8 s

    def add(self, bus, x, at, gain=1.0):
        s = int(at * SR)
        if s < 0 or s >= len(self.bus[bus]):
            return
        e = min(s + len(x), len(self.bus[bus]))
        self.bus[bus][s:e] += x[: e - s] * gain

    def steps(self, start, end):
        """Yield (time, step-in-bar) for every 16th between start and end."""
        i = int(np.ceil(start / self.step - 1e-6))
        while i * self.step < end - 1e-6:
            yield i * self.step, i % 16
            i += 1

    def transition(self, stop_beats=1):
        """Riser into a short silence, then impact on the hero downbeat."""
        h = self.hero
        rlen = 4 * self.beat
        self.add("fx", riser(rlen), h - stop_beats * self.beat - rlen, 0.8)
        # carve the stop: silence drums/bass/music for stop_beats before hero
        a, b = int((h - stop_beats * self.beat) * SR), int(h * SR)
        for k in ("drums", "bass", "music"):
            self.bus[k][a:b] *= np.linspace(1, 0, b - a) ** 4
        self.add("fx", impact(), h, 0.9)

    def mixdown(self, path):
        d = self.bus
        music = reverb(d["music"], 1.8, 0.45, 0.3)
        mono = d["drums"] * 1.0 + d["bass"] * 0.9 + music + d["fx"]
        mono = highpass(mono, 28, 2)
        # stereo: widen the music bus with a short delay
        dly = int(0.013 * SR)
        side = np.concatenate([np.zeros(dly), music[:-dly]]) - music
        L, R = mono + 0.35 * side, mono - 0.35 * side
        st = np.stack([L, R], 1)[: int(self.length * SR)]
        st = np.tanh(st / (np.abs(st).max() + 1e-9) * 1.6)  # soft-clip "master"
        st /= np.abs(st).max() / 0.92
        fade = int((2.5 if self.hero > self.length else 0.6) * SR)
        st[-fade:] *= np.linspace(1, 0, fade)[:, None]
        with wave.open(path, "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((st * 32767).astype(np.int16).tobytes())

    def cuts(self, beats_per_cut=1):
        p = self.beat * beats_per_cut
        n = int(round(self.hero / p))
        return [round(i * p, 3) for i in range(1, n + 1)]


# ----------------------------------------------------------------- styles
def phonk(length):
    T = Track(130, length)
    root = 42                                              # F#
    riff = [0, 3, 7, 3, 10, 7, 3, 0, 0, 3, 7, 12, 10, 7, 5, 3]
    for at, s in T.steps(0, length):
        post = at >= T.hero
        if s in (0, 6, 10) or (post and s == 14):
            T.add("drums", kick(1.5 if post else 1), at)
        if s in (4, 12):
            T.add("drums", clap(), at, 0.9)
        if s % 2 == 0 or (post and s % 4 == 3):
            T.add("drums", hat(), at, 0.8 if s % 4 else 1)
        T.add("music", cowbell(root + 24 + riff[s]), at, 0.55 if s % 2 else 0.8)
        if s in (0, 6, 10):
            bar = int(at / (T.beat * 4))
            note = root + (0, 0, -2, -4)[bar % 4] - 12
            T.add("bass", bass808(note, T.step * (6 if s != 10 else 6), drive=4 if post else 3), at)
    T.transition()
    return T, T.cuts(1)


def house(length):
    T = Track(124, length)
    chords = [[57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 65], [52, 55, 59, 64]]  # Am7 Fmaj7 G7 Em
    for at, s in T.steps(0, length):
        post = at >= T.hero
        bar = int(at / (T.beat * 4))
        ch = chords[bar % 4]
        if s % 4 == 0:
            T.add("drums", kick(1.2), at)
        if s in (4, 12):
            T.add("drums", clap(), at, 0.8)
        if s % 4 == 2:
            T.add("drums", hat(True), at, 0.9)
        T.add("drums", hat(), at, 0.35)
        if s % 4 == 2:
            T.add("bass", pluck(ch[0] - 24, T.step * 1.8, 600) * 2.5, at)
        if s in (3, 6, 11, 14):
            # filter opens through the build, fully open after the drop
            prog = min(at / T.hero, 1.0)
            fc = 4500 if post else 600 + 2500 * prog
            T.add("music", stab([n + 12 for n in ch], 0.28, fc), at)
    for b in range(int(length / (T.beat * 4)) + 1):
        at = b * T.beat * 4
        T.add("music", pad(chords[b % 4], T.beat * 4, 1000), at, 0.7)
    T.transition()
    return T, T.cuts(1)


def trap(length):
    T = Track(145, length)
    root = 38                                              # D
    mel = [14, None, 13, None, 10, None, 9, None, 14, None, 17, None, 13, 10, None, 9]
    bars8 = [(0, 0), (6, 0), (10, -2)]
    for at, s in T.steps(0, length):
        post = at >= T.hero
        bar = int(at / (T.beat * 4))
        if s in (0, 10) or (post and s == 7):
            T.add("drums", kick(1.3), at)
        if s == 8:
            T.add("drums", snare(), at)
            T.add("drums", clap(), at, 0.6)
        if s % 2 == 0:
            T.add("drums", hat(), at, 0.8)
        if s == 14 and bar % 2 == 1:                       # hi-hat triplet roll
            for k in range(3):
                T.add("drums", hat(), at + k * T.step * 2 / 3, 0.7)
        if mel[s] is not None:
            T.add("music", bell(root + 36 + mel[s] - 12, 0.8), at, 0.8)
        for st, off in bars8:
            if s == st:
                prev = root + bars8[(bars8.index((st, off)) - 1) % 3][1] - 12
                T.add("bass", bass808(root + off - 12, T.step * 5.5,
                                      glide_from=prev if st == 10 else None, drive=3.5), at)
    for b in range(int(length / (T.beat * 4)) + 1):
        T.add("music", pad([root + 12, root + 15, root + 19], T.beat * 4, 900), b * T.beat * 4, 0.8)
    T.transition()
    return T, T.cuts(1)


def dnb(length):
    T = Track(172, length)
    root = 40                                              # E
    for at, s in T.steps(0, length):
        post = at >= T.hero
        bar = int(at / (T.beat * 4))
        if s in (0, 10):
            T.add("drums", kick(1.2), at)
        if s in (4, 12):
            T.add("drums", snare(), at, 1.0)
        if s in (7, 15) and bar % 2:
            T.add("drums", snare(0.12), at, 0.35)          # ghost notes
        if s % 2 == 0:
            T.add("drums", hat(), at, 0.6)
        if s % 8 == 0:
            note = root + (0, 0, 3, -2)[(bar // 2) % 4] - 12
            T.add("bass", reese(note, T.step * 8, 900 if post else 500), at, 1.1 if post else 0.8)
    for b in range(0, int(length / (T.beat * 4)) + 1, 2):
        T.add("music", pad([root + 24, root + 27, root + 31, root + 34], T.beat * 8, 1600, 0.6),
              b * T.beat * 4, 0.9)
    T.transition()
    return T, T.cuts(2)


def cinematic(length):
    T = Track(96, length)
    root = 38                                              # D
    prog = [0, 0, -4, -2]
    for at, s in T.steps(0, length):
        post = at >= T.hero
        bar = int(at / (T.beat * 4))
        if s in (0, 3, 6, 10) or (post and s in (12, 14)):
            T.add("drums", tom(38 if s == 0 else 45, 0.7), at, 1.0 if s == 0 else 0.6)
        if s in (0, 8):
            T.add("drums", kick(1.5, 0.8), at, 0.9)
        if s in (4, 12):
            T.add("drums", snare(0.5), at, 0.6)
        if s % 2 == 0:                                     # string ostinato
            n = root + 12 + prog[bar % 4] + (0, 12, 7, 12)[(s // 2) % 4]
            T.add("music", pluck(n, T.step * 2, 1800), at, 1.4)
        if s % 2 == 0 and at > T.hero - T.beat * 4 and not post:
            T.add("drums", tom(50, 0.3), at, 0.4 * (1 + (at - T.hero + T.beat * 4) / (T.beat * 4)))
    for b in range(int(length / (T.beat * 4)) + 1):
        r = root + prog[b % 4]
        T.add("music", pad([r + 12, r + 15, r + 19, r + 24], T.beat * 4, 1200, 0.6), b * T.beat * 4, 0.9)
    T.transition()
    T.add("bass", braam([root - 12, root, root + 7], length - T.hero), T.hero, 0.9)
    return T, T.cuts(1)


def driftphonk(length):
    """Fast drift phonk: kick + distorted 808 on every beat, 16th cowbell riff."""
    T = Track(155, length)
    root = 41                                              # F
    riff = [12, 12, 15, 12, 19, 12, 17, 15, 12, 12, 15, 19, 22, 19, 17, 15]
    prog = [0, 0, -2, 3]
    for at, s in T.steps(0, length):
        post = at >= T.hero
        bar = int(at / (T.beat * 4))
        r = root + prog[bar % 4]
        if s % 4 == 0:
            T.add("drums", kick(1.8 if post else 1.4), at)
            T.add("bass", bass808(r - 12, T.beat * 0.95, drive=5 if post else 4), at, 0.9)
        if s in (4, 12):
            T.add("drums", clap(), at, 1.0)
            T.add("drums", snare(0.2), at, 0.5)
        T.add("drums", hat(), at, 0.9 if s % 2 == 0 else 0.5)
        if post and s % 4 == 2:
            T.add("drums", hat(True), at, 0.7)
        T.add("music", cowbell(r + 24 + riff[s] - 12, 0.18), at, 0.9 if s % 2 == 0 else 0.6)
    T.transition(stop_beats=0.5)
    return T, T.cuts(1)


def hardtechno(length):
    """Hard techno: pounding kick every beat, rolling offbeat bass, acid line."""
    T = Track(150, length)
    root = 33                                              # A
    acid = [0, 0, 12, 0, 3, 0, 15, 0, 0, 7, 0, 12, 10, 0, 3, 5]
    for at, s in T.steps(0, length):
        post = at >= T.hero
        prog = min(at / T.hero, 1.0)
        if s % 4 == 0:
            T.add("drums", kick(2.2), at, 1.0)
        if s % 4 in (1, 2, 3):                             # rolling rumble bass
            T.add("bass", pluck(root, T.step * 0.9, 300) * 4, at, 0.8 if s % 4 == 2 else 0.5)
        if s % 4 == 2:
            T.add("drums", hat(True), at, 1.0)
        T.add("drums", hat(), at, 0.6)
        if s in (4, 12):
            T.add("drums", clap(), at, 0.9)
        fc = 3500 if post else 500 + 2500 * prog         # acid filter opens up
        T.add("music", pluck(root + 24 + acid[s], T.step * 0.95, fc) * 2.2, at, 0.9)
    T.transition(stop_beats=0.5)
    return T, T.cuts(1)


def epiano(notes, dur):
    """Soft electric-piano chord: sine + bell-like tine that decays faster."""
    t = t_(dur)
    x = np.zeros(len(t))
    for n in notes:
        f = midi(n)
        x += np.sin(2 * np.pi * f * t + 0.6 * np.sin(2 * np.pi * f * t) * np.exp(-t * 6)) * np.exp(-t * 0.9)
        x += 0.18 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t * 7)
    trem = 1 + 0.12 * np.sin(2 * np.pi * 4.5 * t)
    env = np.minimum(t / 0.006, 1) * np.minimum((dur - t) / 0.15, 1)
    return lowpass(x * trem * env, 3500) * 0.06


def podcast(length):
    """Laid-back lo-fi bed to sit under speech: soft drums, warm chords, round bass.
    No riser/impact; fades in and out so it can sit behind a voice for any length."""
    T = Track(84, length)
    T.hero = length + 10                                   # no hero section
    root = 50                                              # D
    # Dmaj9 - Bm9 - Gmaj7 - A7sus, voiced in the mid register
    chords = [[0, 4, 7, 11, 14], [-3, 0, 4, 7, 11], [-7, -3, 0, 4, 9], [-5, 0, 2, 5, 9]]
    bass = [0, -3, -7, -5]
    bar_len = T.beat * 4
    swing = T.step * 0.18
    for at, s in T.steps(0, length):
        bar = int(at / bar_len)
        sw = swing if s % 2 else 0
        if s in (0, 7, 10):
            T.add("drums", lowpass(kick(0.3, 0.5), 1800), at, 0.75 if s == 0 else 0.5)
        if s in (4, 12):
            T.add("drums", lowpass(snare(0.35), 4500), at + sw, 0.32)
        if s % 2 == 0 or s in (7, 15):
            T.add("drums", lowpass(hat(), 9000), at + sw, 0.35 if s % 4 == 0 else 0.22)
        if s == 0:
            T.add("music", epiano([root + n for n in chords[bar % 4]], bar_len * 0.98), at, 1.0)
            T.add("bass", lowpass(bass808(root - 24 + bass[bar % 4], T.beat * 2.6, drive=1.2), 400), at, 0.55)
        if s == 10:
            T.add("bass", lowpass(bass808(root - 24 + bass[bar % 4] + 7, T.beat * 1.4, drive=1.2), 400), at, 0.4)
        if s in (6, 14) and bar % 2 == 1:                  # little melodic answer
            top = root + 12 + chords[bar % 4][(s // 6) + 2]
            T.add("music", bell(top, 1.2), at + sw, 0.35)
    # vinyl crackle + hiss for warmth
    n = len(T.bus["fx"])
    crackle = (rng.random(n) > 0.9993) * rng.standard_normal(n) * 0.25
    T.bus["fx"] += highpass(crackle + rng.standard_normal(n) * 0.002, 1500)
    fi = int(1.5 * SR)
    for k in T.bus:
        T.bus[k][:fi] *= np.linspace(0, 1, fi) ** 2
    return T, []


STYLES = dict(podcast=podcast, driftphonk=driftphonk, hardtechno=hardtechno, phonk=phonk, house=house, trap=trap, dnb=dnb, cinematic=cinematic)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("style", choices=STYLES)
    ap.add_argument("out")
    ap.add_argument("--length", type=float, default=12.5)
    a = ap.parse_args()
    T, cuts = STYLES[a.style](a.length)
    T.mixdown(a.out)
    print(json.dumps({"style": a.style, "bpm": T.bpm, "hero": round(T.hero, 3),
                      "cuts": cuts, "end": a.length - 0.03}))


if __name__ == "__main__":
    main()
