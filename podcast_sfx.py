"""Original synthesized sound effects for the podcast edit (48 kHz stereo).

Everything here is generated from oscillators and filtered noise, so there are
no third-party samples involved.
"""
import numpy as np

SR = 48000
_rng = np.random.default_rng(7)


def _t(dur):
    return np.arange(int(dur * SR)) / SR


def _spec(x, gain_fn):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(X * gain_fn(f), len(x))


def _lp(x, fc, order=2):
    return _spec(x, lambda f: 1 / np.sqrt(1 + (f / fc) ** (2 * order)))


def _hp(x, fc, order=2):
    return _spec(x, lambda f: 1 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * order)))


def _sweep_filter(noise, f0, f1, q=1.2, block=512):
    """Time-varying band-pass via short overlapping FFT blocks."""
    n = len(noise)
    out = np.zeros(n)
    win = np.hanning(block * 2)
    hop = block
    freqs = np.fft.rfftfreq(block * 2, 1 / SR)
    for start in range(0, n - block * 2, hop):
        frac = start / max(1, n - block * 2)
        fc = f0 * (f1 / f0) ** frac
        bw = fc / q
        g = np.exp(-0.5 * ((freqs - fc) / bw) ** 2)
        seg = noise[start:start + block * 2] * win
        out[start:start + block * 2] += np.fft.irfft(np.fft.rfft(seg) * g, block * 2)
    return out


def _stereo(x, width=0.0, pan=0.0):
    """Mono -> stereo with optional Haas-style width and pan (-1..1)."""
    x = x.astype(np.float32)
    left, right = x.copy(), x.copy()
    if width > 0:
        d = int(width * 0.012 * SR)
        right = np.concatenate([np.zeros(d, np.float32), x[:-d]]) if d else right
    gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    return np.stack([left * gl * 1.414, right * gr * 1.414], axis=1)


def _norm(x, peak=0.9):
    return x * (peak / (np.max(np.abs(x)) + 1e-9))


def _reverb(x, size=1.2, mix=0.25):
    n = int(size * SR)
    ir = _rng.standard_normal(n) * np.exp(-_t(size) * 6 / size)
    ir = _lp(ir, 6000)
    wet = np.convolve(x, ir)[: len(x) + n]
    wet = np.pad(wet, (0, len(x) + n - len(wet)))
    dry = np.concatenate([x, np.zeros(n)])
    return dry * (1 - mix) + _norm(wet, np.max(np.abs(x))) * mix


# --- effects ---------------------------------------------------------------

def whoosh(dur=0.9, up=True):
    """Air swish: band-passed noise sweeping across the spectrum."""
    t = _t(dur)
    noise = _rng.standard_normal(len(t))
    f0, f1 = (300, 6000) if up else (6000, 300)
    x = _sweep_filter(noise, f0, f1, q=1.5)
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    x = _norm(x * env, 0.8)
    s = _stereo(x, width=0.6)
    # slow pan across for movement
    p = np.linspace(-0.6, 0.6, len(t))[:, None]
    s[:, 0] *= (1 - p[:, 0]) / 1.6 + 0.4
    s[:, 1] *= (1 + p[:, 0]) / 1.6 + 0.4
    return s


def reverse_swell(dur=1.6):
    """Reverse-cymbal style swell that builds into a hit."""
    t = _t(dur)
    noise = _hp(_rng.standard_normal(len(t)), 3000)
    shimmer = sum(np.sin(2 * np.pi * f * t + _rng.uniform(0, 6)) for f in (5200, 6900, 8300, 9700)) * 0.15
    x = (noise + shimmer) * (t / dur) ** 3
    x[-int(0.01 * SR):] *= np.linspace(1, 0, int(0.01 * SR))
    return _stereo(_norm(x, 0.7), width=0.8)


def boom(dur=2.2):
    """Sub drop impact: pitched-down sine + noise transient + tail."""
    t = _t(dur)
    f = 30 + 90 * np.exp(-t * 7)
    phase = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(phase) * np.exp(-t * 1.8)
    hit = _lp(_rng.standard_normal(len(t)), 2500) * np.exp(-t * 25) * 0.6
    x = np.tanh((body + hit) * 1.6)
    x = _reverb(x, size=1.5, mix=0.2)[: len(t)]
    return _stereo(_norm(x, 0.95), width=0.3)


def cash(dur=0.9):
    """Bright coin/cash-register 'ching' (original FM bell)."""
    t = _t(dur)
    out = np.zeros(len(t))
    for start, base in ((0.0, 2093.0), (0.07, 2637.0)):
        tt = np.clip(t - start, 0, None)
        on = (t >= start).astype(float)
        mod = np.sin(2 * np.pi * base * 1.41 * tt) * 2.0 * np.exp(-tt * 9)
        out += on * np.sin(2 * np.pi * base * tt + mod) * np.exp(-tt * 6)
    click = _hp(_rng.standard_normal(len(t)), 4000) * np.exp(-t * 120) * 0.4
    x = _reverb(out + click, size=0.6, mix=0.18)[: len(t)]
    return _stereo(_norm(x, 0.7), width=0.4, pan=0.2)


def clock_ticks(n=4, interval=0.42):
    """Quick tick-tock, alternating pitch and pan."""
    dur = n * interval + 0.2
    t = _t(dur)
    out = np.zeros((len(t), 2), np.float32)
    for i in range(n):
        s = int(i * interval * SR)
        tt = _t(0.06)
        f = 3200 if i % 2 == 0 else 2400
        click = (np.sin(2 * np.pi * f * tt) + _hp(_rng.standard_normal(len(tt)), 2000) * 0.4) * np.exp(-tt * 140)
        out[s:s + len(tt)] += _stereo(_norm(click, 0.6), pan=-0.4 if i % 2 == 0 else 0.4)
    return out


def party_horn(dur=0.55):
    """Cheeky party-blower: buzzy saw with a pitch bend up."""
    t = _t(dur)
    f = 420 + 160 * np.clip(t / 0.12, 0, 1) + 15 * np.sin(2 * np.pi * 22 * t)
    phase = np.cumsum(f) / SR
    saw = 2 * (phase % 1) - 1
    x = _lp(saw, 2800) * np.minimum(1, t / 0.02) * np.minimum(1, (dur - t) / 0.08)
    return _stereo(_norm(x, 0.5), width=0.3, pan=-0.2)


def pop(pitch=880.0):
    """Notification-style double pop."""
    t = _t(0.4)
    out = np.zeros(len(t))
    for start, mult in ((0.0, 1.0), (0.09, 1.5)):
        tt = np.clip(t - start, 0, None)
        on = (t >= start).astype(float)
        f = pitch * mult * (1 + 0.6 * np.exp(-tt * 60))
        out += on * np.sin(2 * np.pi * np.cumsum(f * on) / SR) * np.exp(-tt * 22)
    return _stereo(_norm(out, 0.6), width=0.2)


def tape_stop(dur=0.7):
    """Low synth note winding down like a stopping tape."""
    t = _t(dur)
    f = 220 * (1 - t / dur) ** 2 + 20
    phase = np.cumsum(f) / SR
    x = np.sin(2 * np.pi * phase) + 0.4 * np.sin(4 * np.pi * phase)
    x = _lp(x * np.minimum(1, (dur - t) / 0.05), 1500)
    return _stereo(_norm(x, 0.6), width=0.2)


EFFECTS = {
    "whoosh": whoosh,
    "whoosh_down": lambda: whoosh(up=False),
    "swell": reverse_swell,
    "boom": boom,
    "cash": cash,
    "ticks": clock_ticks,
    "horn": party_horn,
    "pop": pop,
    "tape_stop": tape_stop,
}
