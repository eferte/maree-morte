#!/bin/sh
# Fabrique la version navigateur dans build/web : le jeu compilé en WebAssembly, la page, les assets.
# Il faut un clang qui sait produire du WebAssembly : `brew install llvm lld`.
set -e
cd "$(dirname "$0")/.."
: "${BLOOD_CC:=/opt/homebrew/opt/llvm/bin/clang}"
: "${BLOOD_WASM_LD:=/opt/homebrew/opt/lld/bin/wasm-ld}"
export BLOOD_CC BLOOD_WASM_LD
out=build/web
rm -rf "$out"
mkdir -p "$out/vendor" "$out/assets"
blood build --release --target wasm32-unknown-unknown --emit cdylib -o "$out/surface.wasm"

# L'hôte navigateur de Blood (paquet ui.web), copié dans vendor/ui_web.
for f in abi.js editor.js host.js render.js trap.js window.js; do cp "vendor/ui_web/js/$f" "$out/vendor/$f"; done
chmod u+w "$out"/vendor/*.js
# Deux points d'accroche pour la page : à l'ouverture du jeu, et après chaque image.
node - "$out/vendor" <<'JS'
const fs = require('fs'), dir = process.argv[2]
function accroche(fichier, avant, apres) {
  const p = `${dir}/${fichier}`, s = fs.readFileSync(p, 'utf8')
  if (s.split(avant).length !== 2) throw Error(`${fichier} : point d'accroche introuvable`)
  fs.writeFileSync(p, s.replace(avant, apres))
}
accroche('window.js', "if (!handle) throw Error('Failed to open window')",
  "if (!handle) throw Error('Failed to open window')\n  globalThis.__mm?.ouvert(e, handle)")
accroche('host.js', "lastInterleaved = !!draw(frame, width, height, scale, { baseInk: ink, overlayInk, showShapes, showLabels })",
  "lastInterleaved = !!draw(frame, width, height, scale, { baseInk: ink, overlayInk, showShapes, showLabels })\n    globalThis.__mm?.trame(frame, width, height, scale)")
// L'hôte démarre de lui-même dès qu'il est chargé ; ici c'est la page qui le démarre, une fois ses fichiers lus.
accroche('host.js', "if (typeof document !== 'undefined' && document.getElementById('surface')) {\n  start().catch(fail)\n}", "")
// Le navigateur n'a pas la police avec laquelle Blood mesure les textes : un libellé un peu plus large que prévu
// est resserré à la largeur mesurée, au lieu de déborder sur son voisin. Au-delà d'un quart de trop, c'est que la
// mise en page a rogné la place du libellé : il est coupé, comme en natif.
accroche('render.js', "function paintRun(ink, r, scale) {", "const serre = (ink, text, w) => (ink.measureText(text).width <= w * 1.25 ? w : undefined)\n\nfunction paintRun(ink, r, scale) {")
accroche('render.js', "      ink.fillText(text, tx, 0)\n", "      ink.fillText(text, tx, 0, serre(ink, text, w))\n")
accroche('render.js', "      ink.fillText(text, tx, cy)\n", "      ink.fillText(text, tx, cy, serre(ink, text, w))\n")
JS
cp web/index.html web/mm.js "$out/"
cp assets/*.bsm assets/carte*.bin assets/sol*.jpg assets/arbres.png "$out/assets/"
# Les sons sont servis compressés (AAC) : 110 Mo de .wav n'ont pas leur place sur une page. Il faut ffmpeg.
# La conversion est gardée dans build/sons_web et n'est refaite que pour un .wav plus récent.
mkdir -p build/sons_web "$out/assets/sons"
for f in assets/sons/*.wav; do
  m="build/sons_web/$(basename "${f%.wav}").m4a"
  case "$f" in */air_*) debit=96k ;; *) debit=80k ;; esac
  if [ ! -f "$m" ] || [ "$f" -nt "$m" ]; then ffmpeg -loglevel error -y -i "$f" -c:a aac -b:a "$debit" "$m"; fi
done
cp build/sons_web/*.m4a "$out/assets/sons/"
echo "ok : $out ($(du -sh "$out" | cut -f1))"
