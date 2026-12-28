# Personal and shared boards

A personal board is one person's own, and it may read that person's own accounts. A shared board has two or more members, and it never reads anyone's own accounts.

## A personal board

- It has one member.
- It reads that member's own accounts (mailbox, Drive, Slack direct messages, GitHub notifications) through that member's own agents, and for no one else.
- Its brain is that member's own.
- Its user agent is the one agent that works across boards, and it does so by reading and messaging only.

## A shared board

- It has two or more members.
- It has one brain that all its members share.
- Its agents belong to it alone: an agent is listed on exactly one board, and the `sessions` tool on a shared board lists only that board's agents. An agent writes only on its own board, and a note for another board goes as a `message` to that board's agents.
- It never reads anyone's own accounts, for any member or any agent.
- A member's verdict can cross to it through a twin item: the member's personal board watches the member's own source, and only the verdict goes to the shared item, never the source's text.

## How the kind is set

The kind is the setting `kind` in the `[board]` table of the board's own `stackshot.toml`. Its words are `personal` and `shared`. The default is `shared`: `stackshot board-create` writes `shared` unless it is given `--kind personal`.

A board with no kind, or with a kind that is neither word, counts as shared. A personal board with more than one member counts as shared too, at every read, until it has one member again. These four cases are the whole rule:

| `[board] kind` | Members | Counts as |
|---|---|---|
| none | 1 | shared |
| personal | 1 | personal |
| personal | 2 | shared |
| shared | 2 | shared |

The rule is `board_kind` in `stackshot/core/config.py`. The full list of what the kind decides is in [Board kind: personal or shared](configuration.md#board-kind-personal-or-shared).

## What code enforces and what is only written

Enforced by code today:

- A shared board refuses an anchor on a person's own account, and its anchor hub drops routes of those accounts.
- A personal board's anchors on those accounts are added only for its owner and the owner's agents.
- The anchor hub signs in as the instance's first member. It reads for another board only when that member is among the board's members (compared by sign-in address, so a board or a first member with no address does not count). Every other board's anchors, of any kind, are refused when added and are not read, with a log line.
- On a shared board, a member who is no admin of the instance, and an agent listed as theirs, name only what the board already has: a GitHub repository in the board's config or in an anchor no such member added, a Notion, Slack, Drive or Gmail link only as such an anchor, and a cloud session only one an item holds. The server reads these with its own sign-ins, so a public repository is no exception.
- A shared board never keeps a twin item; only a personal board does.
- An agent is listed on one board only, except a personal board's user agent.
- An agent's name belongs to the member whose machine listed it (`member` on its record entry, which `tools/project.py agent-add --member` also sets); an agent that names none is the board owner's. A member who is no admin of the instance lists, registers and reports under no other member's or owner's agent, idle or not, in any letter case or by its transcript id: only under one of theirs (its record entry names them, or it is under their `[[members]] agents`) or a name no record or roster holds here. A session that registered or polled before it was listed is listed by that member while their machines alone report its name, and no registry row, other board or open item holds it; a file that cannot be read refuses it.
- A member who is no admin of the instance holds and releases only the inboxes of their own sessions and agents, none of this board's others.
- A member who is no admin of the instance sends no message: the `message` tool and `POST /client/message` refuse it (kind `member-no-message`), for their machine token and an agent listed as theirs too, and point to a board item. There are two exceptions. The first is a signed-in member writing to their own cos back, from their own sign-in or their own AI connected with it (`own_back`): the `message` tool lets it through when the board is personal, `to` is the exact name of an agent whose working key records the side `back` and that member, the agent is still that member's, the key's VM token records that member, and a session goes by that name and every one that does is one that VM reports. All of it is read at the time of the send, anything missing or unreadable refuses, and each answer leaves a `member scope:` line in the log. It never reaches the cos front or another member's agent. A machine token, a key pass and an agent key are no member's sign-in here. The second is between the two agents of a member's VM: the `message` tool lets the agent signed in by the cos front key write to the agent holding the cos back key, and the other way, when both keys record that side, the same member and the same VM (`vm/keys.py issue --front --back`), both agents are still that member's, the sender is the key's own agent, `to` is the other's name and every session going by that name is one the VM reports. It is read from the board's key store, and anything missing or unreadable refuses. A new key from `tools/agent_keys.py issue` records no side. They pass no notice on either (`route` with `to`, or ruled `passed`), and their machine makes no `handover` and no `repoint`. Such a member names only the board's own agents (`stackshot/service/member_scope.py`, which also says who is held): an item they write names no other (as mover, in a need or a step, or among those told of it), a quote is looked up in no other's transcript (the entry is stored unchecked), and the sessions listing and the front door's lookup show no other. They send only under their own name, an agent listed as theirs or a cloud session id the server does not hold; a machine token also under a session its machine reports, unless that report uses the id or name (in any letter case) of a session or member that is not theirs, or gives a transcript id other than the session's own as its name. Such a token takes no id from another machine, and what it reports gives way to a later report of a token that is not held: that one takes the session id, and takes back a cloud session id it names. A cloud session id that another machine named first is not recorded from such a token. It changes and closes only the terminal-prompt and job-gap rows its own machine filed, a catch id it sends counts only against its own replays, and no refusal or reply names a background agent that is not one of the board's own. It is handed the waiting lines and held notices of those sessions alone, and holds or releases the inbox of those or of one of this board's own. While a session file cannot be read, the sessions such a token's machine reports count as nobody's. Such a member also lists no agent under a name an open item already holds, whoever created the item (their own items included), unless their machine's records or the record of agents give them that name: they take the name off the item (give it another mover and drop its steps that name it, or ask the board's owner to), list the agent, and name it in a step of the item again. A report from their machine that ends a wait still reaches an item that carries the name one of their sessions had before its last rename, while no session outside that machine goes by it. They rule (`route`) only a notice delivered to a session of their own, and their ruling releases and wakes only their own items (those whose stored mover names them or, naming no member, whose notices go to a session of their own). What an earlier ruling that was not held this way had passed or merged on the same notice, for everyone, stays released, and a routed notice that follows a member's ruling onto another page keeps their limit. The same holds for an agent key listed as theirs (`[[members]] agents`), a machine token that records them, the pass of a key approved as theirs (`keys approve --member`, [client-contract.md](client-contract.md), *A caller's own key*) and a token whose record cannot be read. An admin of the instance and the agents listed as theirs, an agent no member lists, a token that records no member or an admin, the server's own sends and a board with sign-in off are not held.
- An admin of the instance on a connection the front door holds (`only_backends`) is no such member: their message and their `route` pass-on go on reaching this board's own sessions and pages, and no other's, and `sessions` and `brief` keep the session links.
- The same rule covers what such a caller writes. A `sender` is one they may send under, on every client route and, for an agent key, on every writing tool; a machine token also passes the fleet tool's fixed script labels, each on its own write (`job-gap`, `project`, `project-list`); its terminal prompt is written under `sala-stuck` and its `question` and `question-close` under `sala`, whatever label it sends, and the label it sends for a question still finds that question again from the same machine. A catch's `sender` is who started the turn, so its `pane` is judged instead: a session of their own, no cloud session id. Their catch's `sender` is dropped, and the word about it goes only to a builder of this board. A pass is no machine token and is not held on these writes. A machine token files or clears a terminal prompt only for a session its machine reports or an agent listed as theirs, removes only the waiting lines of sessions it may take for, records no session under another's id or name (in any letter case), nor under an id or name that an open item holds and that neither its own records, the registry nor the agents of this board give it, repoints only from a session its machine reports or an agent listed as theirs, marks a recycle only on items such a session holds, applies no orphan hand-over (the dry run answers), writes no event of another machine, and by an event it does report (recycle, fleet op, job) ends only the waits of items its sessions hold and the waits that name its machine. A route the fleet's own scripts call replaces a snapshot of the whole fleet or acts on items and pages whoever holds them, so it is refused whole, dry runs included: `released`, `sweep-released`, `sweep-step-proof`, `page-debt`, `backfill-contact`, `decision-canvas`, `stale-wait-close`, `cap-words`, `item-sync`, `canvas-import`, `agent-state` and `machines`. Its job alerts (`job-failed`, `job-ok`) name its own host: `host` is the token's machine name, read up to the first dot and in any letter case, so such a token is minted under the machine's hostname. A script's write through the client API names sessions and outside sources under the same limits as a tool call.

Only a written rule, with no check in code:

- That a personal board's agent works across boards by reading and messaging only. Nothing in code checks it: a personal board's agent writing to a shared board is a written rule only.

## More

- [Configuration](configuration.md#board-kind-personal-or-shared): the setting and what it decides.
- [Configuration: anchor-hub and integrations](configuration-integrations.md): the account anchors.
- [Client contract](client-contract.md): the verdict and the twin.
- [Front door](front-door.md#creating-a-board): making a board and a personal board for each member.
- [Principles](principles.md): the rule that an agent belongs to one board.
