## What a member is held to

`[frontdoor.members."<member>"]` narrows what one member reaches through the front door. The key is the member's key in the members file.

```toml
[frontdoor.members."kim"]
withheld_tools = ["delete_page", "forget", "forget_fact"]   # on every connection
only_backends = ["kim-notes", "kim-brain"]                  # what a connection reaches ...
full_access_apps = ["claude.ai", "claude.com", "portal"]    # ... unless its sign-in was made by one of these
```

- **Withheld tools.** A tool named in `withheld_tools` is left out of the member's tool list, and a call of it gets the answer of a tool that does not exist. The name is matched as the front door lists it.
- **A held connection.** With `only_backends`, a connection reaches those backends alone, unless the host of the callback address its sign-in was made with is in `full_access_apps`. A held connection is told of no other board, is refused another board in `board` or in an item id written `<board>#N`, and gets the brains among `only_backends` only. The board it reaches holds it to what is that board's own, as it holds a member who is no admin of the instance, so messages and session lists stay on that board too.
- **The member's own agent.** An agent whose key is [marked as the member's own](#agent-keys-at-the-front-door) is held to the same two keys at the front door, on top of its own limits. It signs in with no app, so `full_access_apps` never lifts `only_backends` for it: a board or a brain that is not listed there is not the agent's, its own board included. The board itself does not read this table for it, and a direct connection with the key is not held by it.
- **How the app is known.** The board stores, with each grant, the host it delivered the authorization code to; that address has to be on the redirect allowlist, so a client cannot claim another's. The token check answers it as `app`, the sign-in service passes it on in the identity, and the front door reads it. Nothing a client chooses (its name, a header, `User-Agent`) is used. The portal's machine token counts as `portal`.
- **Fail closed.** A connection is held when the app is unknown: a grant made before the board recorded it (sign in again), an app not listed, or an identity with no app. A table that cannot be applied as written (an unknown key, a backend that is not configured, a member the members file does not list) stops the front door from starting.
- **Restart** the front door and the sign-in service after a change here: both read the table at their start.
- **Which account an app may sign in under.** An app whose callback is on a full-access host signs in as it always has: `claude.ai`, `claude.com`, `localhost`, the board's own, and the hosts `[auth] full_access_apps` names (a portal's, for one). Any other app, ChatGPT among them, signs in only under an account that has `only_backends` here and does not list that app in `full_access_apps`. Another account is refused after Google's sign-in, on a page that names it, and the app gets no code; an allowed account is named on a page whose link carries the code to the app. The board's sign-in reads this table for it, so the board that signs people in needs `[frontdoor]` in its config, and it is checked again on every call: a grant whose account is no longer held stops answering.
- **Which account signs in.** An app's sign-in never takes the browser's board session: the Allow page is shown, and Google then asks which account. The Allow page comes before that choice, so it names no account.
- **The front door only.** A board with no `[behind_frontdoor]` also answers on its own connector address, and nothing here holds a connection made to it.

