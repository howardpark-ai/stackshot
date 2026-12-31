# The deploy timer

`stackshot-deploy-timer.timer` lets the server host deploy `main` by itself once a person has allowed the commit, with no release session and no test run on the server. It is off by default and only root installs it.

## Who runs what

| What | Account | Where |
| --- | --- | --- |
| the gates, the allows, the settings, the state, the program itself | root | `/usr/local/lib/stackshot-deploy/`, `/etc/stackshot-deploy/`, `/var/lib/stackshot-deploy/` |
| `deploy.sh`, git in the server's checkout, the board and live checks, `client.py`, `alarm_cmd`, `notice_cmd` | the server account | the server's checkout |

The timer is a system unit, apart from the server's own units. For each step that touches the checkout it starts a new process as the server account, with an environment of its own, and takes back only what that account says happened. Root never imports from the checkout and never runs git, a hook or a script there; the gates read a bare repository of the timer's own, fetched from `repo_url`. The one exception to what the gates read is the server's review verdicts (below), which the server account answers. Deployed code therefore cannot write an allow or change the timer, unless the server account can act as root (the known gap below). It can still misreport its own deploy and checks, and what it can do to its own server is not limited by this.

Each tick and each `allow` refuses when a file the timer relies on is owned by anyone but root, is writable by a group or everyone (a folder above it too), or has an access list; when the token file is readable by others; or when the server account is root.

**Known gap.** A server account that has a `sudo` rule, or is in `sudo`, `wheel`, `admin`, `docker`, `lxd`, `incus-admin` or `disk`, can act as root, so deployed code could write an allow. This stops nothing: the installer, `check`, `allow` and each tick print a warning that says so and write it to the system log. An account without those rights closes the gap.

## Installing it

As root on the server host. The server account keeps its checkout and its user units as they are.

    apt install git python3                       # python3 3.11 or later
    git clone https://github.com/howardpark-ai/stackshot.git /usr/local/src/stackshot-deploy
    git -C /usr/local/src/stackshot-deploy checkout <a reviewed commit>
    /usr/local/src/stackshot-deploy/tools/deploy_timer_install.sh <server user> <server checkout> <server config>
    editor /etc/stackshot-deploy/settings.toml    # enabled = true, board_url, two names in alarm_to
    editor /etc/stackshot-deploy/record-key       # the deployer's key (The release state record)
    stackshot-deploy check
    systemctl enable --now stackshot-deploy-timer.timer

A merged change to the timer does nothing until root pulls in that clone and runs the install script again. Stop releasing with `release.sh` from another machine: that machine's pauses and holds are not seen here.

No GitHub token is needed: with `/etc/stackshot-deploy/token` empty the runs, jobs and PR comments of the public repository are read anonymously. A token that only reads this repository (mode 0600) raises GitHub's limit from 60 reads an hour per address.

The people who allow commits need their own login on the server with `sudo`, never the server account.

## Allowing a commit

    ssh <server> sudo stackshot-deploy facts <full commit id>
    ssh <server> sudo stackshot-deploy allow <full commit id> --reader <PR>=<session> [--reader <PR>=<session> ...]

Both print, for each merged PR since the live commit, who opened it and every `verify: PASS` comment that covers its diff (the account, the time, the head, the reader you gave and what else the comment says), then the listed paths touched and whether a database changes.

`allow` records the yes only when every merged PR in that range has each of these, and otherwise refuses and names what is missing:

- a PASS comment whose one line names the PR's merged head; `PASS+NOTES` counts as `PASS`, and a PASS that names an earlier head does not count, even for the same diff:

      verify: PASS patch-id=<40 hex> head=<the PR's merged head, 40 hex>

- where the server lists the repository in `[review_verdicts] repos`, the server's PASS as well (see *The server's verdicts*);
- a `--reader <PR>=<session>` from the person allowing; the session is one word of letters, digits, `.`, `_` or `-`, starting with a letter or digit.

`facts` ends each range with the `--reader` words `allow` needs. A `--reader` for a PR that is not merged in the range is refused. The readers are recorded in the allow's file, which only root writes, and printed on that PR's PASS lines.

The command does not judge who the reader is: the comments are written by shared accounts, so it takes the name from whoever allows. That person checks that the reader is not the author, that a path on `.github/second-review-paths` had two readers, and the database changes.

An allow is for one commit and is spent when its deploy starts (not before the release state record says `unclear`), whatever the outcome; a newer allow or deploy removes the unused allows of older commits. The tick deploys the newest allowed commit on main's own line ahead of the live one, so a merge after the allow does not undo it. With none allowed it asks once, by alarm, for main's head, without saying that its runs passed: `facts` reads that.

## What a tick does

It runs `tools/deploy_timer.py`. It reads GitHub only when `main` is ahead of the server and a commit of it is allowed (without an allow it asks for one, from its own git, whatever that commit's runs say). It deploys only when all of these hold:

- the stop switch is off, and `release.sh` has no hold or deploy pause on this box;
- GitHub's merge queue built that very commit (a `merge_group` run on a `gh-readonly-queue/main/` branch) and its required job `suites` passed;
- main's own push run passed on it (a run not done yet: it is looked at again, see *Reading GitHub*);
- the commit has not failed here before, and was not rolled back by hand (a `last-good` that names no commit of main refuses the deploy);
- every merge since the live commit has a standing `verify: PASS` (judged as `tools/review_gate.py` does);
- where the server lists the repository, every merge since the live commit has the server's PASS (*The server's verdicts*);
- the commit is allowed.

The deploy itself is the deploy unit's: `deploy.sh`, the boards asked before and after, a rollback when it fails and `last-good`. The record is `/var/lib/stackshot-deploy/deploy-record.jsonl`. No request ref is read.

The live commit is kept in `/var/lib/stackshot-deploy/live`, so what an allow covers does not depend on what the checkout reports. After a release by hand, remove that file; the next tick takes the checkout's commit.

## The server's verdicts

For a repository named in `[review_verdicts] repos` of the server's config, `allow` and the tick that deploys also need the server's PASS for every merged PR between the live commit and the new one, judged as `release.sh` judges a merged PR (`tools/review_gate.py`, *The server's verdicts* in [tool-notes.md](tool-notes.md)). No PASS, a FAIL or UNCLEAR, a record or config that cannot be read, a question that cannot be asked, and a commit that is no PR merge deploy nothing; the tick sends one alarm for that commit. A repository that is not listed needs none. `[release] review_verdicts` of `release.sh` is not read here.

The installed root-owned `review_gate.py` judges. The list and the verdict record are the server account's, so the question runs as that account, with its checkout's `config.py` and `core/review_verdicts.py`, and root takes its answer:

| Root now takes into account | Who can write it |
| --- | --- |
| the server's config file (`[review_verdicts] repos`, `[paths] state`) and any base it includes | the server account, root |
| `review-verdicts.jsonl` in the server's state folder | the server account (the server appends what the reviewer's key sends), root |
| `stackshot/core/config.py`, `stackshot/core/review_verdicts.py` and what they import, in the server's checkout | the server account, root |

So a server account that is taken over, or deployed code, can unlist the repository or forge a PASS. The verdicts therefore add a refusal against a missing or failed review and are no guard against the server account: the allow, which only root writes, stays that guard.

## Reading GitHub

| When | Reads |
| --- | --- |
| nothing to deploy, or no allow | none |
| an allowed commit that is not ready | 5, and 2 per merged PR once the runs passed; then none for 10 minutes, or 90 seconds per read if longer (under 40 an hour). A new `allow` looks at once |
| the tick that deploys | 7, and 2 per merged PR |
| `facts` or `allow` | 5, and 2 per merged PR |

A PR with over 100 comments costs one more read per 100. A rate limit or an outage passes nothing: the tick waits, and one alarm says so for each live commit. An allowed step of more than about 25 merged PRs does not fit in 60 reads: allow an earlier commit first, or add a token.

A PR's comments are public, so anyone can write one. A verdict counts by the account GitHub records for it (type and numeric id), never by its text or login, as `tools/review_gate.py` judges; every page is read, and a PR with more than 500 comments is refused. GitHub may serve an anonymous reader an answer up to about a minute old.

## After a deploy

The tick runs `tools/live_check.py` against the public site.

| Result | What happens |
| --- | --- |
| pass | each merged PR's items are settled and get their live line (`client.py released`) |
| the deploy or the check fails (a check that does not end counts) | back to the commit that was live before, an alarm, and that commit is not tried again |
| a database change failed | no rollback: the timer stops and sends an alarm |
| the rollback fails | the timer stops and sends an alarm; the tick after `resume` tries it again |
| the public check fails after a rollback | an alarm |
| a board cannot be vouched for | the timer stops and sends an alarm |
| a lesser fault, or the check cannot run | the deploy stays, and an alarm |

A deploy that stays and changed what sessions are told (the tool text snapshot, a write rule, the audit rubric) sends `release.sh`'s notice through the server's `[fleet] notice_cmd`. Where the server account does not have that command, no notice is sent and one alarm says so.

A tick that was killed before the checkout moved gives nothing up: it spends the allow and sends an alarm. One killed later, before it saved the check's verdict, counts the deploy as failed at the next tick: it goes back and checks the boards and the public site. When that is not done it stops, sends an alarm and tries again after `resume`; a database change is not rolled back. A state file (`record.json`) that is empty, cut short or unreadable stops every tick with an alarm.

A database change is a change to `stackshot/registry/migrations/`, `stackshot/service/migrations.py`, `stackshot/service/canvas_migrate.py`, `stackshot/registry/db.py` or a `db_paths` glob. The timer applies no migration.

A failed fetch, a busy deploy lock or `deploy.sh` refusing without moving the checkout spends the allow and sends an alarm; the commit may be allowed again.

## The release state record

The server keeps what a VM reads before it queues a change: `POST /client/vm-release-state`, `{"paused", "last"}` ([client-contract.md](client-contract.md), "Release state"). The timer is its only writer. `release.sh` writes none.

To set it up, the server must already run a version with the route. On the server box, as the server account, mint a client whose name ends `-deployer` (`client.py mint <name>`), name it in the board's config (`[release_state] key = "<name>"`), and have root put its token in `/etc/stackshot-deploy/record-key` (mode 0600). `board_url` must be `https` (or a loopback address).

| What the timer sees | What it writes |
| --- | --- |
| about to deploy | `unclear`; not taken: nothing is deployed, the allow is kept, one alarm |
| the deploy starts | `running` |
| the deploy is live and passed its check, or found a lesser fault | `good` |
| the live check could not be run, or a board is not vouched for | `unclear` |
| the deploy failed, rolled back or not | `failed` |
| nothing moved (`deploy.sh` refused, or never started) | the last result again |
| the stop switch, a `release.sh` hold or deploy pause on this box, a way back not done, a timer state file that does not read | `unclear` |

`good` and `failed` read as not paused; a `failed` commit is in `last`, and the queue's reader decides what it means. `unclear`, `running`, a missing or unreadable record read as paused, so nothing may be queued until the first deploy by the timer. While the stop switch, a hold or pause, or an unfinished deploy stands, the timer writes `unclear` alone: a `good` or `failed` from then, or one not yet taken, is written once that is over. A write that is not taken is tried again at the next tick. A `running` older than 2 hours raises the server's job alert `release-state`.

A disabled timer writes nothing: run `stop`, let one tick pass, then disable it.

## Alarms

An alarm is a board message to every name in `alarm_to` (at least two, or a tick and `check` refuse), and `alarm_cmd` when set. It stays queued, and is sent again at each tick, until every receiver has it. The board's messages go through the server that a bad deploy may have taken down, so set `alarm_cmd` to a way that does not, where the box has one. Where it has none, leave it unset: the queued messages go out at the first tick after the server answers again, and while it stays down nothing leaves the box.

A checkout that cannot be looked at sends an alarm and nothing moves. The server's state folder is found before a deploy and kept, so a commit that breaks `config.py` is still rolled back.

What the server account prints is shown on lines that start `server| `, without control characters, and not at all during `facts`, `allow` and `status`.

## Known gaps

- A server account that can act as root (see "Who runs what").
- The commit a deploy starts from, and is rolled back to, is the head the server account reports.
- The server's review verdicts are the server account's word (*The server's verdicts*).
- Alarms leave through the server account (`client.py`, `alarm_cmd`, `notice_cmd`): deployed code can drop one or report it as sent.

## The stop switch and the way back

    ssh <server> 'sudo stackshot-deploy stop "why"'
    ssh <server> 'sudo stackshot-deploy status'
    ssh <server> 'sudo stackshot-deploy resume'

A deploy under way finishes, with its check; no other starts. Stop before going back by hand. To switch it off for good: `systemctl disable --now stackshot-deploy-timer.timer` and `enabled = false`.

## Trying the way back once

Do this on a throwaway instance, never the live one: its own machine or server account, checkout, config and port, its own install of the timer, with a `board_url` that reaches it (`http://127.0.0.1:<port>` will do) and `alarm_to` naming a receiver on it.

1. Put the checkout one merge behind: `git reset --keep origin/main~1`. That merge's PR needs its `verify: PASS`.
2. Set `enabled = true` and `drill_allowed = true`, then `sudo stackshot-deploy allow <main's head> --reader <that PR>=<session>`.
3. Run `sudo STACKSHOT_DEPLOY_DRILL=<main's head> stackshot-deploy`.

The tick deploys main's head for real, counts its check as failed, goes back with `deploy.sh`'s rollback and sends the alarm. Then the checkout is at `origin/main~1` again, `status` lists the head as failed, and `deploy-record.jsonl` says `rolled back`. `tests/run-suite deploy_timer` walks the same paths with stand-ins.

## What `release.sh` does at deploy time, and where it is now

| `release.sh` | The timer |
| --- | --- |
| one deploy at a time (`deploy.lock`) | kept |
| main's full run passed before the deploy | kept, with the merge queue's run |
| `deploy.sh`: language-file gate, units, restarts, health checks, republish | kept |
| board check before and after | kept |
| rollback of a failed deploy | kept, to the commit live before |
| a commit known to hang a board is no rollback target | kept |
| live check of the public site, no rollback | kept, and a failure rolls back |
| `last-good` and a record | kept, on the server |
| hold and deploy pause | read, when `release.sh` runs on the server |
| a report to the project | alarms only: no message for a good deploy |
| `client.py released` (items settled, live line) | kept |
| one board item on a failed live check (`item_mover`) | dropped: the alarm instead |
| the rollback command in the report | dropped: the timer rolls back |
| the release queue's pause | the release state record; `queue.paused` is not read |
| machine holds and pauses made on the releasing machine | dropped: only the ones on this box are seen |
| verdict and codex review (only the recorded `verify: PASS` and, for a listed repository, the server's PASS are read), waiting for PR checks, enqueueing, mending generated files, groups and the `salamander mq` mode | dropped: they are before the merge |
| retargeting and deleting the merged branch | dropped |
| session pick: the notice to running sessions | kept, through `[fleet] notice_cmd` |
| session pick: the recycle | dropped |
| the live guard (revert PR for a copy or color change that is not on the pages) | dropped |
| the picker's index (`suitemap_warm_cmd`) and `[deploy] after_cmd` | dropped |
| `deploy_checkout_unit` (other checkouts on the server) | dropped |
| the releasing box's checkout and puller following (`deploy_ssh`) | dropped |
| the running-release notice (busy hold, "Queued for release") | dropped |
| stage events (the board's stage, the release speed report) | dropped |
| other repositories (`--repo`) | dropped |
