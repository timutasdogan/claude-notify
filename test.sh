#!/bin/bash
# Fire a fake "session finished" notification through the real pipeline,
# pointed at this exact terminal tab. Click it - it should come back here.
BASE="$HOME/.claude/automations/session-notify"

/usr/bin/python3 - "$@" <<'PY' > /tmp/cc-notify-test.json
import json, os, subprocess, sys
tty = subprocess.run(["/bin/ps","-o","tty=","-p",str(os.getppid())],
                     capture_output=True, text=True).stdout.strip()
json.dump({
    "hook_event_name": "Stop",
    "session_id": "manual-test",
    "cwd": os.getcwd(),
    "last_assistant_message": (sys.argv[1] if len(sys.argv) > 1 else
        "This is a test notification. Click it and you should land back in the "
        "terminal tab you fired it from."),
}, open("/tmp/cc-notify-test.json", "w"))
PY

/usr/bin/python3 "$BASE/notify.py" < /tmp/cc-notify-test.json
sleep 1
echo "sent. last log line:"
tail -1 "$BASE/notify.log" 2>/dev/null || echo "(logging is off - set \"log\": true in config.json)"
