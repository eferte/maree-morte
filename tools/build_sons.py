# build_sons.py - synthese des musiques et bruitages de Marée Mortelle.
# Usage : python tools/build_sons.py assets/sons
import sys, os, wave
import numpy as np
from scipy.signal import fftconvolve, butter, sosfilt

GAIN = 1.0
ARMES = {"arbalete", "bombarde", "explosion", "plouf", "feu", "filet", "trebuchet", "baliste", "orgue", "phare", "herse", "ecluse"}
OUT = sys.argv[1] if len(sys.argv) > 1 else "assets/sons"
rng = np.random.default_rng(7)


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def tt(dur, sr):
    return np.arange(int(dur * sr)) / sr


def filt(x, lo, hi, sr):
    if lo and hi:
        sos = butter(2, [lo, hi], btype="band", fs=sr, output="sos")
    elif hi:
        sos = butter(2, hi, btype="low", fs=sr, output="sos")
    else:
        sos = butter(2, lo, btype="high", fs=sr, output="sos")
    return sosfilt(sos, x)


def noise(dur, sr, lo=None, hi=None):
    x = rng.standard_normal(int(dur * sr))
    return filt(x, lo, hi, sr) if (lo or hi) else x


def env(t, a, r, dur):
    return np.clip(t / a, 0, 1) * np.clip((dur - t) / r, 0, 1)


def pluck(f, dur, sr, bright=1.0):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for k in range(1, 13):
        if f * k > sr * 0.45:
            break
        y += np.sin(2 * np.pi * f * k * t + rng.uniform(0, 0.3)) * (bright ** (k - 1)) / k * np.exp(-t * (1.6 + 0.75 * k))
    return y * np.clip(t / 0.004, 0, 1)


def pad(f, dur, sr):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for d in (-0.004, 0.0, 0.005):
        ff = f * (1 + d)
        y += np.sin(2 * np.pi * ff * t + rng.uniform(0, 6)) + 0.35 * np.sin(4 * np.pi * ff * t) + 0.12 * np.sin(6 * np.pi * ff * t)
    return y / 3 * env(t, dur * 0.3, dur * 0.35, dur)


def flute(f, dur, sr):
    t = tt(dur, sr)
    vib = 1 + 0.006 * np.sin(2 * np.pi * 5.2 * t) * np.clip(t / 0.4, 0, 1)
    ph = 2 * np.pi * np.cumsum(f * vib) / sr
    y = np.sin(ph) + 0.28 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)
    y += 0.05 * noise(dur, sr, f * 1.5, f * 4)[: len(t)]
    return y * env(t, 0.09, min(0.35, dur * 0.4), dur)


def bowed(f, dur, sr, att=0.05):
    t = tt(dur, sr)
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t)
    ph = 2 * np.pi * np.cumsum(f * vib) / sr
    y = np.zeros_like(t)
    for k in range(1, 15):
        if f * k > 5000:
            break
        y += np.sin(k * ph) / k / (1 + (f * k / 1400) ** 2)
    return y * env(t, att, min(0.18, dur * 0.4), dur)


def horn(f, dur, sr):
    t = tt(dur, sr)
    ph = 2 * np.pi * f * t
    y = sum(np.sin(k * ph) * a for k, a in ((1, 1), (2, 0.6), (3, 0.38), (4, 0.2), (5, 0.1)))
    return y * env(t, 0.12, min(0.4, dur * 0.4), dur)


def bell(f, dur, sr, dec=1.0):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for r, a, d in ((0.5, 0.5, 0.7), (1.0, 1.0, 1.0), (1.19, 0.6, 1.3), (1.5, 0.45, 1.7), (2.0, 0.55, 2.2), (2.51, 0.3, 3.0), (2.66, 0.22, 3.4), (3.01, 0.2, 4.0), (4.1, 0.12, 5.5)):
        y += a * np.sin(2 * np.pi * f * r * t + rng.uniform(0, 6)) * np.exp(-t * d * dec)
    return y * np.clip(t / 0.003, 0, 1)


def drum(dur, sr, f0=95, f1=42, dec=7.0):
    t = tt(dur, sr)
    f = f1 + (f0 - f1) * np.exp(-t * 18)
    y = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * dec)
    y += 0.25 * noise(dur, sr, None, 900)[: len(t)] * np.exp(-t * 40)
    return y


def celesta(f, dur, sr):
    t = tt(dur, sr)
    y = np.sin(2 * np.pi * f * t) * np.exp(-t * 3.2) + 0.45 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t * 9) + 0.2 * np.sin(2 * np.pi * f * 7.1 * t) * np.exp(-t * 16)
    return y * np.clip(t / 0.002, 0, 1)


def marimba(f, dur, sr):
    t = tt(dur, sr)
    y = np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + 0.35 * np.sin(2 * np.pi * f * 3.9 * t) * np.exp(-t * 22) + 0.15 * np.sin(2 * np.pi * f * 9.2 * t) * np.exp(-t * 40)
    return y * np.clip(t / 0.002, 0, 1)


def clavecin(f, dur, sr):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for k in range(1, 20):
        if f * k > sr * 0.45:
            break
        y += np.sin(2 * np.pi * f * k * t + k) / (k ** 0.7) * np.exp(-t * (2.5 + 0.35 * k))
    return y * np.clip(t / 0.001, 0, 1) * 0.5


def pizz(f, dur, sr):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for k in range(1, 9):
        y += np.sin(2 * np.pi * f * k * t) / k / (1 + (f * k / 1800) ** 2) * np.exp(-t * (7 + 2.5 * k))
    return y * np.clip(t / 0.003, 0, 1)


def orgue(f, dur, sr):
    t = tt(dur, sr)
    y = sum(np.sin(2 * np.pi * f * m * t + rng.uniform(0, 6)) * a for m, a in ((0.5, 0.5), (1, 1), (2, 0.6), (3, 0.3), (4, 0.25), (6, 0.1), (8, 0.08)))
    y *= 1 + 0.03 * np.sin(2 * np.pi * 5.8 * t)
    return y / 2.5 * env(t, 0.12, min(0.5, dur * 0.3), dur)


def choeur(f, dur, sr):
    t = tt(dur, sr)
    y = np.zeros_like(t)
    for d in (-0.006, 0.0, 0.007):
        ff = f * (1 + d) * (1 + 0.004 * np.sin(2 * np.pi * (4.6 + 30 * d) * t))
        ph = 2 * np.pi * np.cumsum(ff) / sr + rng.uniform(0, 6)
        for k in range(1, 12):
            fr = f * k
            if fr > 5000:
                break
            form = np.exp(-((fr - 650) / 260) ** 2) + 0.55 * np.exp(-((fr - 1100) / 300) ** 2) + 0.25 * np.exp(-((fr - 2700) / 500) ** 2) + 0.12
            y += np.sin(k * ph) * form / k ** 0.5
    return y / 5 * env(t, dur * 0.25, dur * 0.3, dur)


def clarinette(f, dur, sr):
    t = tt(dur, sr)
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.0 * t) * np.clip(t / 0.5, 0, 1)
    ph = 2 * np.pi * np.cumsum(f * vib) / sr
    y = sum(np.sin(k * ph) / k for k in (1, 3, 5, 7, 9)) + 0.08 * np.sin(2 * ph)
    return y * env(t, 0.07, min(0.3, dur * 0.4), dur)


def hautbois(f, dur, sr):
    t = tt(dur, sr)
    vib = 1 + 0.005 * np.sin(2 * np.pi * 5.6 * t) * np.clip(t / 0.3, 0, 1)
    ph = 2 * np.pi * np.cumsum(f * vib) / sr
    y = sum(np.sin(k * ph) * a for k, a in ((1, 0.6), (2, 1.0), (3, 0.8), (4, 0.55), (5, 0.35), (6, 0.2), (7, 0.1)))
    return y / 2 * env(t, 0.05, min(0.25, dur * 0.4), dur)


def put(buf, x, at, sr, gain=1.0, pan=0.0):
    i = max(0, int(at * sr))
    n = min(len(x), buf.shape[0] - i)
    if n <= 0:
        return
    buf[i:i + n, 0] += x[:n] * gain * (1 - max(0, pan))
    buf[i:i + n, 1] += x[:n] * gain * (1 + min(0, pan))


def reverb(buf, sr, secs=2.4, wet=0.3):
    t = tt(secs, sr)
    out = np.zeros_like(buf)
    for c in range(2):
        ir = rng.standard_normal(len(t)) * np.exp(-t * 6.9 / secs)
        ir = filt(ir, 150, 5200, sr)
        ir /= np.sqrt(np.sum(ir ** 2))
        out[:, c] = fftconvolve(buf[:, c], ir)[: buf.shape[0]]
    return buf + wet * out


def sea(dur, sr):
    a = noise(dur, sr, 180, 1400)
    t = tt(dur, sr)
    swell = 0.5 + 0.5 * np.sin(2 * np.pi * t / 9.7 - 1.2)
    swell2 = 0.5 + 0.5 * np.sin(2 * np.pi * t / 6.3 + 0.7)
    return a[: len(t)] * (0.25 + 0.75 * swell ** 2), noise(dur, sr, 300, 2600)[: len(t)] * (0.2 + 0.8 * swell2 ** 2)


def save(name, x, sr, peak=0.9):
    x = np.atleast_2d(x.T).T if x.ndim == 1 else x
    m = np.max(np.abs(x))
    if m > 0:
        x = x / m * peak * GAIN * (0.55 if name in ARMES else 1.0)
    d = (x * 32767).astype("<i2")
    with wave.open(os.path.join(OUT, ("son_" if GAIN < 1.0 else "") + name + ".wav"), "wb") as w:
        w.setnchannels(d.shape[1] if d.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(d.tobytes())
    print("SON", name, "%.1f s" % (len(x) / sr), "%d Ko" % (d.nbytes // 1024))


def loopable(buf, n):
    out = buf[:n].copy()
    tail = buf[n:]
    out[: len(tail)] += tail
    return out


def gen_melody(chords, seed, lo, hi, down=0.5, extra=()):
    r = np.random.default_rng(seed)
    pcs = set(extra)
    for root, q in chords:
        pcs |= {root % 12, (root + (4 if q == "M" else 3)) % 12, (root + (6 if q == "d" else 7)) % 12}
    cand = [m for m in range(lo, hi + 1) if m % 12 in pcs]
    rhythms = [[(0, 2), (2, 1), (3, 1)], [(0, 3), (3, 1)], [(0, 1), (1, 1), (2, 2)], [(0, 2), (2, 2)], [(0, 1.5), (1.5, 0.5), (2, 2)], [(0, 4)]]
    i = len(cand) // 2
    out = []
    for root, q in chords:
        tones = {root % 12, (root + (4 if q == "M" else 3)) % 12, (root + (6 if q == "d" else 7)) % 12}
        bar = []
        for k, (bt, ln) in enumerate(rhythms[int(r.integers(len(rhythms)))]):
            if k == 0:
                near = sorted((abs(j - i), j) for j in range(len(cand)) if cand[j] % 12 in tones)
                i = near[int(r.integers(min(2, len(near))))][1]
            else:
                i = int(np.clip(i + (-1 if r.random() < down else 1) * int(r.integers(1, 3)), 0, len(cand) - 1))
            bar.append((bt, cand[i], ln))
        out.append(bar)
    return out


CALM = [
    (66.0, [(50, "m"), (46, "M"), (53, "M"), (48, "M"), (50, "m"), (43, "m"), (46, "M"), (45, "M")]),
    (72.0, [(48, "M"), (45, "m"), (53, "M"), (43, "M"), (48, "M"), (52, "m"), (53, "M"), (43, "M")]),
    (60.0, [(52, "m"), (45, "M"), (52, "m"), (50, "M"), (43, "M"), (45, "M"), (52, "m"), (47, "m")]),
    (76.0, [(43, "m"), (51, "M"), (46, "M"), (53, "M"), (48, "m"), (43, "m"), (51, "M"), (50, "M")]),
    (63.0, [(45, "m"), (50, "m"), (43, "M"), (48, "M"), (53, "M"), (50, "m"), (52, "M"), (52, "M")]),
]


def music_calm(var=0):
    sr = 32000
    bpm, chords = CALM[var]
    beat = 60 / bpm
    bar = 4 * beat
    rounds = 3
    total = rounds * 8 * bar
    n = int(total * sr)
    buf = np.zeros((n + 6 * sr, 2))
    if var == 0:
        mel = [[(0, 69, 2), (2, 74, 1), (3, 76, 1)], [(0, 77, 3), (3, 74, 1)], [(0, 72, 2), (2, 69, 1), (3, 72, 1)], [(0, 76, 2), (2, 72, 2)],
               [(0, 74, 2), (2, 77, 1), (3, 81, 1)], [(0, 79, 3), (3, 77, 1)], [(0, 74, 2), (2, 77, 1), (3, 76, 1)], [(0, 76, 2), (2, 73, 2)]]
    else:
        mel = gen_melody(chords, 40 + var, 67, 82)
    shapes = [[0, 2, 3, 4, 5, 4, 3, 2], [0, 3, 2, 4, 0, 5, 4, 2], [0, 2, 4, 3, 5, 3, 4, 2], [3, 2, 0, 2, 4, 5, 4, 2], [0, 4, 2, 5, 3, 4, 2, 3]][var]
    for r in range(rounds):
        for b, (root, q) in enumerate(chords):
            t0 = (r * 8 + b) * bar
            third = root + (3 if q == "m" else 4)
            pool = [root, root + 7, root + 7, root + 12, third + 12, root + 19]
            tones = [pool[k] for k in shapes]
            for i, m in enumerate(tones):
                if r == 0 and b < 2 and i % 2:
                    continue
                arp = (pluck(hz(m), 2.6, sr, 0.8), celesta(hz(m + 12), 2.2, sr) * 0.75, pizz(hz(m), 1.2, sr) * 1.5, marimba(hz(m), 1.6, sr) * 1.1, clavecin(hz(m), 2.2, sr) * 0.9)[var]
                put(buf, arp, t0 + i * beat / 2 + rng.uniform(-0.008, 0.008), sr, 0.20 * (1.0 if i % 4 == 0 else 0.7), pan=0.25 * np.sin(i))
            for m in (root - 12, root + 7, third + 12, root + 19):
                bed = (pad, choeur, orgue, pad, choeur)[var](hz(m if var != 1 or m > root else m + 12), bar * 1.25, sr)
                put(buf, bed, t0 - 0.1 * bar if t0 > 0 else t0, sr, (0.085, 0.07, 0.05, 0.085, 0.06)[var])
            if r >= 1:
                for (bt, m, ln) in mel[b]:
                    mm = m if r == 1 else m - 12
                    v1 = (flute, clarinette, hautbois, bowed, flute)[var]
                    v2 = (bowed, celesta, bowed, clarinette, hautbois)[var]
                    vf = v1 if r == 1 else v2
                    if vf is celesta:
                        mm = m + 12
                    voice = vf(hz(mm), ln * beat * (2.5 if vf is celesta else 1.02), sr) * {flute: 1.0, clarinette: 0.55, hautbois: 0.5, bowed: 1.0, celesta: 1.3}[vf]
                    put(buf, voice, t0 + bt * beat, sr, 0.17 if r == 1 else 0.2, pan=-0.15)
            if b in (0, 4):
                put(buf, bell(hz(root + 24), 5.0, sr, 0.9), t0, sr, 0.05, pan=0.4)
    buf = reverb(buf, sr, 3.0, 0.42)
    a, b2 = sea(len(buf) / sr, sr)
    buf[:, 0] += 0.035 * a[: len(buf)] + 0.012 * b2[: len(buf)]
    buf[:, 1] += 0.035 * np.roll(a, sr // 3)[: len(buf)] + 0.012 * b2[: len(buf)]
    save("air_calme%d" % var, loopable(buf, n), sr, 0.8)


TENSE = [
    (38, 96.0, [(0, "m"), (0, "m"), (1, "M"), (1, "M"), (0, "m"), (0, "m"), (-2, "m"), (-1, "M")]),
    (36, 104.0, [(0, "m"), (0, "m"), (-4, "M"), (-4, "M"), (0, "m"), (0, "m"), (1, "M"), (-1, "M")]),
    (40, 88.0, [(0, "m"), (6, "d"), (0, "m"), (1, "M"), (0, "m"), (6, "d"), (-2, "m"), (-1, "M")]),
    (35, 108.0, [(0, "m"), (0, "m"), (5, "m"), (5, "m"), (1, "M"), (1, "M"), (0, "m"), (-1, "M")]),
    (41, 100.0, [(0, "m"), (-2, "M"), (0, "m"), (1, "M"), (0, "m"), (-2, "M"), (-4, "M"), (-1, "M")]),
]


def tremolo(x, sr, rate, depth=0.45):
    return x * (1 - depth + depth * np.sin(2 * np.pi * rate * np.arange(len(x)) / sr))


def music_tense(var=0):
    sr = 32000
    tonic, bpm, prog = TENSE[var]
    chords = [(tonic + o, q) for o, q in prog]
    beat = 60 / bpm
    bar = 4 * beat
    rounds = 4
    total = rounds * 8 * bar
    n = int(total * sr)
    buf = np.zeros((n + 6 * sr, 2))
    dry = np.zeros_like(buf)
    dark = [(tonic + k) % 12 for k in (0, 1, 3, 5, 7, 8, 11)]
    mel = gen_melody(chords, 70 + var, tonic + 19, tonic + 33, down=0.68, extra=dark)
    for k in range(int(total / (2 * bar)) + 1):
        for m, g in ((tonic, 0.11), (tonic + 12, 0.06), (tonic + 7, 0.035)):
            put(buf, tremolo(bowed(hz(m), 2 * bar * 1.15, sr, 0.6), sr, 4.5 + var * 0.4, 0.3), k * 2 * bar, sr, g)
    wind = noise(total + 4, sr, 180, 900)
    wind *= 0.5 + 0.5 * np.sin(2 * np.pi * np.arange(len(wind)) / sr / (bar * 3.1))
    put(buf, wind, 0, sr, 0.035, pan=-0.3)
    for r in range(rounds):
        for b, (root, q) in enumerate(chords):
            t0 = (r * 8 + b) * bar
            third = root + (4 if q == "M" else 3)
            ost = [root, root, root + 12, root, root + 1, root, root + 7, root + 6]
            for i, m in enumerate(ost):
                if r == 0 and (b < 4 and i % 2 or i in (4, 7)):
                    continue
                ov = (bowed(hz(m), beat * 0.46, sr, 0.015), clavecin(hz(m + 12), beat * 0.9, sr) * 1.2, marimba(hz(m + 12), beat * 0.9, sr) * 1.5, pizz(hz(m), beat * 0.9, sr) * 2.2, orgue(hz(m), beat * 0.44, sr) * 0.8)[var]
                put(buf, ov, t0 + i * beat / 2, sr, 0.27 * (1.0 if i % 4 == 0 else 0.68), pan=0.2)
            for bt in (0.0, 0.42, 2.0, 2.42) if r else (0.0, 0.42):
                put(dry, drum(1.1, sr, 78, 34, 5.5), t0 + bt * beat, sr, 0.6 if bt in (0.0, 2.0) else 0.38)
            if r >= 2:
                for bt in (1.0, 1.5, 3.0, 3.25, 3.5, 3.75):
                    put(dry, noise(0.05, sr, 2500, 7000) * np.exp(-tt(0.05, sr) * 90), t0 + bt * beat, sr, 0.06, pan=-0.3)
            if r >= 1:
                for m, g in ((root + 24, 0.05), (third + 24, 0.04)) + (((root + 25, 0.028),) if r >= 2 else ()):
                    put(buf, tremolo(bowed(hz(m), bar * 1.1, sr, 0.25), sr, 11.0, 0.5), t0, sr, g, pan=0.3)
            if b % 2 == 0:
                for m in (root + 12, third + 12, root + 18 if q == "d" else root + 19):
                    put(buf, (pad, orgue, choeur, choeur, pad)[var](hz(m), bar * 2.3, sr), t0, sr, (0.06, 0.04, 0.05, 0.05, 0.06)[var])
            if r in (1, 3):
                for (bt, m, ln) in mel[b]:
                    lead = (horn, choeur, clarinette, hautbois, bowed)[var]
                    put(buf, lead(hz(m), ln * beat, sr) * {horn: 1.0, choeur: 2.2, clarinette: 0.6, hautbois: 0.55, bowed: 1.3}[lead], t0 + bt * beat, sr, 0.13, pan=-0.2)
                    if r == 3:
                        put(buf, bowed(hz(m - 12), ln * beat, sr, 0.1), t0 + bt * beat, sr, 0.11, pan=0.2)
            if b % 2 == 0:
                put(buf, bell(hz(tonic + 12), 8.0, sr, 0.5), t0, sr, 0.15, pan=0.35)
            if b == 7:
                for m in (root + 12, root + 18, root + 25):
                    put(buf, horn(hz(m), beat * 1.6, sr), t0 + 2 * beat, sr, 0.09 + 0.02 * r)
                sw = noise(2 * beat, sr, 400, 5000) * np.linspace(0, 1, int(2 * beat * sr)) ** 3
                put(buf, sw, t0 + 2 * beat, sr, 0.05 + 0.015 * r)
    buf = reverb(buf, sr, 2.8, 0.36) + dry + 0.14 * reverb(dry, sr, 1.4, 1.0)
    save("air_assaut%d" % var, loopable(buf, n), sr, 0.82)


def sfx():
    sr = 44100
    def T(d):
        return tt(d, sr)
    def st(x, wet=0.0, secs=0.8):
        b = np.stack([x, x], axis=1)
        if wet:
            b = np.vstack([b, np.zeros((int(secs * sr), 2))])
            b = reverb(b, sr, secs, wet)
        f = min(len(b), int(0.01 * sr))
        b[-f:] *= np.linspace(1, 0, f)[:, None]
        return b
    t = T(0.3)
    x = pluck(180, 0.3, sr, 0.9) * 0.8 + noise(0.3, sr, 1500, 6000) * np.exp(-t * 30) * np.clip(t / 0.01, 0, 1) * 0.6
    save("arbalete", st(x), sr, 0.42)
    t = T(0.9)
    x = drum(0.9, sr, 160, 38, 6) + noise(0.9, sr, None, 1800) * np.exp(-t * 9) * 0.9
    save("bombarde", st(x, 0.25), sr, 0.8)
    t = T(1.1)
    x = drum(1.1, sr, 110, 30, 5) * 0.9 + noise(1.1, sr, 60, 3000) * np.exp(-t * 6) + noise(1.1, sr, 2000, 8000) * np.exp(-t * 25) * 0.3
    save("explosion", st(x, 0.3), sr, 0.75)
    t = T(0.9)
    x = noise(0.9, sr, 500, 5000) * np.exp(-t * 7) * np.clip(t / 0.02, 0, 1) + drum(0.9, sr, 120, 60, 12) * 0.5
    save("plouf", st(x, 0.2), sr, 0.6)
    save("cloche", st(bell(hz(74), 3.0, sr, 1.2), 0.3, 1.5), sr, 0.6)
    t = T(0.35)
    x = drum(0.35, sr, 220, 90, 22) + noise(0.35, sr, 300, 2500) * np.exp(-t * 45) * 0.7
    c = drum(0.2, sr, 260, 120, 30) * 0.6
    k = int(0.09 * sr)
    x[k:k + len(c)] += c
    save("pose", st(x, 0.15), sr, 0.6)
    x = np.zeros(int(0.7 * sr))
    for i, d in enumerate((0, 0.07, 0.13, 0.21, 0.3)):
        c = bell(hz(96 + (i * 5) % 7), 0.35, sr, 9)
        k = int(d * sr)
        x[k:k + len(c)] += c[: len(x) - k] * (0.9 - 0.1 * i)
    save("vente", st(x, 0.15), sr, 0.45)
    x = np.zeros(int(0.9 * sr))
    for i, m in enumerate((74, 78, 81, 86)):
        c = pluck(hz(m), 0.6, sr, 0.7) + 0.5 * bell(hz(m), 0.6, sr, 4)
        k = int(i * 0.07 * sr)
        x[k:k + len(c)] += c[: len(x) - k]
    save("amelioration", st(x, 0.3), sr, 0.5)
    t = T(0.22)
    x = (np.sin(2 * np.pi * 150 * t) + 0.5 * np.sin(2 * np.pi * 225 * t)) * env(t, 0.01, 0.12, 0.22)
    save("refus", st(x), sr, 0.35)
    t = T(0.5)
    f = 190 * np.exp(-t * 2.2)
    ph = 2 * np.pi * np.cumsum(f) / sr
    x = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.3 * np.sin(3.1 * ph)) * (1 + 0.5 * np.sin(2 * np.pi * 31 * t)) * env(t, 0.02, 0.3, 0.5)
    x += noise(0.5, sr, 400, 3000) * np.exp(-t * 14) * 0.5
    save("noye", st(x, 0.15), sr, 0.4)
    x = drum(1.4, sr, 80, 30, 3.5) * 1.2
    b = bell(hz(50), 1.4, sr, 2.0) + 0.7 * bell(hz(51), 1.4, sr, 2.0)
    save("abbaye", st(x + 0.6 * b, 0.35, 1.2), sr, 0.85)
    x = np.zeros(int(2.2 * sr))
    for i, m in enumerate((62, 66, 69, 74, 78, 81)):
        c = horn(hz(m), 0.5 if i < 5 else 1.3, sr)
        k = int(i * 0.14 * sr)
        x[k:k + len(c)] += c[: len(x) - k]
    x[: int(2.0 * sr)] += bell(hz(86), 2.0, sr, 1.5) * 0.4
    save("niveau", st(x, 0.35, 1.5), sr, 0.6)
    t = T(2.2)
    x = horn(hz(50), 2.2, sr) + 0.6 * horn(hz(57), 2.2, sr) * np.clip((t - 0.5) / 0.3, 0, 1)
    save("maree", st(x, 0.4, 1.8), sr, 0.5)
    x = np.zeros(int(1.2 * sr))
    for i, m in enumerate((69, 74, 81)):
        c = pluck(hz(m), 0.9, sr, 0.8)
        k = int(i * 0.11 * sr)
        x[k:k + len(c)] += c[: len(x) - k]
    save("repoussee", st(x, 0.35, 1.2), sr, 0.5)
    x = np.zeros(int(5.0 * sr))
    for i, m in enumerate((50, 49, 45, 38)):
        c = bell(hz(m), 3.5, sr, 0.8)
        k = int(i * 0.75 * sr)
        x[k:k + len(c)] += c[: len(x) - k]
    save("defaite", st(x, 0.45, 2.5), sr, 0.7)
    t = T(0.06)
    save("clic", st(np.sin(2 * np.pi * 900 * t) * np.exp(-t * 70)), sr, 0.25)
    t = T(0.7)
    x = noise(0.7, sr, 200, 2400) * env(t, 0.08, 0.5, 0.7) * (1 + 0.4 * np.sin(2 * np.pi * 23 * t))
    save("feu", st(x, 0.1), sr, 0.3)
    t = T(0.45)
    x = noise(0.45, sr, 1200, 7000) * np.exp(-t * 12) * np.clip(t / 0.03, 0, 1) + pluck(110, 0.45, sr) * 0.6
    save("filet", st(x, 0.1), sr, 0.45)
    t = T(2.4)
    x = noise(2.4, sr, 150, 3500) * env(t, 0.25, 1.6, 2.4) + drum(2.4, sr, 70, 35, 2.5) * 0.6
    save("ecluse", st(x, 0.3, 1.2), sr, 0.7)
    save("glas", st(bell(hz(38), 6.0, sr, 0.45) + 0.5 * bell(hz(45), 6.0, sr, 0.6), 0.45, 2.5), sr, 0.8)
    t = T(0.8)
    x = drum(0.8, sr, 140, 50, 9) + noise(0.8, sr, 300, 2500) * np.exp(-t * 5) * np.clip(t / 0.05, 0, 1) * 0.5 + pluck(70, 0.8, sr) * 0.7
    save("trebuchet", st(x, 0.2), sr, 0.6)
    t = T(0.5)
    x = pluck(95, 0.5, sr, 0.9) + noise(0.5, sr, 800, 5000) * np.exp(-t * 14) * np.clip(t / 0.01, 0, 1) * 0.8 + drum(0.5, sr, 180, 70, 20) * 0.6
    save("baliste", st(x, 0.15), sr, 0.55)
    t = T(0.22)
    x = drum(0.22, sr, 320, 110, 26) + noise(0.22, sr, 800, 6000) * np.exp(-t * 40) * 0.8
    save("orgue", st(x), sr, 0.32)
    t = T(0.6)
    x = sum(np.sin(2 * np.pi * f * t + 3 * np.sin(2 * np.pi * 7 * t)) * a for f, a in ((880, 1), (1320, 0.5), (1760, 0.3), (220, 0.6)))
    x = x * env(t, 0.08, 0.3, 0.6) + noise(0.6, sr, 3000, 9000) * env(t, 0.05, 0.3, 0.6) * 0.25
    save("phare", st(x, 0.2), sr, 0.2)
    t = T(0.3)
    x = noise(0.3, sr, 500, 4000) * np.exp(-t * 22) * (1 + np.sign(np.sin(2 * np.pi * 45 * t))) + drum(0.3, sr, 200, 80, 25) * 0.6
    save("herse", st(x), sr, 0.38)


os.makedirs(OUT, exist_ok=True)
if "musiques" not in sys.argv:
    GAIN = 0.62
    sfx()
    GAIN = 1.0
if "bruitages" not in sys.argv:
    for v in range(5):
        music_calm(v)
        music_tense(v)
