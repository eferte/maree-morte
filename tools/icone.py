# icone.py - dessine assets/mareemortelle.ico et le pose dans un exe.
# Usage : python tools/icone.py [build/mareemortelle.exe ...]
import ctypes, io, math, struct, sys
from PIL import Image, ImageDraw, ImageFilter

S = 1024
SIZES = [256, 128, 64, 48, 32, 24, 16]


def layer(im, fn, blur=0):
    g = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    fn(ImageDraw.Draw(g))
    if blur:
        g = g.filter(ImageFilter.GaussianBlur(blur))
    im.alpha_composite(g)


def wave(d, y, amp, per, ph, col):
    pts = [(x, y + amp * math.sin(x / per + ph)) for x in range(0, S + 1, 8)]
    d.polygon(pts + [(S, S), (0, S)], fill=col)


def draw():
    stops = [(0, (60, 30, 84)), (0.35, (190, 70, 80)), (0.56, (250, 160, 80)), (0.57, (40, 60, 96)), (1, (16, 30, 60))]
    im = Image.new("RGBA", (S, S))
    d = ImageDraw.Draw(im)
    for y in range(S):
        t = y / (S - 1)
        for k in range(len(stops) - 1):
            a, ca = stops[k]
            b, cb = stops[k + 1]
            if a <= t <= b:
                u = (t - a) / (b - a)
                d.line([(0, y), (S, y)], fill=tuple(int(ca[n] + (cb[n] - ca[n]) * u) for n in range(3)) + (255,))
                break
    layer(im, lambda d: d.ellipse([300, 330, 724, 754], fill=(255, 210, 120, 150)), 50)
    layer(im, lambda d: d.pieslice([362, 392, 662, 692], 180, 360, fill=(255, 226, 150, 255)))
    layer(im, lambda d: [d.rounded_rectangle([512 - w, 600 + n * 46, 512 + w, 612 + n * 46], radius=6, fill=(255, 200, 120, 170 - n * 30)) for n, w in enumerate((150, 110, 170, 90, 130))])
    k = (22, 18, 30, 255)

    def ship(d):
        d.polygon([(200, 700), (250, 610), (330, 640), (720, 560), (840, 470), (800, 640), (700, 720), (300, 760)], fill=k)
        d.polygon([(470, 620), (500, 600), (430, 180), (408, 186)], fill=k)
        d.polygon([(300, 330), (600, 250), (606, 272), (306, 352)], fill=k)
        d.polygon([(320, 350), (560, 290), (540, 470), (470, 430), (430, 500), (380, 440), (336, 480)], fill=(236, 214, 170, 255))
        d.polygon([(480, 310), (560, 290), (540, 470), (500, 446)], fill=(196, 170, 130, 255))
        d.line([(428, 186), (840, 470)], fill=k, width=7)
        d.line([(428, 186), (214, 690)], fill=k, width=7)
        for x in (360, 450, 540, 630):
            d.ellipse([x, 640 - (x - 360) * 0.19, x + 34, 674 - (x - 360) * 0.19], fill=(250, 170, 90, 255))
        d.polygon([(100, 790), (300, 730), (760, 700), (940, 780), (940, 830), (100, 830)], fill=(60, 44, 50, 255))
    layer(im, ship)
    layer(im, lambda d: wave(d, 820, 12, 58, 0.3, (26, 44, 80, 255)))
    layer(im, lambda d: wave(d, 890, 12, 46, 1.9, (14, 26, 54, 255)))
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=210, fill=255)
    out.paste(im, (0, 0), mask)
    return out


def write_ico(im, path):
    im.save(path, format="ICO", sizes=[(s, s) for s in SIZES])


def attach(ico, exe):
    data = open(ico, "rb").read()
    n = struct.unpack_from("<H", data, 4)[0]
    k = ctypes.windll.kernel32
    k.BeginUpdateResourceW.restype = ctypes.c_void_p
    k.UpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ushort, ctypes.c_char_p, ctypes.c_uint]
    k.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    h = k.BeginUpdateResourceW(exe, False)
    if not h:
        raise OSError("exe verrouille : " + exe)
    grp = struct.pack("<HHH", 0, 1, n)
    for i in range(n):
        w, hh, c, r, pl, bpp, size, off = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        img = data[off:off + size]
        k.UpdateResourceW(h, 3, i + 1, 0, img, len(img))
        grp += struct.pack("<BBBBHHIH", w, hh, c, r, pl, bpp, size, i + 1)
    k.UpdateResourceW(h, 14, 1, 0, grp, len(grp))
    if not k.EndUpdateResourceW(h, False):
        raise OSError("ecriture refusee : " + exe)


if __name__ == "__main__":
    im = draw()
    write_ico(im, "assets/mareemortelle.ico")
    im.resize((256, 256), Image.LANCZOS).save("assets/mareemortelle.png")
    for exe in sys.argv[1:]:
        attach("assets/mareemortelle.ico", exe)
        print("icone posee :", exe)
