#!/bin/zsh
set -euo pipefail

ROOT="${0:A:h:h}"
APP_DIR="$ROOT/dist/AppLaud Settings.app"
BINARY="$ROOT/.build/release/AppLaudSettings"

swift build --package-path "$ROOT" --configuration release --product AppLaudSettings
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS"
cp "$BINARY" "$APP_DIR/Contents/MacOS/AppLaudSettings"
cat > "$APP_DIR/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>ja_JP</string>
    <key>CFBundleExecutable</key>
    <string>AppLaudSettings</string>
    <key>CFBundleIdentifier</key>
    <string>local.applaud.settings</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>AppLaud Settings</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSPrincipalClass</key>
    <string>NSApplication</string>
</dict>
</plist>
PLIST
codesign --force --sign - "$APP_DIR"

if [[ "${1:-}" == "--install" ]]; then
  ditto "$APP_DIR" "/Applications/AppLaud Settings.app"
  print "インストールしました: /Applications/AppLaud Settings.app"
else
  print "ビルドしました: $APP_DIR"
fi
