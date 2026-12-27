# Notes on the live switch scripts

What this page covers: the module notes of `tools/frontdoor_switch.py` and of the four commands of a live switch to the front door. The overview of
the commands is in [front-door.md](front-door.md#the-live-switch-scripts). Back to [Install](install.md).

## tools/frontdoor_switch.py

tools/frontdoor_switch.py: what the four scripts of a live switch to the front door share. Standard library only (Python 3.11+). Not a command.

The commands, all described in docs/front-door.md, "The live switch scripts":
```text
  tools/frontdoor_preflight.py   the list that has to hold before the first step; read-only
  tools/frontdoor_snapshot.py    the snapshot (the way back) and the front door's secrets and members file
  tools/frontdoor_cutover.py     the cut-over as one run: it stops at the first failed check, and from the board's restart on it brings the board back by itself
  tools/frontdoor_undo.py        the way back to the single-user board on its old port
```

Every script that writes is a dry run unless it is given --apply, and none asks a question: what a person has to look at is printed as MANUAL lines, and
the exit code says so. No script commits or pushes anything. A secret value is never printed, never an argument of a program and never part of a message.

Environment:
```text
  STACKSHOT_CONFIG              the instance's stackshot.toml (required)
  FRONTDOOR_PUBLIC_URL          the public address of the board (https://...); required by --apply of the cut-over and the undo
  FRONTDOOR_BACKUP_DIR          a folder of the board's daily backups (pre-flight, when --backup-dir is not given)
  FRONTDOOR_BACKUP_LOG          the log of a backup job that keeps its copy elsewhere (pre-flight, when --backup-log is not given)
  FRONTDOOR_SNAPSHOT_ROOT       the folder the snapshots go into (default ~/.local/share/stackshot-runs/frontdoor-switch)
  FRONTDOOR_SECRETS_DIR         the folder of the front door's secrets (default ~/.config/stackshot/frontdoor)
  FRONTDOOR_SWITCH_CHECKOUT     the checkout whose install.sh, release.sh, git history and Python are used (default: the one this file is in)
  FRONTDOOR_SWITCH_PYTHON       the command that runs the front door's Python (default: uv run in that checkout with the server extra)
  FRONTDOOR_SWITCH_WINDOW       seconds from the first restart within which the cut-over's checks and, when one fails, the way back end (default 300)
  FRONTDOOR_SWITCH_RESERVE      the end of that window kept for the way back: the checks have the rest (default 90, never more than half of the window)
  FRONTDOOR_SWITCH_CHECK        seconds one check of the cut-over is asked again before it counts as failed (default 30)
  FRONTDOOR_SWITCH_UNDO_WINDOW  seconds a person's run of the undo waits for the board's answers (default 120)
  FRONTDOOR_SWITCH_POLL         seconds between two asks (default 1)
```
A number of seconds above 300 is read as 300; one that is not above 0, or no number, is refused.

## tools/frontdoor_preflight.py

tools/frontdoor_preflight.py: what has to hold before the first step of a live switch to the front door. Read-only: it changes nothing of the board,
its config or its units, so it has no --apply. One thing it may write: it reads the config notes through `uv run` in the checkout, which first brings that
checkout's Python environment up to date when it is behind (FRONTDOOR_SWITCH_PYTHON names another command).

    python3 tools/frontdoor_preflight.py (--backup-dir DIR | --backup-log FILE) [--baseline FILE] [--confirm NAME ...]

One line per check. PASS or FAIL for what the script reads itself; MANUAL for what only a person can see, until --confirm NAME says it holds:
```text
    go            the owner's go for the switch is given
    token-choice  the owner's answer on accept_portal_token is written down
    ssh           a second ssh session to the board's machine is open
    signed-in     the owner is signed in on a second device
    no-long-call  no long tool call is running (the front door's replay window is 300 s)
```

Where today's backup of the board shows (one of the two at least; with both, either one passes the line), "today" being in [instance] timezone:
--backup-dir (or FRONTDOOR_BACKUP_DIR) is a folder of the board's daily backups: the newest file there is not empty and dated today.
--backup-log (or FRONTDOOR_BACKUP_LOG) is the log of a backup job that keeps its copy elsewhere, one line a run, tab-separated: the time (ISO 8601 with
its UTC offset), the job, ok|skipped|failed, the bytes sent, a note. The last line of the job "stackshot" is ok, of more than 0 bytes and dated today.
Only the log is read: the copy itself is not fetched or checked. Neither the cut-over nor the way back reads a daily backup, so none has to be on this machine.
--baseline is a saved list of the config notes to compare with; without it the notes are printed (the snapshot script saves them as the baseline).

Exit 0: every line passes. 1: a check failed. 2: the script cannot run. 3: every check passes and MANUAL lines are left.

## tools/frontdoor_snapshot.py

tools/frontdoor_snapshot.py: before a live switch to the front door, the snapshot (the way back) and the front door's secrets and members file.

    python3 tools/frontdoor_snapshot.py --expect MEMBERS,ALIASES,ADDRESSES [--data PATH ...] [--apply]

Dry run by default: it prints the plan and writes nothing. With --apply it checks the member list, then does the snapshot, then the secrets, and reads
both back. One run of the scripts that write goes at a time (a lock).

The member list is checked before anything is written: the members.json that will be used (the one that is there, else the one to be made) has to hold
--expect's number of members, aliases and addresses, and the front door has to read every entry of it. When it does not, nothing is written.

The snapshot is a new folder (700, files 600) under FRONTDOOR_SNAPSHOT_ROOT, named by the time in [instance] timezone; an existing folder is never written into:
```text
  board.tar.gz       tar of the data folders: [paths] repo and [paths] state, or each --data PATH. A data folder that is a link is followed to the real
                     folder. A link inside them that leads outside them is refused (the archive would hold the link alone): give each folder it leads to
                     with --data too. Two data folders that would get the same name in the archive (or one inside the other's) are refused: unpacking
                     would put one over the other. tar's exit 0 or 1 (a file changed while read) passes
  <the config file>  a copy of STACKSHOT_CONFIG, which has to be the single-user config: the cut-over's way back runs the board on it
  stackshot-head     the checkout's commit
  config-notes.txt   the config notes as they are now: the cut-over refuses a note that is not in this list
  snapshot-complete  written last, only when every check of the snapshot passed: the cut-over refuses a snapshot without it
```
The archive is read back with its listing thrown away (a listing would show the names of sign-in files), and every file that was in the data folders both
before and after tar ran has to be in it.

The secrets go into FRONTDOOR_SECRETS_DIR (700, files 600). identity.key and verify.key (48 random bytes, base64) and members.json (the board's members as
the board itself reads them: [[members]], else [instance] owner and owner_aliases and [auth] allowed_emails; board `main`) are made when missing and KEPT
when there: to make them again, remove them first. Each member the config gives has to reach the board `main` through a members.json that stays.
board-token is the board's machine token of <paths.secrets>/oauth.env, copied again on each run; a board-token that is also another file (a link to
oauth.env, to a key, or to a file the config names) is refused. Only counts and lengths are printed. The printed undo removes only the files this run
made. `stackshot frontdoor-token --check` needs the [frontdoor] table: it is run here when the config has one, and the cut-over runs it before the restart.

A signal that asks the run to end (an interrupt, a hangup, a termination) ends the program it runs and prints the undo lines of what it made.

Exit 0: the plan (dry run), or every read-back, passes. 1: one failed, or another run holds the lock. 2: the script cannot run.

## tools/frontdoor_cutover.py

tools/frontdoor_cutover.py: the cut-over of a live switch to the front door, as one run.

    python3 tools/frontdoor_cutover.py --snapshot DIR [--apply]

DIR is the folder tools/frontdoor_snapshot.py made. Dry run by default: only reads, nothing written. It asks no question and commits and pushes nothing.
The one config save of the cut-over is made and pushed first; run this within five minutes of it (the journal check below looks back five minutes).
One run of the scripts that write goes at a time (a lock).

BEFORE THE RESTART, stopping at the first failed check and restarting nothing:
```text
  nothing answers on 8021 yet (a run after a switch that was made changes nothing)
  the release hold is on with 15 minutes or more left, the release queue is empty, no release runs
  the snapshot holds a single-user config that this code can load, its notes and its archive, passed its own checks and is from the last 24 hours; no
  override of an earlier way back is in place
  the saved config is put aside for the way back
  the config is pulled; it holds the cut-over's settings; it has no config note the snapshot's list does not have
  the front door holds the board's machine token; `./install.sh units`
  the journal of the board's current run says server.port waits for the next restart; the board still answers on its old port
  the test splitter is disabled and stopped
  the failed state of the board and the minute runner is cleared (a unit that hit its start limit would refuse the restart)
  right before the restart: the release hold is still on, and no release runs
```

FROM THE BOARD'S RESTART, where the window of 300 s starts. The checks below have its first 210 s; the last 90 s are kept for the way back. The first
check that fails, or a checks' time that runs out, or any error or signal in this part, brings the board back by itself (tools/frontdoor_undo.py, on the
saved config; no person needed, no data touched), each of its calls held to what is left of the window:
```text
  the board and the minute runner are restarted
  health on 8021, 8030 and 8031; a call to the board without the front door is refused (403)
  the splitter is enabled and started; the portal sync is restarted; `stackshot.frontdoor.check --installed` passes
  health on 8020 and the public address; a call without a sign-in is refused (401) on both
```

Checks only a person can make are printed as MANUAL lines with the time they are due and the command that undoes the switch.

Exit 0: the dry run's checks pass. 3: every automated check passes, MANUAL checks are pending. 1: stopped before the restart. 2: the script cannot run.
4: a check failed after the restart and the board is back on its old port. 5: it failed and the way back did not complete: a person is needed now.
A run that is killed with SIGKILL, or whose machine goes down, brings nothing back: run the undo script then. Give the run 15 minutes before any outside timeout.

What the 300 s bound: this script's own waiting, each program it runs being ended at its limit. systemd goes on with a job whose `systemctl` call was ended,
and the checks a person makes, and a run of the undo by a person, are not bounded by it.

## tools/frontdoor_undo.py

tools/frontdoor_undo.py: the way back from a live switch to the single-user board on its old port.

    python3 tools/frontdoor_undo.py [--apply] [--saved] [--snapshot DIR] [--end-hold]
    python3 tools/frontdoor_undo.py [--apply] --drop-saved

Dry run by default: it prints what it would do and writes nothing. It asks no question. It commits and pushes nothing. With --apply it ignores the signals
that would end it (an interrupt, a hangup, a termination, quit, the user signals) from before its first change to its end, so a dropped terminal leaves no
half of a way back; each program it runs has a time limit. One run of the scripts that write goes at a time (a lock). Which way it goes is read from the
config on disk (STACKSHOT_CONFIG):

THE CONFIG IS REVERTED (the commits of the switch are reverted, pushed and pulled)
```text
  The checkout's code has to load the config (`python -m stackshot.core.config check`). When it does not, nothing is changed: fix the config, or run this
  with --saved (and --snapshot DIR when there is no saved copy that such a run would take).
  1  the splitter is disabled; it runs on until step 4
  2  an override of an earlier run is removed
  3  `./install.sh units`. When step 2 or 3 fails, nothing is restarted and the override is put back
  4  the splitter is stopped. When it still runs afterwards, nothing is restarted and the override is put back
  5  the board is restarted; it answers on its old port
  6  the minute runner and the portal sync are restarted
  7  the board answers on the public address
  When the board does not come up on this config (step 5) and there is a saved copy to run on (below), it is put on the saved copy.
```

THE CONFIG STILL SHOWS THE SWITCH (the cut-over runs this by itself after a failed check), or --saved is given
```text
  The board comes back on a SAVED copy of the single-user config: the one the cut-over put aside from the snapshot, or the one in --snapshot DIR. A saved
  copy that no unit reads and that is more than a day old may be left from an earlier switch: it is refused, and --snapshot DIR is asked for. A person's
  run also refuses a saved copy that the checkout's code cannot load.
  1  the saved copy is put where the units are to read it
  2  the splitter is disabled and stopped
  3  a drop-in for the same three units points STACKSHOT_CONFIG at the saved copy (it holds across a reboot, and `install.sh units` leaves it)
  4  the board is restarted; it answers on its old port
  5  the minute runner and the portal sync are restarted
  6  the board answers on the public address
  A person still has to revert the commits of the switch (or fix the config on disk), push and pull, run this script again (it removes the override) and
  end the release hold. These steps are printed on every end of this way, a failed one included.
```

The cut-over's own run does not refuse: when the config on disk cannot be loaded, its units cannot be set up for it, or the board does not come up on it,
it takes the saved copy.

NO DATA IS RESTORED OR REMOVED, either way: the board's records stay as they are, with everything written since the snapshot. The snapshot's archive
is not used.

--drop-saved removes the saved copy of a switch that is kept. It is refused while an override makes a unit read the copy.

When the cut-over runs this, every program is held to what is left of the cut-over's window, and the portal sync's restart is asked for and not waited for.

Exit 3: reverted config, the automated checks pass, MANUAL checks are left. 4: the board is back on the saved config (--saved, a config that still shows
the switch, or one it did not come up on); the revert or the fix is left.
5: a step or a check failed, a person is needed now. 1: refused (no config the board can come back on, or another run holds the lock), nothing changed.
2: the script cannot run. A dry run exits 0, or 1 when it would refuse. FRONTDOOR_PUBLIC_URL is required with --apply (not with --drop-saved).
