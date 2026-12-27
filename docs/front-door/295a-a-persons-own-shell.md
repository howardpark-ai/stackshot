## A person's own shell

A person with a record in `[user_vms]` has a shell on their own machine and on nothing else. With no record there is none. The owner's shell under `/sessions/` is another route with another listener and key, and does not change.

- **The record** is keyed by the sign-in address (`stackshot.example.toml`), in the instance config. A record that is incomplete, shares its address, url, certificate name, certificate file or key file with another, or points at the board or at `[sessions_proxy]`, is not used (the config notes say why).
- **An address of its own.** `origin` is a web address for that person alone, because the machine's pages are its owner's to change and must never run where the board's sign-in is. The edge in front of it must pass `Host` unchanged and pass WebSockets. Use a domain that is not the board's own and not under it: addresses of one domain count as one site to a browser. When a record goes, remove its DNS name too.
- **The way in.** The person opens `/shell` on the board (the Shell row of the left menu). The board's sign-in decides who they are, and the page posts a ticket (good once, for 60 seconds) to their own address, which sets a session cookie for that address alone (12 hours). A link cannot do this: only a form of the board's own page is taken. Signing out of the board ends the sessions; so does a restart of the server.
- **What goes on.** `/shell/<path>` and its WebSocket go to the machine as `<path>`, with `X-Forwarded-User`, `X-Stackshot-Proxy-Key` (that machine's key), `X-Forwarded-Prefix: /shell` and `X-Forwarded-For`; the browser's cookie, authorization and identity headers never go. The certificate must be `cert_file`. A request body is limited to 1 MiB. Nothing in an address, query or header names a person or a machine.
- **Refused**, before the machine is contacted: signed out, another person (the instance's owner included), a member with no record, the read-only render cookie, another origin's write or socket, a standby copy, a board that asks for no sign-in. A shell address serves no other route of the board.

Checked by `tests/user_shell_scenario.py` (fake machines with their own certificates).

