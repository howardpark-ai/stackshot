## The sessions page

A board can offer the pages of a sessions manager (a separate program, on another machine) under `/sessions/` of its own address, for the board's owner alone. The owner signs in once, at the board's address, and finds a Sessions icon next to Log out; nothing of the manager is reachable without that sign-in.

```toml
[sessions_proxy]
url = "https://192.0.2.10:8445"        # the manager's private HTTPS listener
host = "sessions.example.test"         # the name in its certificate
key_file = "~/.config/stackshot/sala-proxy.key"
```

- **Who.** The check is made by the board server, on its own browser sign-in (the proxy's `forward_auth` answers a connector's bearer token and cannot name a browser). Signed out: a browser is sent to the sign-in and comes back, a script gets a 401. Signed in and not an owner (a member who is no admin, see `admin` in `[[members]]`): 403, and nothing is sent. The owner is the board's admin, the first member unless others are written `admin = true`. The Sessions icon is drawn for the owner only.
- **The sala app's cookie.** When the board's own sign-in names nobody and the request holds the sala app's cookie (`__Host-sala_app`, set by sala's sign-in) and the config has a `[sala_app]` table, the board asks sala's `/app-signin/verify` (on the listener of `[sessions_proxy]`, the cookie and nothing else, 3 seconds) who it is, and the address must pass the same owner check as the board's own sign-in. The answer is kept 60 seconds in memory under a hash of the cookie, so sala's removal of an address shows within a minute. An unknown or expired cookie is a 401 (never the sign-in page: the app reads a 401 as a sign-out); sala not answering is a 503 with `X-Stackshot-Upstream: sala-unreachable` and `Retry-After`, never a 401 and never an owner. The board's own cookie wins when both are sent. The cookie never goes to the manager, is never logged, and is accepted on `/sessions/` only: no other page and no MCP route reads it.
- **What is sent.** `/sessions` is taken off the path and the query is kept. The request goes to `url` with `Host` and the TLS server name set to `host`, and the certificate is always checked (a name that does not match, or an unknown authority, is a 502). Two headers say who is calling: `X-Forwarded-User` (the owner's sign-in address) and `X-Stackshot-Proxy-Key` (the key); `X-Forwarded-Prefix: /sessions` tells the manager where its pages are mounted, and a value the browser sends for it is dropped. The caller's own cookie and authorization never leave this server. A POST's `Origin` must be this address (a missing one, `null` or another address is a 403) and goes on in the manager's own name. Bodies are capped at 1 MiB.
- **The key.** It is read from `key_file` and read again whenever the file's modification time changes, so a rotation needs no restart. A missing, empty, too short or loosely protected file makes every `/sessions/` request a 403 with a line in the log (never the value), and an empty key is never sent. Create the file by hand, mode 600, with the value the manager is given.
- **The terminal is not reachable.** `/sessions/tty...` and `/sessions/terminal...` are a 404 before anything is sent, and so is an address with a dot segment, an empty part, a backslash or an encoded slash, dot or NUL. The bare `/sessions` goes to `/sessions/`.
- **The live stream** is handed on as it arrives, never held back. `Set-Cookie` and the connection headers of an answer are dropped, and a `Location` in the manager's own name is put under `/sessions`.
- **A standby** answers 503, as for any write. The route is always there: with no `[sessions_proxy]` table it is a 404, and a change of the table needs no restart.

Checked by `tests/sessions_proxy_scenario.py` (a fake upstream with its own certificate authority) and, for the sala app's cookie, `tests/sala_owner_scenario.py` (a fake sala).
