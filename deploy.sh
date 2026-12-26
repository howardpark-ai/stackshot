#!/usr/bin/env bash
# deploy.sh — the builder's one command on the server box: bring this checkout to origin/main and restart what the change
# touched. main is production: whatever is merged there is what this runs.
#
#   ./deploy.sh              fetch, fast-forward main, install changed units, restart the affected services, check health
#   ./deploy.sh --dry-run    say what would happen (the commits and the restarts), change nothing
#   DEPLOY_TO=<sha> ...      fast-forward to that commit of origin/main instead of its tip: release.sh pins the deploy to the commit
#                            main's tests passed on, so a merge another release landed meanwhile waits for its own run;
#                            a checkout that already contains the commit (a later release deployed past it) has nothing to do
#   DEPLOY_ROLLBACK=1 DEPLOY_TO=<sha> ...   go BACK to that older commit of origin/main: release.sh's rollback, when main's
#                            tests fail on a commit it deployed at the merge. Only the value 1 counts. Without it a DEPLOY_TO behind
#                            HEAD is "nothing to deploy" and a deploy never moves backward. Refused unless: the deploy lock is held
#                            (<paths.state>/releases/deploy.lock, or DEPLOY_LOCK_FILE; by hand: `flock <that file> env DEPLOY_ROLLBACK=1
#                            DEPLOY_TO=<sha> ./deploy.sh`); no tracked file is changed (staged or not), and no untracked file stands at a
#                            path the commit tracks (a reset would overwrite it; other untracked files, a .claude/ say, are left alone);
#                            HEAD is on origin/main; the commit is older than HEAD; and the commit's own deploy.sh
#                            knows the second step below. Two steps, so that the GOOD tree's deploy logic does the work: this script
#                            resets the checkout to the commit and re-runs the checked-out ./deploy.sh with DEPLOY_ROLLED_BACK_FROM=<the
#                            commit it came from>, which reads the restarts from the files that differ between the two, reinstalls the
#                            units, restarts, and checks health. A rollback does not undo what the rolled-back commits did to data or
#                            state, and does not disable a unit or timer they added (install.sh only ever adds), with one exception: the minute
#                            unit. A commit from before it has a deploy.sh that knows nothing of it and would leave it running against the older code, next to the older server's own runner (two
#                            runners, one lock), so when the unit is installed and the commit has no units/stackshot-minute.service.in, the first step runs `./install.sh minute-off` (stop, disable, remove)
#                            BEFORE the reset and the hand-over; if that cannot stop the unit the rollback stops there with the checkout untouched. What runs the runner after it is the older server: its
#                            own runner, a thread of the server, which comes up with the restart the older deploy.sh makes (the plan and the --dry-run say so in a note, and omit the unit). The unit is gone before the
#                            reset, and the order stays: if the reset or the older deploy.sh then fails, the server may run at "unit" with no runner, and this step prints a WARNING saying what to run (./install.sh units
#                            when the checkout did not move, then restart stackshot.service; otherwise just restart it)
#
# The release version: the fetch also brings the tags (`fetch --tags`: a tag on a commit the checkout already has would not follow a plain fetch), and right
# after the checkout moves, `python3 -m stackshot.version --write` stores `git describe` in stackshot/_version.txt (not tracked) for the restarts to read.
# A checkout with no tag shows "untagged-<sha>"; a failed write is a WARNING line and the deploy goes on.

# What restarts, by the files the fast-forward changed:
#   stackshot.service        any module the server imports (every *.py but the hub's, the clients' and the one-off scripts; the paths are the package's, stackshot/<area>/<module>.py),
#                            its unit, icons/* (their URLs carry a version read at the start, render.py ICON_V), fonts/*
#                            (the code font's, render.py font_href), shared/* (the shared color tool, read at import by ui/colortool.py), or
#                            stackshot/web/tools/text/*.md (the tools' text files, read at import by web/tools/textfile.py), or
#                            stackshot/web/i18n_catalog.json (the pages' copy, read at import by web/i18n_catalog.py), or
#                            stackshot/core/theme.css (the pages' colors, read at import by core/theme.py)
#   stackshot-minute.service whatever restarts stackshot.service for its code or data (it imports the server's modules: the same files, but not the unit files of the server and of its reload watcher),
#                            install.sh, or its unit; and only when that unit is installed, the instance's config still says [runner] process = "unit" (install.sh installs it only then and
#                            removes it at "inline") and the box is not a read-only standby (install.sh removes it there too: units/scope.sh standby()), so at "inline" (set in the config: "unit" is the default) it is never in the plan
#                            nor restarted. A config that cannot be read counts as "unit" (a restart is harmless, a missing runner is not; install.sh decides). A restart is preceded by `systemctl --user reset-failed`: past its start
#                            limit a plain restart is refused, and under set -e that would stop the deploy before the hub, the puller and the health check (reset-failed exits 1 for a unit that is not failed, hence the `|| true`). It restarts right after the server
#                            (it waits for /healthz only at its own start). A rollback reads the same map, with the exception above for a commit from before the unit. A unit this very deploy installs for the first time is started
#                            by the restart but is not in a --dry-run's plan (nothing is installed yet when the plan is made: a first install has no unit file yet, and the plan reads the file)
#                            The setting [runner] process is read once at a start, so a deploy that flips it back to "inline" with the unit installed must restart the server in the same deploy (install.sh removes the
#                            unit, and a server started at "unit" runs no runner of its own): the plan restarts the server even for a docs-only change and prints a note saying why, never leaving the box with no runner.
#                            The unit is Type=simple, so a restart that succeeds and a /healthz that answers say nothing of the runner: after the health check and the republish, for a unit this deploy restarted,
#                            deploy.sh waits up to DEPLOY_MINUTE_WAIT seconds (default 90; 0 looks once) for it to be active AND for a heartbeat (status.json under <paths.state>/minute/, read through
#                            stackshot/core/runner_files.py) that comes from the unit's own process (the unit's MainPID or a process below it) and is newer than the restart; a unit that is failed ends the wait at once.
#                            A runner that does not show is one WARNING line (the unit, its state, what was seen of the heartbeat, and the systemctl and journalctl commands to run) and the deploy still exits 0, like a failed
#                            republish: the server runs the new code and the deploy is done by then, and a nonzero exit would read to release.sh as "merged, not live" and pause its queue for a runner that is only slow to start.
#                            The server's runner watchdog and `stackshot doctor` flag a runner that stays down. At "inline" (no unit restarted) there is no check and no wait.
#   anchor-hub.service       stackshot/anchors/anchor_hub.py, stackshot/anchors/anchorhub/*, anchors.py, project_registry.py, projects.py (apply() reaches it), push.py, fleet.py, liveness.py, routing.py, inbox.py, sessions_registry.py, interp.py, config.py (all under stackshot/), or its unit
#   stackshot-puller.service stackshot/fleet/puller.py, stackshot/fleet/client.py, stackshot/core/config.py, or its unit
#   stackshot-frontdoor.service, stackshot-signin.service (docs/front-door.md): whatever restarts stackshot.service, or the unit's own template; and only a unit its
#                            owner has turned on (installed, and enabled or running: installing one turns nothing on, and a failed unit that is not enabled is off, since `disable --now`
#                            leaves that state behind). Restarted after the server, by name, with `reset-failed` first;
#                            a restart that fails is a WARNING line, and the check below then says what does not answer
#   stackshot-board-<name>.service  every extra board's server (docs/front-door.md, Creating a board), one per board, each its own `stackshot server` from this checkout: whatever restarts stackshot.service, and only
#                            the units systemd lists as active now (`systemctl --user list-units`): a board that is stopped on purpose stays stopped, and a host with no board unit has nothing to do. Restarted after the front
#                            door's units, with `reset-failed` first; a restart that fails is a WARNING line. After the main /healthz, each restarted board's own /healthz (the port of the config its unit names,
#                            else ~/.config/stackshot/boards/<name>/stackshot.toml) is waited for up to DEPLOY_BOARD_WAIT seconds (default 180): one that does not answer, or whose config gives no port, fails the deploy, as the front door's check does
#                            (one named in DEPLOY_BOARDS_DOWN_BEFORE, release.sh's list of boards that did not answer before the deploy, is a WARNING line; the list `unknown`, release.sh could not check them before, makes every one a WARNING line)
#   stackshot-minute-<board>.service  a board's own minute runner, made by `install.sh units` from the board's folder (core/boards.py board_units(); hand-made ones are the same unit): whatever restarts stackshot.service or stackshot-minute.service (it imports the same modules), and only the units systemd lists as
#                            active now. Restarted after the board servers, with `reset-failed` first, and checked for a heartbeat from its own config (its unit's STACKSHOT_CONFIG, else its board's) once the boards answer /healthz;
#                            a restart that fails or a runner that shows no heartbeat is a WARNING line, never a failed deploy
#   stackshot-puller-<board>.service  a board's own puller (a board folder with puller/stackshot.toml), made by install.sh like the runner: restarted after the main puller whenever it is, only the units systemd lists as active now; a failed restart is a WARNING line
#   stackshot-splitter.service  its own templates (units/stackshot-splitter.*), and only while it runs: nothing here ever starts it, and a server restart leaves it running
#                            (it holds the port the clients connect to)
# The front door's health check: when a front door unit is turned on, `python -m stackshot.frontdoor.check --installed` runs after /healthz (after the republish and the minute unit's
# check): a real tool call through the parts that are on, since a /healthz of theirs answers with the board down. It waits up to DEPLOY_FRONT_WAIT seconds (default 90) for them,
# and a failure fails the deploy exactly as an unanswered /healthz does (exit 1; release.sh then reports "merged, not live" and pauses its queue; nothing is rolled back by it).
# After the front door's check, each board this deploy restarted gets `stackshot board check <its config> --live` (docs/front-door.md, Checking a board): one FAIL line per piece it still lacks
# (template values, units, token, the route of /client/* through the front door, the all-boards read ...). What it finds is a WARNING line, never a failed deploy.
# Code is restarted here, deliberately; stackshot-reload.path only reloads the config file (SIGHUP). It is still held
# while the units are reinstalled, so a config change never reloads a service whose unit is being replaced.
# After a server restart the board is published once more, so a change to the renderer is live at once and not at the next timer.
# A failed fast-forward (local commits, a dirty tree) stops everything: this checkout is deployed to, never worked in.
# The units are user units (systemctl --user, no sudo; the system scope was removed in an earlier change). A config that still names a
# removed mode ([units] scope = "system", a legacy [client] value) stops config.py, and so this script, before anything changes.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE"
# The restart rules: which units the files named on stdin (one per line) restart. Sets the flags server, minute, hub, puller, door, signin and splitter to 1; the deploy below and
# `./deploy.sh --restarts-for` (read-only, used by stackshot/tools/unit_freshness.py) both run this one table. A server restart is a restart of stackshot.service and of every board unit.
classify_files() {
    local f
    while IFS= read -r f; do
        case "$f" in
            units/stackshot.service.in|units/stackshot-reload.*) server=1 ;;
            install.sh) server=1; minute=1 ;;      # it renders the minute unit as well
            units/stackshot-minute.service.in) minute=1 ;;
            units/anchor-hub.service.in) hub=1 ;;
            units/stackshot-puller.service.in) puller=1 ;;
            units/stackshot-frontdoor.service.in) door=1 ;;
            units/stackshot-signin.service.in) signin=1 ;;
            units/stackshot-splitter.*) splitter=1 ;;
            stackshot/core/frontdoor_splitter_config.py) splitter=1; server=1; minute=1 ;;      # it renders the splitter's Caddyfile (the app-only block), and the splitter has no reload: only a restart takes the new file; the server and the minute runner import it too
            stackshot/anchors/anchor_hub.py|stackshot/anchors/anchorhub/*|stackshot/fleet/push.py) hub=1 ;;
            stackshot/anchors/merge_log.py) server=1; minute=1; hub=1 ;;      # the hub writes the merge log and the server reads it: both read the file at their start
            stackshot/anchors/event_log.py) server=1; minute=1; hub=1 ;;      # the same for the event log (events.jsonl): the hub writes it, the server's last-activity pass reads it
            pyproject.toml|uv.lock) server=1; minute=1; hub=1 ;;      # the units' pinned dependencies (uv run --project --locked): a new pin takes effect at the restart
            stackshot/cli.py) server=1; minute=1; hub=1 ;;      # the units start the server and the hub through it (the audit's oneshot reads it fresh)
            stackshot/web/tools/text/*.md) server=1; minute=1 ;;      # the tools' text files: read once at import by stackshot/web/tools/textfile.py
            stackshot/web/i18n_catalog.json) server=1; minute=1 ;;      # the pages' copy: read once at import by stackshot/web/i18n_catalog.py
            stackshot/core/theme.css) server=1; minute=1 ;;      # the pages' colors: read once at import by stackshot/core/theme.py
            icons/*) server=1; minute=1 ;;             # a new icon is a new ?v= in the manifest and the pages' links, read at the start
            fonts/*) server=1; minute=1 ;;             # the code font's ?v= is in the pages' stylesheet, read at the start (render.py font_href)
            shared/*) server=1; minute=1 ;;            # the shared color tool (shared/colortool.js) is read at import and inlined in every page (stackshot/web/ui/colortool.py)
            stackshot/fleet/puller.py|stackshot/fleet/client.py) puller=1 ;;
            stackshot/core/config.py|stackshot/core/config_notes.py|stackshot/core/config_audit.py|stackshot/core/config_health.py) server=1; minute=1; hub=1; puller=1 ;;
            stackshot/core/retired_inputs.py) server=1; minute=1; puller=1 ;;      # client.py imports it: the puller's source
            stackshot/core/nowindow.py) server=1; minute=1; puller=1 ;;      # the no-window flags: version.py, clients.py, versions.py and the puller import it
            stackshot/__init__.py|stackshot/__main__.py|stackshot/paths.py) server=1; minute=1; hub=1; puller=1 ;;      # every program finds the checkout's files through it
            stackshot/anchors/anchors.py|stackshot/projects/project_registry.py|stackshot/projects/projects.py|stackshot/fleet/fleet.py|stackshot/fleet/front_door.py|stackshot/fleet/liveness.py|stackshot/router/routing.py|stackshot/fleet/inbox.py|stackshot/fleet/sessions_registry.py|stackshot/core/interp.py) server=1; minute=1; hub=1 ;;
            *.py) case "$f" in tests/*|stackshot/projects/rename_page.py|stackshot/anchors/anchor_hub_google_auth.py) ;; *) server=1; minute=1 ;; esac ;;
        esac
    done
}

if [ "${1:-}" = "--restarts-for" ]; then   # read-only: file names on stdin, one per line; prints the flags the rules set (server, minute, hub, puller, door, signin, splitter), one per line, nothing else
    server=0; minute=0; hub=0; puller=0; door=0; signin=0; splitter=0
    classify_files
    if [ $server = 1 ]; then door=1; signin=1; fi
    for k in server minute hub puller door signin splitter; do [ "${!k}" = 1 ] && echo "$k"; done
    exit 0
fi
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
ROLLBACK=""; [ "${DEPLOY_ROLLBACK:-}" = 1 ] && ROLLBACK=1            # only exactly 1 turns it on
FROM="${DEPLOY_ROLLED_BACK_FROM:-}"                                   # set by the rolling-back step for the good tree's deploy.sh to finish with
G="git"
MAIN_REF=refs/remotes/origin/main   # the full name: the fetch brings tags, and a tag named origin/main would win over the short name
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"     # a transient unit (release.sh) has no ~/.local/bin on its PATH
python3 stackshot/core/config.py check || exit 1; . "$HERE/units/scope.sh"      # server_ctl (systemctl --user), xdg_repair
if [ -n "$($G status --porcelain --untracked-files=no)" ]; then echo "deploy refused: the production checkout has local changes ($HERE); work happens on a branch in a worktree, not here" >&2; exit 1; fi
if [ -n "$FROM" ] && [ -z "$ROLLBACK" ]; then echo "deploy refused: DEPLOY_ROLLED_BACK_FROM is only for the second step of a rollback (DEPLOY_ROLLBACK=1)" >&2; exit 1; fi
if [ -n "$ROLLBACK" ] && [ $DRY = 0 ]; then   # the lock must be held by someone: release.sh holds it for its children, by hand `flock <file> env ... ./deploy.sh`
    LOCKF="${DEPLOY_LOCK_FILE:-$(python3 stackshot/core/config.py state releases)/deploy.lock}"; mkdir -p "$(dirname "$LOCKF")"
    if flock -n "$LOCKF" true 2>/dev/null; then echo "deploy refused: a rollback needs the deploy lock held; by hand: flock $LOCKF env DEPLOY_ROLLBACK=1 DEPLOY_TO=<sha> ./deploy.sh" >&2; exit 1; fi
fi
fetch_main() {   # release.sh's main_green fetches in this checkout too, outside the deploy lock: two fetches racing fail one ("incorrect old value
    local try    # provided"), and a second try finds the ref the other one set
    for try in 1 2 3 4 5; do $G fetch --quiet --tags origin main 2>/dev/null && return 0; [ $try = 5 ] || sleep 1; done
    return 1
}
if ! fetch_main; then       # no remote, or a remote without main: say which, not git's raw error
    url="$($G remote get-url origin 2>/dev/null | sed -E 's#//[^/@]*@#//#' || true)"   # never a credential that sits in the URL
    echo "deploy refused: cannot fetch main from origin (${url:-no origin remote})" >&2; exit 1
fi
OLD="$($G rev-parse HEAD)"; NEW="$($G rev-parse "$MAIN_REF")"; target="origin/main"
if [ -n "$ROLLBACK" ] && [ -z "${DEPLOY_TO:-}" ]; then echo "deploy refused: DEPLOY_ROLLBACK needs DEPLOY_TO=<the commit to go back to>" >&2; exit 1; fi
if [ -n "${DEPLOY_TO:-}" ]; then
    if ! $G cat-file -e "$DEPLOY_TO^{commit}" 2>/dev/null; then echo "deploy refused: DEPLOY_TO=$DEPLOY_TO is not a commit this checkout knows" >&2; exit 1; fi
    NEW="$($G rev-parse "$DEPLOY_TO^{commit}")"; target="$(git rev-parse --short "$NEW") (DEPLOY_TO)"
    if ! $G merge-base --is-ancestor "$NEW" "$MAIN_REF"; then echo "deploy refused: DEPLOY_TO=$DEPLOY_TO is not on origin/main" >&2; exit 1; fi
    if [ -n "$FROM" ]; then   # the second step: the checkout was reset to NEW by the script that came before this one (the commit's own deploy.sh)
        if [ "$OLD" != "$NEW" ] || ! $G cat-file -e "$FROM^{commit}" 2>/dev/null || ! $G merge-base --is-ancestor "$NEW" "$FROM"; then
            echo "deploy refused: DEPLOY_ROLLED_BACK_FROM=$FROM does not fit a checkout at $NEW" >&2; exit 1
        fi
        OLD="$($G rev-parse "$FROM^{commit}")"
    fi
    if [ -n "$ROLLBACK" ]; then
        if [ -z "$FROM" ]; then   # a reset to the target overwrites an untracked file that stands where the target tracks a path (or a folder over a file, or the reverse): those, and only those, are refused
            # NUL-separated and unquoted throughout (git's default quoting turns a non-ASCII name into octal escapes); a git that fails is a refusal, never "no clash"
            clash="$(python3 - "$NEW" <<'PYEOF'
import subprocess, sys
def z(*a):
    return subprocess.run(["git", *a], capture_output=True, check=True).stdout.split(b"\0")[:-1]
others = z("ls-files", "--others", "--exclude-standard", "-z")
bad = []
if others:
    tree = set(z("ls-tree", "-r", "-t", "-z", "--name-only", sys.argv[1]))     # every path the target tracks: files and folders
    files = set(z("ls-tree", "-r", "-z", "--name-only", sys.argv[1]))          # its files
    for o in others:
        parts = o.split(b"/")
        if o in tree or any(b"/".join(parts[:i]) in files for i in range(1, len(parts))): bad.append(o)   # the same path, or a folder over a file the target tracks
print(" ".join(x.decode("utf-8", "replace") for x in bad[:3]))
PYEOF
)" || { echo "deploy refused: cannot tell whether an untracked file stands where the target commit tracks a path (git failed), and a reset could overwrite one" >&2; exit 1; }
            if [ -n "$clash" ]; then echo "deploy refused: an untracked file stands where the target commit tracks a path, and a reset would overwrite it: $clash" >&2; exit 1; fi
        fi
        if ! $G merge-base --is-ancestor "$OLD" "$MAIN_REF"; then echo "deploy refused: a rollback starts from a commit on origin/main, and $OLD is not" >&2; exit 1; fi
        if [ "$OLD" != "$NEW" ] && ! $G merge-base --is-ancestor "$NEW" "$OLD"; then
            echo "deploy refused: DEPLOY_ROLLBACK=1 but $target is not older than HEAD ($OLD)" >&2; exit 1
        fi
    fi
    if [ -z "$ROLLBACK" ] && [ "$OLD" != "$NEW" ] && $G merge-base --is-ancestor "$NEW" "$OLD"; then
        echo "already contains $target (at $(git rev-parse --short HEAD), a later deploy); nothing to deploy"; exit 0
    fi
fi
if [ "$OLD" = "$NEW" ]; then echo "already at $target ($(git rev-parse --short HEAD)); nothing to deploy"; exit 0; fi
if [ -z "$ROLLBACK" ] && ! $G merge-base --is-ancestor "$OLD" "$NEW"; then echo "deploy refused: $target does not contain HEAD ($OLD); this checkout has commits of its own" >&2; exit 1; fi
files="$($G diff --name-only "$OLD" "$NEW")"
if [ -n "$ROLLBACK" ]; then echo "rolling back $(git rev-parse --short "$OLD") to $(git rev-parse --short "$NEW"), taking out:"; $G log --oneline "$NEW..$OLD" | sed 's/^/  /'
else echo "deploying $(git rev-parse --short "$OLD")..$(git rev-parse --short "$NEW"):"; $G log --oneline "$OLD..$NEW" | sed 's/^/  /'; fi
server=0; minute=0; hub=0; puller=0; door=0; signin=0; splitter=0
front_on() {   # a front door unit its owner has turned on: installed (install.sh), and enabled or running now
    [ -f "$HOME/.config/systemd/user/$1" ] || return 1
    case "$(systemctl --user is-enabled "$1" 2>/dev/null || true)" in enabled|enabled-runtime) return 0 ;; esac
    front_running "$1"      # not enabled: it counts only while it runs. A failed one does not: `disable --now` leaves the failed state behind, and its owner turned it off
}
front_running() {   # an installed front door unit that runs now
    [ -f "$HOME/.config/systemd/user/$1" ] || return 1
    case "$(systemctl --user is-active "$1" 2>/dev/null || true)" in active|activating|reloading) return 0 ;; esac
    return 1
}
board_units() {   # the per-board server units systemd lists as active now, one per line; none (or no user manager) prints nothing and returns 0
    { systemctl --user list-units --type=service --state=active --plain --no-legend 'stackshot-board-*.service' 2>/dev/null || true; } | awk '$1 ~ /^stackshot-board-.+\.service$/ {print $1}'
}
board_minute_units() {   # the per-board minute runner units systemd lists as active now (stackshot-minute-<board>.service, made by hand beside install.sh), one per line; the main stackshot-minute.service is not one of them
    { systemctl --user list-units --type=service --state=active --plain --no-legend 'stackshot-minute-*.service' 2>/dev/null || true; } | awk '$1 ~ /^stackshot-minute-.+\.service$/ {print $1}'
}
MINUTE_UNIT="$HOME/.config/systemd/user/stackshot-minute.service"      # there only when install.sh put it there: [runner] process = "unit"
MINUTE_DROP=0; [ -n "$ROLLBACK" ] && [ -z "$FROM" ] && [ -f "$MINUTE_UNIT" ] && ! $G cat-file -e "$NEW:units/stackshot-minute.service.in" 2>/dev/null && MINUTE_DROP=1     # a rollback's first step to a commit from before the unit: its own deploy.sh knows nothing of the unit, so this one takes it out before it hands over
runner_mode() {   # [runner] process as the instance's config reads it ("inline" or "unit"), "unreadable" when the config cannot be read
    python3 -c 'from stackshot.core import config as c; print(c.runner_process())' 2>/dev/null || echo unreadable
}
minute_on() {   # the unit is installed, is not on its way out (a rollback to a commit from before it), the instance's config does not say "inline" (install.sh removes it there, so a deploy that flips the setting back neither plans nor restarts it) and the box is
    # no read-only standby (install.sh removes it there too); a config that cannot be read counts as "unit": install.sh decides
    [ $MINUTE_DROP = 0 ] && [ -f "$MINUTE_UNIT" ] && [ "$(runner_mode)" != inline ] && ! standby
}
minute_gone() {   # the unit is installed and the config reads "inline": install.sh is about to remove it, while a server started at "unit" (the setting is read at a start only) runs no runner of its own
    [ $MINUTE_DROP = 0 ] && [ -f "$MINUTE_UNIT" ] && [ "$(runner_mode)" = inline ]
}
classify_files <<< "$files"
swap=0; if minute_gone; then server=1; swap=1; fi   # the unit goes at "inline" and the server that ran without a runner (started at "unit") gets its own at its restart: in this same deploy, never left to a later one
if [ $server = 1 ]; then door=1; signin=1; fi   # the door and the sign-in service restart with the board
board_puller_units() {   # the per-board puller units systemd lists as active now (stackshot-puller-<board>.service, made by install.sh from core/boards.py board_units()), one per line; the main stackshot-puller.service is not one of them
    { systemctl --user list-units --type=service --state=active --plain --no-legend 'stackshot-puller-*.service' 2>/dev/null || true; } | awk '$1 ~ /^stackshot-puller-.+\.service$/ {print $1}'
}
plan=""; [ $server = 1 ] && plan="$plan stackshot.service"; [ $minute = 1 ] && minute_on && plan="$plan stackshot-minute.service"; [ $hub = 1 ] && plan="$plan anchor-hub.service"; [ $puller = 1 ] && plan="$plan stackshot-puller.service"
if [ $door = 1 ] && front_on stackshot-frontdoor.service; then plan="$plan stackshot-frontdoor.service"; fi
if [ $signin = 1 ] && front_on stackshot-signin.service; then plan="$plan stackshot-signin.service"; fi
if [ $splitter = 1 ] && front_running stackshot-splitter.service; then plan="$plan stackshot-splitter.service"; fi
boards=""; if [ $server = 1 ]; then boards="$(board_units)"; for u in $boards; do plan="$plan $u"; done; fi
bminutes=""; if [ $server = 1 ] || [ $minute = 1 ]; then bminutes="$(board_minute_units)"; for u in $bminutes; do plan="$plan $u"; done; fi   # a board's own runner imports the server's modules, so it follows whatever restarts the server or the main runner
bpullers=""; if [ $puller = 1 ]; then bpullers="$(board_puller_units)"; for u in $bpullers; do plan="$plan $u"; done; fi
echo "restarts:${plan:- none}"
if [ $swap = 1 ]; then echo "note: stackshot-minute.service is installed but [runner] process reads \"inline\": install.sh removes it, and the server restarts in this deploy, since one started at \"unit\" runs no runner of its own"; fi
if [ $MINUTE_DROP = 1 ]; then echo "note: $target predates stackshot-minute.service, whose removal this deploy runs first (install.sh minute-off): its own deploy.sh knows nothing of it, and the older server's runner starts with its restart"; fi
if [ -n "$ROLLBACK" ] && [ -z "$FROM" ] && ! $G show "$NEW:deploy.sh" 2>/dev/null | grep DEPLOY_ROLLED_BACK_FROM >/dev/null; then   # not grep -q: it stops at its first match, git show then gets SIGPIPE on the rest of the file, and pipefail turns that into a false refusal; so grep reads to the end
    echo "deploy refused: the deploy.sh of $target predates the rollback's second step; roll back by hand" >&2; exit 1
fi
locale_gate() {   # the language files (outside the repository, [ui] locale_dir) must give every key of the catalog the deploy brings: 0 when they do, none is set, or NEW has no such check (an older tree), 1 on a gap (the keys are printed),
    # and anything the check could not read or run is a WARNING only. It runs on NEW's own tree (git archive), so the catalog it compares is the one about to go live, and the checkout is not touched
    $G cat-file -e "$NEW:stackshot/tools/locale_gap.py" 2>/dev/null || return 0
    local t out rc=0 cfg="${STACKSHOT_CONFIG:-${BOARD_MCP_CONFIG:-}}"; t="$(mktemp -d)" || return 0
    # the check runs from the extracted tree (python puts the working directory first on sys.path, and here that is the live checkout, whose older catalog would win); the config is found by path from the live checkout, as it was when the check ran there
    case "$cfg" in ""|/*|"~"*) ;; *) cfg="$PWD/$cfg" ;; esac
    [ -n "$cfg" ] || [ -f "${HOME:-}/.config/stackshot/stackshot.toml" ] || [ ! -f "$PWD/stackshot.toml" ] || cfg="$PWD/stackshot.toml"
    if $G archive "$NEW" stackshot | tar -x -C "$t"; then out="$(cd "$t" && STACKSHOT_CONFIG="$cfg" PYTHONPATH="$t" python3 -m stackshot.tools.locale_gap 2>&1)" || rc=$?; else rc=2; out=""; fi
    rm -rf "$t"
    [ -z "$out" ] || echo "$out" | sed 's/^/  /' >&2
    case "$out" in *"locale_gap:"*) ;; *) [ $rc = 0 ] || rc=2 ;; esac      # a failure that is not the check's own words (an import error) is not a gap
    if [ $rc = 2 ] || [ $rc -gt 2 ]; then echo "  WARNING: the language files could not be checked (the deploy goes on)" >&2; return 0; fi
    return $rc
}
if [ -z "$ROLLBACK" ] && [ $server = 1 ]; then
    locale_gate || { echo "deploy refused: a language file lacks a key of the catalog this deploy brings (the lines above name them); add the keys to the file, then release again; the checkout is unchanged" >&2; exit 1; }
fi
[ $DRY = 1 ] && exit 0
if [ -n "$ROLLBACK" ] && [ -z "$FROM" ]; then   # step one: the checkout goes back, and the commit's own deploy.sh does the rest (its file map, its units, its restarts)
    if [ $MINUTE_DROP = 1 ]; then   # the minute unit would run on against the older server and checkout, and the older deploy.sh will never stop it: out first (stopped, disabled, removed), and a failure of that stops the rollback with the checkout untouched
        ./install.sh minute-off | sed 's/^/  /' || { echo "rollback stopped: stackshot-minute.service could not be stopped; the checkout is unchanged" >&2; exit 1; }
    fi
    if [ $MINUTE_DROP = 1 ]; then   # the unit is gone by now: if the reset or the older deploy.sh then fails, the server may run at "unit" with no runner, so this step stays here to say so (it is not an exec)
        rc=0; { $G reset --hard --quiet "$NEW" && env DEPLOY_ROLLED_BACK_FROM="$OLD" "$HERE/deploy.sh"; } || rc=$?
        [ $rc = 0 ] || echo "WARNING: the rollback to $target failed after stackshot-minute.service was removed, so the server may be running with no runner: if the checkout is still at $($G rev-parse --short "$OLD"), run ./install.sh units and restart stackshot.service (systemctl --user restart stackshot.service); if it moved, restart stackshot.service, so that the older server's own runner starts" >&2
        exit $rc
    fi
    $G reset --hard --quiet "$NEW"
    exec env DEPLOY_ROLLED_BACK_FROM="$OLD" "$HERE/deploy.sh"
fi
server_ctl stop stackshot-reload.path
trap 'server_ctl start stackshot-reload.path' EXIT
[ -n "$ROLLBACK" ] || $G merge --ff-only --quiet "$NEW"   # a rollback (second step) is at NEW already
python3 -m stackshot.version --write | sed 's/^/  version: /' || echo "  WARNING: the version file was not written; healthz and --version show no release version (the deploy goes on)" >&2   # the restarts below read it; a failure never stops the deploy
./install.sh units --force-host | sed 's/^/  /'      # deploy.sh runs on the server host only (the deploy lock and the restart below are of this box), so the server-host check of `units` has nothing to refuse here: a refusal after the merge would leave a half-done deploy
if [ $server = 1 ]; then server_ctl restart stackshot.service; echo "  restarted stackshot.service"; fi
beat_since=""   # set when the minute unit was restarted here: the moment, for the check of its heartbeat after the health check
if [ $minute = 1 ] && minute_on; then beat_since="$(python3 -c 'import time; print(time.time())')"; systemctl --user reset-failed stackshot-minute.service 2>/dev/null || true; systemctl --user restart stackshot-minute.service; echo "  restarted stackshot-minute.service"; fi   # after the server (it waits for /healthz at its own start); not installed: [runner] process is not "unit"
if [ $hub = 1 ] && [ -f "$HOME/.config/systemd/user/anchor-hub.service" ]; then systemctl --user restart anchor-hub.service; echo "  restarted anchor-hub.service"; fi   # not installed: [anchor_hub] enabled is off
if [ $puller = 1 ]; then systemctl --user restart stackshot-puller.service; echo "  restarted stackshot-puller.service"; fi
for u in $bpullers; do systemctl --user reset-failed "$u" 2>/dev/null || true; if systemctl --user restart "$u"; then echo "  restarted $u"; else echo "  WARNING: $u could not be restarted: systemctl --user status $u"; fi; done      # a board's own puller follows the main one (same file rules); a failed restart is a WARNING, never a failed deploy
front_restart() {   # past a start limit a plain restart is refused, hence reset-failed first. A restart that fails does not stop the deploy here: the front door check below says what does not answer
    systemctl --user reset-failed "$1" 2>/dev/null || true
    if systemctl --user restart "$1"; then echo "  restarted $1"; else echo "  WARNING: $1 could not be restarted: systemctl --user status $1"; fi
}
if [ $door = 1 ] && front_on stackshot-frontdoor.service; then front_restart stackshot-frontdoor.service; fi
if [ $signin = 1 ] && front_on stackshot-signin.service; then front_restart stackshot-signin.service; fi
if [ $splitter = 1 ] && front_running stackshot-splitter.service; then front_restart stackshot-splitter.service; fi
BOARDS_DONE=""   # the board units this deploy restarted, for the health check below
board_restart() {   # like front_restart: a restart that fails is a WARNING line and the deploy goes on
    systemctl --user reset-failed "$1" 2>/dev/null || true
    if systemctl --user restart "$1"; then echo "  restarted $1"; BOARDS_DONE="$BOARDS_DONE $1"; else echo "  WARNING: $1 could not be restarted: systemctl --user status $1"; fi
}
for u in $boards; do board_restart "$u"; done
BMINUTES_DONE=""; bmin_since=""   # the per-board minute runners this deploy restarted, and the moment, for the heartbeat check below
bminute_restart() {   # after the board servers (a runner waits for its server's /healthz at its own start); a restart that fails is a WARNING line and the deploy goes on
    systemctl --user reset-failed "$1" 2>/dev/null || true
    if systemctl --user restart "$1"; then echo "  restarted $1"; BMINUTES_DONE="$BMINUTES_DONE $1"; else echo "  WARNING: $1 could not be restarted: systemctl --user status $1"; fi
}
if [ -n "$bminutes" ]; then bmin_since="$(python3 -c 'import time; print(time.time())')"; for u in $bminutes; do bminute_restart "$u"; done; fi
board_cfg() {   # the config of a board unit: the one its unit names (STACKSHOT_CONFIG), else the board folder's default place
    local n="${1#stackshot-board-}" cfg; n="${n%.service}"
    cfg="$(systemctl --user show -p Environment --value "$1" 2>/dev/null | tr ' ' '\n' | sed -n 's/^STACKSHOT_CONFIG=//p;T;q')"
    echo "${cfg:-$HOME/.config/stackshot/boards/$n/stackshot.toml}"
}
health_ok() {   # health_ok <port> <socket or "">: /healthz of the server on that port, asked on its [server] socket when it has one (what takes the free port then is not the server)
    local s="${2/#\~/$HOME}"
    curl -sf -m 3 ${s:+--unix-socket "$s"} "http://127.0.0.1:$1/healthz" >/dev/null
}
board_sock() {   # the [server] socket of a board unit's own config, "" for none
    STACKSHOT_CONFIG="$(board_cfg "$1")" python3 stackshot/core/config.py get server.socket
}
board_port() {   # the port of a board unit's own config; fails with the error when the config cannot be read
    STACKSHOT_CONFIG="$(board_cfg "$1")" python3 stackshot/core/config.py get server.port
}
BOARD_WAIT="${DEPLOY_BOARD_WAIT:-180}"; case "$BOARD_WAIT" in ''|*[!0-9]*) BOARD_WAIT=180 ;; esac
board_was_down() { case " ${DEPLOY_BOARDS_DOWN_BEFORE:-} " in *" $1 "*|*" unknown "*) return 0 ;; esac; return 1; }
down_words() { case " ${DEPLOY_BOARDS_DOWN_BEFORE:-} " in *" unknown "*) echo "the boards were not checked before this deploy" ;; *) echo "$1" ;; esac; }
board_check() {   # each restarted board's /healthz, like the main one's; returns 1 when one does not answer in BOARD_WAIT seconds (a board whose port cannot be read, or whose config names none, does not answer). A unit in DEPLOY_BOARDS_DOWN_BEFORE (release.sh: it did not answer before this deploy, or `unknown`: the boards were not checked before) is said and does not fail it
    local u bp bs why bdeadline bad=0
    for u in $BOARDS_DONE; do
        if ! bp="$(board_port "$u" 2>/dev/null)" || [ -z "$bp" ]; then
            why="$(board_port "$u" 2>&1 >/dev/null | tail -n 1)" || true
            why="$u: /healthz was not checked, no port from its config (${why:-its config names no [server] port}): systemctl --user status $u"
            if board_was_down "$u"; then echo "  WARNING: $why ($(down_words 'it did not answer before this deploy either'))"; else echo "  $why" >&2; bad=1; fi
            continue
        fi
        bs="$(board_sock "$u" 2>/dev/null)" || bs=""
        on="port $bp"; [ -z "$bs" ] || on="socket $bs"
        bdeadline=$((SECONDS + BOARD_WAIT))
        while ! health_ok "$bp" "$bs"; do
            if [ $SECONDS -ge $bdeadline ]; then
                if board_was_down "$u"; then echo "  WARNING: $u: /healthz did not answer on $on, $(down_words 'as before this deploy'): systemctl --user status $u"
                else echo "  $u: /healthz did not answer on $on within ${BOARD_WAIT} s after the restart: systemctl --user status $u" >&2; bad=1; fi
                continue 2
            fi
            sleep 2
        done
        echo "  $u: healthz ok"
    done
    return $bad
}
front_check() {   # a real tool call through the front door's parts that are turned on (stackshot/frontdoor/check.py); nothing runs when none is
    front_on stackshot-frontdoor.service || front_on stackshot-signin.service || front_on stackshot-splitter.service || return 0
    local wait="${DEPLOY_FRONT_WAIT:-90}"; case "$wait" in ''|*[!0-9]*) wait=90 ;; esac
    "$UV" run --project "$HERE" --locked --extra server python -m stackshot.frontdoor.check --installed --wait "$wait" 2>&1 | sed 's/^/  /'      # pipefail: the check's own exit status
}
board_wiring() {   # `stackshot board check --live` for each board this deploy restarted (stackshot/tools/board_check.py): what it finds is WARNING lines, never a failed deploy, as the minute runner's are
    local u
    for u in $BOARDS_DONE; do
        timeout 120 "$UV" run --project "$HERE" --locked --extra server stackshot board check "$(board_cfg "$u")" --live 2>&1 | sed "s/^/  $u: /" \
            || echo "  WARNING: $u is not completely wired (the lines above say what is missing; docs/front-door.md, Checking a board)"
    done
    return 0
}
port="$(python3 stackshot/core/config.py get server.port)"
sock="$(python3 stackshot/core/config.py get server.socket)"
# Wait up to 180 s: a start reads thousands of files in turn, and on a busy disk (a weekly fstrim, for one)
# it can take a minute while the server comes up fine; 60 s would call that a failed release.
HEALTH_WAIT=180; deadline=$((SECONDS + HEALTH_WAIT))
# The minute unit is Type=simple, so a restart that succeeds says nothing of the process: it can fail at its own start (a lock held, an import error) after the server's /healthz is fine. After the health check,
# for a unit this deploy restarted: wait up to MINUTE_WAIT seconds (DEPLOY_MINUTE_WAIT; 0 looks once and does not wait) for the unit to be active AND for a heartbeat (status.json under <state>/minute/, what the runner writes at
# the top of each round, read through runner_files.status_read) that is the unit's own process (its pid is the unit's MainPID or a descendant of it: `uv run` stays the parent of the runner) and newer than the restart.
# A unit that is "failed" ends the wait at once. A runner that does not show is a WARNING line and the deploy still exits 0, as the republish's: by then the server runs the new code and the deploy is done, and release.sh reads
# a nonzero exit as "merged, not live" and pauses its queue, which a runner that is only slow to start (it waits for /healthz, then imports the server's wiring, on a loaded box) must not do. The server's runner watchdog
# and `stackshot doctor` still flag a runner that stays down.
MINUTE_WAIT="${DEPLOY_MINUTE_WAIT:-90}"; case "$MINUTE_WAIT" in ''|*[!0-9]*) MINUTE_WAIT=90 ;; esac
minute_seen() {   # minute_seen <since> <MainPID> [config]: 0 when the runner of this unit wrote a heartbeat at or after <since> (epoch seconds); else 1 with what it saw on stdout. [config]: the config of a board's own runner (its own state folder)
    if [ -n "${3:-}" ]; then export STACKSHOT_CONFIG="$3"; fi      # only ever called in a command substitution: the export does not leave it
    python3 -c 'import sys, time
from stackshot.core import runner_files as f
since, main = float(sys.argv[1]), int(sys.argv[2] or 0)
d = f.status_read(own=True)
if d is None:
    print("no heartbeat record"); sys.exit(1)
age = max(0, int(time.time() - float(d["heartbeat"])))
def of_unit(p):   # the pid is the MainPID of the unit or below it (`uv run` is the main process, the runner its child)
    while p > 1:
        if p == main:
            return True
        try:
            p = int(open("/proc/%d/stat" % p).read().rsplit(")", 1)[1].split()[1])
        except Exception:
            return False
    return False
if main <= 0 or not of_unit(d["pid"]):
    print("the last heartbeat, %d s ago, is from pid %d, not from this unit" % (age, d["pid"])); sys.exit(1)
if float(d["heartbeat"]) < since:
    print("the last heartbeat is %d s old, from before the restart" % age); sys.exit(1)' "$1" "$2" 2>/dev/null || { [ $? = 1 ] && return 1; echo "its heartbeat could not be read"; return 1; }
}
minute_cfg() {   # the config of a per-board minute unit: the one its unit names (STACKSHOT_CONFIG), else its board's (stackshot-minute-<board> -> stackshot-board-<board>)
    local cfg; cfg="$(systemctl --user show -p Environment --value "$1" 2>/dev/null | tr ' ' '\n' | sed -n 's/^STACKSHOT_CONFIG=//p;T;q')"
    echo "${cfg:-$(board_cfg "stackshot-board-${1#stackshot-minute-}")}"
}
minute_check() {   # minute_check <since> [unit [config]]: waits for the runner of the unit (see above; the main one by default); always 0: a runner that does not show is a WARNING line on stdout, never a failed deploy
    local mdeadline=$((SECONDS + MINUTE_WAIT)) st main seen="" unit="${2:-stackshot-minute.service}" cfg="${3:-}"
    while :; do
        st="$(systemctl --user is-active "$unit" 2>/dev/null || true)"
        main="$(systemctl --user show -p MainPID --value "$unit" 2>/dev/null || true)"
        if [ "$st" = active ]; then
            if seen="$(minute_seen "$1" "${main:-0}" "$cfg")"; then echo "  $unit: running (heartbeat seen)"; return 0; fi
        else seen=""; fi
        [ "$st" = failed ] || [ $SECONDS -ge $mdeadline ] && break
        sleep 2
    done
    echo "  WARNING: $unit is ${st:-unknown} and shows no runner heartbeat after the restart (${seen:-no heartbeat seen, the unit is not active}; waited up to ${MINUTE_WAIT} s); the deploy is done and the server is up, but the runner is not: systemctl --user status $unit, journalctl --user -u $unit -n 50 (the server's runner watchdog and stackshot doctor flag a runner that stays down)"
    return 0
}
while [ $SECONDS -lt $deadline ]; do
    if health_ok "$port" "$sock"; then
        echo "healthz ok at $(git rev-parse --short HEAD)"
        if [ $server = 1 ]; then      # the live board was rendered by the old code until now: one publish, so a release never lags its own deploy
            # This is a command, so on a server that [release] deploy_ssh names by an address or an ssh alias it is refused (it reads as another box) and the warning says so; the running server asks nothing
            # about the host, so its timer still publishes.
            if out="$("$UV" run --project "$HERE" --locked --extra server stackshot publish publish 2>&1)"; then echo "  republished: $(echo "$out" | tail -1)"
            else echo "  WARNING: the republish failed ($(echo "$out" | tail -1)); the deploy itself is done and the server publishes on its own at its next timer mark ([publish] every_minutes, 10 min by default)"; fi
        fi
        if [ -n "$beat_since" ]; then minute_check "$beat_since"; fi      # only when this deploy restarted the minute unit (so never at "inline": it is not installed there)
        board_check || { echo "a board's health check failed after the deploy (the lines above say which board)" >&2; exit 1; }
        for u in $BMINUTES_DONE; do minute_check "$bmin_since" "$u" "$(minute_cfg "$u")"; done      # each per-board runner this deploy restarted: after its board's /healthz (a WARNING line when it shows no heartbeat, never a failed deploy)
        front_check || { echo "the front door check failed after the deploy (the lines above say which part)" >&2; exit 1; }
        board_wiring
        exit 0
    fi
    sleep 2
done
echo "healthz did not answer within ${HEALTH_WAIT} s after the deploy" >&2; exit 1
