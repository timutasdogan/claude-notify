#!/usr/bin/env python3
"""
Session Notify - macOS notification when a Claude Code turn finishes.

Fired by the Stop and Notification hooks in ~/.claude/settings.json.

What it does:
  1. Reads the hook JSON from stdin (session_id, cwd, last_assistant_message).
  2. Forks immediately so the hook returns in ~40ms and never blocks the turn.
  3. Works out WHERE the session lives (Terminal tab by tty, or Cursor/VS Code
     window by workspace folder).
  4. Posts a notification: project name in the title, origin in the subtitle,
     a one-line summary in the body.
  5. Clicking the notification runs focus.py, which brings that exact terminal
     tab or editor window to the front.

No LLM call, no network, stdlib only.
"""

import json
import os
import re
import subprocess
import sys

HOME = os.path.expanduser("~")
BASE = os.path.join(HOME, ".claude", "automations", "session-notify")
CONFIG_PATH = os.path.join(BASE, "config.json")
FOCUS_PY = os.path.join(BASE, "focus.py")
LOG_PATH = os.path.join(BASE, "notify.log")

DEFAULTS = {
    "enabled": True,
    "sound": "Pop",
    "sound_input_required": "Funk",
    "summary_max_chars": 110,
    "skip_when_focused": True,
    "title_prefix": "✓ ",
    "log": False,
    # lines that are chrome, not content: dropped before the summary is built
    "drop_line_prefixes": [],
    # a leading voice-register token on every reply
    "strip_leading": "",
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH) as fh:
            cfg.update(json.load(fh))
    except Exception:
        pass
    return cfg


def log(cfg, msg):
    if not cfg.get("log"):
        return
    try:
        # keep the tail, drop the rest - this runs on every turn forever
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 200_000:
            with open(LOG_PATH) as fh:
                keep = fh.readlines()[-500:]
            with open(LOG_PATH, "w") as fh:
                fh.writelines(keep)
        with open(LOG_PATH, "a") as fh:
            fh.write(msg.rstrip() + "\n")
    except Exception:
        pass


# --------------------------------------------------------------------------
# where did this session come from
# --------------------------------------------------------------------------

def proc_row(pid):
    """(ppid, tty, comm) for a pid, or None."""
    try:
        out = subprocess.run(
            ["/bin/ps", "-o", "ppid=,tty=,comm=", "-p", str(pid)],
            capture_output=True, text=True, timeout=2,
        ).stdout.strip()
        if not out:
            return None
        parts = out.split(None, 2)
        if len(parts) < 3:
            return None
        return int(parts[0]), parts[1], parts[2]
    except Exception:
        return None


def session_tty():
    """Walk up the process tree until we hit a real tty (ttysNNN)."""
    pid = os.getppid()
    for _ in range(12):
        row = proc_row(pid)
        if not row:
            break
        ppid, tty, _comm = row
        if tty and tty not in ("??", "-"):
            return "/dev/" + tty if not tty.startswith("/dev/") else tty
        if ppid <= 1:
            break
        pid = ppid
    return None


def detect_origin():
    """
    Returns (kind, label) where kind is one of:
    terminal | iterm | ghostty | wezterm | kitty | cursor | vscode | unknown
    """
    tp = os.environ.get("TERM_PROGRAM", "")
    table = {
        "Apple_Terminal": ("terminal", "Terminal"),
        "iTerm.app": ("iterm", "iTerm"),
        "ghostty": ("ghostty", "Ghostty"),
        "WezTerm": ("wezterm", "WezTerm"),
        "Warp": ("warp", "Warp"),
    }
    if tp in table:
        return table[tp]

    if tp == "vscode" or os.environ.get("VSCODE_PID"):
        blob = " ".join(os.environ.values())
        if "Cursor.app" in blob or os.environ.get("CURSOR_TRACE_ID"):
            return ("cursor", "Cursor")
        if "Visual Studio Code.app" in blob or "Code.app" in blob:
            return ("vscode", "VS Code")
        return ("cursor", "Cursor")  # Cursor is the one installed here

    # fallback: sniff the ancestor chain
    pid = os.getppid()
    for _ in range(12):
        row = proc_row(pid)
        if not row:
            break
        ppid, _tty, comm = row
        low = comm.lower()
        if "cursor" in low:
            return ("cursor", "Cursor")
        if "code helper" in low or "electron" in low:
            return ("vscode", "VS Code")
        if "iterm" in low:
            return ("iterm", "iTerm")
        if low.endswith("terminal"):
            return ("terminal", "Terminal")
        if ppid <= 1:
            break
        pid = ppid
    return ("unknown", "Terminal")


# --------------------------------------------------------------------------
# is this exact tab already in front? then stay quiet
# --------------------------------------------------------------------------

def frontmost_bundle_id():
    try:
        out = subprocess.run(
            ["/usr/bin/lsappinfo", "front"],
            capture_output=True, text=True, timeout=2,
        ).stdout.strip()
        if not out:
            return None
        info = subprocess.run(
            ["/usr/bin/lsappinfo", "info", "-only", "bundleid", out],
            capture_output=True, text=True, timeout=2,
        ).stdout
        m = re.search(r'"CFBundleIdentifier"\s*=\s*"([^"]+)"', info)
        return m.group(1) if m else None
    except Exception:
        return None


BUNDLES = {
    "terminal": "com.apple.Terminal",
    "iterm": "com.googlecode.iterm2",
    "ghostty": "com.mitchellh.ghostty",
    "wezterm": "com.github.wez.wezterm",
    "warp": "dev.warp.Warp-Stable",
    "cursor": "com.todesktop.230313mzl4w4u92",
    "vscode": "com.microsoft.VSCode",
}


def already_focused(kind, tty):
    """
    True only when the *exact* session is on screen.
    For Terminal/iTerm that means tab-level precision, so a finished session in
    tab B still notifies while you are looking at tab A.
    """
    front = frontmost_bundle_id()
    if not front or front != BUNDLES.get(kind):
        return False

    if kind == "terminal" and tty:
        script = (
            'tell application "Terminal"\n'
            '  try\n'
            '    return tty of (selected tab of front window)\n'
            '  on error\n'
            '    return ""\n'
            '  end try\n'
            'end tell'
        )
    elif kind == "iterm" and tty:
        script = (
            'tell application "iTerm"\n'
            '  try\n'
            '    return tty of current session of current window\n'
            '  on error\n'
            '    return ""\n'
            '  end try\n'
            'end tell'
        )
    else:
        # Cursor / VS Code / unknown: app-level is the best we can cheaply do
        return True

    try:
        out = subprocess.run(
            ["/usr/bin/osascript", "-e", script],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
        return bool(out) and out == tty
    except Exception:
        return False


# --------------------------------------------------------------------------
# the tiny summary
# --------------------------------------------------------------------------

def summarize(text, limit, cfg=None):
    if not text:
        return "done"
    cfg = cfg or DEFAULTS

    # drop fenced code blocks entirely
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)

    strip_leading = cfg.get("strip_leading") or ""
    drop_prefixes = tuple(cfg.get("drop_line_prefixes") or ())

    lines = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if set(s) <= set("-=_—─━ "):   # rules / banners
            continue
        if s.startswith(("|", ">", "!", "<")):
            continue
        if drop_prefixes and s.startswith(drop_prefixes):
            continue
        s = re.sub(r"^#{1,6}\s*", "", s)              # headings
        s = re.sub(r"^[-*+]\s+", "", s)               # bullets
        s = re.sub(r"^\d+[.)]\s+", "", s)             # numbered
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)      # bold
        s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)  # links
        if strip_leading and not lines:
            s = re.sub(strip_leading, "", s, flags=re.I)
        s = s.strip()
        if len(s) < 3:
            continue
        lines.append(s)
        if len(" ".join(lines)) > limit * 2:
            break

    if not lines:
        return "done"

    out = " ".join(lines)
    if len(out) <= limit:
        return out
    cut = out[:limit]
    sp = cut.rfind(" ")
    if sp > limit * 0.5:
        cut = cut[:sp]
    return cut.rstrip(" ,;:.") + "…"


# --------------------------------------------------------------------------
# post it
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# delivery backends, best first
#
# macOS 26 will not grant notification authorization to a locally built app -
# a brand new bundle id reports "denied" before it ever prompts, even signed
# with an Apple Development certificate. So the click-to-jump backends have to
# be an already-notarized sender. Order:
#
#   hammerspoon -> notarized, authorized, real click callbacks   [click works]
#   own app     -> ClaudeNotify.app, if it ever gets authorized  [click works]
#   osascript   -> delivered by Script Editor, always available  [no click]
# --------------------------------------------------------------------------

HAMMERSPOON = "/Applications/Hammerspoon.app"
OWN_APP = os.path.join(BASE, "ClaudeNotify.app", "Contents", "MacOS", "ClaudeNotify")


def urlencode(d):
    from urllib.parse import quote
    return "&".join("{}={}".format(k, quote(str(v), safe="")) for k, v in d.items())


def post_hammerspoon(title, subtitle, message, group, sound, focus_args):
    if not os.path.isdir(HAMMERSPOON):
        return False
    url = "hammerspoon://ccnotify?" + urlencode({
        "title": title, "subtitle": subtitle, "message": message,
        "group": group, "sound": sound or "",
        "kind": focus_args[0], "tty": focus_args[1], "cwd": focus_args[2],
    })
    try:
        r = subprocess.run(["/usr/bin/open", "-g", url],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def post_own_app(title, subtitle, message, group, sound, focus_args):
    if not os.path.exists(OWN_APP):
        return False
    try:
        r = subprocess.run([
            OWN_APP,
            "--title", title, "--subtitle", subtitle, "--message", message,
            "--group", group, "--sound", sound or "none",
            "--kind", focus_args[0], "--tty", focus_args[1], "--cwd", focus_args[2],
        ], capture_output=True, timeout=12)
        return r.returncode == 0
    except Exception:
        return False


def post_osascript(title, subtitle, message, sound):
    """Always available - Script Editor is an authorized sender. No click action."""
    body = message
    if subtitle:
        body = subtitle + " — " + message
    script = 'display notification {} with title {}'.format(
        json.dumps(body), json.dumps(title))
    if sound:
        script += ' sound name {}'.format(json.dumps(sound))
    try:
        subprocess.run(["/usr/bin/osascript", "-e", script],
                       capture_output=True, timeout=10)
        return True
    except Exception:
        return False


def post(cfg, title, subtitle, message, group, sound, focus_args):
    order = cfg.get("backends") or ["hammerspoon", "own_app", "osascript"]
    for name in order:
        if name == "hammerspoon" and post_hammerspoon(
                title, subtitle, message, group, sound, focus_args):
            return name
        if name == "own_app" and post_own_app(
                title, subtitle, message, group, sound, focus_args):
            return name
        if name == "osascript" and post_osascript(title, subtitle, message, sound):
            return name
    return None


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}

    cfg = load_config()
    if not cfg.get("enabled", True):
        return

    # Origin has to be read BEFORE the fork: after forking, the parent exits and
    # the child is reparented to launchd, so walking up for the tty finds pid 1.
    kind, label = detect_origin()
    tty = session_tty()

    # fork so the hook returns instantly; everything below is off the clock
    try:
        if os.fork() > 0:
            os._exit(0)
        os.setsid()
    except Exception:
        pass

    event = data.get("hook_event_name", "Stop")
    cwd = data.get("cwd") or os.getcwd()
    session_id = data.get("session_id", "") or "unknown"
    project = os.path.basename(cwd.rstrip("/")) or cwd

    if event == "Notification":
        title = "⚠ " + project
        body = summarize(data.get("message", "Claude needs you"),
                         cfg["summary_max_chars"], cfg)
        sound = cfg.get("sound_input_required") or cfg.get("sound")
    else:
        title = cfg.get("title_prefix", "") + project
        body = summarize(data.get("last_assistant_message", ""),
                         cfg["summary_max_chars"], cfg)
        sound = cfg.get("sound")
        if cfg.get("skip_when_focused", True) and already_focused(kind, tty):
            log(cfg, "skip (focused) {} {}".format(project, tty))
            return

    subtitle = label
    if tty:
        subtitle += " · " + tty.replace("/dev/", "")

    focus_args = [kind, tty or "", cwd]
    used = post(cfg, title, subtitle, body, "cc-" + session_id, sound, focus_args)
    log(cfg, "[{}] {} | {} | {}".format(used, project, subtitle, body))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    finally:
        os._exit(0)
