# build_vignettes.py - range les vignettes de terrain sous les arbres dans assets/arbres.png.
# Sources : captures/vignettes/terrain<N>.jpg. Met TREE_ROWS a jour dans arbres.blood.
import re
from PIL import Image, ImageDraw

T, TREES, W, VW, VH, N, RAD = 320, 3, 5120, 744, 480, 6, 26
src = Image.open("assets/arbres.png").convert("RGBA").crop((0, 0, W, T * TREES))
atlas = Image.new("RGBA", (W, T * TREES + VH), (0, 0, 0, 0))
atlas.paste(src, (0, 0))
mask = Image.new("L", (VW * 4, VH * 4), 0)
ImageDraw.Draw(mask).rounded_rectangle((0, 0, VW * 4 - 1, VH * 4 - 1), RAD * 4, fill=255)
mask = mask.resize((VW, VH), Image.LANCZOS)
for s in range(N):
    t = Image.open("captures/vignettes/terrain%d.jpg" % s).convert("RGB").resize((VW, VH), Image.LANCZOS)
    atlas.paste(t, (s * VW, T * TREES))
    a = atlas.getchannel("A")
    a.paste(mask, (s * VW, T * TREES))
    atlas.putalpha(a)
atlas.save("assets/arbres.png")
rows = (T * TREES + VH) / T
b = open("arbres.blood", encoding="utf-8").read()
b = re.sub(r"pub const TREE_ROWS: f32 = [0-9.]+", "pub const TREE_ROWS: f32 = %.1f" % rows, b)
b = re.sub(r"\npub const VIG_[A-Z0-9]+: f32 = [0-9.]+", "", b)
b = b.replace("pub const TREE_ROWS", "pub const VIG_U: f32 = %.6f\npub const VIG_V0: f32 = %.6f\npub const TREE_ROWS" % (VW / W, T * TREES / (T * TREES + VH)), 1)
open("arbres.blood", "w", encoding="utf-8", newline="\n").write(b)
