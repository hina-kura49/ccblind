#!/bin/sh
# Build CCBlindBar.app (the ccblind menu bar app) next to this script.
#   ./make-app.sh            -> macos/CCBlindBar.app, signed ad hoc, for this Mac's architecture
#   ARCHS=universal ./make-app.sh   -> arm64 + x86_64 (what releases ship)
#   SIGN_IDENTITY="Developer ID Application: ..." ./make-app.sh   -> hardened runtime + secure timestamp
#   SIGN_IDENTITY=... NOTARIZE=1 ./make-app.sh   -> also notarize and staple (needs NOTARY_*, see
#                                                   scripts/signing/notarize.sh)
#   ZIP=1 ./make-app.sh      -> also write macos/dist/CCBlindBar-<version>-macOS.zip and its .sha256
#                               (NOTARIZE=1 implies ZIP=1)
set -eu
cd "$(dirname "$0")"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' ../src/ccblind/__init__.py)"
APP=CCBlindBar.app
SIGN_IDENTITY="${SIGN_IDENTITY:--}"
ARCHS="${ARCHS:-native}"
NOTARIZE="${NOTARIZE:-0}"
ZIP="${ZIP:-$NOTARIZE}"

if [ "$ARCHS" = universal ]; then
  set -- --arch arm64 --arch x86_64
else
  set --
fi
swift build --package-path CCBlindBar -c release "$@"
BIN="$(swift build --package-path CCBlindBar -c release "$@" --show-bin-path)/CCBlindBar"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/CCBlindBar"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>io.github.hina-kura49.ccblind.bar</string>
  <key>CFBundleName</key><string>CCBlindBar</string>
  <key>CFBundleDisplayName</key><string>ccblind</string>
  <key>CFBundleExecutable</key><string>CCBlindBar</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>${VERSION}</string>
  <key>CFBundleVersion</key><string>${VERSION}</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHumanReadableCopyright</key><string>MIT License</string>
</dict>
</plist>
PLIST

# A real identity also gets a secure timestamp, which notarization needs.
if [ "$SIGN_IDENTITY" = "-" ]; then TIMESTAMP=--timestamp=none; else TIMESTAMP=--timestamp; fi
codesign --force --options runtime "$TIMESTAMP" --sign "$SIGN_IDENTITY" "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"
echo "built $(pwd)/$APP"

[ "$ZIP" = 1 ] || exit 0
mkdir -p dist
OUT="dist/CCBlindBar-$VERSION-macOS.zip"
rm -f "$OUT" "$OUT.sha256"
ditto -c -k --sequesterRsrc --keepParent "$APP" "$OUT"
if [ "$NOTARIZE" = 1 ]; then
  # Notarize the zip, staple the ticket to the app, then zip the stapled app again for the release.
  [ "$SIGN_IDENTITY" != "-" ] || { echo "NOTARIZE=1 needs SIGN_IDENTITY (a Developer ID Application identity)" >&2; exit 1; }
  ../scripts/signing/notarize.sh "$OUT"
  xcrun stapler staple "$APP"
  xcrun stapler validate "$APP"
  spctl -a -vv -t exec "$APP" 2>&1 | tee /dev/stderr | grep -q "source=Notarized Developer ID"
  rm -f "$OUT"
  ditto -c -k --sequesterRsrc --keepParent "$APP" "$OUT"
fi
(cd dist && shasum -a 256 "$(basename "$OUT")" > "$(basename "$OUT").sha256")
echo "$(pwd)/$OUT"
