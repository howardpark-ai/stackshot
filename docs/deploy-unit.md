# The deploy unit

`stackshot-deploy.service` runs the deploy step of a release from the server's own checkout, so that a later step can move it under a server account that whoever runs `release.sh` cannot edit. It is off by default and nothing installs it: a release deploys as it always has until `[release] deploy_request` is turned on.

## The parts

- `units/stackshot-deploy.service.in`: a oneshot unit that runs `tools/deploy_unit.py` with no arguments. `./install.sh` does not install it.
- `[release] deploy_request = true`: `release.sh` asks the unit for each deploy and rollback. It needs `[release] deploy_ssh`.
- `refs/stackshot/deploy-request` on origin: the one thing the unit is told.

## The request

A commit with an empty tree and no parent, whose message is exactly:

    stackshot deploy request 1

    target <full commit id>
    rollback <full commit id, or ->
    passed <0 or 1>
    nonce <32 hex digits>

`target` is the commit to deploy. `rollback` is where the unit goes back to when that deploy fails; when it equals `target` and the checkout is at another commit, the unit goes back to it at once, with `deploy.sh`'s rollback, which refuses a commit that is not older. `passed 1` says main's run passed on `target`.

The unit fetches the ref and main itself. It refuses, and records as refused, a request that is not such a commit, a commit that is not on `origin/main`, a rollback newer than the target, a commit without `tools/deploy_unit.py`, and a rollback to a commit known to hang a board. A request it has already recorded is not run again.

What it takes on trust: whoever can push the ref can ask for any commit on `origin/main` that has the script, an older one too, and can claim `passed 1`. The unit does not ask GitHub about main's run.

## What the unit does and writes

It holds `deploy.lock`, asks the boards, runs `deploy.sh` with `DEPLOY_TO`, asks the boards again, and after a failed deploy that moved the checkout goes back to `rollback`. In its own state folder (`python3 stackshot/core/config.py state releases`) it writes:

- `deploy-record.jsonl`: one line per request.
- `deploy-result/<request id>`: the output and status of the last 20 requests.
- `last-good`: the target of a healthy deploy with `passed 1` and every board answering. It only moves forward.

With `deploy_request` on, `release.sh` does not copy its own record to the server, asks no board itself, and deploys only after main's run passed.

## Commands a release runs on the server over ssh

With `deploy_request` on (`<id>` is the request's commit id, `<n>` a number of seconds):

    systemctl --user start stackshot-deploy.service
    cd ~/stackshot && python3 tools/deploy_unit.py result <id>
    cd ~/stackshot && exec timeout -k 2 <n> python3 stackshot/core/release_running.py put <n>

The last one carries the running-release notice on its standard input. A key restricted to these three is enough for the releases of this repository.

With it off, `release.sh` runs `deploy.sh` with its settings in the command line, a `sh -c` script that copies the last-good record, and `python3 -I -` with `tools/board_health.py` on its standard input. These cannot be narrowed to fixed commands.

A server that shows releases of another repository from a second host (`[released.repos]` with `ssh`) runs its own reads there: `timeout <n> git -C <path> rev-parse|log|merge-base ...` and one `timeout <n> sh -c '<script>'` for the commits that are ahead. They are the same with `deploy_request` on or off.

## Installing it (not done by anything yet)

The server account needs its own checkout of this repository with a remote `origin` it can fetch, its own config file, and the unit in its user manager with `@CHECKOUT@` and `@CONFIG@` filled in. `release.sh` reaches the result command through `~/stackshot` of the `deploy_ssh` account.
