#!/usr/bin/env bash
# install.sh: render stackshot's systemd units for this checkout (templates: units/*.in) and install them.
# Why each unit is installed, skipped or removed: docs/install.md, "What install.sh installs". This header is also the usage text.
#
# User units only (~/.config/systemd/user, systemctl --user): nothing here calls sudo, except that `units` and `puller`
# make sure lingering is on (`loginctl enable-linger <user>`, then with sudo -n, else a WARNING with the command for root).
#
#   ./install.sh units              render and install the instance's units: stackshot.service, stackshot-reload.{service,path}
#                                   and stackshot-puller.service. Only when configured: stackshot-portal-sync.service ([portal] account_id),
#                                   anchor-hub.service ([anchor_hub] enabled), stackshot-audit.{service,timer} ([audit] enabled),
#                                   stackshot-standby-push.{service,timer} ([standby_copy] push_to), stackshot-pages-mirror.{service,timer}
#                                   ([pages] mirror_source and mirror_checkout), stackshot-personal-boards.{service,timer} ([board_create] personal_job = true),
#                                   stackshot-minute.service only when [runner] process = "unit" (the default) and the box is not a standby.
#                                   Unless STACKSHOT_READ_ONLY=1: the memo-files-clean, unit-freshness, health and stale-waits pairs.
#                                   A timer is enabled and started, its service never. An unwanted pair, or minute unit, is removed.
#                                   The front door's units (docs/front-door.md), only for the tables the config has: NEVER enabled or
#                                   started here, --start included. --restart or --start restarts one that already runs and changed.
#   ./install.sh puller             the puller's user unit alone (a box that only fetches; never sudo)
#   ./install.sh render [name]      print the rendered unit(s), install nothing (no name: the units `units` would install);
#                                   the unit directory goes to stderr
#   ./install.sh minute-off         stop, disable and remove stackshot-minute.service whatever the setting says; exits 1 and keeps
#                                   the file when it cannot be stopped
#   options: --checkout DIR  --config FILE  --restart (restart the units whose file changed; otherwise only say which)
#            --start (after enabling, start this verb's long-running units, or restart them if running)
#            --quiet-hint (no "changed, not restarted" hint)  --force-host (skip the server host check)
#
# Nothing is restarted without --restart or --start.
# `units` refuses (exit 1) on a box that is not the server host, which [release] deploy_ssh and [server] box name (--force-host skips this),
# and while a system-scope stackshot.service is still enabled or running (INSTALL.md#an-instance-installed-in-the-system-scope).
# On a standby the minute unit is removed: a process reads the standby switch at its start only, so a running runner cannot notice the change.
set -euo pipefail
USER="${USER:-$(id -un)}"                     # unset under some sudo, cron and container shells; the units and loginctl need it
HERE="$(cd "$(dirname "$0")" && pwd)"
CHECKOUT="$HERE"; CONFIG=""; RESTART=0; START=0; QUIET_HINT=0; FORCE_HOST=0; VERB="${1:-}"; shift || true
ARGS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --checkout) CHECKOUT="$(cd "$2" && pwd)"; shift 2 ;;
        --config) CONFIG="$2"; shift 2 ;;
        --restart) RESTART=1; shift ;;
        --start) START=1; shift ;;
        --quiet-hint) QUIET_HINT=1; shift ;;
        --force-host) FORCE_HOST=1; shift ;;
        *) ARGS+=("$1"); shift ;;
    esac
done
[ -n "$CONFIG" ] || CONFIG="$(python3 "$CHECKOUT/stackshot/core/config.py" file)"
# One python start reads every setting this script needs (a start of config.py costs ~0.1 s, and eight of them were most of a call): the config's real path, server.port, instance.timezone, whether [portal] account_id /
# [anchor_hub] enabled / [standby_copy] push_to / [pages] mirror_source and mirror_checkout are set (the pages mirror needs both), and [audit] enabled, its HH:MM times (comma-joined: one OnCalendar line each), [runner] process
# ("inline" for any value but "unit") and [audit] project, as config.py's own `get` and config.audit_*() answer them. One line, fields apart by \x1f. When it fails, the same reads run one by one as they always did, so a
# config that is refused or unreadable ends the script with config.py's own text and status.
read_config() {
    python3 -c 'import json, os, sys
cfg = os.path.realpath(os.path.expanduser(sys.argv[1])); os.environ["STACKSHOT_CONFIG"] = cfg
sys.path.insert(0, sys.argv[2]); from stackshot.core import config as c
def g(k):
    v = c.get(*k.split(".")); return ("" if v is None else v if isinstance(v, str) else json.dumps(v)).rstrip("\n")
def has(k): return any(ch not in " \t\n\r\f\v" for ch in g(k))
hub = g("anchor_hub.enabled").translate({i: i + 32 for i in range(65, 91)})
from stackshot.core import local_socket as ls; sock = ls.own()
if sock and ls.problem(sock): sys.exit("config %s: [server] socket %s %s" % (cfg, sock, ls.problem(sock)))
print("\x1f".join([cfg.rstrip("\n"), ("--unix-socket %s " % sock) if sock else "", g("server.port"), g("instance.timezone"), str(int(bool(g("portal.account_id")))), str(int(hub in ("true", "1", "yes"))), str(int(has("standby_copy.push_to"))),
                   str(int(has("pages.mirror_source") and has("pages.mirror_checkout"))),
                   " ".join((str(int(c.audit_enabled())), ",".join(c.audit_times()), c.runner_process(), c.audit_project()))]))' "$CONFIG" "$CHECKOUT"
}
cfg_err="$(mktemp)"
if CONFIG_VALS="$(read_config 2>"$cfg_err")"; then cat "$cfg_err" >&2; rm -f "$cfg_err"      # what config.py says on a good read (its notes) goes out once
else
    rm -f "$cfg_err"
    CONFIG="$(python3 -c 'import os,sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$CONFIG")"
    STACKSHOT_CONFIG="$CONFIG" python3 "$CHECKOUT/stackshot/core/config.py" get server.port >/dev/null
    CONFIG_VALS="$(read_config)"
fi
IFS=$'\x1f' read -r -d '' CONFIG SOCKET_FLAG PORT TZNAME PORTAL HUB PUSH MIRROR AUDIT_LINE <<<"$CONFIG_VALS" || true
TZNAME="${TZNAME:-UTC}"
read -r AUDIT AUDIT_AT RUNNER_PROCESS AUDIT_PROJECT <<<"$AUDIT_LINE"   # the audit's timer pair, its HH:MM times, and [runner] process
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
server_python() {   # python as the services run it (uv run --project --locked --extra server): the one that has the registry database's driver, so a step that reads the registry (the front door check below, the splitter's board routes) reads the database and not its last-good copy
    "$UV" run --project "$CHECKOUT" --locked --extra server python "$@"
}
# the front door's units: which of its tables the config has, and why there is no splitter to render ("" when there is one, "absent" with no [frontdoor_splitter] table)
read -r DOOR SIGNIN PJOB SPLITTER_WHY < <(STACKSHOT_CONFIG="$CONFIG" server_python -c 'import sys; sys.path.insert(0, sys.argv[1]); from stackshot.core import config as c, frontdoor_splitter_config as sp; s = sp.parse()[0]; print(int(c.get("frontdoor") is not None), int(c.get("frontdoor_signin") is not None), int((c.get("board_create") or {}).get("personal_job") is True), "; ".join(sp.blocking(s)) if s.present else "absent")' "$CHECKOUT")
CADDYFILE="$HOME/.config/stackshot/splitter.Caddyfile"
. "$HERE/units/scope.sh"      # UNIT_DIR, xdg_repair, user_manager_ok (config.py refused a removed mode above, with its line)
MEMO=1; [ "${STACKSHOT_READ_ONLY:-}" = 1 ] && MEMO=0      # the memo-box files' daily clean-up (docs/memo-files.md): not where this script runs with STACKSHOT_READ_ONLY=1 (a standby's copy of the data is the server's to change). No question to the user manager here: a standby set up by a drop-in gets the pair too, and the program itself does nothing there
FRESH=1; [ "${STACKSHOT_READ_ONLY:-}" = 1 ] && FRESH=0      # the unit freshness check (which commit each server unit runs, against the last-good record): not where this script runs with STACKSHOT_READ_ONLY=1 (a standby keeps no last-good record)
HEALTH=1; [ "${STACKSHOT_READ_ONLY:-}" = 1 ] && HEALTH=0      # the board health check (docs/stall-and-ladder.md, the board health session): not where this script runs with STACKSHOT_READ_ONLY=1 (a standby's copy of the data is the server's to change; the program itself does nothing there)
STALEW=1; [ "${STACKSHOT_READ_ONLY:-}" = 1 ] && STALEW=0      # the stale-waits check (docs/audit.md): not where this script runs with STACKSHOT_READ_ONLY=1 (a board in close mode writes; a standby's copy of the data is the server's to change)
MINUTE=0; MINUTE_OFF=inline; MINUTE_STUCK=0     # stackshot-minute.service: only at [runner] process = "unit", and never on a standby (`stackshot minute` exits 4 there); MINUTE_OFF says why it is not wanted
if [ "$RUNNER_PROCESS" = unit ]; then if standby; then MINUTE_OFF=standby; else MINUTE=1; MINUTE_OFF=""; fi; fi
minute_off() {   # stop and disable the minute unit: 0 once nothing of it runs, 1 (a line on stderr says what failed) when it still does. `disable --now` first; when it fails, `stop` and `disable` apart; then the unit's own state decides,
    # since a failed call can still have stopped it (a unit that is not loaded is "inactive") and a runner that survives would keep the runner's lock, so that the server's inline runner could not start
    local u=stackshot-minute.service err st
    err="$(systemctl --user disable --now --quiet "$u" 2>&1)" && return 0
    systemctl --user stop "$u" >/dev/null 2>&1 || true
    systemctl --user disable --quiet "$u" >/dev/null 2>&1 || true
    st="$(systemctl --user is-active "$u" 2>/dev/null || true)"
    case "$st" in active|activating|deactivating|reloading|refreshing) echo "  FAILED to stop $u (it is $st): ${err:-systemctl said nothing}" >&2; return 1 ;; esac
    return 0
}
minute_remove() {   # stop, disable and remove the installed minute unit, then clear a failed state it may leave (a unit that already tripped its start limit, or exited 3 or 4, lingers as "not-found failed" and the user manager reads degraded). 1 when it could not be stopped: its file stays
    minute_off || return 1
    rm -f "$UNIT_DIR/stackshot-minute.service"
    systemctl --user reset-failed stackshot-minute.service 2>/dev/null || true      # exits 1 for a unit that is not failed: nothing to clear
}
SERVERU=" stackshot.service stackshot-reload.service stackshot-reload.path stackshot-portal-sync.service stackshot.service.d-portal-sync.conf "   # the server's units: their header names the user manager
kind_of() { case "$SERVERU" in *" $1 "*) echo server ;; *) echo unit ;; esac; }
render_py() {   # render_py <python> <args of the program below>
    local py="$1"; shift
    "$py" - "$@" <<'PY'
import os, re, sys
if sys.argv[1] == "--each":      # prerender: --each <dir> <the ten settings> <template kind>...; a forked child for each pair runs the rest of this program with that template's arguments, its stdout in <dir>/<name>
    out, settings, pairs = sys.argv[2], sys.argv[3:13], sys.argv[13:]
    for t, kind in zip(pairs[::2], pairs[1::2]):
        dest = os.path.join(out, os.path.basename(t)[:-len(".in")])
        pid = os.fork()
        if pid == 0:
            os.dup2(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 1)
            os.dup2(os.open(os.devnull, os.O_WRONLY), 2)      # a template that fails says why when render() runs it alone
            sys.argv = [sys.argv[0], t, *settings[:6], kind, *settings[6:]]
            break
        if os.waitpid(pid, 0)[1] != 0:
            os.remove(dest)
    else:
        sys.exit(0)
t, checkout, config, home, uv, port, tz, kind, audit_at, audit_project, caddyfile, socket_flag = sys.argv[1:13]
name = t.rsplit("/", 1)[1]
s = open(t, encoding="utf-8").read()
# a line that carries @AUDIT_AT@ is written once per time of [audit] at (audit_at is the comma-joined list), so the timer has one OnCalendar line for each
s = "".join("".join(l.replace("@AUDIT_AT@", t) for t in audit_at.split(",")) if "@AUDIT_AT@" in l else l for l in s.splitlines(keepends=True))
board = os.environ.get("BOARD_NAME", "")      # set for one board's own minute runner or puller (put below): its name, its config, its server unit
if board:
    config = os.environ["BOARD_CONFIG"]
pairs = [("@CHECKOUT@", checkout), ("@CONFIG@", config), ("@HOME@", home), ("@UV@", uv), ("@SOCKET_FLAG@", socket_flag), ("@PORT@", port), ("@TZ@", tz), ("@AUDIT_PROJECT@", audit_project),
         ("@BOARD_DESC@", " of the board " + board if board else ""), ("@SERVER_UNIT@", "stackshot-board-%s.service" % board if board else "stackshot.service")]
if name.startswith("stackshot-splitter."):      # the splitter's values come from the module that also says whether this config allows a splitter at all
    sys.path.insert(0, checkout)
    os.environ["STACKSHOT_CONFIG"] = config
    from stackshot.core import frontdoor_splitter_config as sp
    settings = sp.parse()[0]
    why = sp.blocking(settings)
    if why:
        sys.exit("%s: not rendered: %s" % (name[:-3], "; ".join(why)))
    s = s.replace("\t\t@BOARD_ROUTES@\n", sp.board_routes_text())       # a line of its own: the other boards' blocks, or nothing
    if name.endswith(".Caddyfile.in"): s += sp.app_site_text(s, settings)       # the app-only listener's block, after the main one: "" unless [frontdoor_splitter] app_listen_port is set
    pairs += [("@%s@" % k, v) for k, v in sp.values(settings).items()] + [("@CADDYFILE@", caddyfile)]
tunnel = board + "-tunnel.service" if board and os.path.isfile(os.path.join(os.environ.get("UNIT_DIR", ""), board + "-tunnel.service")) else ""      # a board reached through this host's own ssh tunnel unit: kept as a dependency, as the hand-made unit had it
s = s.replace("@TUNNEL_REQUIRES@\n", "Requires=%s\n" % tunnel if tunnel else "")
pairs.append(("@TUNNEL_AFTER@", " " + tunnel if tunnel else ""))
if "@CONFIG_BASE_LINE@" in s:      # a config that includes a base (config.py `files`: its second line) is watched at the base too, so an edit of the base alone reloads; no include, no line
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(checkout, "stackshot", "core", "config.py"), "files"], env=dict(os.environ, STACKSHOT_CONFIG=config), capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("%s: cannot read the config %s: %s" % (t, config, (r.stderr.strip().splitlines() or ["?"])[-1]))
    files = r.stdout.splitlines()
    s = s.replace("@CONFIG_BASE_LINE@\n", "PathChanged=%s\n" % os.path.realpath(files[1]) if len(files) > 1 else "")
for k, v in pairs:
    s = s.replace(k, v)
if name.endswith(".Caddyfile.in"):      # a Caddyfile names its matchers with an @, so only a placeholder's own shape counts there
    left = [l for l in s.splitlines() if re.search(r"@[A-Z0-9_]+@", l.split("#")[0])]
else:
    left = [l for l in s.splitlines() if "@" in l and "@" in l.split("#")[0]]
if left:
    sys.exit("unrendered placeholder in %s: %s" % (t, left[0].strip()))
# The header is part of the installed bytes: it is kept word for word (the server units' one still says `[units] scope = "user"`,
# the key removed in an earlier change), so an upgrade reports every unit unchanged instead of re-installing them all.
head = ("# Rendered by install.sh from units/%s for the user manager ([units] scope = \"user\") — edit the template, not this file.\n" % name
        if kind == "server" else "# Rendered by install.sh from units/%s — edit the template, not this file.\n" % name)
sys.stdout.write(head + s)
PY
}
PRE=""      # the directory prerender() filled
render() {   # render <name> → stdout: the template with its placeholders filled in
    local t="$HERE/units/$1.in"      # the name first: $1 can be the caller's (`render <name>`), and "$PRE/$1" below must be no other file
    case "$1" in */*) false ;; *) [ -f "$t" ] ;; esac || { echo "no template $t" >&2; return 1; }
    if [ -n "$PRE" ] && [ -z "${BOARD_NAME:-}" ] && [ -f "$PRE/$1" ]; then cat "$PRE/$1"; return; fi      # one board's own unit has settings of its own
    local py=python3; case "$1" in stackshot-splitter.*) py=server_python ;; esac      # only the splitter's templates read the registry (its board routes); the rest need no driver
    render_py "$py" "$t" "$CHECKOUT" "$CONFIG" "$HOME" "$UV" "$PORT" "$TZNAME" "$(kind_of "$1")" "$AUDIT_AT" "$AUDIT_PROJECT" "$CADDYFILE" "$SOCKET_FLAG"
}
prerender() {   # prerender <name>...: all of them from one python start (a start for each was most of a `units` run); render() then hands out the file. The splitter's need another python and stay with render()
    local n each=()
    for n in "$@"; do
        case "$n" in stackshot-splitter.*) continue ;; esac
        if [ -f "$HERE/units/$n.in" ]; then each+=("$HERE/units/$n.in" "$(kind_of "$n")"); fi
    done
    [ ${#each[@]} -gt 0 ] || return 0
    PRE="$(mktemp -d)"; trap 'rm -rf "${PRE:?}"' EXIT
    render_py python3 --each "$PRE" "$CHECKOUT" "$CONFIG" "$HOME" "$UV" "$PORT" "$TZNAME" "$AUDIT_AT" "$AUDIT_PROJECT" "$CADDYFILE" "$SOCKET_FLAG" "${each[@]}"
}
SERVER=(stackshot.service stackshot-reload.service stackshot-reload.path); [ $PORTAL = 1 ] && SERVER+=(stackshot-portal-sync.service)
USERU=(); [ $HUB = 1 ] && USERU+=(anchor-hub.service); USERU+=(stackshot-puller.service)
[ "${STACKSHOT_READ_ONLY:-}" = 1 ] && PJOB=0      # the personal boards' job (docs/front-door.md, Creating a board): only with [board_create] personal_job = true, never on a standby
# The timer pairs, stackshot-<name>.{service,timer}: one row each, in the order they are installed, removed and armed. Fields: name | 1 = this run wants the pair | 1 = a removal also clears the
# service's failed state | 1 = say "skipped" when the pair is off and none is installed | why it is off. A wanted pair is installed and its timer enabled and started (never its service: a start is a
# run of the job); an installed pair that is not wanted is disabled and removed.
TIMERS=(
    "audit|$AUDIT|0|1|[audit] enabled is not true"
    "standby-push|$PUSH|1|1|[standby_copy] push_to is empty"
    "pages-mirror|$MIRROR|1|1|[pages] mirror_source or mirror_checkout is empty"
    "memo-files-clean|$MEMO|1|1|STACKSHOT_READ_ONLY=1"
    "personal-boards|$PJOB|1|0|[board_create] personal_job is not true"
    "unit-freshness|$FRESH|1|1|STACKSHOT_READ_ONLY=1"
    "health|$HEALTH|1|1|STACKSHOT_READ_ONLY=1"
    "stale-waits|$STALEW|1|1|STACKSHOT_READ_ONLY=1"
)
timer_row() { IFS='|' read -r T_NAME T_WANT T_RESET T_SAYS T_WHY <<<"$1"; T_SERVICE="stackshot-$T_NAME.service"; T_TIMER="stackshot-$T_NAME.timer"; }
TIMER_UNITS=" "      # every pair's two names, wanted or not: --restart restarts none of them
for row in "${TIMERS[@]}"; do
    timer_row "$row"; TIMER_UNITS+="$T_SERVICE $T_TIMER "
    [ "$T_WANT" = 1 ] && USERU+=("$T_SERVICE" "$T_TIMER")
done
[ $MINUTE = 1 ] && USERU+=(stackshot-minute.service)
FRONTU=()      # installed by `units`, never enabled or started by this script
[ "$DOOR" = 1 ] && FRONTU+=(stackshot-frontdoor.service)
[ "$SIGNIN" = 1 ] && FRONTU+=(stackshot-signin.service)
[ -z "$SPLITTER_WHY" ] && FRONTU+=(stackshot-splitter.Caddyfile stackshot-splitter.service)
changed=()
BOARDU=()      # the per-board unit files this run made or checked, enabled and started with the rest
board_units() {   # board_units <minute|puller|both>: each other board's own runner and puller unit, from core/boards.py board_units() (the list tools/unit_freshness.py checks), rendered from the main board's templates
    local want="$1" rows b kind unit cfg tpl
    rows="$(STACKSHOT_CONFIG="$CONFIG" python3 -c 'import sys; sys.path.insert(0, sys.argv[1])
from stackshot.core import boards
rows, skipped = boards.board_units()
for r in rows: print("\t".join(r))
for n, why in skipped: print("skipped\t%s\t%s" % (n, why), file=sys.stderr)' "$CHECKOUT")" || { echo "  boards: not read; no per-board unit made" >&2; return 0; }
    while IFS=$'\t' read -r b kind unit cfg; do
        [ -n "$b" ] || continue
        case "$kind" in
            minute) [ "$want" != puller ] && [ $MINUTE = 1 ] || continue; tpl=stackshot-minute.service ;;
            puller) tpl=stackshot-puller.service ;;
            *) continue ;;
        esac
        BOARD_NAME="$b" BOARD_CONFIG="$cfg" put "$tpl" "$UNIT_DIR" "$unit"; BOARDU+=("$unit")
    done <<<"$rows"
}
put() {      # put <name> <dir> [file name, else <name>]  → installs when the rendered text differs
    local name="$1" dir="$2" file="${3:-$1}" tmp; tmp="$(mktemp)"; UNIT_DIR="$UNIT_DIR" render "$name" > "$tmp"
    [ -z "${BOARD_NAME:-}" ] || name="$file"      # one board's own unit (board_units): its file name is what is said and what a restart acts on
    if [ -f "$dir/$file" ] && cmp -s "$tmp" "$dir/$file"; then rm -f "$tmp"; echo "  $name: unchanged"; return 0; fi
    install -D -m 0644 "$tmp" "$dir/$file"
    rm -f "$tmp"; changed+=("$name"); echo "  $name: installed → $dir/$file"
}
front_units() {   # the front door's files for the tables the config has; what an earlier run installed and this config no longer asks for is said, and stays
    local n u stays="; the installed unit stays as it is"
    for n in ${FRONTU[@]+"${FRONTU[@]}"}; do
        if [ "$n" = stackshot-splitter.Caddyfile ]; then
            [ -d "$(dirname "$CADDYFILE")" ] || install -d -m 0700 "$(dirname "$CADDYFILE")"      # the directory the secrets are kept in: private when this makes it
            put "$n" "$(dirname "$CADDYFILE")" "$(basename "$CADDYFILE")"
        else put "$n" "$UNIT_DIR"; fi
    done
    if [ "$DOOR" = 0 ] && [ -f "$UNIT_DIR/stackshot-frontdoor.service" ]; then echo "  stackshot-frontdoor.service: skipped (the config has no [frontdoor] table)$stays"; fi
    if [ "$SIGNIN" = 0 ] && [ -f "$UNIT_DIR/stackshot-signin.service" ]; then echo "  stackshot-signin.service: skipped (the config has no [frontdoor_signin] table)$stays"; fi
    u="$UNIT_DIR/stackshot-splitter.service"
    case "$SPLITTER_WHY" in
        "") ;;
        absent) if [ -f "$u" ]; then echo "  stackshot-splitter.service: skipped (the config has no [frontdoor_splitter] table)$stays, and its own check refuses to start it"; fi ;;
        *) if [ -f "$u" ]; then echo "  stackshot-splitter.service: skipped ($SPLITTER_WHY)$stays, and its own check refuses to start it"
           else echo "  stackshot-splitter.service: skipped ($SPLITTER_WHY)"; fi ;;
    esac
    if [ ${#FRONTU[@]} -gt 0 ]; then echo "  front door units: never enabled or started by this script (systemctl --user enable --now <unit> is your step; docs/front-door.md)"; fi
}
front_restart() {   # a front door unit whose file changed is restarted only when it runs already: nothing here starts one
    local n u seen=" "
    for n in ${changed[@]+"${changed[@]}"}; do
        case "$n" in
            stackshot-frontdoor.service|stackshot-signin.service|stackshot-splitter.service) u="$n" ;;
            stackshot-splitter.Caddyfile) u=stackshot-splitter.service ;;
            *) continue ;;
        esac
        case "$seen" in *" $u "*) continue ;; esac
        seen="$seen$u "
        case "$(systemctl --user is-active "$u" 2>/dev/null || true)" in
            active|activating|reloading)
                if systemctl --user restart "$u"; then echo "  restarted $u"; else echo "  FAILED to restart $u" >&2; return 1; fi ;;
        esac
    done
}
linger_state() {   # yes | no | unknown: logind's own answer, else its flag file (loginctl knows no user that is neither logged in nor lingering)
    local v=""; command -v loginctl >/dev/null 2>&1 && v="$(loginctl show-user "$USER" -p Linger --value 2>/dev/null || true)"
    case "$v" in yes|no) echo "$v"; return ;; esac
    if [ -d /var/lib/systemd/linger ]; then [ -e "/var/lib/systemd/linger/$USER" ] && echo yes || echo no; else echo unknown; fi
}
ensure_linger() {  # the user units keep running without a login session and start at boot
    [ "$(linger_state)" = yes ] && { echo "  lingering: on for $USER"; return 0; }
    if command -v loginctl >/dev/null 2>&1; then
        if loginctl --no-ask-password enable-linger "$USER" >/dev/null 2>&1 || sudo -n loginctl enable-linger "$USER" >/dev/null 2>&1; then
            if [ "$(linger_state)" = yes ]; then echo "  lingering: enabled for $USER (the user units now run without a login session and start at boot)"; return 0; fi
        fi
    fi
    echo "  WARNING: lingering is off for $USER, so the user units stop at logout and do not start at boot. Run this once as root:  sudo loginctl enable-linger $USER" >&2
}
UNITS_SAYS="user units: $UNIT_DIR (systemctl --user, no sudo)"
case "$VERB" in
    render)   # byte-identical to what `units` installs: no separator after a single unit, a comment line between several
        echo "# $UNITS_SAYS" >&2
        first=1
        names="${ARGS[*]:-${SERVER[*]} ${USERU[*]} ${FRONTU[*]:-}}"
        prerender $names
        for n in "${ARGS[@]:-${SERVER[@]} ${USERU[@]} ${FRONTU[*]:-}}"; do for m in $n; do [ $first = 1 ] || echo "# ---------------- $m"; first=0; render "$m"; done; done ;;
    units|puller)
        if [ "$VERB" = units ] && [ "$FORCE_HOST" = 0 ]; then      # the server's units go on the server host only: checked once, first, before lingering or any unit is touched; one line and exit 1 on another box
            why="$(STACKSHOT_CONFIG="$CONFIG" python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); from stackshot.core import config as c; print(c.server_host_refusal())' "$CHECKOUT" 2>/dev/null)" || why=""      # a config that names no server host, or a check that cannot run, refuses nothing
            if [ -n "$why" ] && ! standby; then echo "refused: $why (a deliberate install here: --force-host)" >&2; exit 1; fi      # a read-only standby keeps its own path
        fi
        echo "checkout $CHECKOUT · config $CONFIG · user $USER · $UNITS_SAYS"
        ensure_linger
        xdg_repair                           # enabling lingering just now may have made the runtime directory
        user_manager_ok || exit 1            # both verbs drive user units: stop before anything is half-installed
        if [ "$VERB" = units ]; then
            sysunit="${STACKSHOT_SYSTEM_UNIT_DIR:-/etc/systemd/system}/stackshot.service"      # (tests point it elsewhere)
            if [ -f "$sysunit" ] && { systemctl is-enabled -q stackshot.service 2>/dev/null || systemctl is-active -q stackshot.service 2>/dev/null; }; then
                # a stackshot installed in the system scope, removed in an earlier change, is still live on this box: user units started beside it
                # would race it for the port, so nothing is installed. A read of the system manager, no sudo; its unit files left
                # disabled and stopped after the move are not mentioned.
                echo "refused: $sysunit is enabled or running — a stackshot installed in the system scope, which was removed; move it to user units first (https://github.com/howardpark-ai/stackshot/blob/main/INSTALL.md#an-instance-installed-in-the-system-scope), or the two servers race for port $PORT" >&2
                exit 1
            fi
            dropin=(); [ $PORTAL != 1 ] || dropin=(stackshot.service.d-portal-sync.conf)
            prerender "${SERVER[@]}" "${USERU[@]}" ${dropin[@]+"${dropin[@]}"} ${FRONTU[@]+"${FRONTU[@]}"}
            for n in "${SERVER[@]}"; do put "$n" "$UNIT_DIR"; done
            if [ $PORTAL = 1 ]; then
                tmp="$(mktemp)"; render stackshot.service.d-portal-sync.conf > "$tmp"      # the drop-in that starts the portal re-sync after the server
                if ! cmp -s "$tmp" "$UNIT_DIR/stackshot.service.d/portal-sync.conf" 2>/dev/null; then
                    install -D -m 0644 "$tmp" "$UNIT_DIR/stackshot.service.d/portal-sync.conf"
                    echo "  stackshot.service.d/portal-sync.conf: installed"
                else echo "  stackshot.service.d/portal-sync.conf: unchanged"; fi; rm -f "$tmp"
            else
                echo "  stackshot-portal-sync.service, stackshot.service.d/portal-sync.conf: skipped ([portal] account_id is empty)"
            fi
            [ $HUB = 1 ] || echo "  anchor-hub.service: skipped ([anchor_hub] enabled is not true)"
            for row in "${TIMERS[@]}"; do      # a pair this run does not want: one an earlier run installed goes, so its timer never fires into a refused or unwanted run
                timer_row "$row"
                [ "$T_WANT" != 1 ] || continue
                if [ -f "$UNIT_DIR/$T_TIMER" ] || [ -f "$UNIT_DIR/$T_SERVICE" ]; then
                    systemctl --user disable --now --quiet "$T_TIMER" 2>/dev/null || true
                    rm -f "${UNIT_DIR:?}/$T_TIMER" "${UNIT_DIR:?}/$T_SERVICE"
                    if [ "$T_RESET" = 1 ]; then systemctl --user reset-failed "$T_SERVICE" 2>/dev/null || true; fi
                    echo "  $T_TIMER, $T_SERVICE: disabled and removed ($T_WHY)"
                elif [ "$T_SAYS" = 1 ]; then
                    echo "  $T_TIMER, $T_SERVICE: skipped ($T_WHY)"
                fi
            done
            if [ $MINUTE = 0 ]; then       # not wanted: back at "inline" the server runs the runner again; on a standby `stackshot minute` exits 4 at its start, and a runner already running there is a writer the standby drop-in does not reach
                if [ -f "$UNIT_DIR/stackshot-minute.service" ]; then   # an installed unit goes, stopped first: a process cannot notice that its box became a standby, and a runner left running keeps the lock the server's own runner needs
                    if minute_remove; then
                        if [ "$MINUTE_OFF" = standby ]; then echo "  stackshot-minute.service: stopped, disabled and removed (this box is a read-only standby: a runner would write the board)"
                        else echo "  stackshot-minute.service: stopped, disabled and removed ([runner] process is not \"unit\"); the server runs no runner until it is restarted: systemctl --user restart stackshot.service"; fi
                    else      # still running: its file stays (a unit that is gone from disk but alive is one nobody can find), and the script ends with an error after the rest is installed
                        MINUTE_STUCK=1; echo "  stackshot-minute.service: its file is left in place, it could not be stopped; stop it (systemctl --user stop stackshot-minute.service), then run this again" >&2
                    fi
                elif [ "$MINUTE_OFF" = standby ]; then
                    echo "  stackshot-minute.service: skipped ([runner] process is \"unit\", but this box is a read-only standby)"
                else
                    echo "  stackshot-minute.service: skipped ([runner] process is not \"unit\")"
                fi
            fi
        fi
        for n in "${USERU[@]}"; do [ "$VERB" = units ] || [ "$n" = stackshot-puller.service ] || continue; put "$n" "$UNIT_DIR"; done
        if [ "$VERB" = units ]; then board_units both; else board_units puller; fi      # every other board's own runner and puller (a board made after the last run gets them now)
        if [ "$VERB" = units ]; then front_units; fi
        systemctl --user daemon-reload
        [ "$VERB" = units ] && { systemctl --user enable --quiet stackshot.service stackshot-reload.path 2>/dev/null || true; }
        [ "$VERB" = units ] && [ $HUB = 1 ] && systemctl --user enable --quiet anchor-hub.service 2>/dev/null || true
        [ "$VERB" = units ] && [ $MINUTE = 1 ] && systemctl --user enable --quiet stackshot-minute.service 2>/dev/null || true
        if [ "$VERB" = units ]; then      # arming a timer runs nothing: each timer's own schedule says when its service runs
            for row in "${TIMERS[@]}"; do
                timer_row "$row"
                [ "$T_WANT" = 1 ] || continue
                systemctl --user enable --now --quiet "$T_TIMER" 2>/dev/null || true
                case " ${changed[*]:-} " in *" $T_TIMER "*) systemctl --user restart "$T_TIMER" 2>/dev/null || true ;; esac      # a new schedule
            done
        fi
        systemctl --user enable --quiet stackshot-puller.service 2>/dev/null || true
        for n in ${BOARDU[@]+"${BOARDU[@]}"}; do systemctl --user enable --quiet "$n" 2>/dev/null || true; done
        if [ "$START" = 1 ]; then          # start what this verb runs, or restart it if it is running (covers --restart too)
            failed=()
            start() {   # start <name>
                if [[ "$1" == stackshot-minute.service || "$1" == stackshot-minute-*.service ]]; then systemctl --user reset-failed "$1" 2>/dev/null || true; fi      # past its start limit a plain restart is refused: clear the count first
                systemctl --user restart "$1" && echo "  started $1" || { echo "  FAILED to start $1" >&2; failed+=("$1"); }
            }
            if [ "$VERB" = units ]; then
                start stackshot.service; start stackshot-reload.path
                if [ $HUB = 1 ]; then start anchor-hub.service; fi
                if [ $MINUTE = 1 ]; then start stackshot-minute.service; fi      # after the server: it waits for /healthz only at its own start
            fi
            start stackshot-puller.service
            for n in ${BOARDU[@]+"${BOARDU[@]}"}; do start "$n"; done     # a board's own runner after the servers, as the main one
            if [ "$VERB" = units ]; then front_restart || failed+=("a front door unit"); fi
            if [ ${#failed[@]} -gt 0 ]; then echo "not started: ${failed[*]}" >&2; exit 1; fi
        elif [ ${#changed[@]} -gt 0 ]; then
            if [ "$RESTART" = 1 ]; then
                for n in "${changed[@]}"; do
                    case "$TIMER_UNITS" in *" $n "*) continue ;; esac   # a restart of a pair's service would run its job (cue an audit, push); the timers are re-armed above
                    case "$n" in
                        stackshot-reload.service|stackshot-portal-sync.service) ;;
                        stackshot-frontdoor.service|stackshot-signin.service|stackshot-splitter.service|stackshot-splitter.Caddyfile) ;;   # front_restart below: only one that runs already
                        stackshot-minute.service|stackshot-minute-*.service) systemctl --user reset-failed "$n" 2>/dev/null || true; systemctl --user restart "$n" && echo "  restarted $n" ;;   # reset-failed first: past its start limit a plain restart is refused
                        *) systemctl --user restart "$n" && echo "  restarted $n" ;;
                    esac
                done
                front_restart || exit 1
            elif [ "$QUIET_HINT" = 0 ]; then
                echo "changed, not restarted: ${changed[*]}  (rerun with --restart, or restart them yourself)"
            fi
        fi
        [ $MINUTE_STUCK = 0 ] || { echo "not finished: stackshot-minute.service is still running" >&2; exit 1; } ;;
    minute-off)   # the minute unit stopped, disabled and removed, whatever the setting says: deploy.sh runs it before a rollback to a commit from before this unit, whose own deploy.sh knows nothing of it
        if [ ! -f "$UNIT_DIR/stackshot-minute.service" ]; then      # the file first: with nothing installed there is nothing to stop, and no systemctl is needed to say so
            echo "  stackshot-minute.service: not installed"
        elif ! command -v systemctl >/dev/null 2>&1; then      # fail closed: a unit file that cannot be stopped is not removed
            echo "  stackshot-minute.service: its file is left in place, it could not be stopped: systemctl is not available" >&2; exit 1
        else
            user_manager_ok || exit 1
            minute_remove || { echo "  stackshot-minute.service: its file is left in place, it could not be stopped; stop it (systemctl --user stop stackshot-minute.service), then run this again" >&2; exit 1; }
            systemctl --user daemon-reload
            echo "  stackshot-minute.service: stopped, disabled and removed"
        fi ;;
    *) sed -n '2,/^set -euo/{/^set -euo/!p}' "$0"; exit 2 ;;
esac
