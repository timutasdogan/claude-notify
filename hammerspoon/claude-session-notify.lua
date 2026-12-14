-- Claude Code session notifications, click-to-jump backend.
--
-- Loaded from ~/.hammerspoon/init.lua. Hammerspoon is here for one reason:
-- it is notarized and therefore actually gets notification authorization on
-- macOS 26, which a locally built app does not. Everything else (the summary,
-- the origin detection, the window focusing) lives in
-- ~/.claude/automations/session-notify/ and is called from here.
--
-- notify.py fires:
--   open -g "hammerspoon://ccnotify?title=..&subtitle=..&message=..&kind=..&tty=..&cwd=.."
--
-- Event name is lowercase on purpose: mixed-case hs.urlevent names do not
-- match on macOS 26 (Hammerspoon issue #3837).

local M = {}

local BASE = os.getenv("HOME") .. "/.claude/automations/session-notify"
local FOCUS = BASE .. "/focus.py"
local LOG = BASE .. "/hammerspoon.log"

-- Own log file. The Hammerspoon console is not readable from a shell, and
-- `open hammerspoon://…` returns 0 whether or not anything was delivered, so
-- without this there is no way to tell a working install from a silent one.
local function say(msg)
  local f = io.open(LOG, "a")
  if f then
    f:write(os.date("%Y-%m-%d %H:%M:%S ") .. msg .. "\n")
    f:close()
  end
end

-- one live notification per session, so a long session does not stack up
local live = {}

local function focus(kind, tty, cwd)
  local cmd = string.format(
    "/usr/bin/python3 %q %q %q %q",
    FOCUS, kind or "", tty or "", cwd or ""
  )
  hs.execute(cmd)
end

hs.urlevent.bind("ccnotify", function(_, params)
  local group = params.group or "claude-code"
  local kind = params.kind or ""
  local tty = params.tty or ""
  local cwd = params.cwd or ""

  -- replace the previous banner for this session
  local prev = live[group]
  if prev then
    pcall(function() prev:withdraw() end)
  end

  local n = hs.notify.new(function(notification)
    say("click -> focus " .. kind .. " " .. tty .. " " .. cwd)
    focus(kind, tty, cwd)
    live[group] = nil
  end, {
    title = params.title or "Claude Code",
    subTitle = params.subtitle or "",
    informativeText = params.message or "",
    soundName = (params.sound ~= "" and params.sound) or nil,
    withdrawAfter = 0,          -- stays in Notification Center until dismissed
    hasActionButton = true,
    actionButtonTitle = "Jump",
    alwaysPresent = true,       -- show even when Hammerspoon is frontmost
  })

  live[group] = n
  n:send()
  say(string.format("sent [%s] %s | %s", group, params.title or "", params.message or ""))
end)

say("loaded, hammerspoon " .. (hs.processInfo.version or "?"))

return M
