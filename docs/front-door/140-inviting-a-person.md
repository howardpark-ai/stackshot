## Inviting a person

A board's admin lets a person in by their Google address, through the admin's own AI agent. All of it is off (no `invite` tool, no `/join` page, no further redirect URI) until the board's config has `[invites]` ([Configuration: integrations](configuration-integrations.md), `invites.*`; restart-only):

```
[invites]
admins = ["alice"]      # members, by their names in the members file
```

It goes in the config of the board the sign-in service asks, which is the sign-in server, and needs there `[auth] mode = "google"` with an https `base_url`, and `[behind_frontdoor]` with `members_file`, `board_name` and `verify_secret_file`. While one is missing the tool refuses and says which, and so do the config notes. To invite through the front door, as in the steps below, the board needs `identity_secret_file` as well ([A board behind the front door](#a-board-behind-the-front-door)), which `[invites]` does not check: without it the board takes a call from the front door as the account of the door's own credential, so the admin is not known there. A machine token is then refused, and a credential that is an admin's own sign-in would let everybody the door lets through invite. The user the board runs as has to be able to write the members file and its directory: a change is a new file renamed over the old one (the mode kept, a link followed), made under a lock on `<members file>.lock`, which stays beside it. A change is refused, and the file left as it was, when the file writes a name twice (writing it again would drop one), when it would pass 64 KiB, and on a read-only standby.

### The steps

1. The admin asks their agent to add an address, and the agent calls `invite(address="new@example.com")`. The server checks that the caller is signed in as a member `admins` names, registers the address on this board (refused when the member name its writes would carry, made from the address, is already another member's on this board or its brain) and answers with the setup link (`<base_url>/join`; `<base_url>/<name>/join` for a board other than `main` with a `[web] path_prefix`, since the root addresses of a shared host are the first board's) and an invite mail, subject and body, in the language the admin reads the board in. The body opens with two lines for the invitee's own AI agent (open the setup link and set up the connection; the connection is the one MCP address on that page, and the person signs in with Google once, by hand), then a rule line, then a short guide for the person: what stackshot is, this board's name and address, the setup link, the one step only they can do, and whom to ask (the sender). The mail names only the board the person is invited to, and holds no secret. The board sends no mail: the agent drafts it with its own mail connector, and it goes when the admin sends it.
2. The newcomer gives the link to their own AI agent. The page says how to add the board's MCP address (`mcp_url`) in claude.ai, Claude Code, ChatGPT and Cursor, for the agent to do or to tell the person.
3. The person signs in with Google and allows. A newcomer gets in only once their address is registered ([who reads and writes](#who-reads-and-writes)).
4. Once connected, the connector's instructions tell the agent how to walk a newcomer through the first use. Nothing is made for them at joining: no board and no brain of their own.

### The registration

The board writes one entry of the members file, which the front door, the sign-in service and the board read as any other member:

```json
"new@example.com": {"boards": ["main"], "emails": ["new@example.com"],
                    "invited": {"by": "alice", "at": "2027-01-02T10:00:00+09:00", "google_sub": ""}}
```

For an entry with `invited` the board asks two things more of each Google sign-in: that Google reports the address as verified, and that the account is the one the entry has recorded. The first verified sign-in records the account's id in `google_sub`. The board asks this of a sign-in to its own connector at every list, read and call and before it gives the instructions text, at its browser sign-in and the session that made, and at the [token check](#the-token-check-for-the-sign-in-service), which is where a sign-in that comes through the front door is asked. It asks for every invited entry of the file, with `[invites]` or without. While `[auth] ui_open` is true (the default) the board's web pages ask for no sign-in, so neither a registration nor its removal decides who reads or uses them: that is for whatever stands in front of those pages. An entry written by hand is asked neither, and the tool changes none: an address that any such entry already holds, as a key, an alias or a sign-in address, is not registered a second time. Registering an address another board registered adds this board to its entry.

**An invitation expires.** One that nobody has signed in with ends 7 days after an admin last sent it (`invited.at`): from then on every sign-in of the address is refused as `expired`, at each place named above. Calling `invite` for the address again sends it again, which sets `invited.at` and starts a new 7 days, and so does adding a board to it. The reply gives the date in the board's time zone, and `invite()` with no address lists this board's waiting invitations with their dates and changes no entry. An entry with `invited` but no readable `at` counts from the day the board first ran this rule, which it writes once to `invite_expiry_since` under `[paths] state`. A person who has signed in is not affected, however old `at` is.

**The board's brain goes with the board.** The entry also gets `<board_name>-brain`, the name [creating a board](#creating-a-board) gives its brain, when the board's config says `[board] kind = "shared"` and `[behind_frontdoor] brains` lists that name (`board-create` writes both). No brain is given on a personal board, whose brain is its owner's own notes, on a board that names no kind, or for a brain this config's `[[frontdoor.backends]]` marks `personal = true`. Inviting a person who is already on the board gives them the brain they lack. Removing them from the board takes that brain name off the entry too; the brains of their other boards stay. Both changes are lines of the access log, which name the boards and brains before and after.

| Reason | What the person reads after their address |
| --- | --- |
| `expired` | `This invitation has expired. Ask the board's admin for a new one.` |
| `unverified` | `Google does not report this address as verified.` |
| `other_account` | `This address first joined with another Google account, or was registered anew after this account joined. An admin can remove the registration, on every board it is on, and make it again.` |
| `unrecorded` | `The first sign-in could not be recorded, so nothing is let in yet. Try again, or ask the person who invited you.` |
| `unreadable` | `The board cannot check this address's registration now. Try again, or ask the person who invited you.` |

Through the front door these follow `you are not a member of any board. <address> signed in and is not let in.`; the board's own connector answers every list, read and call with `Refused: <address> is not let in.` (a call as a tool error, any other request as a JSON-RPC error with code -32003) and gives no instructions text; the browser sign-in answers `<address> is not let in.`; each with the reason. A sign-in service older than the board takes such an answer for an outage and lets nobody in.

### Who reads and writes

What a signed-in person gets from the connector. Reading is the instructions text, the lists (tools, resources, resource templates, prompts), every read, the rulebook included, and every tool that reads; writing is every tool that changes something.

| Signed in as | Reads and writes |
| --- | --- |
| an address no member holds: a stranger, or a person not yet added | nothing: no read and no write, and no text of a board's instructions |
| a registered address, from a Google account the registration accepts | what any member of the board does; `invite` is refused unless `admins` names them |
| a registered address that Google does not report as verified, or from another account than the recorded one | nothing, and the refusal says which address signed in and why |
| a removed person, or a member taken off the board in the members file | nothing of that board, from their next request on, in an open session too |

The refusals are worded in [The refusals](#the-refusals) and under [The registration](#the-registration). To someone it does not let in, a board's own connector refuses every list, read and call, and still answers the start of a session (`initialize`, `server/discover`), with no instructions text, and a `ping`. The front door refuses such a person the tool list and every call; it serves tools only, so to anyone its resource and prompt lists are empty and a read of one finds nothing. Through it, a person the members file puts on no backend gets the door's own `preface` and no backend's text. The board's web pages are not part of this table (`ui_open`, above).

### Taking it back

`invite(address="new@example.com", remove=true)` takes this board off the registration. An entry left on no board stays, with `google_sub` empty and `invited.cut_off` set to the time of the removal; one still on another board lists this board in `invited.removed_from`. The members file is read at each request, so from the person's next request on, they get no list, read, call or instructions text of this board through a connector, with sign-in tokens already issued too, unless an entry written by hand still lets the address in (the tool's answer says so). Through the front door, a person the members file still puts on another board goes on using that one. A machine token that names the person (`client.py mint <name> --member <member>`) ends with the registration: the removal revokes it (unless another entry still lets the address in), a new registration revokes any made in between, and the client API refuses (401, with a `client_token_refused` line in the access log) a token that names a member who does not have the board. An admin who runs the instance has every board; while the members cannot be read, every token that names one is refused. Machine tokens that name no member, and enrolled keys, are not part of a registration and are revoked separately; the tool's answer says so. Neither are the web pages of a board whose `ui_open` is true (above). Registering a removed person again makes an ordinary member: an entry that was on no board loses its `admin` mark and goes to the end of the file. **A removal from the last board ends the sign-ins made before it, for good.** Every web session and connector sign-in made for the address until `invited.cut_off` is refused, whatever is invited or removed afterwards: a web session cookie says when it was made (one that does not is refused for an address that has a cut-off, and for no other), and a connector sign-in's time is that of its authorization code, issued when Google answers, which the exchange and a refresh keep. The stored connector grant is deleted when it is first presented again, which ends its refresh token too, with an `invite_refused` line (`signed_out`) in the access log. A person invited again signs in anew, with that Google account or another: the first verified sign-in records it. One invitation is all it takes. A person taken off one of several boards stays signed in for the others, with the account the entry keeps; giving them that board again (an invitation, or a board joined to the entry) sets `cut_off` then, so they sign in once more, with the same account. An entry an earlier release wrote, with `former_subs`, gets a cut-off in its place when the address is next put on a board; until then an account in `former_subs` is still refused. An admin's own entry is not removed (take the name out of `admins` first), and a hand-written entry is changed in the file. An address removed and registered again within the sign-in service's `cache_seconds` (5 by default) of the old account's last call can be passed for the rest of those seconds without the account being asked.

### Who may invite

A member `admins` names, signed in with their own Google account. A board called directly refuses its machine token. Behind the front door, with `identity_secret_file`, the board sees the identity the door signed and not which token the caller held: the sign-in service refuses the machine token unless `accept_portal_token` is on, and with it on, whoever holds the token invites as its member where that member is an admin (the config notes say so).

### The setup page

`GET /join` (and `/<name>/join` on a board with a `[web] path_prefix`) is open to anyone. It holds the connector's address and the same words for everyone: no secret, member, item or board name, and nothing about whether an address is registered. It is in a signed-in reader's language, else English, carries no script and loads nothing. It answers 60 requests a minute from one source and 600 from all together, then 429 with `Retry-After`. The source is the connection's address as the board's server reads it: the peer, or the client that a proxy on the loopback address names in `X-Forwarded-For` (a proxy there that names none makes every reader one source). An IPv6 address counts by its /64, an IPv4-mapped one as the IPv4 address it carries. The proxy in front has to send the path to the board with no token ([Caddy in front](#caddy-in-front); the [splitter](#the-splitter) already does).

### The apps' redirect URIs

These are accepted beside `[auth] allowed_client_redirect_uris` and the board's own callback by a board whose `[invites]` is on, and by the first board behind a front door (`board_name = "main"` with `members_file` and `verify_secret_file`): every member's app signs in there, so it needs no `[invites]` of its own. Scheme, host and path have to match, the path to the letter and the host in any case. A loopback entry written with no port takes any port ([RFC 8252](https://www.rfc-editor.org/rfc/rfc8252#section-7.3), 7.3). An entry written with a port takes that port only, but `http://localhost/callback` has none, so while it is in the list `/callback` on `localhost` is taken on every port, Cursor's 8787 among them. An entry for another host takes the scheme's default port, written out (`:443`) or not. The sign-in library compares nothing else, so a URI with an added query, `;parameters` or `#fragment` is accepted too, for these entries and for claude.ai's. The code is still sent only to a listed host and path.

| App | Redirect URI | Where the app says so |
| --- | --- | --- |
| ChatGPT | `https://chatgpt.com/connector_platform_oauth_redirect` | [Apps SDK, authentication](https://developers.openai.com/apps-sdk/build/auth), [its client metadata](https://chatgpt.com/oauth/client.json) |
| Claude Code | `http://localhost/callback`, `http://127.0.0.1/callback` | [its client metadata](https://claude.ai/oauth/claude-code-client-metadata), [MCP in Claude Code](https://code.claude.com/docs/en/mcp) |
| Cursor | `http://localhost:8787/callback`, `https://www.cursor.com/agents/mcp/oauth/callback` | [Cursor, MCP](https://cursor.com/docs/mcp) |

An app of this table that is not on a full-access host (ChatGPT, Cursor on the web) signs in only under an account that is held for it ([What a member is held to](#what-a-member-is-held-to)); another account is refused.

claude.ai's callback is in the default of `allowed_client_redirect_uris`. ChatGPT's callback of the form `https://chatgpt.com/connector/oauth/<id>`, with an id of its own for each connector, is not added, since taking it would need a wildcard in the path: where an app asks for one, add that exact URI to `[auth] allowed_client_redirect_uris` (restart-only). ChatGPT uses the fixed URI of the table where the server says which issuer answered ([RFC 9207](https://www.rfc-editor.org/rfc/rfc9207)), which this one does, and shows the URI it will use on the connector's management page.

