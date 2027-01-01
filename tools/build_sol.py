# build_sol.py - peint la texture de sol de chaque decor (assets/sol<N>.jpg).
# Usage : python tools/build_sol.py assets [decor...]
import struct
import sys

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

S = 4096
N = 56.0
PX = S / N
FILES = ["carte.bin"] + ["carte%d.bin" % i for i in range(1, 12)]
PAL = [
    [0xd9cb9e, 0x9aa55a, 0x6f9d48, 0x4c7c38, 0xb1aa98],
    [0xcfc5a6, 0x8f9468, 0x5f8450, 0x41663c, 0x9d9a90],
    [0xd2c6a2, 0xa9a48e, 0x9b998e, 0x85847b, 0xbab5a7],
    [0xdad5c4, 0xc4c1a8, 0x93a070, 0x778758, 0xc9c4b2],
    [0xd4c79c, 0x92965e, 0x688e48, 0x4c7036, 0xa29c8c],
    [0xe0d2a4, 0xb6ac74, 0x7da650, 0x5c8a40, 0xc2b79c],
    [0xcbc4ae, 0x8f9070, 0x6c8a54, 0x4f6f42, 0x9a9a94],
    [0xd8c898, 0xb0a070, 0x86984e, 0x66803e, 0xb8a888],
    [0xd0c4a0, 0x9a9068, 0x7a8a50, 0x5c6e40, 0xa8a496],
    [0xdccb9a, 0xa7a562, 0x78a04a, 0x56803a, 0xc9b78a],
    [0xd6c8a2, 0xa39a70, 0x72924c, 0x54743c, 0xb9b2a2],
    [0xd8cda6, 0x98a460, 0x6aa04c, 0x4a7e3a, 0xaaa79a],
]


def lin(hexv):
    c = np.array([(hexv >> 16) & 255, (hexv >> 8) & 255, hexv & 255], np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def smooth(t):
    x = np.clip(t, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def noise(rng, tiles, order=3):
    n = max(4, int(round(N / tiles)) + 3)
    a = rng.random((n, n), dtype=np.float32)
    z = ndi.zoom(a, S / (n - 3), order=order, mode="reflect")
    return np.clip(z[:S, :S], 0.0, 1.0)


def fbm(rng, tiles, octaves=4):
    out = np.zeros((S, S), np.float32)
    amp, tot = 1.0, 0.0
    for _ in range(octaves):
        out += noise(rng, tiles) * amp
        tot += amp
        amp *= 0.5
        tiles *= 0.47
    return out / tot


def grain(rng, sigma):
    a = rng.standard_normal((S, S), dtype=np.float32)
    a = ndi.gaussian_filter(a, sigma)
    return a / (a.std() + 1e-6)


def mix(a, b, t):
    t = np.clip(t, 0.0, 1.0)[..., None]
    return a + (b - a) * t


def band(v, period, half, soft=0.22):
    f = v / period - np.floor(v / period)
    return 1.0 - smooth((np.abs(f - 0.5) * period - half) / soft)


def cells(X, Y, size, rng_seed, jitter=0.8):
    gx = np.floor(X / size).astype(np.int64)
    gy = np.floor(Y / size).astype(np.int64)
    d1 = np.full(X.shape, 9.0, np.float32)
    d2 = np.full(X.shape, 9.0, np.float32)
    idc = np.zeros(X.shape, np.float32)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cx = gx + ox
            cy = gy + oy
            h = (cx * 73856093) ^ (cy * 19349663) ^ (rng_seed * 83492791)
            r1 = ((h * 2654435761) >> 7 & 1023).astype(np.float32) / 1023.0
            r2 = ((h * 40503) >> 5 & 1023).astype(np.float32) / 1023.0
            r3 = ((h * 97531) >> 3 & 1023).astype(np.float32) / 1023.0
            px = (cx + 0.5 + (r1 - 0.5) * jitter) * size
            py = (cy + 0.5 + (r2 - 0.5) * jitter) * size
            d = np.hypot(X - px, Y - py).astype(np.float32)
            closer = d < d1
            d2 = np.where(closer, d1, np.minimum(d2, d))
            idc = np.where(closer, r3, idc)
            d1 = np.where(closer, d, d1)
    return d1, d2, idc


def build(folder, si):
    rng = np.random.default_rng(1000 + si)
    b = open(f"{folder}/{FILES[si]}", "rb").read()
    hv = np.frombuffer(b, "<i2", 57 * 57, 6).reshape(57, 57).astype(np.float32) / 256.0
    off = 6 + 57 * 57 * 3
    nd = struct.unpack_from("<H", b, off)[0]
    decor = [struct.unpack_from("<BhhBB", b, off + 2 + 7 * i) for i in range(nd)]

    t = (np.arange(S, dtype=np.float32) + 0.5) / PX
    X, Y = np.meshgrid(t, t)
    H = ndi.map_coordinates(hv, [Y, X], order=1, mode="nearest").astype(np.float32)
    H = ndi.gaussian_filter(H, PX * 0.12)
    gy, gx = np.gradient(H)
    slope = np.hypot(gx, gy) * PX

    n1 = fbm(rng, 9.0, 3)
    n3 = fbm(rng, 3.4, 4)
    n2 = fbm(rng, 1.1, 4)
    nf = fbm(rng, 0.35, 3)
    g1 = grain(rng, 0.8)
    g2 = grain(rng, 2.2)

    pal = [lin(c) for c in PAL[si]]
    sand, dryg, grass_a, grass_b, paved = pal
    mud = lin(0x5b5748)
    wet = lin(0x9a8d6d)
    rock_a = lin(0x8d8e85)
    rock_b = lin(0x6a6b64)

    hh = H + (n1 - 0.5) * 1.1 + (nf - 0.5) * 0.3

    c = np.empty((S, S, 3), np.float32)
    c[:] = mud
    c = mix(c, wet, hh / 1.1 + (n3 - 0.5) * 0.5)
    c = mix(c, sand, (hh - 1.1) / 3.0 + (n3 - 0.5) * 0.4)

    chan = np.abs(fbm(rng, 2.2, 3) - 0.5)
    riv = (1.0 - smooth(chan / 0.035)) * smooth((2.6 - H) / 1.2)
    c *= (1.0 - 0.22 * riv)[..., None]
    weed = smooth((fbm(rng, 1.6, 3) - 0.62) / 0.08) * smooth((2.2 - H) / 0.8)
    c = mix(c, lin(0x3f4a34) * (0.8 + 0.4 * nf[..., None]), weed * 0.7)

    warp = fbm(rng, 2.5, 2)
    rip = np.sin(H * 34.0 + warp * 26.0 + n3 * 9.0)
    krip = smooth((3.9 - H) * 1.4) * smooth((H - 0.2) * 2.0)
    c *= (1.0 + 0.075 * rip * krip)[..., None]

    d1, d2, idc = cells(X, Y, 0.16, 7 + si, 0.9)
    peb = (idc > 0.86) & (d1 < 0.028 + 0.03 * idc)
    kpeb = peb * smooth((4.9 - hh) / 0.4) * smooth((hh - 0.4) / 0.5)
    tone = 0.55 + 0.9 * ((idc * 7.3) % 1.0)
    c = mix(c, (rock_a * 1.05)[None, None, :] * tone[..., None], kpeb * 0.85)
    sh = ndi.shift(kpeb.astype(np.float32), (2.0, 1.5), order=1)
    c *= (1.0 - 0.25 * np.clip(sh - kpeb, 0.0, 1.0))[..., None]

    wr = np.exp(-(((hh - 4.5) / 0.07) ** 2)) * smooth((n2 - 0.42) / 0.1)
    c = mix(c, lin(0x4a4630), wr * 0.55)
    c *= (1.0 + 0.035 * g1 + 0.03 * g2)[..., None]

    kg1 = smooth((hh - 4.75 + (nf - 0.5) * 0.5 + 0.1 * g2) / 0.9)
    kg2 = smooth((hh - 5.3 + (nf - 0.5) * 0.7 + 0.12 * g2) / 0.7)
    grass = mix(np.broadcast_to(grass_a, (S, S, 3)), grass_b, smooth(n3 * 1.6 - 0.3))
    grass = mix(grass, dryg, np.maximum(0.0, n1 - 0.62) * 1.6)
    a = rng.standard_normal((S, S), dtype=np.float32)
    blades = ndi.gaussian_filter(a, (3.2, 0.7)) + ndi.gaussian_filter(rng.standard_normal((S, S), dtype=np.float32), (0.7, 3.2))
    blades /= blades.std()
    clump = smooth((n2 - 0.35) / 0.4)
    grass = grass * (0.84 + 0.28 * clump + 0.07 * blades + 0.05 * g2)[..., None]
    grass = mix(grass, grass * np.array([1.12, 1.08, 0.7], np.float32), smooth((nf - 0.6) / 0.2) * 0.5)
    fl1, fl2, fid = cells(X, Y, 0.21, 31 + si, 1.0)
    dens = smooth((fbm(rng, 4.0, 2) - 0.5) / 0.12)
    fl = (fid > 0.9) & (fl1 < 0.03)
    fcol = np.where((fid * 37.0 % 1.0 > 0.5)[..., None], lin(0xf2efe0), lin(0xe8cc54))
    c = mix(c, dryg * (0.9 + 0.2 * g2[..., None]), kg1)
    c = mix(c, grass, kg2)
    if si in (0, 4, 5, 8, 11):
        c = mix(c, fcol, fl * dens * kg2 * 0.9)
    if si == 9:
        ccol = np.stack([lin(v) for v in (0xe04a3a, 0xf2c230, 0x3f8fd0, 0xf4f0e2)])[(fid * 53.0 % 1.0 * 4).astype(int) % 4]
        c = mix(c, ccol, fl * dens * kg2 * 0.85)

    flat = smooth((H - 5.0) / 0.3) * (1.0 - smooth((slope - 0.5) / 0.4))
    if si == 1:
        k = np.maximum(band(X + 0.9, 6.0, 0.5, 0.1), band(Y + 1.0, 6.75, 0.5, 0.1)) * smooth((H - 5.0) / 0.3)
        gravel = lin(0xcfc7b0) * (0.86 + 0.1 * g1 + 0.1 * g2 + 0.12 * nf)[..., None]
        edge = np.maximum(band(X + 0.9, 6.0, 0.62, 0.06), band(Y + 1.0, 6.75, 0.62, 0.06)) * smooth((H - 5.0) / 0.3) - k
        c = mix(c, lin(0x77705e), np.clip(edge, 0, 1) * 0.6)
        c = mix(c, gravel, k * 0.92)
    elif si == 2:
        jx = band(X + 0.375, 0.75, 0.335, 0.03)
        jy = band(Y + 0.375 + 0.375 * (np.floor(X / 0.75) % 2), 0.75, 0.335, 0.03)
        ix = np.floor(X / 0.75)
        iy = np.floor((Y + 0.375 * (ix % 2)) / 0.75)
        tone = 0.82 + 0.34 * ((np.sin(ix * 12.9898 + iy * 78.233) * 43758.5453) % 1.0)
        st = lin(0xb3ab98)[None, None, :] * (tone * (0.93 + 0.05 * g2 + 0.06 * n2))[..., None]
        st = mix(st, lin(0x55524a), 1.0 - jx * jy)
        c = mix(c, st, flat * 0.92)
    elif si == 3:
        pan = 1.0 - np.maximum(band(X, 3.5, 0.3, 0.12), band(Y + 0.7, 2.75, 0.3, 0.12))
        ix = np.floor((X - 1.75) / 3.5)
        iy = np.floor((Y - 0.675) / 2.75)
        tt = (np.sin(ix * 12.9898 + iy * 78.233) * 43758.5453) % 1.0
        water = mix(np.broadcast_to(lin(0x8fb3be), (S, S, 3)), lin(0xeeeee6), tt)
        crust = smooth((nf - 0.45) / 0.2) * tt
        water = mix(water, lin(0xf6f4ec), crust * 0.6) * (0.96 + 0.05 * g2)[..., None]
        dyke = mix(c, lin(0x8f8468), 0.6) * (0.9 + 0.12 * g1)[..., None]
        rim = pan * (1.0 - pan) * 4.0
        water = mix(water, lin(0xfbfaf4), rim * 0.7)
        c = mix(c, mix(dyke, water, pan), flat * smooth((6.4 - H) / 0.3) * (H <= 6.4))
    elif si == 4:
        k = smooth((fbm(rng, 2.9, 3) - 0.5) * 6.0) * flat
        s1, s2, sid = cells(X, Y, 0.9, 53, 0.75)
        joint = smooth((s2 - s1) / 0.07)
        st = lin(0xa39d8d)[None, None, :] * ((0.8 + 0.36 * sid) * (0.94 + 0.05 * g2 + 0.08 * n2))[..., None]
        st = mix(mix(c, grass * 0.8, 0.6), st, joint)
        c = mix(c, st, k * 0.92)
    elif si == 5:
        lane = np.maximum(band(Y + 3.0, 6.0, 0.5, 0.18), band(X + 1.5, 11.0, 0.45, 0.18)) * flat
        dirt = lin(0xc7b88c)[None, None, :] * (0.86 + 0.1 * g2 + 0.14 * n2 + 0.05 * g1)[..., None]
        rut = np.maximum(band(Y + 3.0, 6.0, 0.2, 0.05) - band(Y + 3.0, 6.0, 0.12, 0.05), band(X + 1.5, 11.0, 0.2, 0.05) - band(X + 1.5, 11.0, 0.12, 0.05))
        dirt = dirt * (1.0 - 0.16 * np.clip(rut, 0, 1))[..., None]
        c = mix(c, dirt, lane * 0.9)
    elif si == 6:
        k = smooth((fbm(rng, 3.3, 3) - 0.48) * 7.0) * smooth((H - 5.0) / 0.3)
        s1, s2, sid = cells(X, Y, 1.5, 61, 0.9)
        joint = smooth((s2 - s1) / 0.06)
        slab = lin(0x7d7e78)[None, None, :] * ((0.78 + 0.34 * sid) * (0.93 + 0.06 * g2 + 0.1 * n2))[..., None]
        slab = mix(slab, lin(0xa9ad8c), smooth((nf - 0.62) / 0.1) * 0.45)
        slab = mix(mix(c, lin(0x3f4238), 0.7), slab, joint)
        c = mix(c, slab, k * 0.92)
    elif si == 7:
        chips = smooth((fbm(rng, 2.0, 3) - 0.5) * 5.0) * flat
        dust = lin(0xd9c08a)[None, None, :] * (0.88 + 0.1 * g1 + 0.1 * n2)[..., None]
        c = mix(c, dust, chips * 0.6)
        c1, c2, cid = cells(X, Y, 0.2, 73, 1.0)
        shav = (cid > 0.8) & (c1 < 0.035)
        c = mix(c, lin(0xead9aa), shav * chips * 0.8)
        lane = np.maximum(band(Y + 1.0, 5.0, 0.7, 0.2), band(X + 3.0, 9.0, 0.6, 0.2)) * flat
        mudl = lin(0x9a8460)[None, None, :] * (0.84 + 0.1 * g2 + 0.16 * n2)[..., None]
        rut = np.maximum(band(Y + 1.0, 5.0, 0.36, 0.05) - band(Y + 1.0, 5.0, 0.26, 0.05), band(X + 3.0, 9.0, 0.32, 0.05) - band(X + 3.0, 9.0, 0.22, 0.05))
        mudl = mudl * (1.0 - 0.22 * np.clip(rut, 0, 1))[..., None]
        c = mix(c, mudl, lane * 0.9)
    elif si == 8:
        R = np.hypot(X - 28.0, Y - 28.0)
        heath = smooth((fbm(rng, 2.5, 3) - 0.5) * 6.0) * flat
        tuft = smooth((fbm(rng, 0.5, 3) - 0.42) / 0.12)
        hcol = mix(np.broadcast_to(lin(0x6f5a70), (S, S, 3)), lin(0xa0649a), tuft) * (0.86 + 0.12 * g2 + 0.08 * blades)[..., None]
        c = mix(c, hcol, heath * 0.62)
        ring = band(R + 1.0 + (nf - 0.5) * 0.8, 4.5, 0.35, 0.2) * smooth((13.0 - R) / 1.0) * flat
        earth = lin(0xa89a78)[None, None, :] * (0.84 + 0.1 * g2 + 0.16 * n2)[..., None]
        c = mix(c, earth, ring * 0.85)

    if si == 9:
        # piste de sciure autour du chapiteau, allees de sciure vers les roulottes
        R = np.hypot(X - 28.0, Y - 28.0) + (nf - 0.5) * 0.9
        saw = lin(0xe2c98c)[None, None, :] * (0.86 + 0.1 * g1 + 0.12 * n2 + 0.05 * g2)[..., None]
        ring = (1.0 - smooth((R - 7.6) / 0.7)) * flat
        hoof = band(R, 1.3, 0.5, 0.2) * smooth((7.4 - R) / 0.6)
        saw = saw * (1.0 - 0.1 * hoof)[..., None]
        lane = np.maximum(band(X + Y * 0.35 + 2.0, 13.0, 0.55, 0.2), band(Y - X * 0.3 + 3.0, 11.0, 0.5, 0.2)) * flat
        c = mix(c, saw * 0.93, lane * 0.8)
        c = mix(c, saw, ring * 0.92)
        edge = band(R - 7.75, 40.0, 0.16, 0.05) * flat
        c = mix(c, lin(0xb8342c), edge * 0.85)
    elif si == 10:
        # place du marche pavee, ruelles, pave du faubourg
        R = np.maximum(np.abs(X - 28.0), np.abs(Y - 28.0)) + (nf - 0.5) * 0.8
        fb = np.hypot((X - 4.6) / 3.2, (Y - 28.0) / 8.0)
        k = np.maximum(1.0 - smooth((R - 8.6) / 0.6), 1.0 - smooth((fb - 0.8) / 0.12)) * flat
        lane = np.maximum(band(Y + 0.0, 56.0, 0.75, 0.12) * (X < 28.0), band(X - 3.0, 9.5, 0.5, 0.12)) * flat
        k = np.maximum(k, lane)
        del grass, blades, fcol
        s1, s2, sid = cells(X, Y, 0.46, 57, 0.55)
        joint = smooth((s2 - s1) / 0.05)
        st = lin(0xb8ac94)[None, None, :] * ((0.8 + 0.34 * sid) * (0.94 + 0.05 * g2 + 0.08 * n2))[..., None]
        st = mix(st, st * np.array([1.08, 0.98, 0.86], np.float32), smooth((nf - 0.55) / 0.15) * 0.5)
        del s1, s2, sid, fb, R, lane
        st = mix(np.broadcast_to(lin(0x5a564c), (S, S, 3)), st, joint)
        c = mix(c, st, k * 0.93)
        del st, joint, k
    elif si == 11:
        # pres du moulin : chemin de halage le long de la lagune
        lane = np.maximum(band(Y + 2.0, 9.0, 0.45, 0.18), band(X + 4.0, 12.0, 0.4, 0.18)) * flat
        dirt = lin(0xc9b98c)[None, None, :] * (0.86 + 0.1 * g2 + 0.14 * n2 + 0.05 * g1)[..., None]
        c = mix(c, dirt, lane * 0.85)
        vase = smooth((2.3 - H) / 0.5) * smooth((H - 0.9) / 0.4) * (np.hypot(X - 28.0, Y - 40.0) < 10.5)
        c = mix(c, lin(0x4f5a44) * (0.85 + 0.3 * n2)[..., None], vase * 0.45)

    rk = smooth((slope - 1.0) / 0.5) * np.where(H > 3.9, 1.0, 0.45) * (1.0 - 0.75 * smooth((H - 5.2) / 0.4) * (1.0 - smooth((slope - 2.2) / 0.6)))
    strata = fbm(rng, 0.9, 3)
    rock = mix(np.broadcast_to(rock_a, (S, S, 3)), rock_b, smooth((strata - 0.35) / 0.3))
    crack = 1.0 - smooth(np.abs(fbm(rng, 0.7, 3) - 0.5) / 0.02)
    rock = rock * (0.9 + 0.1 * g2 + 0.06 * g1)[..., None] * (1.0 - 0.45 * crack)[..., None]
    rock = mix(rock, lin(0xa9ad8c), smooth((nf - 0.68) / 0.08) * 0.5)
    c = mix(c, rock, rk)

    deck = np.zeros((S, S), np.float32)
    for kind, xi, yi, di, sci in decor:
        x, y, sc = xi / 256.0, yi / 256.0, sci / 64.0
        if kind == 8:
            deck = np.maximum(deck, 1.0 - smooth((np.maximum(np.abs(X - x) - 0.1, np.abs(Y - y)) - 0.95) / 0.12))
        if kind == 1:
            r = 2.3 * sc
            lo_x, hi_x = int(max(0, (x - r - 1) * PX)), int(min(S, (x + r + 1) * PX))
            lo_y, hi_y = int(max(0, (y - r - 1) * PX)), int(min(S, (y + r + 1) * PX))
            sx, sy = X[lo_y:hi_y, lo_x:hi_x], Y[lo_y:hi_y, lo_x:hi_x]
            d = np.maximum(np.abs(sx - x), np.abs(sy - y)) + (nf[lo_y:hi_y, lo_x:hi_x] - 0.5) * 0.9
            k = (1.0 - smooth((d - 1.25 * sc) / (0.9 * sc))) * 0.75
            earth = lin(0x8a7a58)[None, None, :] * (0.85 + 0.12 * g2[lo_y:hi_y, lo_x:hi_x] + 0.2 * n2[lo_y:hi_y, lo_x:hi_x])[..., None]
            c[lo_y:hi_y, lo_x:hi_x] = mix(c[lo_y:hi_y, lo_x:hi_x], earth, k)

    if deck.max() > 0:
        # tablier du pont : dalles en travers, bordures plus sombres (calcul borne a l'emprise du pont)
        ys_, xs_ = np.nonzero(deck > 0)
        sl = (slice(ys_.min(), ys_.max() + 1), slice(xs_.min(), xs_.max() + 1))
        dk, Xs, Ys = deck[sl], X[sl], Y[sl]
        jx = band(Xs, 0.5, 0.21, 0.03)
        jy = band(Ys + 0.25 * (np.floor(Xs / 0.5) % 2), 1.0, 0.46, 0.03)
        ix, iy = np.floor(Xs / 0.5), np.floor(Ys + 0.25 * (np.floor(Xs / 0.5) % 2))
        tone = 0.8 + 0.32 * ((np.sin(ix * 12.9898 + iy * 78.233) * 43758.5453) % 1.0)
        st = lin(0xb4ab98)[None, None, :] * (tone * (0.94 + 0.05 * g2[sl] + 0.07 * n2[sl]))[..., None]
        st = mix(np.broadcast_to(lin(0x55524a), st.shape), st, jx * jy)
        c[sl] = mix(c[sl], st, dk)
        c[sl] = mix(c[sl], lin(0x6f6a5e), np.clip(dk * (1.0 - dk) * 4.0, 0, 1) * 0.8)
    del deck

    rr = np.hypot(X - 28.0, Y - 28.0)
    kp = smooth((4.9 - rr + (nf - 0.5) * 0.5) / 0.5)
    lo, hi = int(21.5 * PX), int(34.5 * PX)
    sl = (slice(lo, hi), slice(lo, hi))
    p1, p2, pid = cells(X[sl], Y[sl], 0.42, 91, 0.7)
    joint = smooth((p2 - p1) / 0.05)
    stone = paved[None, None, :] * ((0.82 + 0.3 * pid) * (0.95 + 0.04 * g2[sl] + 0.06 * n2[sl]))[..., None]
    stone = mix(np.broadcast_to(lin(0x5d5a50), stone.shape), stone, joint)
    c[sl] = mix(c[sl], stone, kp[sl])

    cav = H - ndi.gaussian_filter(H, PX * 0.7)
    c *= (1.0 + np.clip(cav * 0.5, -0.2, 0.1))[..., None]
    micro = ndi.gaussian_filter(g2 + 0.6 * g1, 1.0) * 0.5 + (n2 - 0.5) * 3.0 + (nf - 0.5) * 1.5
    my, mx = np.gradient(micro)
    c *= (1.0 + np.clip((mx * 0.6 + my * 0.8) * 0.9, -0.14, 0.14))[..., None]
    c *= (0.9 + 0.2 * n2)[..., None]

    img = (srgb(c) * 255.0 + 0.5).astype(np.uint8)
    Image.fromarray(img, "RGB").save(f"{folder}/sol{si}.jpg", quality=93, subsampling=0)
    print("sol", si)


if __name__ == "__main__":
    folder = sys.argv[1]
    which = [int(a) for a in sys.argv[2:]] or list(range(len(FILES)))
    for si in which:
        build(folder, si)
