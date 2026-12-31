# build_arbres.py - assemble assets/arbres.png et rendu/arbres.blood a partir des rendus de arbres_rendu.py.
# Usage : python tools/build_arbres.py <dossier des rendus>
import json, glob, os, sys
import numpy as np
from PIL import Image, ImageFilter

SRC = sys.argv[1]
T = 320
NA = 16
NAMES = ["chene", "pin", "saule"]
meta = {}
for f in glob.glob(os.path.join(SRC, "meta_*.json")):
    meta.update(json.load(open(f)))


def bleed(im):
    px = np.asarray(im).astype(np.float32)
    a = px[..., 3:4] / 255.0
    rgb = px[..., :3]
    done = a[..., 0] > 0
    for rad in (2, 5, 12, 30):
        pm = np.asarray(Image.fromarray((rgb * a).astype(np.uint8)).filter(ImageFilter.GaussianBlur(rad))).astype(np.float32)
        ba = np.asarray(Image.fromarray((a[..., 0] * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(rad))).astype(np.float32) / 255.0
        hit = (~done) & (ba > 0.01)
        rgb[hit] = np.clip(pm[hit] / ba[hit][:, None], 0, 255)
        done |= hit
    out = np.concatenate([rgb, px[..., 3:4]], axis=2).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


atlas = Image.new("RGBA", (T * NA, T * len(NAMES)), (0, 0, 0, 0))
rows = []
for j, name in enumerate(NAMES):
    ims = [Image.open(os.path.join(SRC, "%s_%d.png" % (name, d))).convert("RGBA").transpose(Image.FLIP_LEFT_RIGHT) for d in range(NA)]
    R = ims[0].size[0]
    boxes = [Image.eval(i.split()[3], lambda v: 255 if v > 24 else 0).getbbox() for i in ims]
    x0 = max(0, min(b[0] for b in boxes) - 3)
    y0 = max(0, min(b[1] for b in boxes) - 3)
    x1 = min(R, max(b[2] for b in boxes) + 3)
    y1 = min(R, max(b[3] for b in boxes) + 3)
    cw, ch = x1 - x0, y1 - y0
    f = (T - 8) / max(cw, ch)
    w, h = int(round(cw * f)), int(round(ch * f))
    ox, oy = (T - w) // 2, (T - h) // 2
    for d, im in enumerate(ims):
        t = im.crop((x0, y0, x1, y1)).resize((w, h), Image.LANCZOS)
        atlas.paste(t, (d * T + ox, j * T + oy))
    unit = meta[name]["span"] / R
    rows.append((cw * unit, ch * unit, (R / 2 - x0) / cw, (meta[name]["base"] * R - y0) / ch, ox / T, oy / T, w / T, h / T))
atlas = bleed(atlas)
atlas.save("assets/arbres.png")
with open("rendu/arbres.blood", "w", encoding="utf-8", newline="\n") as o:
    o.write("// arbres.blood - cases de assets/arbres.png, ecrit par tools/build_arbres.py.\nnamespace zombies\n\n")
    o.write("pub const TREE_COLS: f32 = %d.0\n" % NA)
    o.write("pub const TREE_ROWS: f32 = %d.0\n\n" % len(NAMES))
    o.write("pub fn tree_tile(sp: u64) -> [f32; 8] {\n    match sp {\n")
    for i, r in enumerate(rows):
        o.write("        %s => [%s],\n" % ("%du64" % i if i < len(rows) - 1 else "_", ", ".join("%.4f" % v for v in r)))
    o.write("    }\n}\n")
print(rows)
import runpy
runpy.run_path("tools/build_vignettes.py")
