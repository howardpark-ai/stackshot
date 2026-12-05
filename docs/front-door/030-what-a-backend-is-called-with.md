## What a backend is called with

The front door's own credential, never the caller's: `Authorization: Bearer <the token in token_file>`, or an OAuth access token the front door asks for with the client credentials in `client_id_file` and `client_secret_file` and the `scopes` listed. A secret file is read as a brain's `secret_file` is: a regular file private to its owner, at most 64 KiB, a printable value of 16 characters or more; nothing it holds is printed or logged.

The caller's identity goes to the backend as a second header, `x-stackshot-identity`, signed: `v1.<identity>.<time>.<HMAC-SHA256>` under the secret in `identity_secret_file` (`stackshot/core/frontdoor_identity.py`, `sign` and `verify`, shared by the front door and the boards: a value that is altered, signed with another secret, older than five minutes or dated ahead of the clock does not verify). A board that is told so by its config checks it (next section); the front door signs it for each connection it opens to a backend.

