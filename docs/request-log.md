# The request log

What this page covers: the server's request log (what a line holds, where the files are, how long they are kept and what is never written) and the one command that summarizes it. Back to the [README](../README.md).

The server writes one JSON line for every HTTP request it answers, plus a line when it starts and when it stops cleanly. It is there to read the server's health and latency back: how long a page or a tool call takes, which routes fail, when the server restarted. It is on by default and needs no setting.

## The files

- The directory is `<state>/requests/`, where `<state>` is `[paths] state`.
- One file per UTC day, `requests-YYYY-MM-DD.jsonl`. A line is appended as the request ends, under one lock, and flushed at once.
- At the first write of a new day, and at the start, a background thread gzips every finished day's file to `requests-YYYY-MM-DD.jsonl.gz` and deletes the files more than 90 days old. A request never waits for it.
- A write that fails (a full disk, a read-only directory) never fails a request: the server prints one line on stderr, at most once in ten minutes, and the next write tries again.
- A warm [read-only standby copy](read-only-standby.md) writes nothing under its state directory, so it keeps no log.

## What a line holds

| Field | Meaning |
|---|---|
| `ts` | When the request ended: UTC, with milliseconds. |
| `method` | The HTTP method when it is one of GET, HEAD, POST, PUT, PATCH, DELETE or OPTIONS; any other text a client sends as a method is `OTHER`. |
| `route` | The route, never the address: a path parameter's value is replaced by its name (`/items/{key}/answer`); a catch-all is `/{name}`, whatever its first folder; a path no route took is `(unmatched)`. The MCP endpoint is one path, so its route is the JSON-RPC method (`mcp:tools/list`) or, for a tool call, `tool:<name>` of a tool the server has (`tool:{other}` for any other name). The client API keeps its verb (`/client/poll`) only when its handler took the verb; a guess, or a call that was refused before its verb was read (no token), is `/client/{other}`. |
| `status` | The response status (0 when the client left before there was one). |
| `ms` | The request's whole time in milliseconds, from the first byte in to the last byte out. |
| `bytes` | The response size in bytes. |
| `caller` | The machine a client token belongs to (a name the server holds), or the `sender` of an accepted call to a tool the server has, when it is a lower-case label of letters, digits and hyphens (up to 61 characters), the shape of a session's own name; otherwise `anon`. A call the tool layer refused, a made-up tool name and any other `sender` text are `anon`. |
| `reason` | For a refused `POST /client/said-vouch`, a fixed word naming the check that failed: `body` (not a JSON object), `sender`, `not_sala` (a 403), `agent`, `text`, `ts`, `not_front` (no project page lists the agent as a front agent), `not_signed_in` (a 403 at the board's own name: the `X-Sala-Signed-In` header). Never anything that was sent. Absent otherwise. |
| `times` | For a Closed page drawn for a person's boards: where its time went, phase names to whole milliseconds (the phases of the `Server-Timing` header, below, taken when the page was drawn). Absent otherwise. |
| `err` | For an exception: its type and where it was raised, `<type> at <module>:<function>:<line>`, and nothing it says. For a 5xx the app answered with no exception: `status <n>`. |

A start line is `{"kind":"start","pid":...,"head":"<short commit>","mode":"unit"}` (`mode` is where the minute runner runs, `[runner] process` as the server reads it: `unit` at the default, or `inline`); a clean stop is `{"kind":"stop","pid":...}`.

A `POST /<name>/client/said-vouch` ([client contract](client-contract.md#the-said-vouch)) also writes one line of its own, `{"ts":...,"kind":"vouch","agent":"<front agent>","id":"<vouch id>","status":200}`; a refused call has no `agent` or `id`.

## Sends from the pages

Every attempt to send from a page of the board (a pick, a step's Done, a note, a comment) is one more line in the same files, whether it was recorded or not. Read them with `grep '"kind":"send"' <state>/requests/requests-*.jsonl` (a finished day: `zcat`).

```
{"ts":"2026-11-22T09:36:53.123Z","kind":"send","source":"server","surface":"panel","app":"standalone","attempt":"k3j9d0aa","action":"decision","ok":false,"status":403,"error":"refused: the form's token does not match; reload the item's page and send again","board":"north","item":"north#12","dev":"phone","who":"Oliver"}
```

| Field | Meaning |
|---|---|
| `source` | `server`: the answer route's own line, one for every `POST /items/{key}/answer`. `page`: the page's report of a send that failed with no reply from that route. `client`: one `POST /client/answer` ([client contract](client-contract.md#a-tap-on-a-decision-card)), accepted or refused, with the caller (a key as `key <fingerprint start>`, a machine token's machine by name) as `caller`, and no `surface`, `app`, `attempt` or `action`. |
| `surface` | Where the press was: `home-card` (a row on the home, a project, Closed, search or all-boards page), `panel` (the item panel), `item-page`, `brief-page`, `answer-frame`; with `-canvas` after it when the option sent was picked in the item's canvas. `unknown` when the sender named none (an older cached page, a script, a form posted without script), and another site's own name when it gave one. |
| `app` | `standalone` (the page runs as an installed app) or `browser`. Beside it, `dev` is `phone`, `desktop` or `bot` from the User-Agent. |
| `action` | `decision` (an option picked), `step-done`, `step-note`, `note` (words in place of a pick), `comment`, `other`. Missing when the request was refused before its form was read. |
| `ok`, `status`, `code` | Whether something was recorded, the HTTP status (0: no reply at all) and the answer's code (`decision`, `done`, `stale`, `closed`, `empty`, ...). |
| `error` | Only when `ok` is false. From the server: the refusal's sentence, `nothing recorded: <code>`, or an exception's type and place. From a page: `network`, `timeout`, `http` (an error status from something in front of the server), `bad-reply`, `not-sent` (the press sent nothing), why a press sent nothing by design, each also said on the form (`empty`: nothing picked or written; `no-note`: nothing written where only words are sent; `uploading`; `busy`: a send under way; `spent`: already sent; `repeat`: pressed again within 8 s; `no-token`: the row's send token could not be read, so it has no Send), `exception:<name>`, `other`. |
| `attempt` | The page's id of the attempt: a `server` line and a `page` line with the same one are one press. |
| `ago_s` | On a page's report, the seconds since the failure (a report kept while offline arrives later). |
| `board`, `item`, `who` | The board, the item and the signed-in member. `item` is missing when the address names no item the board holds. |

A send line never holds the words typed, a file's name, a token or a cookie.

**For another site.** A site that shows the [answer frame](answer-frame.md) adds `surface=<name>` to the frame's address. A sender that posts to the answer route itself sets the header `X-Send-Surface: <name>`. A name is `[a-z][a-z0-9-]{0,31}`; anything else is logged as `unknown`, and the send goes through the same either way.

A page's send also carries `X-Send-Once`, one id for the thing sent, kept until a reply comes: the same words sent again under it (a reply that was lost) get the first code and are recorded once, until the server restarts.

The page's report is `POST /items/{key}/send-report`, behind the same sign-in and origin check as an answer, 1 KB at most. A report that cannot be delivered is kept in the browser (10 at most), tried again when a page loads or the network returns, and dropped after 5 tries.

## What is never written

The query string, a header, a cookie, an Authorization value, a token, a request or response body, an IP address and a user agent (the [arrival record](#how-a-page-request-arrived), a separate folder kept 14 days, holds a cleaned referer, redirect target, device class, member name, address, host and app token). The route is built from the path alone; a sign-in link's one-time values travel in the query string and never reach the file. No text a client typed freely is written, apart from the one label above: the route is a template or a fixed word, the method one of seven or `OTHER`, the caller a validated label or `anon`. An exception's message is never written, because it can hold anything (a URL with a password, a header, a body); `err` is the type and the place only, and the full message stays in the server's own log with its traceback.

The wrapper that writes the log sits outside every other layer of the HTTP app and passes each message through as it comes: it reads no body, buffers nothing and changes nothing, so a streamed response reaches the client as before.

## How a page request arrived

A second, shorter record answers one question: how did a person land on this page (a link in chat or mail, a typed address, a redirect)? It is for the people who run the server, read from the files on its machine.

- The directory is `<state>/arrivals/`, with the same day files, gzip and pruning as above (one folder 0700, files 0600, the owner's only). Its files are deleted when they are more than 14 days old, at the first write of a day. The request log above keeps its 90 days.
- A day file holds at most 5 MiB (5,242,880 bytes, about 35,000 lines; 14 days at most 70 MiB). A line that would pass it is dropped, never the page, and the server's stderr says so once for that day; the next day starts a new file. The request log above has no such ceiling.
- A line is written for a page request only: a GET or HEAD that is not an MCP call (the `/mcp` path included), a tool call or a client-API call. A line holds `ts`, `method`, `route`, `status`, `dev` and, when there is one: `ref`, `to`, `who`, `ip`, `host`, `app`, `ua`.
- `ref` is the Referer and `to` the Location of a redirect (a 3xx), each cut to scheme, host (no port, user or password) and path (a scheme-relative `//user:pw@h/p` is kept as `//h/p`); the fragment and every query parameter but two are dropped. A path segment is written `{token}` when it has 20 or more characters of `A-Z a-z 0-9 _ -` (a digit or not), or contains any of `.` `%` `+` `=` `;`, or follows `files-up` (the memo box's upload token). The one exception: a page's `.html` ending is set aside before the check, so `12.html` stays. Short route words, board names, numbers and short slugs stay as they are. Of the query only `board` and `item` stay, each with the same check on its value: a value that would be written `{token}` as a path segment (or is not made of letters, digits, `.`, `_`, `-`, at most 64) is written `{token}` too, and the name stays.
- `dev` is `phone`, `desktop` or `bot` from the User-Agent (none at all is `bot`). The raw User-Agent is kept, up to 80 characters, for a bot only, since its name says which tool opened a link; a person's browser string is not kept.
- `host` is the request's Host header, lowercased: its leading run of `a-z 0-9 . -` (a port, a path or a query after it is cut), at most 100 characters. `app` is the User-Agent's app token with its version, `name/version` of the first token that is not a browser engine's own (`salaapp/0.5.10`; name of `A-Z a-z 0-9 . _ -`, at most 31 characters, version at most 16), else a browser's family only (`Edge`, `Opera`, `Firefox`, `Chrome`, `Safari`, no version), else left out. Both are cut from a header, never copied: no other part of the User-Agent, no cookie and no query reaches the line, and a header that fits no shape leaves the field out. A line of a phone app's launch names its host and version.
- `who` is the signed-in member's short name (the name the members file stores), never the cookie, the address or an account id. A request with no valid sign-in has none.
- `ip` is the client address as the server reads it: when the connection comes from the loopback proxy in front of it (the splitter's Caddy, which keeps a tunnel's `X-Forwarded-For` from a trusted loopback peer), uvicorn takes the client from `X-Forwarded-For`, and that is the address kept; from any other peer the address is the peer's. No header is read by this record itself, so a caller cannot choose the address by sending one.
- Never written: the cookie, any token, an Authorization value, a request body, a query value of any other name. Nothing reads the folder through a web route or a tool.
- The line is formed and written on a worker thread after the response is on its way, so the member lookup (it reads the sign-in and the members file) never holds a page up. At most 256 lines wait for a thread; one more is dropped.
- A line that cannot be formed or written is dropped: the page and the request log's own line are not touched. A read-only standby copy writes none (the switch is read at each write, so no line is made even if it changes after the server is built); the arrivals folder is a record of requests, not the board's state, so the tests that check a GET changes no state leave it out, as they leave out the request log.

## Where a page's time goes

A page's answer to a signed-in GET or HEAD (2xx, HTML) carries a `Server-Timing` header, readable in a browser's network panel or with `curl -D -`. A page answer or redirect that took more than 0.8 s to start, and a board's `home_rows` answer to the all-boards page (JSON, no header) that did, also prints one line in the server's log, `slow page: page=open_page status=200 auth=3ms ... total=912ms` (`page` is the handler's name, not the address). Both otherwise hold phase names and milliseconds only (the line also the `openrows` count), and a standby copy sends them too. A request with no sign-in that holds gets no header, the sign-out page included.

| Phase | What it times |
|---|---|
| `total` | The request inside the server, up to the start of the answer. |
| `auth` | Reading and checking the sign-in and session cookies. |
| `queue` | Waiting for a worker thread. |
| `home` | The board home: the kept copy, the wait behind another draw of it, or a new draw. |
| `load` | Reading the board from the store. |
| `draw` | Drawing the page. |
| `lists` | Sorting a board's open items into the home lists, for the all-boards page. Holds `classify`, `sort` and `stages`; `lists` less those three is time no part names. |
| `cards` | Drawing that board's rows of those lists. |
| `classify` | Reading each open row and putting it into its list. Holds `behind`, and `scoped` when the queue asks first. |
| `behind` | The queued-behind map over the open rows. Holds `front` and `names`. |
| `front` | Asking, for each on-agent candidate, whether its mover is a front agent (the session roles). |
| `names` | Looking up each candidate mover's session name. |
| `scoped` | Mapping the anchors to the items they are scoped to. |
| `sort` | The final sort of the lists. |
| `stages` | Which items wait for a running release, and each release's stage. Holds `releases`, `prlinks` and `releaselog`. |
| `prlinks` | Finding the pull requests each item's anchors and open steps name. |
| `releaselog` | Reading the running releases' logs. |
| `systemctl` | The `systemctl` calls inside `releases`. |
| `gitorigin` | The one `git remote get-url` of a process. |
| `sessionfile` | Waiting for and re-reading the session registry files. |
| `boxcopy` | Looking after the local copy of the files of another box, the wait for a copy included. |
| `registry` | Building the page registry again after a file or setting changed. |
| `registrydb` | Reading the registry database, or its kept answer, with the wait for another reader. |
| `hostlookup` | Waiting for and running a `[hosts]` lookup command. |
| `openrows` | A count, not a time: the open rows the lists were made from. |
| `gc` | Garbage collection in the server process while the request ran; it stops every thread. |
| `releases` | Asking systemd (and the release notes a release box left) which releases run. Part of `draw`. |
| `cpu` | CPU time of the threads in `load`, `draw`, `lists` and `cards`. Far less than those together means they waited. |
| `boards`, `rows`, `peer` | The all-boards view: reading every board, this board's own rows, and the slowest of the other boards. |
| `post` | What is done to the drawn page before it is sent: the person's panel, menu and links, and gzip. |

Phases are wall time, summed over repeats, and they nest (`load`, `draw`, `lists` and `cards` are inside `home` or `rows`), so they do not add up to `total`. A phase that did not run is left out. The time a request spends before the server takes it (the tunnel, the splitter's proxy, a busy event loop) is not in `total`: compare `total` with the client's time to first byte.

A slow `GET /client/items` prints both lines too (`page=client_items`, its read the phase `client`). A slow one also prints a second line, `slow draw: page=board_home wall=5000ms cpu=640ms proc_cpu=4900ms threads=12 gc=0ms load=2179/310ms ... lock.home=0/0ms vcsw=40 icsw=12`. Each `name=<wall>/<CPU of the request's thread>ms` is one of the phases above or a step this line alone has: `read.fleet`, `read.items`, `read.projects`, `read.anchors`, `read.machines` (the reads inside `load`), `lock.<name>` (the wait for a lock), `sub.<program>` (a subprocess). `proc_cpu` is the CPU time of the whole process over the request: near `wall` with a small `cpu`, other threads had the interpreter. `inblock` (blocks read from disk), `majflt`, `vcsw` (the thread blocked) and `icsw` (it was preempted) are the request's threads' own counts.

## The summary

```
python3 -m stackshot requests summary [--since 24h] [--until now] [--top 10] [--route TEXT] [--json]
```

- `--since` and `--until` take a date (`2026-11-22`), a date and time (`2026-11-22T14:30`), or a time back from now (`90m`, `24h`, `7d`). A date or time with no offset is in the instance's timezone, `[instance] timezone`, which is also the zone every printed time is in. A bare date in `--until` means the end of that day. The default range is the last 24 hours.
- The output is a table per route (count, p50, p95 and max in ms, and the 5xx count), the slowest calls (`--top`), the errors (a 5xx or a line with `err`: the count and the first few), the server starts and stops in the range, and the totals (requests and the error rate). A percentile is the value at position ceil(q x n) of the n times in order (p95 of 20 times is the 19th).
- `--route TEXT` keeps the requests whose route contains the text. `--json` prints the same as JSON.
- It reads plain and gzipped files, skips a half-written last line and a missing day, and an empty range prints `no requests in range` and exits 0.
