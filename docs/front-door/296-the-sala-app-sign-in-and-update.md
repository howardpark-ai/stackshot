## The sala app's sign-in and update calls

With a `[sala_app]` table (it reuses the address, certificate name and key file of `[sessions_proxy]`, and sets the limits of the relay in `web/sala_relay.py`), the board passes six calls of the sala app through to the same private listener, so the app can sign in and update at the board's address:

| Call | Goes to the listener as |
| --- | --- |
| `POST /app-signin/nonce`, `POST /app-signin/google`, `POST /app-signin/pickup` | the same path, on the key door |
| `GET /app-signin/signout` | the same path; also deletes the board's own session cookie. Answered only for a page opened from the board's own origin or a typed address, as `/ui/logout` is; another site's link, a frame or an image is a 403 with nothing sent |
| `GET /app-update/latest`, `GET /app-update/apk` | the same path, the unsigned update route of the key door |

- **The board mints nothing and checks no sign-in here.** The listener decides. The board sends its key header (the relay's own, never the caller's) and the caller's address as `X-Forwarded-For`; it sends no door header, no cookie, no authorization and no `Origin`.
- **The app link's landing page: `GET /app-signin/done`.** Answered by the board itself, to anybody: the address of the app's verified link, for a browser that stays on it. The one-time code is after the `#`, which a browser never sends. A fixed page with no script, no link and nothing from elsewhere (`no-store`, `Referrer-Policy: no-referrer`, `Content-Security-Policy: default-src 'none'`).
- **Only these six passed-on paths** (and `GET /app-signin/done`, above, and `GET /app-signin/start`, below). A request is passed on only when its path is, byte for byte, one of the five (the decoded path and the raw one both) and its method is the one listed. Every other address under `/app-signin/` and `/app-update/` (`/app-signin/verify` included), the bare two, a trailing slash, an extra segment, an encoded slash or dot, another case and a `;` part are a plain 404 and nothing is sent; a wrong method is a 405. The relay is handed the table's path, never the request's.
- **Cookies.** Of the answer's `Set-Cookie` lines only `__Host-sala_app` passes, byte for byte; any other name is dropped. When a sign-in sets it and the request carries the board session of another person (or the listener does not say whose the new one is), that board session ends as in a sign-out.
- **Origin and size.** A write with no `Origin` is accepted (the app sends none); an `Origin` that is present must be the board's own. A POST body is limited to 64 KiB.
- **Limits.** Per address: `nonce`, `google` and `pickup` 10 a minute each, the two update calls 30 a minute together; one more is a 429 with `Retry-After`, counted before anything is sent. Sign-out is not limited.
- **Off by default.** With no `[sala_app]` table every one of these paths is a 404. A standby answers a POST with 503. `app-signin` and `app-update` are reserved words, so no board is named like them.


### Browser sign-in: `GET /app-signin/start`

The one address of the family that checks a sign-in. The board's own login is the gate:

- An owner signed in to the board (`stackshot_ui`, `members.is_admin_email`) has the request passed to the listener's `/app-signin/start` with the relay's key header, `X-Forwarded-User` set to the owner's address and the query kept. The listener's 303 to the app's own address scheme comes back unchanged (no `Location` is rewritten, no cookie of the listener's passes on this address). The app then calls `POST /app-signin/pickup`, which is passed through as above.
- A signed-out browser is sent to `/ui/login?next=<this address with its query>`; a script's request gets a plain 401. A signed-in member who is no owner gets a 403, and so does the session the board makes for the app's own cookie: only a sign-in made in the browser gets a code.
- It needs the listener to accept the owner on the key plus the identity header and to mint the app cookie at pickup; nothing here turns the feature on.

Checked by `tests/app_passthrough_scenario.py` and `tests/app_signin_start_scenario.py`: a fake listener with its own certificate authority.
