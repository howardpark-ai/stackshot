## The sala app's root calls and the page's uploads

With a `[sala_app]` table, the board passes two signed calls of the sala app through to the private listener, for the board's owner, and streams the sessions page's file uploads instead of buffering them:

| Call | Goes to the listener as |
| --- | --- |
| `POST /api/call-record` | the same path (a zip of a call's record) |
| `POST /api/push/unsubscribe` | the same path |
| `GET` and `POST /sessions/api/upload` | `/api/upload` (the page's attachment), through the same relay |

- **Who may call.** The sala app's cookie proves the owner, as on `/sessions/`: the board's own sign-in first, else the listener's verify (kept 60 seconds), then `members.is_admin_email`. A call that proves nobody is a 401, never a redirect to the sign-in; a listener that does not answer is a 503 with `X-Stackshot-Upstream: sala-unreachable` and `Retry-After`, never a 401 (the app reads a 401 as a sign-out); an address that is no owner is a 403. The listener gets the key header and `X-Forwarded-User: <the proven address>`; never the cookie.
- **Only these two root paths.** A request is passed on only when its path is, byte for byte, one of the two and its method is `POST` (a wrong method is a 405). Every other address under `/api/` and the bare `/api` is a 404 and nothing is sent. The paths are only at the root address, never under a board's name.
- **Origin.** A call with no `Origin` is accepted on the two root calls (the app sends none); an `Origin` that is present must be the board's own, else 403 (a cross-site browser's POST), checked before the listener is asked. `/sessions/` keeps its rule: a write needs the board's own `Origin`.
- **Size.** Bodies are streamed both ways and never held. A `Content-Length` above the relay's cap (`[sala_app] max_body_bytes`, 100 MB by default) is a 413 before the listener is contacted; a body that is longer than it said is cut at the cap. The listener's own answers (for example a 415 for a file that is no zip) come back as they are. Every other body under `/sessions/` stays at 1 MiB.
- **A standby** answers a POST with 503. With no `[sala_app]` table the two root paths are a 404; `/sessions/api/upload` then goes through the relay with the defaults of the table's limits.

Checked by `tests/app_root_calls_scenario.py`: a fake listener with its own certificate authority, and a board process of its own for the 90 MiB upload.
