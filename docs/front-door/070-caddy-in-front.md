### Caddy in front

Use Caddy 2.11.8 or later. What the earlier releases lack:

- Before 2.11.2, `copy_headers` could leave a client's own identity header in place when the check's answer did not carry it ([GHSA-7r4p-vjf4-gxv4](https://github.com/caddyserver/caddy/security/advisories/GHSA-7r4p-vjf4-gxv4)).
- Before 2.11.6, `forward_auth` beside `reverse_proxy` could send a request over a connection made for the wrong upstream ([GHSA-6365-7ppr-5r92](https://github.com/caddyserver/caddy/security/advisories/GHSA-6365-7ppr-5r92)). The advisory names 2.11.5, which has no release to install (the tag has none).
- 2.11.6 cuts off a streamed answer to a request with a body, an MCP call's event stream among them, 60 seconds after the body was read ([2.11.7 fixed it](https://github.com/caddyserver/caddy/releases/tag/v2.11.7)).
- 2.11.8 completes the fix for connection headers of an upstream that the proxy passed on to the client, in interim (1xx) answers too ([GHSA-8qx7-j2v2-x6q5](https://github.com/caddyserver/caddy/security/advisories/GHSA-8qx7-j2v2-x6q5)), and it is the first release that refuses a `Host` holding dot segments or slashes ([GHSA-r766-rf9f-588h](https://github.com/caddyserver/caddy/security/advisories/GHSA-r766-rf9f-588h)).

For a front door on port 8020 whose `identity_header` is `x-forwarded-user`, a service on port 8021 and the board that service asks on port 8010:

```
mcp.example.com {
	# The board's own sign-in, which a connector uses before it has a token, and the setup page an invite links to. The match is
	# on the request line as it arrived: a `path` matcher would ignore case and tidy the path before comparing, and the board does neither.
	@signin vars_regexp {http.request.orig_uri} ^/(\.well-known(/[A-Za-z0-9_-][A-Za-z0-9._-]*)+|authorize|token|register|consent|auth/callback|join)(\?.*)?$
	route {
		request_header -X-Forwarded-User
		reverse_proxy @signin 127.0.0.1:8010
		forward_auth 127.0.0.1:8021 {
			uri /verify
			copy_headers X-Verified-User>X-Forwarded-User
		}
		reverse_proxy 127.0.0.1:8020
	}
}
```

- `route` keeps the lines in the order written. Outside it, Caddy's own order runs `forward_auth` before `request_header`, which would remove the identity the check had just set.
- `request_header -X-Forwarded-User` removes a client's own identity header before anything else. It names the front door's `identity_header`, as `copy_headers` does.
- Seven kinds of path go to the board unchecked, and no others: `/.well-known/...` (the discovery documents), `/authorize`, `/token`, `/register`, `/consent`, `/auth/callback` and `/join`, the setup page of [Inviting a person](#inviting-a-person) (a board without `[invites]` has no such page). Everything else goes through the check to the front door, `/mcp` included, and so does one of these paths written another way (another case, an encoded character, a dot segment, a doubled or trailing slash): it needs a token like any other.
- On the board the service asks, `[auth] base_url` is the public address (`https://mcp.example.com` here), so that the metadata's `resource` and the `resource_metadata` of a 401 name the URL a connector uses. The board's Google OAuth client lists `https://mcp.example.com/auth/callback` as a redirect URI.
- The board's own browser sign-in (`[auth] ui_open = false`) is built on `base_url` too and ends at `/ui/callback`, which this block does not send to the board, so with `base_url` at the front door's address that sign-in does not work.

- The board's pages are proxied to the board with every request header kept, except the identity headers removed above. `X-Sala-Shell: 1`, which asks a page for its content-only fragment (see the board pages doc), reaches the board unchanged; only `reverse_proxy`'s own `X-Forwarded-*` headers are added. The board's sign-in cookie (`Path=/`) is kept too, so a fragment request and the route list (`/fragment-routes.json`) at `/<name>/...` are signed in as the page is, on the board the splitter serves and on a board of its own alike. An edge written by hand must not strip either.
