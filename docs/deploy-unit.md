# The deploy unit

`stackshot-deploy.service` runs the deploy step of a release from the server's own checkout, so that a later step can move it under a server account that whoever runs `release.sh` cannot edit. It is off by default and nothing installs it: a release deploys as it always has until `[release] deploy_request` is turned on.

## The parts

- `units/stackshot-deploy.service.in`: a oneshot unit that runs `tools/deploy_unit.py` with no arguments. `./install.sh` does not install it.
- `[release] deploy_request = true`: `release.sh` asks the unit for each deploy and rollback. It needs `[release] deploy_ssh`.
- `refs/stackshot/deploy-request` on origin: the one thing the unit is told.
- Two optional system units on the server, installed by root there (not part of this repository), with a polkit rule that lets the deploying login `start` them without `sudo`:
  - `[release] deploy_request_unit`: a unit that starts `stackshot-deploy.service` in the login's user manager and ends as it does. `release.sh` starts it in place of the user unit.
  - `[release] deploy_checkout_unit`: a unit that brings other checkouts on the server up to date. `release.sh` starts it after a forward deploy that succeeded. A failure is warned of in the release log and a message, and the deploy stays live. It is not started after a rollback.

## The request

A commit with an empty tree and no parent, whose message is exactly:

    stackshot deploy request 1

    target <full commit id>
    rollback <full commit id, or ->
    nonce <32 hex digits>

While it pushes the request, `write` holds it with a local ref under `refs/stackshot/request-push/`, removed afterwards: a pre-push content check may read a `git bundle --all` copy, which holds only what a ref reaches. When git refuses, `write` shows everything it said.

`target` is the commit to deploy. `rollback` is where the unit goes back to when that deploy fails; when it equals `target` and the checkout is at another commit, the unit goes back to it at once, with `deploy.sh`'s rollback, which refuses a commit that is not older.

The unit fetches the ref and main itself. It refuses, and records as refused:

- a request that is not such a commit;
- a target or rollback that is not on `origin/main`'s own line (`git rev-list --first-parent`). A commit inside a merged branch is an ancestor of main that no run of main tested;
- a rollback newer than the target, a commit without `tools/deploy_unit.py`, and a rollback to a commit known to hang a board;
- a target or rollback that the server does not know as good (below) and on which main's run has not passed, or cannot be read.

A request it has already recorded is not run again.

## Main's run

Before anything moves, the target and the rollback must each be a commit the server knows as good (the commit its checkout is at, or its `last-good` record) or one on which main's run passed. For a commit it does not know, the unit asks GitHub itself: the push runs of `tests.yml` on `main` for exactly that commit, then the jobs of a completed one. It passes when the step `run every suite, measured` succeeded, or when the run succeeded and GitHub has not filled in that step yet.

The unit signs these reads with the server's own token, found as the server finds it: the file `[github] token_file` names, else `gh auth token` in the account the unit runs under. A token's reads have an hourly allowance of their own. With no token, or when GitHub answers the token with 401, 403, 404 or 429, the unit reads without one (the repository is public). Without a token GitHub allows 60 reads an hour for one public address, shared with everything else behind it that reads without a token. Each commit asked about takes two (more when it has several runs). When those are used up, the unit waits for the reset GitHub names and reads again, 25 minutes at most in all for one deploy request, holding its lock with nothing moved; `release.sh` waits that much longer for its own deploy lock. A reset further off than that, or a GitHub that does not answer, makes the unit refuse such a commit and say when the limit resets; nothing moves. Going back to the last-good commit needs no read. `release.sh` names its own `last-good` record or the live commit, which the server may not know: after a commit was deployed by hand there, after boards that could not be vouched for, or for the live commit of before a deploy once the server has moved off it. Those are asked about like any other. To go back without the unit, turn `deploy_request` off.

What it still takes on trust: whoever can push the ref can ask for any commit on main's own line that has the script and is known good or passed, an older one too. The account that writes requests must not be able to write `last-good` or move the server's checkout: that holds once the unit runs under its own account with the ssh key restricted (below), and not while both are one account.

## What the unit does and writes

It holds `deploy.lock`, checks the target and the rollback, asks the boards, runs `deploy.sh` with `DEPLOY_TO`, asks the boards again (after going back, with the board check it read before the checkout moved, not the older commit's), and after a failed deploy that moved the checkout goes back to `rollback`. The last line of its output says what it did when it failed: refused (nothing moved), rolled back, the checkout did not move, or a rollback that failed; `release.sh` asks for no second rollback after the first three, and pauses no deploys after a refusal. In its own state folder (`python3 stackshot/core/config.py state releases`) it writes:

- `deploy-record.jsonl`: one line per request.
- `deploy-result/<request id>`: the output and status of the last 20 requests.
- `last-good`: the target of a healthy forward deploy with every board answering. It only moves forward.

With `deploy_request` on, `release.sh` does not copy its own record to the server, asks no board itself, and deploys only after main's run passed. When the unit goes back further than `release.sh`'s own checkout is, `release.sh` moves that checkout back with it.

`deploy_request` is read only for a repository that has `tools/deploy_unit.py`. A rollback cannot go to a commit older than that script: `release.sh` then asks for a deploy with no rollback and says so, and going back further is done by hand with `deploy_request` off.

## Commands a release runs on the server over ssh

With `deploy_request` on (`<id>` is the request's commit id, `<n>` a number of seconds):

    systemctl --user start stackshot-deploy.service
    cd ~/stackshot && python3 tools/deploy_unit.py result <id>
    cd ~/stackshot && exec timeout -k 2 <n> python3 stackshot/core/release_running.py put <n>

The last one carries the running-release notice on its standard input. A key restricted to these three is enough for the releases of this repository.

A release feeder on that box (a job that runs `release.sh queue` by itself) may also tell the server which pull requests it will queue, with `release_running.py waiting` (docs/stall-and-ladder.md); that runs `cd ~/stackshot && exec timeout -k 2 <n> python3 stackshot/core/release_running.py put-waiting <owner/repo>`, which a restricted key has to allow too.

With `deploy_request_unit` set, the first command is `systemctl --no-ask-password start <that unit>` instead. With `deploy_checkout_unit` set there is one more, `systemctl --no-ask-password start <that unit>`, and a restricted key has to allow it too. A value that is not a plain `*.service` name stops `release.sh` before any step.

With it off, `release.sh` runs `deploy.sh` with its settings in the command line, a `sh -c` script that copies the last-good record, and `python3 -I -` with `tools/board_health.py` on its standard input. These cannot be narrowed to fixed commands.

A server that shows releases of another repository from a second host (`[released.repos]` with `ssh`) runs its own reads there: `timeout <n> git -C <path> rev-parse|log|merge-base ...` and one `timeout <n> sh -c '<script>'` for the commits that are ahead. They are the same with `deploy_request` on or off.

## Installing it (not done by anything yet)

The server account needs its own checkout of this repository with a remote `origin` it can fetch, its own config file, and the unit in its user manager with `@CHECKOUT@` and `@CONFIG@` filled in. `release.sh` reaches the result command through `~/stackshot` of the `deploy_ssh` account.
