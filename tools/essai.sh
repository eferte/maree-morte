#!/bin/sh
# essai.sh - compile un exe muet, joue une suite de touches, capture build/h.png.
# Usage : tools/essai.sh "w:2000" [recadrage 0|1] [decor 0-5]
cp main.blood build/main.bak
python - "${3:-0}" <<'PY'
import sys
p="main.blood"; s=open(p,encoding="utf-8").read()
a="        g.loaded = load_map(mut g, mb)"
s=s.replace(a,a+"\n        g.music = false\n        g.sounds = false\n        set_scene(mut g, "+sys.argv[1]+"u64)",1)
s=s.replace("g.menu = g.opened > 1u64 && !bench","g.menu = false",1)
open(p,"w",encoding="utf-8").write(s)
PY
blood build zombies.main -o build/bm_test.exe 2>&1 | tail -1
cp build/main.bak main.blood; rm build/main.bak
./build/bm_test.exe & PID=$!
sleep 9
powershell -ExecutionPolicy Bypass -File tools/capture.ps1 -Name bm_test -Out build/n0.png -Do "$1" | tail -1
kill $PID; sleep 1; rm -f build/bm_test.exe
python - "$2" <<'PY'
import sys
from PIL import Image
a=Image.open('build/n0.png'); W,H=a.size
if sys.argv[1]=="1":
    cx=int(W*0.57); cy=int(H*0.5); r=int(W*0.2)
    a=a.crop((cx-r,cy-int(r*0.66),cx+r,cy+int(r*0.66)))
else:
    a=a.crop((int(W*0.14),0,W,H))
a.resize((1500,int(1500*a.size[1]/a.size[0]))).save('build/h.png')
PY
cp build/n0.png build/full.png; rm -f build/n0.png
