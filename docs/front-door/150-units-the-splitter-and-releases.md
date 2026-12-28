## Units, the splitter and releases

### The units

`./install.sh units` renders a user unit for each part of the front door whose table the config has. A config without the tables installs exactly what it installed before.

| Unit | Rendered when | What it runs |
| --- | --- | --- |
| `stackshot-frontdoor.service` | `[frontdoor]` | the front door |
| `stackshot-signin.service` | `[frontdoor_signin]` | the sign-in service |
| `stackshot-splitter.service`, with `~/.config/stackshot/splitter.Caddyfile` | `[frontdoor_splitter]`, `[frontdoor]` with an identity header and `[frontdoor_signin]`, and a `listen_port` that `[server] port` does not give the board | the splitter, a Caddy on 127.0.0.1 |

Nothing here turns one on: not `setup`, not `./install.sh units` with or without `--start`, not a release. A person does it once, with `systemctl --user enable --now <unit>` (a release restarts a front door or sign-in unit that is turned on, which starts an enabled one that is stopped: [Releases](#releases)). With `--restart` or `--start`, `install.sh` restarts a front door unit whose file changed only when it runs already. A unit an earlier run installed is not removed when its table goes.

The front door and the sign-in service are `PartOf=stackshot.service`: a restart of the board restarts them and a stop of the board stops them. Once enabled they are also wanted by the board, so starting it starts them.

### The splitter

The splitter takes the address the board's clients already use. It sends the MCP path (`/mcp`) through the sign-in service's check to the front door and everything else to the board. Before anything reads a request it removes the identity headers a client sends; it answers the board's token check (`/frontdoor/*`) with 404; its admin API is off; it trusts `X-Forwarded-*` from the loopback address only; and it listens on 127.0.0.1 only. It needs Caddy 2.11.8 or later ([why](#caddy-in-front)) at `[frontdoor_splitter] caddy` (`/usr/bin/caddy` by default).

While a service restarts, a request whose connection is refused waits and is tried again for up to 15 s, every 250 ms: on the board's pages, each other board's routes, `/client`, the sign-in service's check and the MCP path to the front door. Only a failed connect is retried, and every request to a service goes over a new connection (on one used before, Caddy sends a cut GET again), so the splitter does not send a request a service has taken a second time. A request body under 4,000,000 bytes is read before the connect, so a write whose caller gave up while it waited is not delivered later. A longer body gets no new wait: `/client`, the other boards and the MCP path answer at once while their service is down, and the board's pages wait as before, where a caller that gives up can leave a cut-short body to be delivered. A body that declares no length is treated as a short one. A call with a timeout shorter than the restart still ends on that timeout. The wait does not cover an MCP call that reaches the sign-in service or the front door while the board behind it is down: the splitter's connect succeeds, and the answer is theirs.

Moving a board that clients reach on a port behind the splitter, in this order:

1. Give the board another port (`[server] port`). Point at that port everything that asks the board directly: the board's `url` and `health_url` in `[[frontdoor.backends]]`, `[frontdoor_signin] board_verify_url`, and a client on this machine that must not go through the front door. Add the board's `[behind_frontdoor]` table with `verify_secret_file`, which the sign-in service needs. Restart the board.
2. Add `[frontdoor_splitter]` with `listen_port` set to the old port, run `./install.sh units`, and enable the front door and the sign-in service.
3. Enable the splitter: `systemctl --user enable --now stackshot-splitter.service`. From here the old address reaches the splitter.

The splitter cannot take the port while it is the board's. `install.sh` renders no splitter whose `listen_port` is the one `[server] port` gives the board, and the unit checks again before every start, a reboot's included (`ExecStartPre`, `stackshot/frontdoor/splitter.py`): it does not start unless the values it was rendered with are what the config says now, the config still allows a splitter and the Caddy is new enough.

To undo, stop the splitter first:

1. `systemctl --user disable --now stackshot-splitter.service`. The check runs only when the splitter starts, so a splitter that is still running keeps the port, and the board cannot bind it.
2. Give the board its port back (`[server] port`, and the addresses of step 1), restart it, and disable the front door and the sign-in service if they are not to run.

A splitter left enabled after the config gave the port back does not start at the next boot; `systemctl --user --failed` shows it.

Before the server is rolled back to a commit from before the splitter's unit existed, undo the move with the two steps above. Such a rollback takes the module of the splitter's check out of the checkout and leaves the unit installed: a splitter that is running goes on, but from its next start, a reboot's included, the check cannot run, so the splitter does not start and nothing answers at the old address.

### The board on a Unix socket

A loopback port is open to every account of the machine. `[server] socket` puts the board on a Unix socket in a folder only the server's own account can enter, so the server can run under an account whose files and ports the other accounts cannot reach. Off by default (`""`): nothing changes until it is set.

```toml
[server]
host = "127.0.0.1"                                  # stays a loopback address
port = 8020                                         # stays set: it names the board; nothing listens on it
socket = "/var/lib/stackshot/run/board.sock"
```

- At start the server makes the folder `0700` when it is missing, refuses one that another account owns or that group or others can enter, makes the socket `0600` and replaces a socket file nothing listens on. The path holds letters, digits and `_ . / @ + : , = -` only, at most 107 bytes.
- The folders above the socket's folder must not be writable by another account either. A client sends nothing over the socket, and the server does not start on it, when its folder, one above it, or one that a link on the way passes through belongs to another account (not root) or is writable by group or others; a sticky folder such as `/tmp` passes above the socket's own folder. A client follows no redirect over the socket.
- Each board on a socket, the first one included, names the same path as `socket = "..."` in its `[[frontdoor.backends]]` entry, which is how the other boards reach it; its `url` stays `http://127.0.0.1:<its port>/mcp`. When the front door's config has `[server] socket`, the new board's socket is `board-<name>.sock` in the same folder: `board-create` writes it into the new board's config and prints the front door entry for you to add, and the personal boards' job writes both.
- The splitter, the sign-in service, the front door, anchor-hub's wait for the server, the client on this machine, `doctor` and the health and freshness checks connect to the socket, as do the server's own sign-in calls, `deploy.sh`'s health waits and `reboot-hooks/stackshot-hook`. All of them run as the server's account. A brain stays on its TCP port, and so do the splitter and anchor-hub's hook port; the front door and the sign-in service do too unless they are given a socket of their own (next point).
- `[frontdoor] socket` and `[frontdoor_signin] socket` put the front door and the sign-in service on sockets of their own, under the same rules; `listen_port` stays set and nothing listens on it. Run `./install.sh units` so the splitter is rendered for them, and restart the two services and the splitter. A front door on a socket takes the identity header from the server's account only. Something other than the splitter that pointed at one of these ports (a tunnel, an edge) has to be moved to the splitter or to the socket first.
- What still asks the TCP port and gets no answer: a client on this machine under another account (give it the splitter's address), an edge, tunnel or proxy pointed at the board's port (point it at the splitter or at the socket), and a config that names the board only by its loopback `[client] url`, such as a board's puller config with no `[server] socket` and no backend `socket` of its own: its token would go to whoever takes the port. Move those first, and give `[auth] base_url` another address than the board's port.
- After setting or changing it: `./install.sh units`, then restart the board, anchor-hub, the front door, the sign-in service and the splitter.

### An app-only listener

`[frontdoor_splitter] app_listen_port` is optional. Unset or 0, the Caddyfile is what it always was. Set to a port, `./install.sh units` adds a second site block, `http://:<port>`, on the loopback address only (the global `trusted_proxies` option covers it). It is for a second hostname that only the sala app uses, the app-only hostname.

The block carries no connector route. It strips the same identity headers as the main block, then answers 404 on `/mcp`, `/client`, `/frontdoor` (each with everything under it), `/.well-known/*`, `/authorize`, `/token`, `/register`, `/consent`, `/auth/callback`, `/join` and `/keys` (with everything under it: the machine callers' `/keys/enroll` and `/keys/pass` stay on the main listener only). One address under a closed path passes: `GET` or `HEAD /.well-known/assetlinks.json`, exactly as written, goes to the board with no sign-in (Android's App Links check; the file comes from `[android_app_links]`). Each other board's prefix goes to that board and everything else to the board with the same wait as the main block, so the app's own routes (`/app-signin/*`, `/app-update/*`, `/sessions/*` and its root calls) reach the board relay. The hostname is gated by the sala sign-in, not by the browser login, so it must not offer the connector's paths, whose sign-in it does not run.

The port must be a whole number from 1024 to 65535 and differ from `listen_port`, `[server] port`, the front door's and the sign-in service's ports and every `[[frontdoor.backends]]` url port. Any other value is refused: `install.sh` renders nothing and the splitter's start check fails with a message that names the key. A change needs `./install.sh units` and a restart of the splitter. Pointing the app-only hostname at the port, with a tunnel ingress line, is the operator's step; nothing here touches DNS or the tunnel.

### Releases

`deploy.sh` restarts the front door and the sign-in service with the board, where their units are turned on: enabled, or running. A unit that failed and is not enabled is off (`disable --now` leaves the failed state behind), so no release restarts or checks it. It restarts a running splitter only when the splitter's unit or Caddyfile template changed, or `stackshot/core/frontdoor_splitter_config.py` (what the Caddyfile is rendered from) did. After the board's health check, with at least one front door unit turned on, the deploy runs

```
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.check --installed --wait 90
```

and fails, as it fails on a board that does not answer, when a part does not do its work (a release then reports it, pauses deploys (for a single release, not the release queue, which has handed off at the merge; a group still pauses the queue) and rolls the checkout back to the last good commit). A health route is not enough here: the front door answers its own routes and an MCP initialize with its board down. So the check makes a real tool call (`sessions`, which only reads): through the front door with a member's identity, and through the splitter with the board's machine token. It also asks the sign-in service's token check, and sees that the splitter refuses a client's own identity header and the token check path. With `accept_portal_token` off the machine token is refused through the splitter by design: the check says so and makes no tool call that way. The token checks need to know which board is this machine's: the `[[frontdoor.backends]]` entry whose url is a loopback address on `[server] port`, else the only board listed. Where that cannot be told, the front door is still called on every board listed, the sign-in service and the splitter are checked without a token, and their lines say that the token was not tried. With no board listed, the front door's health route alone is asked. The units are found by the names above; a part run another way is not checked.

**The other boards' servers.** Each extra board runs its own `stackshot server` from this checkout as `stackshot-board-<name>.service` ([Creating a board](#creating-a-board)). Whenever the deploy restarts `stackshot.service`, it restarts every such unit that systemd lists as active (`systemctl --user list-units`), after the front door's units and with `reset-failed` first, and the release report names each in "restarted". A unit that is stopped on purpose, or not installed on the box, is left alone, so a box without boards does nothing here. A restart that fails is a WARNING line. After the main `/healthz`, the deploy asks each restarted board's own `/healthz`, at the port of the config its unit names (`STACKSHOT_CONFIG`, else `~/.config/stackshot/boards/<name>/stackshot.toml`), for up to `DEPLOY_BOARD_WAIT` seconds (default 180); a board that does not answer, or whose config gives no port (the error's last line is shown), fails the deploy, as a front door that does not answer does.

**The release's board check.** `release.sh` also asks every `stackshot-board-<name>.service` for its `/healthz`, with `tools/board_health.py` on the box that serves them (fed to `python3 -I -` over ssh with `[release] deploy_ssh`), before each deploy and again after it, under the deploy lock. It lists the units with `systemctl --user list-units --all` (every one that is not stopped), and asks by name for those seen before the deploy and those the deploy restarted, so the list cannot shrink to nothing. A board that answered before the deploy and does not after it (`RELEASE_BOARD_WAIT` seconds, default 90), like a failed board check in `deploy.sh`, rolls the deploy back to the last good commit and pauses deploys, and the commit does not become the last good one. A board that did not answer before the deploy either rolls nothing back: `deploy.sh` is told its name (`DEPLOY_BOARDS_DOWN_BEFORE`) and only warns, and nothing rolls back for it. A release does not vouch for a board it could not see pass: when a board does not pass (down before the deploy, a config or port that cannot be read, not listed, or a check that did not run to its end), the release queue is paused under the deploy lock and before the queue is handed on, a HARD live check says why, no report of the release is green, and the commit does not become the last good one. A release that finds its merge already live deploys nothing and asks the boards the same. With the state before the deploy unknown, `deploy.sh` is told `DEPLOY_BOARDS_DOWN_BEFORE=unknown` and no board rolls the deploy back. A commit known to hang a board is never a rollback target, and no by-hand command that rolls back to it is printed. `RELEASE_BOARD_CHECK=off` switches the check off.

The same check by hand, against an address:

```
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.check --door http://127.0.0.1:8030 [--as MEMBER] [--board NAME]
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.check --signin http://127.0.0.1:8031 [--board NAME]
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.check --splitter http://127.0.0.1:8020 [--board NAME]
```

Set `STACKSHOT_CONFIG` to the instance's config. `--door` sends the identity header itself, naming a member of the board; `--splitter` and `--signin` read the board's machine token from the front door's `token_file`. The token is never printed or passed as an argument, and is not sent over plain http to another machine. Exit 0: passed; 1: something did not, and the last line says what; 2: the arguments or the config allow no check.

### After a new machine token

The front door keeps its own copy of the board's machine token (`[[frontdoor.backends]] token_file`). After a new token in `<paths.secrets>/oauth.env`:

1. Restart the board: it reads the file at its start only.
2. At once, copy the token: `stackshot frontdoor-token` (or `uv run --project <checkout> --locked python -m stackshot.frontdoor.boardtoken`), with `--board NAME` when more than one of the front door's boards is on this config's `[server] port`. Without `--board` the board is this config's own (a loopback url on `[server] port`) and the token is the one in `<paths.secrets>/oauth.env`. With `--board NAME` for another board on this machine (a loopback url on another port, such as one `stackshot board-create` made), the token is the one in the `oauth.env` beside that entry's `token_file` (`<board folder>/secrets/`, where board-create puts both). A board whose url is no loopback address is refused: no `oauth.env` here is its own. The front door reads its token file at each request, so it needs no restart; between step 1 and this step its calls to the board are refused.
3. Check with a real call: `python -m stackshot.frontdoor.check`, as above.

The command writes a new file, readable by its owner only, and moves it over the old one in one step. It prints no value and takes none as an argument. `--check` says whether the file holds the board's token and writes nothing (exit 0 it does, 1 it does not, 2 it cannot tell). Where releases run, hold them around the steps (next).

### Holding releases

A release restarts the board. While work on the server must not have that in its middle, hold releases:

```
./release.sh hold --minutes 30 --by "<who>" --why "<what for>"
./release.sh hold --status
./release.sh hold --end
```

While the hold stands no release deploys: one started by hand or by the queue still merges its PR, then waits before its deploy, says in its log and in one message who holds and why, and goes on by itself when the hold ends. A rollback waits too. `release.sh queue --list` shows the hold. It ends after the minutes given, 120 at most, or by `--end`. The command first waits for a deploy that is under way. `deploy.sh` run by hand does not look at the hold. Where `release.sh` runs on another machine than the server (`[release] deploy_ssh`), run the hold there.

