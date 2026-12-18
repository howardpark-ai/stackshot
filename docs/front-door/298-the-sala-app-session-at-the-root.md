## The sala app's session at the board's root

With a `[sala_app]` table and the board's own sign-in (`[auth] ui_open = false`), the sala app's webview can open the board's root. A `GET` (or `HEAD`) of exactly `/` or `/items/<key>` that holds no valid `stackshot_ui` but holds the sala app's cookie `__Host-sala_app` is answered as the page, and that same answer sets the board's own `stackshot_ui`, when all of this holds:

- the listener's verify (the call `/sessions/` already makes, the same client, certificate check and 3-second wait, answers kept 60 seconds) says 200, with an address that passes `members.is_admin_email`;
- verify's `X-Auth-Request-Expires` is a whole number of epoch seconds, and the session's life is above zero: it is the smaller of 24 hours and that end minus now. A missing, unreadable or past end, a 401, an error, a timeout or any other address gives no session, and the answer is the one the request would get without the cookie (the sign-in).

The session is made by the function every sign-in uses, with the same name and flags (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`) and a `fix` mark in its signed payload: it is never renewed, so it ends at its time, and the sala cookie is asked again after. A valid `stackshot_ui` on the request always wins: it is never replaced and sala is not asked. Other methods and every other path (`/api`, `/mcp`, `/client`, `/ui/`, the answer and write routes, an item's sub-pages, a board's own address) never read the cookie here. Behind the edge's sign-in (`ui_open = true`), and wherever the cookie is absent (it is host-only), nothing changes. One `signin` line is written per session, naming the address (`detail.via` is `sala_app`); the cookie's value is in no line and on no answer.

`GET /chat` and `GET /s/<name>` (a push url's two addresses) are a 302 to `/sessions/chat` and `/sessions/s/<name>`, the name quoted whole, no host and no query; `/sessions/` asks for the sign-in itself. `chat` and `s` are reserved board names for it.

Checked by `tests/app_root_session_scenario.py`: a fake listener with its own certificate authority, one item, and every case of the list above.

