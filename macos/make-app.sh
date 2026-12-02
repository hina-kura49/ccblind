#!/bin/sh
# Build CCBlindBar.app (the ccblind menu bar app) next to this script.
#   ./make-app.sh            -> macos/CCBlindBar.app, signed ad hoc
#   SIGN_IDENTITY="Developer ID Application: ..." ./make-app.sh   -> signed with that identity
set -eu
cd "$(dirname "$0")"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' ../src/ccblind/__init__.py)"
APP=CCBlindBar.app

swift build --package-path CCBlindBar -c release
BIN="$(swift build --package-path CCBlindBar -c release --show-bin-path)/CCBlindBar"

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

codesign --force --options runtime --sign "${SIGN_IDENTITY:--}" "$APP"
echo "built $(pwd)/$APP"
