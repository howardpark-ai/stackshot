## The sala app's sign-in and update calls

With a `[sala_app]` table (it reuses the address, certificate name and key file of `[sessions_proxy]`, and sets the limits of the relay in `web/sala_relay.py`), the board passes five calls of the sala app through to the same private listener, so the app can sign in and update at the board's address:

| Call | Goes to the listener as |
| --- | --- |
| `POST /app-signin/nonce`, `POST /app-signin/google` | the same path, on the key door |
| `GET /app-signin/signout` | the same path; also deletes the board's own session cookie |
| `GET /app-update/latest`, `GET /app-update/apk` | the same path, the unsigned update route of the key door |

- **The board mints nothing and checks no sign-in here.** The listener decides. The board sends its key header (the relay's own, never the caller's) and the caller's address as `X-Forwarded-For`; it sends no door header, no cookie, no authorization and no `Origin`.
- **Only these five paths.** A request is passed on only when its path is, byte for byte, one of the five (the decoded path and the raw one both) and its method is the one listed. Every other address under `/app-signin/` and `/app-update/` (`/app-signin/verify` included), the bare two, a trailing slash, an extra segment, an encoded slash or dot, another case and a `;` part are a plain 404 and nothing is sent; a wrong method is a 405. The relay is handed the table's path, never the request's.
- **Cookies.** Of the answer's `Set-Cookie` lines only `__Host-sala_app` passes, byte for byte; any other name is dropped.
- **Origin and size.** A write with no `Origin` is accepted (the app sends none); an `Origin` that is present must be the board's own. A POST body is limited to 64 KiB.
- **Limits.** Per address: `nonce` and `google` 10 a minute each, the two update calls 30 a minute together; one more is a 429 with `Retry-After`, counted before anything is sent. Sign-out is not limited.
- **Off by default.** With no `[sala_app]` table every one of these paths is a 404. A standby answers a POST with 503. `app-signin` and `app-update` are reserved words, so no board is named like them.

Checked by `tests/app_passthrough_scenario.py`: a fake listener with its own certificate authority.
