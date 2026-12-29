# How stackshot is changed

`main` is production: the services on the server box run from a checkout of `main`, and `deploy.sh` there is how a merge
becomes live. Nobody commits to `main` directly; nobody works in the production checkout.

## In brief

- A change starts on a branch in its own worktree, named `<kind>/<short-topic>`, and reaches `main` through a pull request.
- A PR title is `type(scope): subject`.
- Commit messages, branch names, PR titles and PR bodies carry none of the instance owner's data, no attribution lines and no
  session links. Turn the hooks on once per clone with `git config core.hooksPath .githooks`.
- Run the suites that cover what you changed (`tests/run-suite <name>`; several at once: `python3 tests/suitemap.py run -j 4 <name> <name> ...`), then, before the push:

  ```
  tools/prepush --title "<PR title>" --body-file <file holding the PR body>
  ```

- A merged pull request is released with `release.sh <pr>` on the server box: [docs/release.md](docs/release.md).

The sections below name the page that holds each rule in full.

## The branch model

See [docs/branch-model.md](docs/branch-model.md).

## Branch names carry the builder

See [docs/branch-model.md](docs/branch-model.md).

## Commit and PR text

See [docs/commit-text.md](docs/commit-text.md).

## Before a push

See [docs/testing.md](docs/testing.md).

## A second review for code that reads members' data

See [docs/branch-model.md](docs/branch-model.md).

## Where work is recorded

See [docs/branch-model.md](docs/branch-model.md).

## Layout and dependencies

See [docs/layout.md](docs/layout.md).

## Exit codes

A program exits 0 when done, 1 when refused or when the other side was not reached, and 2 on a usage error. New code holds
to this. Known exceptions keep their codes, because callers read them: `client.py` exits 1 on a usage error, a program that
prints its docstring for a wrong call (`rename-page`) exits 1, and `brain_spend status` exits 3 to say stop.

## Page text: the string table, and no text in another language

See [docs/commit-text.md](docs/commit-text.md).

## Scratch folders: a suite leaves nothing behind

See [docs/testing.md](docs/testing.md).

## Suite selection

See [docs/testing.md](docs/testing.md).

## The weekly test-suite report

See [docs/testing.md](docs/testing.md).

## The weekly release-speed report

See [docs/release.md](docs/release.md).

## Files one step writes

See [docs/layout.md](docs/layout.md).

## The tool-text gates

See [docs/tool-text.md](docs/tool-text.md).

## The fast lane: copy, colors and docs

See [docs/ci-operations.md](docs/ci-operations.md).

### After the release: the live guard

See [docs/ci-operations.md](docs/ci-operations.md).

## Where CI runs: hosted runners, and our own

See [docs/ci-operations.md](docs/ci-operations.md).

## When the stall pass misfires

See [docs/operations.md](docs/operations.md).

## GitHub's hourly call budget

See [docs/ci-operations.md](docs/ci-operations.md).

## Where the instance lives

See [docs/operations.md](docs/operations.md).

## The merge queue's replay cases

See [docs/ci-operations.md](docs/ci-operations.md).

### Running the replay: `run`, `report`, `clean`

See [docs/ci-operations.md](docs/ci-operations.md).
