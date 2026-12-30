#!/usr/bin/bash
# The runner's job-started hook, in a CI runner guest: it lets a job start only for a listed repository's own code.
# It returns success only on its last line. Every other way out never returns: a hook that fails would fail the job, but the runner
# would still run its always() and failure() steps. It holds instead, and root, seeing <marks>/refused, powers the guest off.
# Arguments, for tests only: the list file and the mark folder.
allowed=
list=${1:-/opt/ci-vm/repositories}
marks=${2:-/run/ci-vm}

hold() {
    if [ -z "$allowed" ]; then
        set +e
        { : > "$marks/refused"; } 2>/dev/null
        while :; do /usr/bin/sleep 60; done
    fi
}
trap '' HUP INT QUIT PIPE TERM      # a cancelled job does not get past this either
trap hold EXIT
set -eu
: > "$marks/started"

refuse() {
    echo "refused: $1"
    exit 1
}

repository=${GITHUB_REPOSITORY:-}
[ -n "$repository" ] || refuse "no repository is named"
[[ $repository != *[[:space:]]* ]] || refuse "the repository name is not one"
repository=${repository,,}
/usr/bin/grep -qixF -- "$repository" "$list" || refuse "the repository is not listed"

event=${GITHUB_EVENT_NAME:-}
[ -n "$event" ] || refuse "no event is named"
rules='
def own(x): (x | type) == "string" and (x | ascii_downcase) == $repository;
if type != "object" then "the event is not an object"
elif (($event | startswith("pull_request")) or has("pull_request")) and (own(try .pull_request.head.repo.full_name catch null) | not)
then "the pull request is from another repository"
elif $event == "workflow_run" and (own(try .workflow_run.head_repository.full_name catch null) | not)
then "the run that started this one is from another repository"
elif $event == "issue_comment" and ((.issue | type) != "object" or (.issue | has("pull_request")))
then "a comment on a pull request"
else "ok" end
'
answer=$(/usr/bin/jq -r --arg event "$event" --arg repository "$repository" "$rules" "${GITHUB_EVENT_PATH:-}") || refuse "the event cannot be read"
[ "$answer" = ok ] || refuse "${answer:-the event is empty}"
allowed=yes
