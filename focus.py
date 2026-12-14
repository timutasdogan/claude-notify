#!/usr/bin/env python3
"""
Session Notify - click handler.

Run by terminal-notifier when you click a notification:

    focus.py <kind> <tty> <cwd>

kind : terminal | iterm | ghostty | wezterm | warp | cursor | vscode | unknown
tty  : /dev/ttysNNN of the Claude session (may be empty)
cwd  : the session's working directory

Terminal and iTerm get tab-level precision (matched on tty), so the exact tab
comes forward even with a dozen sessions open. Cursor and VS Code get the
window holding that workspace folder.
"""

import os
import subprocess
import sys

BUNDLES = {
    "terminal": "com.apple.Terminal",
    "iterm": "com.googlecode.iterm2",
    "ghostty": "com.mitchellh.ghostty",
    "wezterm": "com.github.wez.wezterm",
    "warp": "dev.warp.Warp-Stable",
    "cursor": "com.todesktop.230313mzl4w4u92",
    "vscode": "com.microsoft.VSCode",
}

APP_NAMES = {
    "cursor": "Cursor",
    "vscode": "Visual Studio Code",
}


def osa(script):
    try:
        r = subprocess.run(["/usr/bin/osascript", "-e", script],
                           capture_output=True, text=True, timeout=15)
        return r.returncode == 0, (r.stdout or "").strip()
    except Exception:
        return False, ""


def focus_terminal(tty):
    if not tty:
        return False
    ok, out = osa('''
tell application "Terminal"
  activate
  repeat with w in windows
    repeat with t in tabs of w
      try
        if tty of t is "%s" then
          set frontmost of w to true
          set selected of t to true
          return "hit"
        end if
      end try
    end repeat
  end repeat
end tell
return "miss"
''' % tty)
    return ok and out == "hit"


def focus_iterm(tty):
    if not tty:
        return False
    ok, out = osa('''
tell application "iTerm"
  activate
  repeat with w in windows
    repeat with t in tabs of w
      repeat with s in sessions of t
        try
          if tty of s is "%s" then
            select w
            select t
            select s
            return "hit"
          end if
        end try
      end repeat
    end repeat
  end repeat
end tell
return "miss"
''' % tty)
    return ok and out == "hit"


def focus_editor(kind, cwd):
    """Cursor / VS Code: focus (or reopen) the window for this workspace."""
    name = APP_NAMES.get(kind, "Cursor")
    if cwd and os.path.isdir(cwd):
        try:
            subprocess.run(["/usr/bin/open", "-a", name, cwd],
                           capture_output=True, timeout=15)
            return True
        except Exception:
            pass
    return activate_app(kind)


def activate_app(kind):
    bid = BUNDLES.get(kind)
    if not bid:
        return False
    try:
        subprocess.run(["/usr/bin/open", "-b", bid], capture_output=True, timeout=10)
        return True
    except Exception:
        return False


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else "unknown"
    tty = sys.argv[2] if len(sys.argv) > 2 else ""
    cwd = sys.argv[3] if len(sys.argv) > 3 else ""

    if kind in ("cursor", "vscode"):
        focus_editor(kind, cwd)
        return

    if kind == "terminal" and focus_terminal(tty):
        return
    if kind == "iterm" and focus_iterm(tty):
        return

    # Ghostty / WezTerm / Warp / unknown: no scriptable tab addressing,
    # so bring the app forward and let you pick the tab.
    if not activate_app(kind):
        # last resort: try Terminal by tty, then just open Terminal
        if not focus_terminal(tty):
            activate_app("terminal")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
