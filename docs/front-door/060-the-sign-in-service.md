## The sign-in service

`python -m stackshot.frontdoor.signin` (`stackshot/frontdoor/signin.py`) is the program the proxy's `forward_auth` asks about each request. It is a program of its own and listens on 127.0.0.1 only; `./install.sh units` renders its unit when the config has its table, and nothing enables or starts it.

```
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.signin            # serve
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor.signin --check    # read the settings, print what would run, exit
```

The board's Google sign-in asks for consent and for the account chooser (`prompt=consent select_account`), so a browser with one Google session does not go through as that account unasked.

The settings are the `[frontdoor_signin]` table ([Configuration: integrations](configuration-integrations.md), `frontdoor_signin.*`). `--check` also loads everything serving needs, so it fails where the `server` extra is not installed. The service does not start (exit 2, the reason on standard error, never a secret) without a `board_verify_url`, a `verify_secret_file`, a `members_file` (its own, or the one of `[frontdoor]`) and an `identity_secret_file` (its own, the one of `[frontdoor]` or the one of `[behind_frontdoor]`). A service asks the board of `board_verify_url`, and the tokens it accepts are the tokens that board accepts. To accept a client that signs in with another board's own token, name that board's token check in `board_verify_urls` (`{ south = "http://127.0.0.1:8011/frontdoor/verify" }`): a token the first board refuses (401) is asked of each of those boards in turn, and the first that does not refuse it answers. The same verify secret signs every check, so each of those boards sets the same `[behind_frontdoor] verify_secret_file` value. A request with no token is asked of the first board only. If a board does not answer for a token the others refused, the answer is 503, never 401. With no `board_verify_urls` only the first board is asked, as before.

The verify secret is a secret of its own. The service does not start when it is the same file as an identity secret its config names (`frontdoor_signin`, `frontdoor` or `behind_frontdoor` `identity_secret_file`, links resolved) or holds the same value, nor when it cannot read one of them: whoever holds the identity secret can sign any caller's identity to a board. The comparison is made at the start; restart the service after changing either secret.

The verify secret has to be the same value as the board's (`[behind_frontdoor] verify_secret_file`, which may name the same file). Where the board the service asks is the one of its own config (a loopback `board_verify_url` on `[server] port`), `--check` compares the two and exits 2 when they do not match, showing neither; its line says when it could not compare.

