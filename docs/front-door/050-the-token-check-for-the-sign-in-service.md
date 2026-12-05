## The token check for the sign-in service

A reverse proxy asks a sign-in service who a connector's bearer token is for before it lets the call reach the front door. The service holds neither the board's Google client nor a copy of the board's token store: it asks the board, which already checks its own tokens. A board offers that check with `verify_secret_file` in its `[behind_frontdoor]` table; the key works alone (a board can offer the check before it takes calls through the door only), and without it the board has no such route.

`GET /frontdoor/verify` answers a request that carries two things: the sign-in service's signed header, `x-stackshot-verify` (the same signing as the signed identity, `frontdoor_identity.sign`, under the secret in `verify_secret_file`, of the fixed word `token-check`, with the same replay window), and the caller's `Authorization: Bearer <token>`, read as the board's MCP path reads it (`Bearer ` in any case, and everything after that one space is the token). The route is reachable wherever the board is (the tunnel and the proxy deliver to one address), so the signed header is the gate and the address is not: a request without a valid header is refused 403 with a sentence, and the route says nothing about its token. The token is still read on such a request: FastMCP's bearer middleware wraps every route of the app and calls the board's `verify_token` on any bearer before a route runs. The proxy in front of the board also blocks the path to everything from outside.

| When | Answer |
| --- | --- |
| no header, an altered one, another secret, older than the window, dated ahead | 403 `refused: ...` (a sentence that names neither secret) |
| the board cannot read the verify secret | 403 `refused: this board cannot read the secret that checks the sign-in service's header...` |
| a correctly signed header, and the verify secret is the same as the identity secret | 403 `refused: this board's secret for the sign-in service's header is the same as its identity secret...` |
| a token the board's sign-in accepts | 200 `{"email": "<lower case>", "via": "google"}`, or `"via": "portal"` for the portal's machine token |
| a token the board's sign-in accepts, of a Google sign-in a registration refuses ([Inviting a person](#inviting-a-person)) | 403 `{"error": "not_admitted", "why": "<reason>", "email": "<lower case>"}` |
| no bearer, an empty one, not `Bearer`, a token the board does not know, expired or revoked, or one with no address | 401 `{"error": "invalid_token"}`, with the `WWW-Authenticate` header below |
| the check itself raised | 503 `{"error": "unavailable"}`, never 401 |
| the board has no sign-in (`[auth] mode` off) | 404 |

The check is the board's own `verify_token`, the call its browser sign-in makes: the token's signature, the stored mapping, and Google's own check of the grant at every call, so a grant revoked at Google is refused at once. What the library swallows (a network failure reads as "no such token") arrives as 401, as it does for a direct call to the board. Every answer is `Cache-Control: no-store`, and no answer holds the token.

A 401 carries the `WWW-Authenticate` value the board's own `/mcp` sends for the same request: with no `Authorization` header the challenge names no error, with one it says `error="invalid_token"`, and both name the `resource_metadata` address a connector discovers the sign-in by (and the scopes to ask for). The board takes the value from the library's own guard on `/mcp`, so it follows the board's `[auth] base_url` and MCP path. A sign-in service that passes it on gives a connector the same sign-in discovery as the board. No other answer (403, 404, 503, 200) carries the header.

**What the sign-in service can rely on.** A 200 says the token is valid and no registration refuses it, not that the account is a member of any board: the sign-in service checks membership. The service treats any 5xx as a refusal. The signed header is bound to neither the token nor the request, so whoever gets hold of one can send it again, with any token, until it is older than `identity_max_age_seconds`: keep that hop as private as the one the signed identity takes. The verify secret and the identity secret must differ, because the service holds the verify secret and with the identity secret it could sign a call as any member: a board that checks identities and whose two files hold the same value answers no check, and its log says why.

