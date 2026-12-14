#!/bin/bash
# Build ClaudeNotify.app - the notification sender with a working click action.
# Re-run this after editing src/main.swift.
set -euo pipefail

BASE="$HOME/.claude/automations/session-notify"
APP="$BASE/ClaudeNotify.app"
BIN="$APP/Contents/MacOS/ClaudeNotify"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>                 <string>Claude Code</string>
  <key>CFBundleDisplayName</key>          <string>Claude Code</string>
  <key>CFBundleExecutable</key>           <string>ClaudeNotify</string>
  <key>CFBundleIdentifier</key>           <string>com.example.claude-session-notify</string>
  <key>CFBundlePackageType</key>          <string>APPL</string>
  <key>CFBundleShortVersionString</key>   <string>1.0</string>
  <key>CFBundleVersion</key>              <string>1</string>
  <key>CFBundleIconFile</key>             <string>AppIcon</string>
  <key>LSUIElement</key>                  <true/>
  <key>LSMinimumSystemVersion</key>       <string>13.0</string>
  <key>NSHighResolutionCapable</key>      <true/>
</dict>
</plist>
PLIST

swiftc -O -o "$BIN" "$BASE/src/main.swift" \
  -framework Cocoa -framework UserNotifications

# icon, if one was generated
[ -f "$BASE/src/AppIcon.icns" ] && cp "$BASE/src/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"

# ad-hoc sign: UNUserNotificationCenter needs a stable signed identity
codesign --force --deep --sign - "$APP"

# make LaunchServices aware, so a click can relaunch the app
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
  -f "$APP"

echo "built: $APP"
