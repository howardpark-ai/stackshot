# Install

What this page covers: the three install commands in one place, with a pointer to the full walk-through. Back to the [README](../README.md).

[INSTALL.md](../INSTALL.md) walks a second person from an empty Linux box to the first item, with three commands as the steps:
`bin/stackshot setup` writes the config, the data repository, the secrets and the units; `bin/stackshot doctor` checks the instance and starts the server once the Google OAuth client is filled in; `bin/stackshot client install` adds the Claude Code hooks (on another machine it also stores the machine's token and starts its puller). `doctor` counts a page hook as present when it is in `~/.claude/settings.json` or in the `hooks/hooks.json` of the enabled stackshot Claude Code plugin (`stackshot@<marketplace>` in `enabledPlugins`, found through `~/.claude/plugins/installed_plugins.json`); a plugin that is installed but disabled does not count.
`setup` writes the person who uses the board as one `[[members]]` table (`name` from `--owner`, `emails` from `--emails`), the form [Members](configuration.md#members) describes; a config that still has the old keys `[instance] owner`, `owner_aliases` and `[auth] allowed_emails` keeps working, read as one member, and the start and `doctor` say to write `[[members]]` instead.
Between them come the Google OAuth client, the HTTPS front and the claude.ai connector; the Windows client is described in [docs/windows.md](windows.md).
The scripts that move a running board behind the front door have their notes in [docs/frontdoor-switch-scripts.md](frontdoor-switch-scripts.md).

## Updating an install that lists agents on its pages

The project record is the only place agents are read from; a page's `agents:` block is ignored. If yours lists agents only there, run this once before updating, on the box that holds the record:

```sh
python3 stackshot/tools/strip_page_agents.py --apply --seed
```

It lists the missing agents in the record, then removes the blocks (a dry run without `--apply` shows what it would do). A sub-page's agents are never seeded: list those on the project with `tools/project.py agent-add`.

## What install.sh installs

`./install.sh` renders the units for this checkout and installs them. `setup` runs it; this section is what the script's own usage text leaves out.

install.sh — render stackshot's systemd units for this checkout and install them. The templates in units/*.in carry no path of any one machine: @CHECKOUT@ (this directory), @CONFIG@ (the instance config, config.py's answer, which stackshot-reload.path watches), @HOME@, @UV@, @PORT@ (server.port), @TZ@ (instance.timezone) @AUDIT_AT@ ([audit] at, HH:MM or a list of them) and @AUDIT_PROJECT@ ([audit] project) are filled in here; the splitter's own (its ports, addresses, identity header, program and Caddyfile path) come from stackshot/core/frontdoor_splitter_config.py.

Every unit is a user unit under ~/.config/systemd/user, driven with systemctl --user, and nothing here calls sudo: the server, its reload watcher and the portal sync are written for the user manager (no User= line, WantedBy=default.target, no Wants=network-online.target, the reload service reloads the server with systemctl --user), as the puller and anchor-hub always were. Lingering keeps them running without a login session and starts them at boot. The system scope under /etc/systemd/system was removed in an earlier change: a config that still says [units] scope = "system" (or names a removed [client] mode) is refused by config.py, and so by this script, with one line; and `units` refuses while a system-scope stackshot.service is still enabled or running on the box, so user units are never started over a live system instance (how such an instance moves: https://github.com/howardpark-ai/stackshot/blob/main/INSTALL.md#an-instance-installed-in-the-system-scope).

Lingering: `units` and `puller` both make sure lingering is on for the user: when loginctl says it is not, they try `loginctl enable-linger <user>` (on systemd 255 or later polkit allows set-self-linger, so a user may switch it on for their own account), then `sudo -n loginctl enable-linger <user>`, and otherwise print a WARNING with the one command root runs once: `sudo loginctl enable-linger <user>`. Without it the user units stop at logout and do not start at boot.

XDG_RUNTIME_DIR (a follow-up fix): units/scope.sh points it at /run/user/<uid> when a shell that is not a login left it unset and that directory exists; when `systemctl --user` still cannot reach the user manager, units and puller stop before installing anything and say what to do.

### The verbs

```
  ./install.sh units              render and install the instance's units: stackshot.service, stackshot-reload.{service,path}
                                  and stackshot-puller.service, plus stackshot-portal-sync.service and its drop-in only when
                                  [portal] account_id is set, anchor-hub.service only when [anchor_hub] enabled = true, and
                                  stackshot-audit.{service,timer} only when [audit] enabled = true (the timer enabled and
                                  started: it only arms the schedule, the audit, or its cue in mode "agent", runs at [audit] at: one unit for the machine, which audits every board of the registry; `at = "hourly"` is every hour),
                                  stackshot-memo-files-clean.{service,timer} on every box unless the run has STACKSHOT_READ_ONLY=1 (the daily pass over the memo-box files; the timer enabled and started, the service never started here),
                                  stackshot-unit-freshness.{service,timer} on every box unless the run has STACKSHOT_READ_ONLY=1 (every 10 minutes: which commit each server unit runs, against the last-good record; the timer enabled and started, the service never started here),
                                  stackshot-health.{service,timer} on every box unless the run has STACKSHOT_READ_ONLY=1 (the board health check every 30 minutes over every board of the registry; the timer enabled and started, the service never started here),
                                  stackshot-stale-waits.{service,timer} on every box unless the run has STACKSHOT_READ_ONLY=1 (the stale-waits check over every board of the registry, at 09:10 and 21:10; the timer enabled and started, the service never started here),
                                  stackshot-standby-push.{service,timer} only when [standby_copy] push_to is set (the timer enabled and
                                  started, the service never started here: a start is a push), removed when it is empty,
                                  stackshot-pages-mirror.{service,timer} only when [pages] mirror_source and mirror_checkout are both set (the timer enabled and started, the service never started here; docs/pages-mirror.md),
                                  and stackshot-minute.service only when [runner] process = "unit" (the default, so unless "inline" is set) on a box that is not a read-only
                                  standby (the minute set's runner as a process of its own; "unit" is the default, so it is installed unless [runner] process = "inline" is set)
                                  The front door's own (docs/front-door.md), after those and only for the tables the config has: stackshot-frontdoor.service ([frontdoor]), stackshot-signin.service
                                  ([frontdoor_signin]), and stackshot-splitter.service with its Caddyfile (~/.config/stackshot/splitter.Caddyfile) when [frontdoor_splitter] and the tables it points at allow
                                  a splitter: never while [server] port gives the board the splitter's port. These are installed and NEVER enabled or started here, --start included: enabling them is a
                                  person's own step (systemctl --user enable --now ...). With --restart or --start one whose file changed is restarted only when it already runs. A config without the tables
                                  changes nothing of the install; a unit an earlier run installed is never removed, and the installed splitter's own check (ExecStartPre) refuses a start the config no longer allows.
  ./install.sh puller             the puller's user unit alone (a box that only fetches; never sudo)
                                  stackshot-personal-boards.{service,timer} with [board_create] personal_job = true (the timer enabled and started)
  ./install.sh render [name]      print the rendered unit(s), install nothing (no name: the units `units` would install, the splitter's Caddyfile among them);
                                  the unit directory goes to stderr
  options: --checkout DIR  --config FILE  --restart (restart the units whose file changed; otherwise only say which)
           --start (after enabling, start the long-running units of this verb, or restart them if running; how setup
           brings a fresh box up)  --quiet-hint (do not print the "changed, not restarted" hint; setup's own next line says
           why the server is not started)  --force-host (see below)
```

### The server host, restarts and removals

The server host (`units` only): the server's units belong on the box the instance's server runs on, and `units` refuses on any other, in one line on stderr, exit 1, before it touches lingering or a unit. The config names that host in [release] deploy_ssh (a name, an alias or user@host, or a host word: the host the server runs on, for a box that only runs release.sh) and says "not here" with [server] box = false; stackshot/core/config.py server_host_refusal() decides. A host that names this box (its own name or short name, or a loopback name or address) is the server host. A config that names no server host (deploy_ssh empty, [server] box unset or true) refuses nothing, as before. A read-only standby (units/scope.sh standby()) keeps its own path and is never refused. --force-host skips the check, for a deliberate install on another box (a server moved there before its config says so). deploy.sh, `stackshot setup` and `stackshot doctor` pass it: they run on the server host by nature. The check makes no lookup of its own (an ssh alias or a non-loopback address of this box is not recognized), a host word whose lookup does not resolve refuses, a deploy_ssh naming another box wins over [server] box = true, and a check that cannot run (a config it cannot read) refuses nothing. `render`, `puller` and `minute-off` are not checked: they install no server unit.

Installing never restarts anything unless --restart or --start is given: deploy.sh restarts the server, the minute runner, anchor-hub and the puller when a change touches them (the reload path only reloads the config file). A unit whose rendered text is unchanged is left alone, so running this twice does nothing the second time. Enables each unit it installs. A unit whose condition is off is skipped, never removed or disabled: an existing one stays as it is. Two exceptions. The audit's pair: with [audit] enabled = false a timer installed by an earlier run is disabled and stopped and both files are removed, since a timer left behind would fire every day into a cue the server refuses. Its service is never restarted here: that would cue an audit. The standby push's pair is handled the same way, on [standby_copy] push_to: installed only when it is set, an installed pair disabled, stopped and removed when it is empty, and its service never restarted here (that would push). The pages mirror's pair (stackshot-pages-mirror.{service,timer}) is handled the same way, on [pages] mirror_source and mirror_checkout: installed only when both are set, an installed pair disabled, stopped and removed when either is empty, and its service never restarted here (that would run a mirror pass). And stackshot-minute.service: with [runner] process back at "inline" (a value that is neither "inline" nor "unit" counts as inline), or on a box that is a read-only standby, the unit an earlier run installed is stopped, disabled and removed. At inline so a runner left running does not keep the lock the server's own runner needs; on a standby because its read-only state is read from the environment at a start only, so a runner that is already running cannot notice the change and would go on writing the board (the standby's drop-in reaches stackshot.service alone, and `stackshot minute` exits 4 on a standby only when it is started). The stop comes first and the file is removed only once the unit is off: when `disable --now` fails it tries `stop` and `disable` apart, and a unit that is still running after that keeps its file, the failure is printed on stderr, the other units are installed all the same, and the script exits 1 at its end (a unit removed while it runs would be left running with no file to stop it by). A failed state the unit leaves (a tripped start limit) is cleared with reset-failed after the removal, so it does not linger as "not-found failed". ./install.sh minute-off         stop, disable and remove stackshot-minute.service whatever the setting says (deploy.sh's rollback to a commit from before the unit, whose own deploy.sh knows nothing of it); exit 1 and the file kept when it cannot be stopped (or when systemctl is missing and the file exists); "not installed" and exit 0, with no systemctl needed, when there is nothing to remove CPUWeight=50 in the unit is ignored where the cpu controller is not delegated to the user manager (systemd then logs nothing and the weight does not apply); Nice=10 does.
