# Installing stackshot

stackshot is a coordination board for one person and their Claude sessions: a web board, a claude.ai
connector (MCP) that every Claude Code and claude.ai session writes through, a set of hooks that keep
the project pages current, and, optionally, anchor-hub, which watches external things (Slack, Notion,
Drive, Gmail, GitHub) and drops one-line notices into the right session.

This is what a second person types, in order. Everything here runs as your own user on one Linux box
with systemd (the *server box*). Other machines where you run Claude Code get a small client later
(step 7).

## 0. What you bring

| You need | Why | Notes |
|---|---|---|
| A Linux box with systemd and a user account | the services run as systemd user units under your account; no `sudo` | they need lingering to keep running after you log out and to start at boot. On systemd 255 or later (Ubuntu 24.04, for one) your account may switch it on for itself without root (polkit allows `set-self-linger`), so setup does it; only where polkit refuses does setup print the one command root runs once, `sudo loginctl enable-linger <user>`. The [Scope](docs/scope.md) page says which setups are supported |
| `git` 2.38 or newer, `curl`, `uv`, Python 3.12+ | code, units, the publisher's pushes | `uv` installs its own Python for the server; the small tools run on `/usr/bin/python3`. Optional: `npm`, for the latest Claude Code version in the Machines panel (without it the panel shows `?`); `gh`, only for a `github-release:` package in `[machines_panel]` or anchor-hub's GitHub receiver |
| A public HTTPS name that reaches `127.0.0.1:8020` on the box | claude.ai and other machines must reach the connector | a Cloudflare tunnel, Caddy, nginx, Tailscale Funnel: your choice. If anchor-hub will take webhooks, also forward a second name or path to `127.0.0.1:8010` |
| A Google account, and a Google Cloud project where you can create an OAuth client | sign-in for the connector and the board | the client is created in step 3 from a URI that setup prints |
| A Claude plan with claude.ai connectors (Pro, Max, Team, Enterprise) and Claude Code | the sessions that use the board | |
| A git repository for the data, and git credentials on the box that can push to it | the board's items and markdown are committed and pushed after every change | can be private and empty; the publisher pushes as your user, so set up its credentials (an ssh key or a credential helper) before step 2. An empty repository needs one first push by hand, `git -C ~/stackshot-data push -u origin main` (after `git -C ~/stackshot-data remote add origin <url>`): the publisher fetches `origin main` before it pushes, and on a remote with no `main` that fetch fails, so it never pushes anything. `publish.git = false` keeps everything local instead |

You do not need gbrain, Postgres, sala, Cloudflare Access, or anything outside this repository.

## 1. Get the code

For a fresh install, clone the public repository. It is public, so a plain clone works: no access request and no git credentials:

```bash
git clone https://github.com/howardpark-ai/stackshot ~/stackshot
cd ~/stackshot
```

A clone you will commit from (not one that only runs the service) also turns on the repository's git hooks, once:
`git config core.hooksPath .githooks`. They refuse a commit message or a push that carries the instance owner's data;
`install.sh` does not change git configuration, so this is yours to run. The hooks also run the machine-wide hook of the same
name when one is installed (in the user's global `core.hooksPath` first, else in `${XDG_CONFIG_HOME:-$HOME/.config}/git/hooks`), and skip it otherwise. CONTRIBUTING.md, "Commit and PR text", has the rest.

## 2. Set up

```bash
bin/stackshot setup
```

`setup` asks for the handful of values that are yours and derives the rest:

- your name as the board should say it, and your timezone;
- the public base URL (`https://board.example.com`);
- the Google account emails allowed to sign in;
- the tags an older title may still open with (`[work] `, `[home] `), comma-separated, none needed; each is normalised to end in
  one space, and a title that opens with one is shown without it;
- where the data repository lives (default `~/stackshot-data`) and where the project pages live
  (default `~/stackshot-data/pages`).

Every answer can be passed as a flag (`--owner`, `--tz`, `--base-url`, `--emails`, `--prefixes`,
`--data`, `--pages`, and `--port`, the server's local port: a second person on the same box sets up
under their own account with a port of their own); with `--yes` nothing is asked and the defaults fill the gaps, which is how the
test suite runs it. The questions need a terminal: piped answers are refused. Without `--yes` and with
stdin not a terminal (a pipe, a script), setup stops with exit 2 and says to pass the answers as flags
and add `--yes`.

What it does, in this order, and says as it goes:

1. Writes the config to `$STACKSHOT_CONFIG` when that is set, else to `~/.config/stackshot/stackshot.toml`:
   a complete copy of `stackshot.example.toml` with your values filled in. One file, every key present,
   nothing to merge.
2. Creates the data repository (`git init`, the store, a short `RULES.md` that the connector's `rules`
   tool serves to every session, `session-names.tsv` and the page registry `board-data/projects.json`) and
   the pages directory with a first project page, `projects/getting-started.md`, so the first item has a
   page to belong to. `board.md` appears when the publisher first runs.
3. Creates the secrets directory (`~/.config/stackshot`, mode 0700) and an `oauth.env` with empty
   `STACKSHOT_GOOGLE_CLIENT_ID` and `STACKSHOT_GOOGLE_CLIENT_SECRET`. The server creates its cookie key,
   `ui-session.key`, on first use.
4. Mints this machine's client token, so the box's own Claude Code sessions can read the board.
5. Renders the systemd units (server, config watcher, this box's puller; anchor-hub only with
   `[anchor_hub] enabled = true` and the Cloudflare portal sync only with `[portal] account_id` set, so
   neither on a fresh config), installs and enables them as user units under `~/.config/systemd/user`,
   and starts the puller; the server starts in step 3. Nothing here needs `sudo`. User units need
   lingering, so this step also sees to it: when it is off, `install.sh` runs `loginctl enable-linger <user>` itself. On
   systemd 255 or later polkit lets a user switch lingering on for their own account (`set-self-linger`),
   so this needs no root; elsewhere it tries `sudo -n loginctl enable-linger <user>`, and when neither
   works it prints a WARNING and setup repeats the one command root runs (`sudo loginctl enable-linger
   <user>`) at the end. Until then the units install and run while you are logged in, stop when you log
   out and do not start at boot. With `--no-systemd` this step is skipped and says how to install the units later.

   `systemctl --user` finds your user manager through `XDG_RUNTIME_DIR`, which only a login sets. From
   ssh, the console, `su -` or `sudo -i` nothing is needed. From a shell that is not a login (`sudo -u`,
   `lxc exec --user`, cron) the variable is unset: `stackshot` and `install.sh` then point it at
   `/run/user/<uid>` themselves when that directory exists (your user manager runs: lingering is on, or
   you are logged in elsewhere). When it does not exist, the unit step stops with `` `systemctl --user`
   cannot reach your user manager: export XDG_RUNTIME_DIR=/run/user/$(id -u), or log in (ssh, console,
   su -, sudo -i) ``: run `export XDG_RUNTIME_DIR=/run/user/$(id -u)` once lingering is on, or log in
   one of those ways, and run the step again.
6. Prints the two URIs you need next:

   ```
   Google OAuth redirect URI:   https://board.example.com/auth/callback
   claude.ai connector URL:     https://board.example.com/mcp
   ```

The server is not up yet: `doctor` starts it after step 3. It also needs at least one allowed email.
With `--yes` and no `--emails` the allowed-email list is empty, and `doctor` will not start the server
until one is set in the `emails` of a `[[members]]` table, so pass `--emails`.

## 3. The Google OAuth client

In the Google Cloud console create an OAuth client of type *Web application*, add the printed redirect
URI, then put its id and secret into `oauth.env` with your editor:

```bash
"${EDITOR:-nano}" ~/.config/stackshot/oauth.env
bin/stackshot doctor
```

`doctor` starts the server when `oauth.env` holds both values and at least one allowed email is set; a
server that is already running is not restarted (after changing `oauth.env` on a running server, run
`systemctl --user restart stackshot.service` yourself). It also reports whether lingering is on, and counts
it missing when it is off: without it the services stop at
logout and do not start at boot. It says whether the data repository has an origin remote. It checks `/healthz` and the OAuth metadata at your
base URL from the box itself, not from outside, so a front that only the box can reach still reports ok;
the outside check is the browser test in step 5. It lists anything still missing. Run it any time
something looks off. Until step 6 it reports the Claude Code hooks missing and exits 1: that is
expected at this point.

## 4. The HTTPS front

Point your tunnel or reverse proxy at `127.0.0.1:8020`. If you will run anchor-hub with webhooks, also
expose `127.0.0.1:8010` under the address you put in `[anchor_hub] hook_url`. `bin/stackshot doctor`
checks your base URL from the box itself, which does not prove the front works from elsewhere: verify it
from a browser on another machine by opening `<base URL>/.well-known/oauth-authorization-server`, which
answers with JSON once the front is live.

**Decide who may see the board page before you open the front.** `[auth] ui_open` defaults to `true`: the web
board is then served to anyone who can reach the address, because an instance often puts an access proxy
(for example Cloudflare Access) in front of it and lets that decide. Without such a proxy, set `ui_open = false` in
`~/.config/stackshot/stackshot.toml`: the server then asks for the same Google sign-in as the connector and lets in
only the members' `emails`. It needs no second OAuth client and no new redirect URI at Google, and a saved
change is live at once (no restart).

## 5. The claude.ai connector

In claude.ai: Settings, Connectors, Add custom connector. Name it **Stackshot** (it becomes the tool
prefix in Claude Code, `claude.ai Stackshot`, so the tools are `mcp__claude_ai_Stackshot__create`, `__update` and
`__complete`). The PostToolUse hook that `client install` writes runs on every MCP tool (`mcp__.*`); `stackshot/projects/pages.py` recognizes
a board write by the server's name inside the tool name, and, once `stackshot/fleet/connectors.py build` has written a connector catalog
(`[portal] catalog_file`), by that catalog, which also lets it see a write made inside an MCP portal's Code Mode script.
Paste the connector URL, connect, and sign in with one of the allowed Google accounts. claude.ai's two callback URIs are
already in your config.

Open a new claude.ai chat and ask it to call the connector's `brief` tool. The empty board comes back.

## 6. Claude Code on the server box

```bash
bin/stackshot client install
```

This adds four hook lines to `~/.claude/settings.json` (SessionStart, UserPromptSubmit, Stop, and
PostToolUse on the connector's write tools), each pointing at a script in the checkout's
`client/hooks/`; it also (re)starts this box's puller. There is no confirmation prompt: it prints the diff, backs up
`settings.json` to `settings.json.bak-<timestamp>`, and writes; a line already present is not added
twice. To look first, `--print` prints the lines for you to add by hand and writes
nothing. Start a new Claude Code session: the connector appears as `claude.ai Stackshot`, the brief is
injected at start, and a board write that leaves its page untouched is nagged at the next prompt, for the session
that owes that page (see step 8). If you run the stackshot Claude Code plugin, `doctor` counts the hooks that
plugin carries as well as the four above, and its hooks line says how many came from the plugin.

The page gate nags: a page debt is said at the next prompt, and again at every prompt while it is owed;
nothing is held. The Stop hook asks nothing about pages. It holds a turn only for the board check, which is
off until you set `[board_check] mode` (docs/page-rule-and-hooks.md, "The board check at the end of a turn"). The hooks read the
config at each run, so no restart is needed.

## 7. Another machine

On the server box, mint a token for it and copy the file over:

```bash
bin/stackshot client mint laptop          # writes ~/.config/stackshot/client-tokens/laptop.token
```

A name that already has a token is refused, so a second `mint` cannot silently cut off the machine
that holds it; `client mint laptop --rotate` replaces it, and the old file stops working at once.
`bin/stackshot client list` shows who holds a token (a jobs-only one is marked), and
`bin/stackshot client revoke laptop` removes one.

For a member's own machine, say whose it is with `--member <member>`: a member who is no admin is then held to their own
sessions and agents through it ([docs/board-kinds.md](docs/board-kinds.md)). A token with no member is the instance's own
machine. Replacing a token that records a member takes `--member` again. `--operations` (with `--member`) marks an admin's token as
the one that writes jobs as the admin ([docs/client-contract.md](docs/client-contract.md)); replacing a marked token takes `--operations` again, and
`client revoke` first is how the mark is dropped.

On the machine (Linux with systemd; Windows per `docs/windows.md`; on macOS, untested, `client install`
stores the token and adds the hooks but only prints how to run the puller):

```bash
git clone https://github.com/howardpark-ai/stackshot ~/stackshot
cd ~/stackshot
bin/stackshot client install --url https://board.example.com --token-file ~/Downloads/laptop.token
```

It stores the token and URL under `~/.config/stackshot`, installs and starts the puller (which fetches
notices and messages for the sessions on that machine), and adds the same four hooks. On a machine with
no config of its own (and no `STACKSHOT_CONFIG`) it also writes `~/.config/stackshot/stackshot.toml`
from the instance's settings, read from the server (timezone, page flavor and directories, subject
prefixes, the page gate, the mirror URL; nothing secret), so the hooks there speak in your timezone and
flavor; an existing config is never touched. The puller there is a user unit too, so lingering applies
as in step 2: `install.sh` switches it on when it may, otherwise warns with the command root runs once
on that machine (`sudo loginctl enable-linger <user>`); without it the puller stops at logout.

Pages are read through the server's client API, so the machine needs no copy of the pages directory.
When a session there owes a page, the nag names it as `<key>.md` "in a checkout of the pages
repository, which this machine does not read pages from": edit it in such a checkout (on the server box, or a clone
anywhere), commit and push; with `[pages] flavor = "gbrain"` the nag names gbrain's tools instead.

A machine that only runs sessions sets `[server] box = false` in its config, so its hooks always ask the server even when a clone of the pages
repository or a copy of the board's store sits on its disk (see [Moving the server to another box](#moving-the-server-to-another-box)); a machine with
no such clone needs nothing set.

`bin/stackshot doctor` works there too. A machine with no `oauth.env` and no installed `stackshot.service`
is a client machine, and doctor says so on its first line. It then checks only this machine's half:
the config, the client token, that the server answers `stackshot/fleet/client.py get whoami` for that token (and with
which machine name), lingering and the puller when the puller's unit is installed, and the four hooks.
It never checks or starts the server's units there. A unit check it could not run (the user manager
out of reach) is a warning, and doctor then exits 1 rather than reporting "all good".

A machine where no puller runs can pass `--no-puller`: `client install` then adds three more hooks
(`stackshot/fleet/client.py register` on SessionStart, `drain` on UserPromptSubmit, `seen` on Stop), so its sessions
register themselves and fetch what waits for them at each prompt.

## 8. The first item

In any session: call `create` with a subject naming the work that closes the item (no tag: the board shows the item's group
from its project), `project = "projects/getting-started"`, and a `next` line. The board at your base URL shows it within seconds,
the data repository has a commit, and a page update is owed for `projects/getting-started`: that is the page
rule, and `RULES.md` says how it works. By default (`[pilot] writer_owes_page = false`) the page's keeper is
charged and the router passes it the update; with `writer_owes_page = true` the session that wrote owes it and,
after `[page_rule] grace_minutes`, the reply of its next state-changing write says the write went through and the page is still owed. The
owing session's next prompt carries the nag. A project made with no page owes none (see "Adding a project").

## Adding a project

A project is an entry in `project-record.json` in the store, keyed by a permanent id (`prj_` and eight hex
digits). Its page is optional: the entry may point at a page of this instance, at a link to another knowledge
base, or at nothing. Make one from the checkout (global flags go before the command):

```bash
python3 stackshot/tools/project.py --by you create Acme --scope general
```

That project has no page and none is made; add `--make-page --page projects/acme` for a page, or
`--page https://example.com/acme` for a pointer. The other commands are `rename` (a dry run unless `--apply`), `move-page` (needs
`[pages] flavor = "gbrain"`, so it refuses on plain pages), `archive` and `reopen`, `agent-add` (with `--surface slack` for an agent that answers the Slack app's messages), `agent-mandate`, `agent-role` (the stored role of an agent: front, lead or builder; `agent-add --role` sets it when listing a background agent), `board-set` (the board's front, audit agent or builder, kept in its roster's `fields`; `front_agent` holds the front's own mandate line and keeper flag), `agent-retire`,
`agent-rename`, `agent-move` (an agent's entry to a project of another board), `mirror` and `show`; `--dry-run` writes nothing. `docs/projects.md` ("Projects: the record first")
has the table (so does the docstring at the top of `stackshot/tools/project.py`; `--help` lists only the command names, and `<command> -h` the flags). The client API has the same verbs as `stackshot/fleet/client.py post project`, `post project-agent`, `post project-agent-mandate`, `post project-agent-rename` and `post project-agent-retire`; `stackshot/fleet/client.py post project -h` prints only a one-line usage. Each verb writes the record
first and then, for a project with a page here, two lines of the page's frontmatter (`display-name:`
and `status:`; agents are kept in the record only). On plain pages the server writes a page file into `paths.brain` and does not commit or
push it. A project with a page and an agent (`agent-add`) gets a default mover from that agent. A project with no page does not: every item filed on it needs an explicit mover, or `create` is refused with "names no mover".

## Optional pieces

- **anchor-hub.** Fill `[anchor_hub]` (`enabled = true`, `hook_url`) and create
  `~/.config/stackshot/anchor-hub/env` (one `NAME=value` per line) with the tokens of the receivers you want:
  Slack (create the app from `anchor-hub-slack-manifest.json`, Socket Mode on; `SLACK_USER_TOKEN` is the
  user token and `SLACK_APP_TOKEN` the app-level token), Notion (`NOTION_TOKEN`, an integration token;
  `NOTION_HOOK_TOKEN` is optional, and without it Notion is polled instead of pushed), Google Drive and
  Gmail (set `[anchor_hub] google_oauth_envs` to `{ <label> = "<path to an oauth.env>" }`, the file holding
  `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`, then run `stackshot/anchors/anchor_hub_google_auth.py <label>`
  once per account), GitHub (the `gh` login you already have). Then run `./install.sh units --start`, which
  installs and starts the unit (and restarts the server): `doctor` only starts units while the server is
  down, so on a running instance it does not.
  Each receiver is independent; a missing token only disables that one.
  Notion's webhook verification token is taken once, when none is stored; anchor-hub writes it to its log for you
  to paste into the subscription form. To register again (a new subscription), remove the `"notion"` entry from
  `<paths.state>/anchor-hub/watches.json`, run `systemctl --user restart anchor-hub`, then have Notion send it.
- **A warm standby on a second machine.** `STACKSHOT_READ_ONLY=1` (a systemd drop-in on `stackshot.service` and
  `anchor-hub.service`) makes an instance read-only, for a board whose data directory is copied over from the
  live one: every write is refused, nothing runs in the background, and removing the drop-in and restarting
  promotes it. Which units stay off, what the copy job touches and the promotion steps are in
  [`docs/read-only-standby.md`](docs/read-only-standby.md).
- **A fleet operator.** If one session on the server box operates the others (relaunches them, runs
  cues), name it in `[fleet] operator_session`; the connector's `sessions` tool then shows it to cloud
  sessions as the one to hand fleet work to. Nothing else changes.
- **A Cloudflare MCP portal.** Fill `[portal]` and the portal's callback URI in
  `[auth] allowed_client_redirect_uris`, then run `./install.sh units --start`: it installs the sync unit
  that pushes the tool list to the portal after every server restart, and restarts the server so the
  sync runs once. `doctor` only starts units while the server is down, so on a running instance it does
  not.
- **Your own page store.** The pages directory can be any git checkout of markdown with YAML
  frontmatter (`title`, `display-name`, `agents`, `board`, `status`), under `projects/` and `infra/`, or the
  directory names you set in `[pages] dirs` (keep `[registries.projects] match` in step with it). An instance can point it at the GitHub mirror of a
  gbrain brain; `[pages] flavor = "gbrain"` switches the nag texts to gbrain's tools, `"plain"` (the
  default) tells sessions to edit the file and commit.

## Updating

```bash
cd ~/stackshot && ./deploy.sh
```

fast-forwards to `origin/main`, re-renders the units that changed, restarts only the affected
services (with `systemctl --user`) and waits for
`/healthz`. `bin/stackshot --version` prints the release version and the commit the checkout is at. `bin/stackshot doctor` afterwards is a good habit. The checkout's `origin` must be a repository
that carries `main` (the one you cloned in step 1): without it, deploy refuses with
`cannot fetch main from origin (…)` and changes nothing.

Run `./deploy.sh` on its own; do not `git pull` first. deploy.sh decides what to restart by comparing the checkout's
current commit with `origin/main`. After a manual `git pull` (or `git merge`) the two are equal, so it prints
`already at origin/main; nothing to deploy` and restarts nothing: the old code keeps running. If that has happened,
`./install.sh units --start` re-renders the units and restarts the server, the config watcher, the puller and (when
enabled) anchor-hub; the board is republished by the publisher's next run, within ten minutes.

### Changing the config

Edit `stackshot.toml` and save: nothing else to run. `stackshot-reload.path` sees the file change and
`stackshot-reload.service` runs `systemctl --user reload` on the server and anchor-hub, which sends each a
SIGHUP; each re-reads the file and checks it as `python3 stackshot/core/config.py check` does. What happens next, in the
journal (`journalctl --user -u stackshot.service`, lines starting `config reload:`):

- **A valid file** is live at once: the next tool call, gate, render or delivery reads the new value, and the
  server publishes the board once.
- **A broken file** (a TOML syntax error, a removed mode) is refused with the reason; the service keeps
  running on the config it had.
- **A setting only a start can apply** is logged as `<key> changed: takes effect at the next restart` and
  keeps its running value until then: the bind address (`[server]`), the OAuth setup (`[auth]` mode, base_url,
  allowed_client_redirect_uris, portal_identity), every `[paths]` entry, `[ids] letter`, `[runner] process`, the text written
  into the tool descriptions (`[instance]` name, owner, board_url, timezone, `[subject] prefixes`,
  `[fleet] operator_label`, `[freshness]`) and anchor-hub's receiver setup (`[anchor_hub]` hook_url, hook_port,
  slack_team, self_emails, github_login, gmail_topics, gmail_names). `[server] port`, `[instance] timezone`, `[anchor_hub] enabled`,
  `[audit] enabled` and `at`, `[portal]`, and `[runner] process` also need `./install.sh units` first, since the units carry
  them. The list is `RESTART_ONLY` in `stackshot/core/config.py`; `systemctl --user restart stackshot.service` (and
  `anchor-hub.service`) applies them.

Code is not watched: `./deploy.sh` restarts what a change touches. A reload by hand is
`systemctl --user reload stackshot.service`.

### An instance installed in the system scope

Earlier releases could install the server's units under `/etc/systemd/system` (`[units] scope = "system"`). That
option is gone: the units are user units, and a config that still says `scope = "system"` (or names one of the
removed `[client]` modes: `reads`, `sessions`, `delivery`, `liveness` at a value other than `api`, `client`, `inbox`,
`puller`) is refused by `stackshot/core/config.py`, so `install.sh`, `deploy.sh`, `doctor` and the reboot hooks stop with one line
naming the key; `install.sh units` also refuses while a system-scope `stackshot.service` is enabled or running. Such an
instance moves to user units **before** updating, with the previous release's section
"Moving an instance from system to user scope" (a section of that release's INSTALL.md, which this repository does not keep),
then updates as above. The keys themselves may stay in the config at their one remaining value (`doctor` lists them as
obsolete) or be dropped; the system unit files left disabled on disk are harmless and `doctor` notes them.

### Moving the server to another box

The server runs on one box and the sessions (the pane hooks and the puller) on others. When the server moves, set these, and only
these, which this repository's settings reference ([`docs/configuration.md`](docs/configuration.md)) describes in full.

On the new server box:

| Setting | What to set |
|---|---|
| `[server] box = true` | This box reads the page registry and page times from its own checkouts. The value is `true` or `false` (the strings `"true"` and `"false"` in any case, with spaces around them, read the same); anything else reads as unset, and `doctor` and a server start say so. |
| `[fleet] publisher_letter` | The key of the Machines panel's first column. Set it: a box whose hostname has no row in `paths.fleet_names` and no fleet machine of that name is otherwise keyed by its lower-cased hostname, and `reboot-hooks/reboot-queue.py` and `push.py` use the same key. The letter must not belong to another machine of the fleet. The server box's own puller takes this letter when it first registers, and any other machine registering first takes another one, so the panel shows one card for the server. The cleanest route for a new server box is still `stackshot setup` there, which writes the box's row in `paths.fleet_names` with this letter, or a row you add by hand (`<os hostname>`, `<fleet name>`, `<letter>`, tab-separated). |
| `[paths]` | `repo`, `store`, `brain` and `fleet_names` point at this box's checkouts and files, which are copied or cloned here first. `brain` is the pages checkout the server keeps fresh. |
| `[server] host`, `port`; `[instance] board_url`; `[auth] base_url` | The address the server binds and the one the board and the sign-in answer to. |
| `[release] deploy_ssh` | Empty, or this box's own hostname. Any other value (one left over from the time this box ran releases for another server, an address, an ssh alias) makes the publisher's commands refuse here, the deploy's republish and the reboot hook's flush among them; the running server publishes all the same. |

On every box that only runs sessions:

| Setting | What to set |
|---|---|
| `[server] box = false` | (`false`, or the string `"false"` in any case with spaces around it.) The pane hooks ask the server's client API for the page registry and page times even when a clone of the pages repository or the board's store is on the disk (the clone is no longer read), and the SessionStart hook never renders a brief from a local store. |
| `<secrets>/client.url` (else `[client] url`) | The server's new address; `stackshot client install --url <server> --token-file <file>` writes it. A box that was the server keeps a `client.url` pointing at its own loopback port until this is changed. |

Left unset, `[server] box` keeps the older rule: a machine that holds the pages checkout is taken for the server box, unless `[release] deploy_ssh`
names another machine. Such a machine asks the server for the registry and page times, keeps showing a keeper its pages' text from the checkout, and renders no local brief.

A session that changed the board without needing a page change drops its page debt with `pages.py clear <key>`. The reminder on its own box
is local, but the owed list is the server's, so a box that is not the server host (`[release] deploy_ssh` names another box, or
`[server] box = false`) runs the same clear on the server host: `ssh -o BatchMode=yes <[release] deploy_ssh>`, in the checkout `~/stackshot`
there, carrying the session's id, name and permanent id, with `--force` passed on. Set `[release] deploy_ssh` on every box that only runs
sessions and give its user an ssh key that logs in to the server host with no prompt. The
command prints the server's own result lines. Exit 0: cleared. Exit 3: another writer's debt was kept, on either box. Exit 4: the server's
entry stays (no plain host name in `deploy_ssh`, ssh or the run there failed, the server's checkout is older than this feature, or the
server host could not rewrite its owed list, also when the clear runs there); the reminders on the box it ran on are dropped all the same.
Off the server host, the line that says so gives the command to run there, which carries the session's id, name and permanent id. A session
name that is not a plain name is never sent by `clear` itself: when the server then keeps a debt, the reply says so and gives that command.
A box with neither `deploy_ssh` nor `[server] box = false` is read as the server host, and clears only what it holds itself.

The publisher's commands run on the server host only. `stackshot publish publish`, `bump` and `flush` render the board from the box's own
copy of the store and its own state, then commit and push it, so on a box that is not the server host (`[release] deploy_ssh` names another
box, or `[server] box = false` with no host named) each prints one line, exits 1 and fetches, writes, commits and pushes nothing; a script or
a pass run by hand that reaches the publisher is refused the same way. The line names the server (the host in `deploy_ssh`; without a plain
host name, the address this box's client reaches it at, when that is another box's) and the command that runs there. A script that publishes
after a change of its own runs that command on the server, for example `ssh <server> '~/stackshot/bin/stackshot publish bump'`. `brief` and
`render` only read, and run on any box. The decision is the one `./install.sh units` makes (below), with no `--force-host`: a config that
names no server host (a one-box or a fresh install) refuses nothing, a host word whose lookup does not resolve refuses, and a check that
cannot run at all refuses nothing. A box with neither setting is read as the server host, so set one on every box that only runs sessions, a
former server box first.

The running server and `stackshot minute` publish without that check: after a write, on the timer and for the `bump_versions` tool, whatever
the config calls their box. So a server that `deploy_ssh` names by an address or an ssh alias goes on publishing, and only the commands are
refused there: `deploy.sh`'s republish ends in a warning and the server's timer publishes, and `reboot-hooks/stackshot-hook flush-stop`
fails and leaves the server running. Name the server host by its hostname and the commands run too. The other side of it: a server started on
a box that is not the server host publishes that box's copy, so start it on the server host only (`./install.sh units` refuses elsewhere;
`--force-host`, which `stackshot setup` and `stackshot doctor` pass, installs it anyway).

A box that runs `release.sh` for a server on another box sets `[release] deploy_ssh` to that box. The release deploys there and copies its
last-good record there, which the server reads to settle released items. When the record was already made before the setting, run
`./release.sh --copy-record` on that box once, or wait for its next release. While a release runs it also tells the server box so, over the same
ssh and with nothing more to set, once both checkouts hold `stackshot/core/release_running.py`.

The server's units belong on the server host only, so `./install.sh units` checks it once, first, before it touches lingering or any unit.
The config names the server host in `[release] deploy_ssh` (the host the server runs on, for a box that only runs `release.sh`; a name, an
alias, `user@host` or a host word) and says "not this box" with `[server] box = false`. On a box that is not that host, `units` prints one line
(naming the configured host or the setting, this box and the flag), exits 1 and installs nothing; a `deploy_ssh` that names this box (its own
name or short name, or a loopback name or address) is the server host. A config that names no server host (the default) refuses nothing, and a
read-only standby ([docs/read-only-standby.md](docs/read-only-standby.md)) is never refused. `./install.sh units --force-host` skips the check
for a deliberate install, for example on the new server box before its config says so. `render`, `puller` and `minute-off` are not checked.
`stackshot setup`, `stackshot doctor` (when it starts the server) and `deploy.sh` pass `--force-host` themselves: each runs on the server host by
its own nature, and a refusal in the middle of a deploy would leave it half done.

Some limits of the check, all on the safe side (a refusal, never a wrong install):

- The check makes no lookup of its own, so an ssh alias of this box, or one of its non-loopback addresses (a VPN address, say), does not count as
  this box, and `deploy_ssh` naming this box that way is refused. Name this box by its hostname in `deploy_ssh`, or pass `--force-host`.
- A host word (`host:<role>`) whose `[hosts]` lookup does not resolve (no lookup configured, or it failed) stays a word and names no box this one
  can be, so `units` refuses and says the lookup did not resolve. Fix the lookup or name the host, or pass `--force-host`.
- The publisher's check (above) shares the first two limits and takes no flag: name the server host by its hostname.
- A `deploy_ssh` that names another box wins over `[server] box = true`: the box is refused all the same.
- If the config cannot be read for the check (the check itself fails), nothing is refused and the install goes on: the check only stops a known
  wrong host, it never blocks an install it cannot judge.

## Where things are

| | Path | Set by |
|---|---|---|
| config | `~/.config/stackshot/stackshot.toml` | setup, then you; on another machine `client install` writes it once from the server's settings |
| secrets | `~/.config/stackshot/` (`oauth.env`, `ui-session.key`, `client.token`, `client-tokens/`, `anchor-hub/`) | setup, you, `client mint` |
| state | `~/.local/state/stackshot/` (ledger, inbox, routing, cimd cache); the services log to journald | the services |
| data | `~/stackshot-data/` (store, `board.md`, `RULES.md`, `pages/`) | the publisher and you |
| units | `~/.config/systemd/user/`: `stackshot.service`, `stackshot-reload.service` (reloads the server and anchor-hub when the config file changes: SIGHUP, no restart), `stackshot-reload.path` (the watcher that triggers it), `stackshot-puller.service`, and with their options `stackshot-portal-sync.service`, the portal drop-in `stackshot.service.d/portal-sync.conf`, `anchor-hub.service` and, with `[runner] process` at `"unit"` (the default; not on a standby, where one installed earlier is removed), `stackshot-minute.service` (the minute set's runner as a process of its own; [`docs/server-passes.md`](docs/server-passes.md#the-runners-unit) says how to switch and roll back) | `install.sh` via setup |
| hooks | `~/stackshot/client/hooks/` (in the checkout; `client.sh` for a machine with `--no-puller`) | the repository; `client install` wires them |

A typical deployment is described in [docs/overview.md](docs/overview.md): one server box, further client machines, a gbrain brain as the page store,
an access proxy in front, and sala as the fleet operator.
