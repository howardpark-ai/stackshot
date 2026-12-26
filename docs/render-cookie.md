# The render cookie

What this page covers: the read-only session cookie a session on the server box uses to look at signed-in board pages headlessly: how it is issued, listed and revoked, what it can open, and what it can never do. Back to the [README](../README.md).

The code is `stackshot/web/auth/render_cookie.py`. The sign-in it builds on is `stackshot/web/auth/signin.py`.

## What it is

A cookie named `stackshot_ui`, the one the board's own sign-in sets, signed with the board's own key (`<secrets>/ui-session.key`, which never leaves the server box). Its signed payload names the board owner's address, an expiry 30 days out, a random id and a read-only marker (`ro`). The board reads it as a session of the owner, so a page draws as the owner sees it, and the check below limits what it may ask for.

## How a session gets one

On the server box, as the user that runs the board. Each board server has its own state folder and its own `render-cookies.json`, so a cookie works only on the board that issued it: issue one per board, with that board's config.

```
STACKSHOT_CONFIG=<that board's stackshot.toml> uv run --extra server stackshot render-cookie issue
```

It prints the cookie's id, its expiry date and the file's path, and nothing else. The value is written as one line, `stackshot_ui=<value>`, to one file per board: `~/.config/stackshot/render-cookie` for the owner board (`main`, or a board with no front-door name) and `~/.config/stackshot/render-cookie.<board>` for any other, where `<board>` is its `[behind_frontdoor] board_name` (the stackshot-dev board's is `~/.config/stackshot/render-cookie.stackshot-dev`). The file is made 0600 from the start in the same folder, fsynced and renamed over the old one. The value is never printed, never taken from the command line and never logged. A headless renderer reads the file and sends the line as its `Cookie` header. Issuing again for the same board replaces that board's file; the earlier cookie stays valid until it expires or is revoked. Issuing for one board never touches another board's file. A board name outside `[a-z][a-z0-9-]{1,31}` is refused (exit 2) before anything is stored.

A headless renderer picks the file by the URL's first path segment: if the segment is a board name and `~/.config/stackshot/render-cookie.<segment>` exists it should read that file, else `~/.config/stackshot/render-cookie`. A `?board=` query on `/` stays on the default file.

A board's page has two addresses: its own, `/<board>/...`, which the board's own server answers, and its place in the `/` shell (`/?board=<board>&canvas=<n>`, `/?board=<board>`), which the server at `/` answers; an item has the one address `/<board>/items/<id>`, which shows a person its full view and a board's cookie the item's page. Each server reads only its own `render-cookies.json`, so a board's cookie is known to its own server and to no other. A request that carries a board's own cookie is therefore answered at the board's own address: `/<board>/canvas/<n>` (and its `/versions/<id>`), `/<board>/items/<id>`, `/<board>/`, `/<board>/closed`, `/<board>/projects` and `/<board>/canvas` draw the page there with a 200 and no redirect, where a person's session is sent on to the shell. A renderer follows no redirect to `/?board=...` with a board's cookie: that address is another server's and refuses it. Nothing about the cookie widens: it is still known to one board, and `/<other-board>/...` and `/?board=<other-board>...` are refused or 404 as before.

A cookie sent to a board that did not issue it (its id is not in that board's `render-cookies.json`) is refused 403 with "this render cookie is not known to this board: issue one for this board on the server box", apart from the revoked-or-expired text.

The command refuses on a box that is not the server host (the key is not there), and on a read-only standby.

## List and revoke

```
stackshot render-cookie list          # id, issued, expires, revoked (ISO dates)
stackshot render-cookie revoke <id>
```

`<state>/render-cookies.json` keeps the id, the issue and expiry times and the revoke time of each cookie, never a value. It is written atomically. The board reads it on each request that carries a read-only cookie, with no cache, so a revoked cookie is refused from the next request. An id the file does not know is refused too.

## What it can open

A request with a read-only cookie is served only for `GET` and `HEAD` of these paths (the board's own `/<name>` address in front of them is allowed; on a server with no path prefix, in front of `/items/<id>` only): the board home (`/`, `/index.html`, and `/<name>/` itself, drawn in place for this cookie), `/boards`, `/closed`, `/projects`, `/search`, `/canvas` (the list of canvases), an item's page (`/items/<id>`, `/items/<id>/brief`, `/items/<id>/answer-frame`), a canvas (`/canvas/<n>`, its `/versions/<id>`, `/raw` and `/revision`), `/render-stamp` (an open page's poll, which says when the home it holds was drawn), `/open`, `/runners` (drawn with no switch button), a project's page (`/<page dir>/<slug>`, one segment after a `[pages] dirs` folder; a sub-page is not read; its answer forms stay without a token), `/audits` (only when the board's first member is an admin, else the same 403 as for anyone who is not; `/<name>/audits` redirects to it), `/fragment-routes.json` (the list of pages the app can draw inline), and the static files the pages load (the icons, `favicon`, `robots.txt`, `manifest.webmanifest`, `/fonts/...`). The list is `PAGE_VIEWS` in the module; project pages are matched by `_project_page_rx` there.

## What it can never do

- Change anything. `POST`, `PUT`, `PATCH` and `DELETE` get a plain 403, and so does any other `GET`: the client API, the MCP and OAuth routes, the token routes, the sign-in routes and sign-out, attachments, `board.md` and the other site files.
- Be renewed or turned into another session. The sliding renewal of the full session skips it, and no route that sets a cookie or hands out a token is reachable with it.
- Outlive its expiry or a revocation. A forged or edited cookie fails the signature and gets a 403.

## The log

Each change and each refusal leaves a line in the [access log](access-log.md), never the value: `render_cookie_issue` (id, expiry date), `render_cookie_revoke` (id), and `render_cookie` refused with a reason: `write_refused` and `not_a_page` (id, method, path), `revoked`, `expired`, `unknown` (id), `bad_signature`. A request that repeats is one line an hour.

The checks are in `tests/signin_cookies_scenario.py`.


## A sample board for a render check

A render check that has no cookie for a board can draw the pages of an invented one instead:

```
uv run --extra server stackshot sample-board [--port N]
```

It prints one JSON line, `{"url": "http://127.0.0.1:<port>", "pages": {<name>: <path>}}`, and serves until SIGTERM or Ctrl-C. The pages are the home, Closed, Projects, one project page, four items (a decision with its options, open and done steps with a long title, a waiting one, a completed one) and two briefs, drawn by the board's own renderers over items written into a temporary folder that is removed on the way out. It reads no board, config, secret or brain of the box, makes no outbound call, listens on `127.0.0.1` alone, asks for no sign-in and refuses every method but GET and HEAD. The pages' own words are English; some of the invented items are written in Korean. A shell that draws board pages inside its own frame gets what a board gives it: the route list at `/fragment-routes.json` and, for a request with the header `X-Sala-Shell: 1`, the page's content-only fragment ([board UI](board-ui.md)). The list is the board's whole list, so it also names pages the sample does not serve (runners, audits, search, open, canvas). `/answer-tokens?ids=...` gives each invented item the fixed made-up token `sample`, so the answer boxes on the home and project pages draw as usable; no sign-in key is made or read, and sending an answer is refused with 405 like every other write, so nothing changes. The page's script asks for `/answer-tokens` at the root of the address it is served from, so a proxy in front of the sample has to forward that path as well as the pages.

It does not stand in for a board's own data or settings: what a board's config or locale file changes is not shown.
