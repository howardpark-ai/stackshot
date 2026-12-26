## Personal brains

A brain backend with `personal = true` is one person's own brain. (A board's own `[gbrain]` or `[[brains]]` is a page store, not a read of a person's account, and is not touched by the board's `[board] kind`.) It is off until a backend sets the key; a brain without it is served exactly as before (shared by whoever the members file lists).

```toml
[[frontdoor.backends]]
name = "olga-brain"
kind = "brain"
board = "olga-notes"
# ...
personal = true      # exactly one member in the members file: the person whose brain it is
```

- **Exactly one member.** The members file lists exactly one member for a personal brain. With two (or none) the front door does not start (`python -m stackshot.frontdoor` and `--check` exit 2 and name the brain and its members): it must fail loud and never serve. The file is read at each request, so the same fault under a running door (a second member added) serves the brain to nobody, with one log line that says why, until the file is right again. The key is `true` or `false`; any other value leaves the brain out with a config note, so a brain meant as one person's is never served as a shared one. On a board backend the key is a config note and is ignored.
- **The member's own agent.** An agent whose key is marked with the brain's one member ([agent keys at the front door](#agent-keys-at-the-front-door)) reaches it with the member's read and page-write tools and no others, while that member is on the key's board, has joined and has not been removed, and the members file lists that member and no other for the brain. An unmarked key, a key marked for another member and a key of another board reach nothing of it.
- **One function.** Every route to a brain goes through `Door.brain_for(caller, requested)`, which returns a backend only when the caller is a member of it or that member's marked agent. A brain that exists and is not the caller's gets the answer a name that does not exist gets (`board 'x' is not one of your boards. You are on: ...`, listing the caller's own), and where that name is a board the caller is on the answer is that the board has no brain here for them, whether or not someone else has one; so nothing tells a person that another person's brain is there. This holds for every tool, the owner of the shared brain included: the owner reads another person's personal brain by no tool.
- **Server-side calls carry a caller.** A call of a backend by the front door itself (`Backends.client`: a tool list, the instructions, a call) is made for a person, and a personal brain is opened for its one member only. A call with no caller reaches a shared brain only (it is sent with no identity), and a personal brain refuses it with `NotMember`. A health check reads the backend's open health route and no data of the brain.
- **The log.** Every call to a personal brain, and every read of its tool list (`tool=tools/list`) or its instructions (`tool=instructions`), is one line in the door's log (`personal brain call: caller=... brain=... tool=...`), so a use by anyone but its person or their marked agent (`caller=agent:<name>`) would show.
- **The open health route.** `/healthz` needs no sign-in, so it never names a personal brain: its `backends` hold the shared backends by name, and the personal brains appear as `personal_brains: {count, ok}`. Their health still counts in `status`.
- **A personal board's brain that lacks the mark.** The server's ten-minute dates pass (`stackshot/audit/brain_marks.py`), on an instance whose config has `[frontdoor]`, reads the boards, the backends and the members file and writes nothing. It sends `[audit] builder` a `brain-mark` finding when a brain of a board whose config says `[board] kind = "personal"` is not `personal = true` or does not have exactly one member, and when a source it needs cannot be read. It is sent once, and again after the item it is filed on is written; nothing is filed while the board has no open item that a session moves.
- **The limit.** This does not hide a personal brain from the person who runs the server: the brain's database and its token sit on a machine that person administers, and no code on that machine hides data from its administrator. The rule is that no tool of the product reads another person's brain, and that a use through the door leaves a line. The AI surface's own memory is outside the board.

