#!/usr/bin/env bash
# tools/deploy_by_hand.sh <ssh host> <40-hex commit>: deploy one commit on the server box, by hand.
#
# Refused unless the `tests` run for the commit's push to main is green (`gh`, run in this checkout, answers that). Then, on
# the host, under the deploy lock: fetch; refuse a commit that is not on origin/main; DEPLOY_TO=<commit> ./deploy.sh; GET
# /healthz on the server's socket or port. When either fails and HEAD moved, deploy.sh's rollback to the commit it was on.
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

cd "$(dirname "$0")/.."
ci="$(gh run list --workflow tests.yml --branch main --event push --commit "$sha" --limit 1 --json status,conclusion \
    --jq '.[] | "\(.status) \(.conclusion)"')" || refuse "could not check CI: gh failed"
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
unset DEPLOY_ROLLBACK DEPLOY_ROLLED_BACK_FROM
state="$(python3 stackshot/core/config.py state releases)" && [ -n "$state" ] || refuse "the state folder cannot be read from the config"
mkdir -p "$state" || refuse "cannot make $state"
lock="${DEPLOY_LOCK_FILE:-$state/deploy.lock}"
exec 9>>"$lock" || refuse "cannot open the deploy lock $lock"
flock -n 9 || refuse "another deploy holds the deploy lock ($lock)"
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

exec 3>&1 >"$state/deploy-by-hand.out" 2>&1
ok=0
rc=0; DEPLOY_TO="$sha" ./deploy.sh </dev/null 9>&- || rc=$?
if [ "$rc" = 0 ] && healthy; then
    result="deployed"; ok=1
else
    if [ "$rc" = 0 ]; then result="failed (/healthz did not answer)"; else result="failed (deploy.sh exit $rc)"; fi
    if ! now="$(git rev-parse --verify HEAD)"; then result="$result, HEAD cannot be read, not rolled back"
    elif [ "$now" = "$old" ]; then result="$result, checkout not moved"
    elif DEPLOY_ROLLBACK=1 DEPLOY_TO="$old" DEPLOY_BOARDS_DOWN_BEFORE=unknown DEPLOY_LOCK_FILE="$lock" ./deploy.sh </dev/null 9>&- \
        && healthy && [ "$(git rev-parse --verify HEAD)" = "$old" ]; then result="$result, rolled back"
    else result="$result, rollback failed"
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
