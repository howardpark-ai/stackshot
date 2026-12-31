#!/usr/bin/env bash
# tools/deploy_by_hand.sh <ssh host> <40-hex commit>: deploy one commit on the server box, by hand.
#
# Refused unless the `tests` run for the commit's push to main is green, as GitHub's API says without a sign-in (curl; no
# answer, a rate limit included, is a refusal). Then, on the host, under the deploy lock: refuse while deploy.paused stands;
# fetch; refuse a commit that is not on origin/main; ask the extra boards (tools/board_health.py); DEPLOY_TO=<commit>
# ./deploy.sh, told which of them were down already; GET /healthz on the server's socket or port. When either fails and HEAD
# moved, deploy.sh's rollback to the commit it was on, and the deploy lane is paused as release.sh pauses it
# (`release.sh deploy --resume` lifts it). A deploy with every board answering becomes release.sh's last-good record.
# One line says the result and the live commit; it is also added to <releases state>/deploy-by-hand.log, and deploy.sh's
# output goes to deploy-by-hand.out beside it, so a lost connection stops nothing. Exit 0 only when the commit deployed.
#
# The server's checkout is ~/stackshot; DEPLOY_BY_HAND_CHECKOUT names another (a path, from the server's home when relative).
set -euo pipefail

[ $# = 2 ] || { echo "usage: tools/deploy_by_hand.sh <ssh host> <40-hex commit>" >&2; exit 2; }
host=$1 sha=$2 checkout=${DEPLOY_BY_HAND_CHECKOUT:-stackshot}
refuse() { echo "deploy by hand refused: $*" >&2; exit 1; }
[[ $host =~ ^[A-Za-z0-9_][A-Za-z0-9_.@-]*$ ]] || refuse "'$host' is not a host name"
[[ $sha =~ ^[0-9a-f]{40}$ ]] || refuse "'$sha' is not a full 40-hex commit"
[[ $checkout =~ ^[A-Za-z0-9_./][A-Za-z0-9_./-]*$ ]] || refuse "DEPLOY_BY_HAND_CHECKOUT '$checkout' is not a plain path"

url="https://api.github.com/repos/howardpark-ai/stackshot/actions/workflows/tests.yml/runs?branch=main&event=push&head_sha=$sha&per_page=1"
answer="$(curl -sS --max-time 30 -w '\n%{http_code}' "$url")" || refuse "could not check CI: GitHub was not reached"
code=${answer##*$'\n'}
[ "$code" = 200 ] || refuse "could not check CI: GitHub answered $code (403 and 429 are its rate limit for calls without a sign-in)"
ci="$(python3 -I -c '
import json, sys
runs = json.loads(sys.argv[1])["workflow_runs"]
if runs:
    assert runs[0]["head_sha"] == sys.argv[2]
    print(runs[0]["status"], runs[0]["conclusion"])
' "${answer%$'\n'*}" "$sha" 2>/dev/null)" || refuse "could not check CI: GitHub's answer cannot be read"
case "$ci" in
    "completed success") ;;
    "") refuse "could not check CI: no run of the tests workflow on main for $sha" ;;
    *) refuse "CI on main is not green for $sha ($ci)" ;;
esac

# The braces make the host read the whole script before it runs any of it: a connection lost while it is sent runs nothing.
# From the lock on, nothing is written to the connection until the last line.
rc=0
ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 "$host" bash -s -- "$sha" "$checkout" <<'REMOTE' || rc=$?
{
set -u
trap '' HUP
sha=$1
refuse() { echo "deploy by hand refused: $*" >&2; exit 1; }
cd -- "$2" || refuse "no checkout at $2"
unset DEPLOY_ROLLBACK DEPLOY_ROLLED_BACK_FROM DEPLOY_BOARDS_DOWN_BEFORE
state="$(python3 stackshot/core/config.py state releases)" && [ -n "$state" ] || refuse "the state folder cannot be read from the config"
mkdir -p "$state" || refuse "cannot make $state"
lock="${DEPLOY_LOCK_FILE:-$state/deploy.lock}"
exec 9>>"$lock" || refuse "cannot open the deploy lock $lock"
flock -n 9 || refuse "another deploy holds the deploy lock ($lock)"
paused="$state/deploy.paused"
[ ! -f "$paused" ] || refuse "deploys are paused here ($(head -n 1 "$paused")); once that is dealt with: release.sh deploy --resume"
git fetch --quiet origin main 9>&- || refuse "cannot fetch main from origin"
git cat-file -e "$sha^{commit}" 2>/dev/null || refuse "$sha is not a commit of this checkout, even after the fetch"
git merge-base --is-ancestor "$sha" refs/remotes/origin/main || refuse "$sha is not on origin/main"
old="$(git rev-parse --verify HEAD)" || refuse "HEAD cannot be read"
port="$(python3 stackshot/core/config.py get server.port)" && [[ $port =~ ^[0-9]+$ ]] || refuse "the server's port cannot be read from the config"
sock="$(python3 stackshot/core/config.py get server.socket)" || refuse "the server's socket cannot be read from the config"
sock="${sock/#\~/$HOME}"
healthy() {
    local i
    for ((i = 0; i < ${DEPLOY_BY_HAND_HEALTH_TRIES:-30}; i++)); do
        curl -sf -m 3 ${sock:+--unix-socket "$sock"} "http://127.0.0.1:$port/healthz" >/dev/null && return 0
        sleep 1
    done
    return 1
}
# the extra boards, as release.sh asks them: 0 all answer, 1 with a FAIL line for each that does not, anything else is not known
boards() {
    [ -f tools/board_health.py ] || return 0
    local out rc=0
    out="$(python3 -I tools/board_health.py --retry-seconds "${DEPLOY_BY_HAND_BOARD_WAIT:-$1}" 2>&1 9>&-)" || rc=$?
    echo "$out"
    down="$(sed -nE 's/^FAIL (stackshot-board-[A-Za-z0-9_.@-]+\.service)(:.*)?$/\1/p' <<<"$out" | paste -sd' ' -)"
    [ "$rc" != 1 ] || [ -n "$down" ] || rc=2
    return "$rc"
}
# release.sh's record_good: the newest commit that deployed well, never moved back, an unreadable record left alone
record_good() {
    (
        flock -w 30 8 || exit 1
        cur="$(cat "$state/last-good" 2>/dev/null)"
        if [ -n "$cur" ]; then
            [[ $cur =~ ^[0-9a-f]{7,64}$ ]] && git cat-file -e "$cur^{commit}" 2>/dev/null || exit 1
            ! git merge-base --is-ancestor "$sha" "$cur" || exit 0
        fi
        printf '%s\n' "$sha" >"$state/last-good.$$" && mv -f "$state/last-good.$$" "$state/last-good"
    ) 8>>"$state/last-good.lock"
}

exec 3>&1 >"$state/deploy-by-hand.out" 2>&1
ok=0
down=""; rc=0; boards 15 || rc=$?
[ "$rc" = 0 ] || [ "$rc" = 1 ] || down=unknown
before=$down
rc=0; DEPLOY_TO="$sha" DEPLOY_BOARDS_DOWN_BEFORE="$before" ./deploy.sh </dev/null 9>&- || rc=$?
if [ "$rc" = 0 ] && healthy; then
    result="deployed"; ok=1
    if [ -n "$before" ] || ! boards 90; then result="deployed, last-good not recorded (not every board passed its check)"
    elif ! record_good; then result="deployed, last-good not recorded (the record cannot be read or written)"
    fi
else
    if [ "$rc" = 0 ]; then result="failed (/healthz did not answer)"; else result="failed (deploy.sh exit $rc)"; fi
    if ! now="$(git rev-parse --verify HEAD)"; then result="$result, HEAD cannot be read, not rolled back"
    elif [ "$now" = "$old" ]; then result="$result, checkout not moved"
    elif DEPLOY_ROLLBACK=1 DEPLOY_TO="$old" DEPLOY_BOARDS_DOWN_BEFORE=unknown DEPLOY_LOCK_FILE="$lock" ./deploy.sh </dev/null 9>&- \
        && healthy && [ "$(git rev-parse --verify HEAD)" = "$old" ]; then result="$result, rolled back"
    else result="$result, rollback failed"
    fi
    if [ "${now:-}" != "$old" ] && [ ! -f "$paused" ]; then
        echo "deploy by hand of ${sha:0:7} failed after it moved the checkout, $(date -u +%FT%TZ)" >"$paused" && result="$result, deploys paused"
    fi
fi
live="$(git rev-parse --verify HEAD)" || live=unknown
line="$(date -u +%FT%TZ) deploy-by-hand $sha: $result; live $live"
echo "$line" >>"$state/deploy-by-hand.log"
[ "$ok" = 1 ] || { echo "--- the end of $state/deploy-by-hand.out on the server:"; tail -n 20 "$state/deploy-by-hand.out"; } >&3
echo "$line" >&3
exit $((1 - ok))
}
REMOTE
[ "$rc" != 255 ] || echo "deploy by hand: ssh did not connect, or the connection was lost; a deploy that had started goes on there: read deploy-by-hand.log in the server's releases state folder" >&2
[ "$rc" = 0 ] || exit 1
