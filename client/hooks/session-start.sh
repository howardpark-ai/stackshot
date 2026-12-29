#!/usr/bin/env bash
# session-start.sh — the SessionStart hook: put the board's brief in front of the session, then show a page's keeper the Current
# state of its pages (pages.py keeper), both as plain text on stdout. Wired by `bin/stackshot client install`.
# The brief comes from the server through the client API with this machine's token (client.py get brief); on the server box,
# when the server cannot be reached, publish.py renders it from the store itself (never where [server] box = false: a machine
# that says it is not the server box has no store of its own to trust). Silent where neither works.
# Always exits 0: a hook that ends on a false test shows as "SessionStart hook error".
HOOKS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHECKOUT="$(cd "$HOOKS/../.." && pwd)"
. "$HOOKS/_python.sh"
[ -n "$PY" ] || exit 0
PAYLOAD="$(cat)"
# SessionStart also fires when a subagent's conversation is compacted; only then does its input carry agent_id. What is
# printed here is for the session itself, so a subagent gets nothing.
printf '%s' "$PAYLOAD" | $PY -c 'import json, sys
sys.exit(0 if json.load(sys.stdin).get("agent_id") else 1)' 2>/dev/null && exit 0
# After a compaction of salamander's chat session the brief loads on use: `pages.py brief-on-use` exits 0 with the line that
# stands for it. On any other exit the brief is printed.
if line="$(printf '%s' "$PAYLOAD" | $PY "$CHECKOUT/stackshot/projects/pages.py" brief-on-use 2>/dev/null)"; then
    printf '%s\n' "$line"
elif brief="$($PY "$CHECKOUT/stackshot/fleet/client.py" get brief 2>/dev/null)"; then      # on a failure client.py prints its error on stdout: never shown
    printf '%s\n' "$brief"
else
    store="$($PY "$CHECKOUT/stackshot/core/config.py" path paths.store 2>/dev/null)"
    box="$($PY "$CHECKOUT/stackshot/core/config.py" server-box 2>/dev/null)"     # normalized: true, false, or empty (unset or not a boolean)
    [ "$box" != "false" ] && [ -n "$store" ] && [ -d "$store" ] && $PY "$CHECKOUT/stackshot/web/publish.py" brief 2>/dev/null
fi
# pages.py keeper answers with a hookSpecificOutput JSON envelope; one hook's stdout is either JSON or plain text, so the
# envelope is unwrapped and its context printed as text after the brief (a setup can run the two as separate hooks).
printf '%s' "$PAYLOAD" | $PY "$CHECKOUT/stackshot/projects/pages.py" keeper 2>/dev/null | $PY -c '
import json, sys
raw = sys.stdin.read()
try: print(json.loads(raw)["hookSpecificOutput"]["additionalContext"])
except Exception: sys.stdout.write(raw)
' 2>/dev/null || true
exit 0
