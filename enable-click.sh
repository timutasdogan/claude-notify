#!/bin/bash
# Turn on click-to-jump for Claude Code session notifications.
#
# Why this exists: macOS 26 will not grant notification authorization to a
# locally built app, so the click action needs a notarized sender. Hammerspoon
# is that sender. It does nothing else here - the summary, origin detection and
# window focusing all stay in this folder.
#
# Safe to re-run.
set -euo pipefail

BASE="$HOME/.claude/automations/session-notify"
HS_DIR="$HOME/.hammerspoon"
LINE='require("claude-session-notify")'

if [ ! -d /Applications/Hammerspoon.app ]; then
  echo "installing Hammerspoon…"
  brew install --cask hammerspoon
fi

mkdir -p "$HS_DIR"
cp "$BASE/hammerspoon/claude-session-notify.lua" "$HS_DIR/claude-session-notify.lua"

touch "$HS_DIR/init.lua"
if ! grep -qF "$LINE" "$HS_DIR/init.lua"; then
  printf '\n-- Claude Code session notifications (click to jump back)\n%s\n' "$LINE" \
    >> "$HS_DIR/init.lua"
  echo "wired into $HS_DIR/init.lua"
else
  echo "already wired into $HS_DIR/init.lua"
fi

open -g -a Hammerspoon || true
sleep 2
# reload config if Hammerspoon was already running
open -g "hammerspoon://" 2>/dev/null || true

cat <<'NEXT'

Hammerspoon is installed and wired. Two one-time approvals it will ask for:

  1. Notifications  -> System Settings > Notifications > Hammerspoon > Allow
  2. Accessibility  -> System Settings > Privacy & Security > Accessibility

Then reload its config from the menu bar hammer icon > Reload Config,
and test with:

  ~/.claude/automations/session-notify/test.sh

NEXT
