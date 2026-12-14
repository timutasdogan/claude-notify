# Claude Notify

macOS banners for Claude Code.

Every finished Claude Code turn posts a macOS notification that says **where it
came from**, **what happened**, and (once click-to-jump is enabled) **takes you
back there when you click it**.

```
┌──────────────────────────────────────────────┐
│ ✓ my-project                                 │
│ Terminal · ttys016                           │
│ Rewrote the outreach cadence to nudge once,  │
│ not twice. 4 files touched.                  │
└──────────────────────────────────────────────┘
```

- **Title** is the project (the basename of the session's cwd).
- **Subtitle** is the origin: `Terminal · ttys016`, `Cursor · ttys041`, `iTerm · …`.
- **Body** is a one-line summary.
- **Click** focuses that exact Terminal tab (matched on tty) or that Cursor
  window (matched on workspace folder).

## Cost: about 60ms

No LLM call and no transcript read. Claude Code hands the Stop hook
`last_assistant_message` directly, so the summary is a regex pass over text
that is already in memory. The script also forks immediately, so the hook
returns before any of the notification work happens.

## Files

| File | Job |
|---|---|
| `notify.py` | the hook entry point: reads the payload, detects origin, builds the summary, picks a backend |
| `focus.py` | the click handler: brings the right tab or window forward |
| `config.json` | knobs |
| `hammerspoon/claude-session-notify.lua` | the click-capable notification backend |
| `enable-click.sh` | installs and wires Hammerspoon |
| `test.sh` | fires a fake finished-turn notification at your current tab |
| `src/main.swift`, `build.sh` | a self-contained notifier app. Built, signed, and currently **unusable** (see below). Kept because it works the moment Apple reopens that door, and the backend chain picks it up automatically if it does. |
| `notify.log` | one line per notification: which backend, which project, which tab, what summary |
| `hammerspoon.log` | the other half: what Hammerspoon actually sent and what you clicked |

Two logs on purpose. `open hammerspoon://…` returns 0 whether or not anything
was delivered, so `notify.log` alone cannot tell a working install from a
silent one. `hammerspoon.log` is the receipt:

```
21:08:31 loaded, hammerspoon 1.1.1
21:08:44 sent [cc-manual-test] ✓ my-project | Click me…
21:08:47 click -> focus terminal /dev/ttys016 /Users/you/Projects/my-project
```

## Install

```bash
git clone https://github.com/timutasdogan/claude-notify.git ~/.claude/automations/session-notify
bash ~/.claude/automations/session-notify/enable-click.sh
```

The scripts expect this path.

## Wiring

Two hooks in `~/.claude/settings.json`, both pointing at the same script:

```json
"Stop":         [{ "matcher": "", "hooks": [{ "type": "command",
  "command": "/usr/bin/python3 ~/.claude/automations/session-notify/notify.py 2>/dev/null; exit 0" }]}],
"Notification": [{ "matcher": "", "hooks": [{ "type": "command",
  "command": "/usr/bin/python3 ~/.claude/automations/session-notify/notify.py 2>/dev/null; exit 0" }]}]
```

`Stop` is the finished-turn banner. `Notification` is the "Claude needs you"
banner, which now also carries the project name and jumps to the right tab
instead of saying `Input Required! 🔔` with no context.

## Why the click action needs Hammerspoon

macOS 26 will not grant notification authorization to a locally built app.
Verified on 26.2, not inferred:

- A **brand-new bundle identifier** reports `authorizationStatus = denied`
  *before it has ever prompted*. Expected value for an unknown app is
  `notDetermined`.
- `requestAuthorization` returns `UNErrorDomain Code=1 "Notifications are not
  allowed for this application"` immediately, with no prompt shown.
- Unchanged across: ad-hoc signing vs. signing with an Apple Development
  certificate; `~/.claude/…` vs. `~/Applications/`; `LSUIElement` accessory app
  vs. regular foreground app with `NSApp.activate`; direct exec vs. launch via
  `open`; before and after `lsregister -f` and a `usernotificationsd` restart.
- No configuration profiles and no Screen Time restrictions on this machine.

So the sender has to be an app that is **already notarized and already
authorized**. Hammerspoon is that, it is free, and `hs.notify` supports real
click callbacks. It does nothing else here: the summary, the origin detection
and the window focusing all stay in this folder, and the Lua file just shells
back out to `focus.py`.

`terminal-notifier` is not an option either. It is a 2017 binary built on
`NSUserNotification`, which Apple deprecated in 10.14. On macOS 26 it exits 0
and silently delivers nothing, and never registers in `com.apple.ncprefs`.

### Backend order

`config.json` → `"backends"`, tried in order, first success wins:

| Backend | Click works | Status |
|---|---|---|
| `hammerspoon` | yes | **installed and in use** |
| `own_app` | yes | built, blocked by the OS above |
| `osascript` | **no** | always works, delivered by Script Editor |

If Hammerspoon is ever removed the chain falls straight through to `osascript`:
you keep the project name, the origin and the summary, and lose only the click.

## Re-enabling on another machine

```bash
bash ~/.claude/automations/session-notify/enable-click.sh   # installs + wires Hammerspoon
bash ~/.claude/automations/session-notify/test.sh           # then click the banner
```

Hammerspoon asks once for Notifications and once for Accessibility. Verify with
`tail ~/.claude/automations/session-notify/hammerspoon.log` — a `sent` line
means delivery worked, a `click ->` line means the jump worked.

Its config lives in `~/.hammerspoon/init.lua`, which loads
`claude-session-notify.lua` and `hs.ipc` (the latter is what makes
`hs -c 'return "ipc works"'` answer from a shell; give it a few seconds after a
restart or it blocks).

## Knobs — `config.json`

| Key | Default | What |
|---|---|---|
| `enabled` | `true` | master switch |
| `sound` | `"Pop"` | any name in `/System/Library/Sounds`, or `""` for silent |
| `sound_input_required` | `"Funk"` | different sound for "Claude needs you" |
| `summary_max_chars` | `110` | body length before it truncates on a word boundary |
| `skip_when_focused` | `true` | stay quiet when that exact tab is already on screen. Tab-precise for Terminal and iTerm, so a finished session in tab B still notifies while you are reading tab A |
| `title_prefix` | `"✓ "` | |
| `backends` | `["hammerspoon","own_app","osascript"]` | |
| `drop_line_prefixes` | `[]` | lines thrown away before summarising |
| `strip_leading` | `""` | strips a leading token from every reply (regex, empty by default) |
| `log` | `false` | one line per notification into `notify.log` |

## Terminal support

| App | Click lands on |
|---|---|
| Terminal.app | the exact tab, matched on tty |
| iTerm2 | the exact split pane, matched on tty |
| Cursor / VS Code | the window holding that workspace folder |
| Ghostty, WezTerm, Warp | the app comes forward; no scriptable tab addressing |

## Uninstall

Point both hooks in `~/.claude/settings.json` back at whatever you want, or set
`"enabled": false` in `config.json` to keep the wiring but go quiet. Hammerspoon
uninstalls with `brew uninstall --cask hammerspoon`; remove the
`require("claude-session-notify")` line from `~/.hammerspoon/init.lua` first.

## License

MIT, see `LICENSE`.
