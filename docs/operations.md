# Operating a live instance

What to do when the stall pass misfires, and where the instance's own data lives.

## When the stall pass misfires

The stall pass (`stackshot/waits/stall.py`, docs/stall-and-ladder.md "The stall pass") moves an item on when its mover's pane has no turn running. When it takes a wrong step on an item, an agent does three things and never a fourth:

1. **Undo the step on the item** with `update` (the `get` tool says the same, and `update` points to it): set `mover` and `next` back after a hand-off (`cold`, `builder`); `status=open` with a new `next` after a close; nothing after a recovery request (the message to the fleet's builder cannot be unsent and the item was left with its mover). The `stall:` line stays in History as the record. A notice already sent (`resend`) cannot be unsent and needs nothing.
2. **Fix the cause through a normal PR** to stackshot (this file's branch model), handed to `my-engineer`: a wrong step is `not_due`, `action` or the registry signal reading the item wrong.
3. **If wrong steps reach the owner before the fix lands, ask him for a pause that ends by itself.** He answers on a board item, and `[stall] pause_item` names it.

**An agent never switches the pass off.** The server honors `enabled = false` or `paused_until` only when `pause_item` names a board item that carries the owner's own answer approving a pause (the chosen option or his comment says "pause"; an unrelated answer of his does not count) from the 4 hours before the server first saw the setting, and no pause lasts longer than 24 hours; a pause answered only after its cap has passed starts when the answer is honored, with one journal line saying so; any other setting is refused with one journal line (and doctor shows it).

## Where the instance lives

The code carries no instance: `stackshot.example.toml` holds the defaults, and an instance's own `stackshot.toml` lives
with its data (the owner's, kept in his config repo), found through `$STACKSHOT_CONFIG` or
`~/.config/stackshot/stackshot.toml` (see `stackshot/core/config.py`). Secrets are under `<paths.secrets>`, never in either repo. Units
are rendered from `units/*.in` by `install.sh` for whatever checkout path and user runs them. A new timer pair is its two
templates and one row of `TIMERS` in `install.sh`; `tests/install_scenario.py` fails when the table and `units/*.timer.in` disagree.

On the server box, `~/.config/stackshot/stackshot.toml` is the live instance. A `stackshot/web/server.py` run outside the production checkout
(`~/stackshot`, `PRODUCTION_CHECKOUT` in stackshot/web/server.py) without `$STACKSHOT_CONFIG` is refused before it reads the store; run it only
with a temporary config (as the scenarios do). A start binds its port before anything else, so a second server on a port already
held exits without touching the store.

## Script notes

The module notes of the agents' box and some maintenance tools are in [Script notes](script-notes.md).

The module notes of the hand-off, stall and wait modules are in [Wait modules](wait-modules.md).

The module notes of the longer modules under `stackshot/core/` are in [Core modules](core-modules.md).

The module notes of the modules under `stackshot/router/` and `stackshot/fleet/` are in [Router modules](router-modules.md) and [Fleet modules](fleet-modules.md).
