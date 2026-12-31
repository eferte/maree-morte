#!/bin/sh
# Construit `build/Marée Mortelle.app` : une application macOS qui se lance par double-clic.
# À lancer depuis la racine du projet : sh tools/app_mac.sh
set -eu

APP="build/Marée Mortelle.app"
VERSION=$(sed -n 's/.*version: "\(.*\)".*/\1/p' package.blood | head -1)

blood build zombies.main --release -o build/mareemortelle

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp build/mareemortelle "$APP/Contents/MacOS/mareemortelle"
# -c : copie par clonage APFS, sans doubler la place prise sur le disque.
cp -Rc assets "$APP/Contents/Resources/assets"
cp LICENSE vendor/THIRD-PARTY-NOTICES.md "$APP/Contents/Resources/"

# Icône : le .ico de Windows converti en .icns.
ICONSET=$(mktemp -d)/icone.iconset
mkdir -p "$ICONSET"
sips -s format png assets/mareemortelle.ico --out "$ICONSET/base.png" >/dev/null
for s in 16 32 128 256; do
    sips -z $s $s "$ICONSET/base.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
done
sips -z 32 32 "$ICONSET/base.png" --out "$ICONSET/icon_16x16@2x.png" >/dev/null
sips -z 256 256 "$ICONSET/base.png" --out "$ICONSET/icon_128x128@2x.png" >/dev/null
rm "$ICONSET/base.png"
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/mareemortelle.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Marée Mortelle</string>
    <key>CFBundleDisplayName</key><string>Marée Mortelle</string>
    <key>CFBundleIdentifier</key><string>io.github.eferte.maree-mortelle</string>
    <key>CFBundleExecutable</key><string>mareemortelle</string>
    <key>CFBundleIconFile</key><string>mareemortelle</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    <key>LSMinimumSystemVersion</key><string>15.0</string>
    <key>LSApplicationCategoryType</key><string>public.app-category.strategy-games</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

# Signature locale (ad hoc) : suffit pour lancer l'application sur ce Mac.
codesign --force --deep -s - "$APP"
echo "ok : $APP"
