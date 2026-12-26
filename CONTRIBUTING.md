# How stackshot is changed

`main` is production: the services on the server box run from a checkout of `main`, and `deploy.sh` there is how a merge
becomes live. Nobody commits to `main` directly; nobody works in the production checkout.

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

See [docs/ci.md](docs/ci.md).

### After the release: the live guard

See [docs/ci.md](docs/ci.md).

## Where CI runs: hosted runners, and our own

See [docs/ci.md](docs/ci.md).

## When the stall pass misfires

See [docs/operations.md](docs/operations.md).

## GitHub's hourly call budget

See [docs/ci.md](docs/ci.md).

## Where the instance lives

See [docs/operations.md](docs/operations.md).

## The merge queue's replay cases

See [docs/ci.md](docs/ci.md).

### Running the replay: `run`, `report`, `clean`

See [docs/ci.md](docs/ci.md).
