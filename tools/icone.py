# icone.py - dessine assets/mareemorte.ico et le pose dans un exe.
# Usage : python tools/icone.py [build/mareemorte.exe ...]
import ctypes, io, struct, sys
from PIL import Image, ImageDraw, ImageFilter

S = 1024
SIZES = [256, 128, 64, 48, 32, 24, 16]


def draw():
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sea = Image.new("RGBA", (S, S))
    d = ImageDraw.Draw(sea)
    for y in range(S):
        t = y / S
        d.line([(0, y), (S, y)], fill=(int(20 + 14 * t), int(70 + 50 * t), int(120 + 48 * t), 255))
    d.ellipse([60, 520, 964, 990], fill=(52, 142, 176, 255))
    d.ellipse([120, 560, 904, 950], fill=(120, 196, 206, 255))
    sea = sea.filter(ImageFilter.GaussianBlur(14))
    d = ImageDraw.Draw(sea)
    d.ellipse([170, 590, 854, 915], fill=(232, 214, 160, 255))
    d.ellipse([170, 575, 854, 890], fill=(240, 226, 178, 255))
    d.ellipse([250, 590, 774, 835], fill=(96, 150, 70, 255))
    d.ellipse([250, 575, 774, 815], fill=(122, 178, 84, 255))

    stone, shade, slate, dark = (226, 218, 198, 255), (176, 166, 146, 255), (62, 74, 96, 255), (42, 50, 68, 255)
    d.polygon([(470, 520), (760, 520), (760, 730), (470, 730)], fill=stone)
    d.polygon([(450, 530), (615, 400), (780, 530)], fill=slate)
    d.polygon([(615, 400), (780, 530), (700, 530)], fill=dark)
    d.rectangle([680, 600, 720, 690], fill=(70, 110, 170, 255))
    d.pieslice([680, 580, 720, 620], 180, 360, fill=(70, 110, 170, 255))
    d.rectangle([560, 600, 600, 690], fill=(180, 60, 60, 255))
    d.pieslice([560, 580, 600, 620], 180, 360, fill=(180, 60, 60, 255))

    d.rectangle([300, 330, 470, 740], fill=stone)
    d.rectangle([420, 330, 470, 740], fill=shade)
    d.rectangle([285, 318, 485, 346], fill=shade)
    d.polygon([(292, 320), (385, 96), (478, 320)], fill=slate)
    d.polygon([(385, 96), (478, 320), (425, 320)], fill=dark)
    d.rectangle([352, 400, 418, 500], fill=dark)
    d.pieslice([352, 367, 418, 433], 180, 360, fill=dark)
    d.rectangle([345, 640, 425, 740], fill=(92, 60, 36, 255))
    d.pieslice([345, 600, 425, 680], 180, 360, fill=(92, 60, 36, 255))
    d.ellipse([878, 96, 938, 156], fill=(250, 240, 200, 255))

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=210, fill=255)
    im.paste(sea, (0, 0), mask)
    return im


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
    write_ico(im, "assets/mareemorte.ico")
    im.resize((256, 256), Image.LANCZOS).save("assets/mareemorte.png")
    for exe in sys.argv[1:]:
        attach("assets/mareemorte.ico", exe)
        print("icone posee :", exe)
