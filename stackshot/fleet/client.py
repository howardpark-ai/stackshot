"""client.py — one machine's half of stackshot (the design doc). Stdlib only, so it
runs on every box.

  client.py mint <machine> [--rotate] [--keep-marks | --member <member> [--operations]] [--jobs-only]
                                on the server box: a new token for that machine. The server keeps only its SHA-256, in
                                <secrets>/clients.json; the token is written to <secrets>/client-tokens/<machine>.token (0600)
                                for provisioning to carry to that box, and is never printed. Minting for the server box itself
                                also installs it as <secrets>/client.token and points <secrets>/client.url at the local port. A name that
                                has a token is refused unless --rotate, which replaces it (the old file stops working). --member
                                records whose token it is and --operations that an admin's token is used as the admin's on jobs: without them
                                the token writes no job (`post job`). --jobs-only makes a token the server
                                accepts for `post job`, `get jobs` and `get decision-time` and nothing else (a second token, under its own name, beside the machine's). A re-mint keeps neither
                                --member nor --operations, so a --rotate that would drop either is refused, and a jobs-only name is re-minted only with --jobs-only (`revoke`, then `mint`, to change that).
                                Nor does --jobs-only replace an ordinary token: `revoke` it first, or pick another name. A name does not start with `-`.
  client.py revoke <machine>    forget that machine's token, and its record in the server's client state (as `forget` does)
  client.py forget <machine>    delete that machine's record from the server's client state (<state>/clients/state.json) and nothing else:
                                a retired box's stale record, whose old puller version would keep it in the provisioning notice. <machine> is the
                                record's key (the hostname the box registered under). Safe to repeat: no record is not an error.
  client.py list                which machines hold a token (names and dates, nothing secret), a jobs-only one marked `jobs-only`
                                -h or --help after mint, revoke or forget prints that verb's usage and writes nothing (`revoke -- <machine>` takes a name that starts with `-`).
  client.py keys list|approve <fingerprint> [--member <member>]|revoke <fingerprint>
                                on the server box: the public keys callers registered for themselves (`POST /keys/enroll`, docs/client-contract.md,
                                *A caller's own key*). list: each key's state (pending | approved), its first 16 fingerprint characters, sender,
                                label and the board item raised for it. approve: a pending key becomes trusted, under its sender label and every label that starts with it and a `-`. --member records that a member's machine holds the key (a name no board of the instance knows is refused; on an approved
                                key too): unless that member is an admin, its passes are then held to what a machine token of theirs may do. A key approved under the sender `sala-web` can only
                                ask whether an address may sign in and get that member's name. Any other key with no member can then read every item and canvas page, see the saved colors,
                                add, rename, move or remove agents, and mark For you rows as seen. A `sala` or other `sala-...` key can also answer your questions as you (Approve
                                included) and record words as typed by you, and `sala` can also change the saved colors. `list` and `approve` name what that key can do.
                                revoke: delete the key, pending or approved (the passes it traded stop at once); a member it recorded is recorded again when the key enrolls again, unless the output says the member could not be kept. A fingerprint is typed with at
                                least its first 8 characters, as many as name one key.
  client.py holds [--board <name> | all]   the open parked items that nothing holds now (no open after item, pane recycle, needs=external or
                                item-scoped anchor): item, mover, wake, who set it and when ("before the record" for a park stored
                                before the server wrote one), one line each, so the item's mover can release them one by one
                                (update clear_hold=true). Reads only: nothing is released here. Exit 0 listed · 1 not reached.
                                `--board all` (`get holds` too): every board is asked, each board's report under a `board <name>:` line, and a board with no answer is named in a last line (never read as nothing parked); no board answered: the failure of a single read.
  client.py get <read> [key] [--board <name>]    registry | rules | brief | page-ts <page key | project id> | items <session> | involved <session> | item-record <id> | open-records <session> | consents <member> | anchors-record | projects-record | project-fields <id | page key | slug> | agent-listed <name> | roster | project <id | page key | slug> | holds |
                                search <words> (below) | answer <<board name>#N> (below) | for-you (below) | your-move (below) | test-items (below) | autonomy [<person>] (below) | whoami | config | roles | state-files — read from the server with this machine's token (<secrets>/client.token);
                                config = the instance's non-secret settings;
                                roles = every session's role, {"generated": <UTC>, "sessions": {name: {role, project}}}; an agent
                                the project record holds whose page line is still owed is listed under its project like a page's, front
                                or back by its flag, with page_owed: true in its entry (no such key for a page's own agents);
                                state-files = the files a box that does not run the server reads from its own state folder, as one JSON object:
                                {host, generated, projects (projects.json), fleet ({letter: {machine, sessions}}), versions (site/versions.json),
                                advertised_commit}; one that is not there is null or "". The puller of such a box keeps them current when
                                `[client] mirror_server_state = true` (with roles.json from `roles`); a reader may also fetch it by hand;
                                project = one project's record, {id, key, keeper, keeper_agent, keeper_source, agents: {name: {front, role,
                                mandate_line, keeper?}}}: its permanent id (prj_<8 hex>), the page key it has now, the page's keeper and its
                                agents (a name the page does not list yet carries page_owed: true). The keeper is a mark on one agent:
                                `keeper: true` on that agent, set in the project record or by a `keeper: <agent>` line on the page (a sub-page can
                                carry a mark of its own, `page_keepers` on the record entry above it). keeper_agent
                                is that agent, else the project's builder, else its -main agent (a one-session page: its own session), and
                                keeper_source says which: mark, derived (no mark), split (a page a split made: it follows the page its
                                `split_from:` or `parent:` line names) or legacy (no mark, and the page's old name line or `agent:` names
                                the keeper; a sub-page or hub-linked page with a name line of its own stays legacy). Both are empty for a retired
                                project with no mark. With a mark, `keeper` is the marked agent too, except on a page a split made (source split): there
                                `keeper` stays what the page's old fields name, so `keeper_agent` is the answer and wins. A page with a
                                `split_from:` or `parent:` line also carries it as `split_from` (optional). Every API entry that takes a project takes the id or the key.
  client.py file <item> <file id> [--out DIR] [--region x,y,w,h] [--board <name>]
                                the original bytes of a file sent with a comment on an item (GET /client/items/<item>/files/<file id>/<name>: the item as
                                `get item-record` takes it, the file id the 32 hex characters in the address `get` lists under files:), written into DIR (default: a
                                new folder under the system temp dir, mode 0700), and one line per file written: path TAB what it is, pixel size, box in original pixels,
                                native pixels or the scale. An image that loses detail at the size the Read tool shows (over 2576 px on the long edge or 4784 visual
                                tokens, ceil(w/28) * ceil(h/28), the limits of the get_file tool) also gets its overview and native-pixel JPEG tiles of the whole image (at most 12; more:
                                the overview and a line telling to use --region); a session opens those paths with the Read tool and sees real pixels. --region cuts one native crop
                                of the upright original instead. Any other file is saved as it is. An image is cut with Pillow: `uv run --with pillow python3 stackshot/fleet/client.py file ...`.
                                Reads one file; writes nothing to the board. Exit 0 · 1 not found, not reached or misused.
  client.py get search <words> [--limit N] [--board <name>]
                                the items of one board, open and closed, that hold any of the words, as JSON: {"query", "total", "items": [{shown ("<board name>#N"), state ("open" | "closed"), updated (epoch seconds of the last
                                change), subject, line (one line of the item that matches)}]}. An item with more of the words comes first, then one with them in its subject, then the one changed last. A word matches inside
                                a longer one, so a Korean word is found with its particle; "quoted text" (inside the argument) is one word. It reads each item's subject, goal, description, outcome, next and ask, not
                                its History; a test item is not listed. 10 rows unless --limit says more (at most 100); `total` counts every match. Reads only, with the token `get item-record` takes. Exit 0 (an
                                empty list when nothing matches) · 1 a wrong call (usage), a refusal or not reached.
  client.py get answer <<board name>#N> [--board <name>]
                                @MEMBER@'s answer on a board item, as one line: <kind> TAB <chosen option's label> TAB <his text> TAB <when>.
                                It is his newest decision on the item (kind decision: he answered it), even if he commented after it;
                                only when he has decided nothing, his newest comment (kind comment). A caller resumes only on a line
                                whose kind is decision, and keeps waiting on a comment. The label is empty when he picked none, the
                                text's line breaks are " / ", and <when> is when he gave it, an ISO time in the instance's timezone
                                (cut -f1, -f2, -f3, -f4 take it apart). On a board of several members, a comment's text opens with who
                                wrote it (`<name>: <text>`, the name alone when there is no text); a decision's text stays the words
                                typed, and who decided is a fifth tab field after the time (cut -f1 to -f4 still read it as on a
                                board of one member). The text of an answer to a step
                                another member had a part in, which left the item on a step, opens with who answered, which step, and
                                who the step was with after that answer: one member's Done need not end the step.
                                The line does not say which question it answers: an item that was
                                answered before a question was filed on it returns that old answer, so
                                a caller files a fresh item for each question (client.py post question). Prints nothing and exits 0 while he has not answered. Exit 1,
                                the reason on stderr and nothing on stdout: no id given (usage; the server's 400 for an empty key),
                                an id that names no item or is not an item id (404), no token on this machine (401) or a server that
                                is not reached ([0]). Older ids work.
  client.py get notice <id>     what the router did with a notice: the hex id a send to a project returns ("held for the router — the
                                router rules notice a1b2c3d4e5f6 …"). Prints the same lines as the get tool for a notice id: sender, when, project, a one-line
                                excerpt, the ruling (passed to whom, merged, archived, held or dropped), reason, rule, item, who ruled it and when; or, for a notice
                                not ruled yet, that it is still held and when the router rules it. Exit 0 · 1 an id no routing log holds ([404] no notice
                                <id>), no id given, no token or not reached.
  client.py get for-you         the owner's For you list (what he should see: a close with his words on it, a decision asked of him, a done check
                                that can never pass, a due date within 24 h), as JSON:
                                {"generated": <ISO time, instance zone>, "rows": [...newest first...]}.
                                A row: {id, kind (closed | reopened | decision | check_failed | due), item ("<board name>#N"), project, what (one line), url, urgent, ts (epoch), when (ISO), slacked}.
                                A row leaves the list when he marks it seen on the board. Reads only.
                                Exit 0 · 1 no token or not reached.
  client.py get involved <session>
                                the open items a session is the contact of or an observer on, whoever moves them, newest write first, as JSON: {"items": [{shown ("<board name>#N"), subject, url (the item's page), mover (the name of whoever moves it now, as the item model reads it and `get item-facts` gives it),
                                contact (the item's contact now, by name), observers ([names]), list ("your-move" | "agents" | "waiting", as `get items` gives it), held (as `get items` gives it: true for a parked item, one that waits on an open item or a doing item waiting for a stated wake), until (the day a held item comes back,
                                "YYYY-MM-DD" as the home page's Waiting row dates it; null for an item that is not held or has no such day), state_updated and updated (epoch seconds, null for none), scope (the item's group: the scope of the board row its project's page rolls up to, one of the names in [project_scopes] order, the default one for an item with no project; `get items`, `get your-move` and `get item-facts` rows carry the same `scope`)}]}. <session> is read as `get items` reads it (a pane name, a transcript uuid, a cse_ id or a permanent id). A closed item is not in it; a session that is neither contact nor
                                observer anywhere, or that no one knows, gets {"items": []}; no session is 400. No cap. Reads only. Exit 0 · 1 no token, a refusal or not reached.
  client.py get test-items      every test item (a proof's or a live check's, made with create test=true), open or closed, newest write first, as JSON: {"items": [{shown ("<board name>#N"), subject, status, project, url, updated}]}.
                                The one list that shows them: the home page, the counts, the brief, board.md, `get your-move`, `get items` and the audit leave them out; `get item-record <id>` reads one by its id. Reads only. Exit 0 · 1 no token, a refusal or not reached.
  client.py get your-move       every open item in @MEMBER@'s Your move group, as JSON: {"items": [{shown ("<board name>#N"), subject, url (the item's page), ask (the open ask line, "" for none), updated (epoch seconds
                                of the item's last write), scope}], "group": {"en": <the group's name>, "ko": <its name in the second language>}}. It is the home page's own list with no cap, in the home page's order (the item that has been his longest first; `get brief` shows the first
                                five lines of the same list), and holds every item whose mover is him, whichever session it names or whether it names one. An empty group is {"items": [], "group": {...}}.
                                `scope` is the name of the subsection the home page lists that item under (one of the names in [project_scopes] order; the default one for an item with no project).
                                `group` is the heading the home page draws over the list in each language, as the string table gives it; a language with no catalog on the install has the English text. Reads only.
                                Exit 0 · 1 no token or not reached.
  client.py post project-agent <project> <name> --role <role> (--front | --back) [--surface sala|slack] [--scoped] --mandate "<one line>" [--sender <session id | label>]
                                --scoped: the agent works its own item(s) only and is never picked as builder or stand-in for another one (a mandate line that ends
                                "(scoped to one item)" says the same).
                                ask to list a new agent of a project (<project> = its id, page key or bare slug). --surface is where a front agent talks with him: sala (the
                                default, a session of sala's list) or slack (an agent that answers his Slack app messages: a front agent that is never the project's keeper, a background
                                agent or its -main agent, and that no router, audit or stall notice is addressed to); the role slack stands for it (`--role slack --front`), and
                                any other surface, or a slack agent with --back, is refused (400). The server
                                accepts it only when the asking session, by its id, resolves through the fleet to the agent marked as the project's keeper
                                or to a front agent its page lists: the id is $CLAUDE_CODE_SESSION_ID (Claude Code sets it in every Bash
                                command) or --sender <transcript id | cse_ id>; a bare name is refused. That id is the session's own
                                word, as every client call's sender is: the machine token proves the machine, nothing proves the session.
                                One more caller: the fleet tool's New session form, which has no session. A call that carries a pass of an
                                approved caller key (service/caller_pass.py) whose label covers --sender (the key's label, or a label that starts with it and a `-`)
                                may list a new agent on any LISTED project, with or without agents (a hidden
                                project: 403, list it again first with post project-list). The name must still start with the project's name or with its board's name (<board>-<role>; the board's name alone is refused);
                                it never changes an agent already listed. A label without the key's pass, or a machine token that is not a key, gets the rules above.
                                The fleet tool's timer, which lists a background agent (--back) for a project with an open want (`client.py background-wanted`), is such a
                                call too, with its own key.
                                The agent is written to the project's agents map in the project record, with its mandate line, and no page's
                                `agents:` block is read or written:
                                there is no line the page still owes, so the reply carries "page_owed": false and "page_yaml": "", and a "mirror"
                                {state, key, note} that says whether the page was written ("failed": the record has the agent all the same, and the
                                project's next change writes the page again). Said again as it stands it changes nothing; the same name with another front or
                                mandate or surface is a 409 (retire or rename it first). Exit 0 listed · 1 refused or not reached.
  client.py get projects --scope <scope|all> [--q <search text>]
                                the projects the fleet tool's New session form offers (the tool is the only reader, over this machine's token): JSON
                                {"scope", "q", "generated", "scopes": [...], "projects": [{id, key, title, name, scope, listed, hidden, listed_by,
                                keeper, main, agents: {name: {front, role, mandate_line, page_owed?}}, items_30d, status, retired}]}. The listed projects of the
                                scope (listed = it has agents, or a board item touched in the last 30 days, or it was made or listed again on
                                purpose; a sub-page such as projects/example/notes never is), listed first, by key; with --q, the hidden ones
                                of the scope (a retired project, page status archived | retired | closed | done | dropped | completed | merged, is never in it) whose key, name or page title holds the text (case-insensitive) follow, each with "hidden": true.
                                A hidden project is never deleted. A scope is a project's group, set on purpose (post project, post project-list
                                --scope) else derived: a key whose prefix [project_scopes.by_prefix] maps to a scope, else the page's org, else its tag, else the default scope. Exit 0 ·
                                1 a bad scope (400), no token or not reached.
  client.py get agent-name <project> <name> [<name> ...]
                                would `post project-agent` take each name as a new agent of the project? The same checks, as a read: nothing is
                                written, no --sender, no lock. Prints the server's JSON {"project", "key", "board", "results": [{name, valid, code, reason}],
                                "first_free", "prefixes"}: one result per name in the order asked, `code` one of ok | format | prefix | clash | listed |
                                pending | hub | hidden | retired, `reason` the text the register gives for it (empty for ok), `first_free` the first name
                                that is valid (null when none is), `prefixes` what the project's names must start with (a name that starts with its board's name, <board>-<role>, is valid too; the board's name alone is not). A name already listed on the project
                                is not valid (the register changes nothing for it only when side and mandate match); a name a pending entry holds is told held. At most
                                20 names, none with a comma. A hub page, a hidden project and a retired one answer with that code for every name; except that with no --board, a key this board holds only as an archived
                                record while exactly one other board of the machine holds a live record of it is answered from that live record. "board" is the board whose record answered, said on stderr as `board: <name>`
                                too; --board <name> always answers from that board's own record.
                                Exit 0 when the call answers, even when every name is invalid · 1 an unknown or ambiguous project (404, 400),
                                a bad call, no token or not reached.
  client.py post project --scope <scope> (--key <projects/slug> | --name <name> [--page <page key or link>] [--make-page true|false]) [--title <title>] [--sender <label>]
                                make a new project (project_verbs.create): its entry in the project record first (a new permanent id, the name, the scope, the
                                mark that lists it), then its page when it has one. A page is optional: with `--name` alone the project has no page and none is
                                made. `--key` is the New session form's own parameter: the project's page, made from the project template of the [pages]
                                template_page page (Part 2) unless `--make-page false`, and the name is the page's slug unless `--name` is given. `--page` is a
                                pointer (a page key of this instance, or a link to another knowledge base) and makes a page only with `--make-page true`.
                                Under [pages] flavor = "plain" (the default) a page is a markdown file written into the server's pages checkout (paths.brain);
                                it is not committed or pushed, the instance's own sync or the caller does that. Under "gbrain" it is written through the
                                gbrain CLI on the server box. Prints the server's JSON {"project": <the record, as get project>, "created": true,
                                "page": {key, state, display_name}, "page_yaml": "", "mirror": {state, key, note}, "note"}, exit 0. The record is right as soon
                                as the call returns: a page that could not be written is told in page.state and the note, and the project's next change writes it again.
                                For a page that was made, the note carries one offer of the ready `anchors` call (the project's repository releases and its Slack channel; off with [anchors] offers = false).
                                Refused, reason on stderr, exit 1: a key outside the page dirs, or with a sub-path, or a slug that is not lowercase letters,
                                digits and dashes when a page is made (400); a page that exists, has sub-pages or is some project's, or a name some project
                                has (409: use post project-list); the record cannot be written (503). The project has no agent: add the first with
                                `post project-agent`: on a project made or listed again this way, the first agent may be registered by a caller whose --sender
                                is the label that made or listed it (within the hour, the keeper no live session). The project name follows the scope
                                (`<scope>-<slug>`) for a page key, else it is the `--name` given.
  client.py post project-list --key <id|key|slug> [--scope <scope>] [--sender <label>]
                                list a hidden project again: it is marked listed on purpose (and given the scope, when one is passed). Prints
                                {"project": <the record>, "changed": bool, "note"}, exit 0; a sub-page is refused (400, naming the page to
                                list), an unknown project (404), an ambiguous slug (400).
  client.py post project-agent-mandate <project> <name> --mandate "<one line>" [--sender <session id>]
                                change the mandate line of an agent already listed on the project (<project> = its id, page key or bare slug);
                                `post project-agent` refuses another line for a listed name (409), and a hand edit of the page's line is not read
                                (the record wins, and the next page write restores it), so this is the way to change it. The server changes the line in
                                the project's agents map in the project record, where alone it is kept (a page's `agents:` block
                                is not read). The agent keeps its side (front or background), its place in the map and who
                                listed it. Same gate as `post project-agent`: the asking session's id ($CLAUDE_CODE_SESSION_ID, or --sender
                                <transcript id | cse_ id>; a bare name is refused) must resolve to the agent marked as the project's keeper or a front agent its page lists;
                                the New session form's label does not apply. Prints the server's JSON, exit 0: {"project", "key", "agent": {name:
                                {front, role, mandate_line}}, "previous", "mirror" {state, key, note}, "note"}; the same line again is 200 "nothing
                                changed". "mirror" state "failed" = the page was not written (the record is right; the project's next change writes it); "retired" = the page is in a brain marked shared (or [pages] copy_project_lines is false) and gets no copy: read the record with `projects fields`.
                                Refused, reason on stderr, exit 1, nothing changed: 400 a missing field, a bad name, an empty line (to remove the agent use
                                post project-agent-retire), a line over 600 characters or with a control character or a backslash, an ambiguous slug, a page that is not
                                a hub · 403 a name as --sender, or a session that is neither the keeper mark's agent nor a front agent · 404 unknown project, or <name>
                                not listed (list it first with post project-agent) · 503 the record cannot be written.
  client.py post project-agent-rename <project> <OLD> <NEW> [--sender <label>] [--check-only]
                                rename an agent's entry in the project's agents map in the project record (<project> = its id, page key or bare
                                slug), in place: the entry keeps its mandate text, its place in the map and its front or background side. A
                                sub-page's `agent:` line that names OLD follows (project_verbs.agent_rename); the registry, projects.json and
                                roles.json follow.
                                It renames no session (the fleet tool's). Same gate as the New session form's calls: --sender must be the label of the key
                                whose pass the call carries (or start with it and a `-`), else 403 (no default label: pass it; a machine token that is not a key is refused). NEW must start with the project's name or with its board's name (<board>-<role>; the board's name alone is refused) and belong to no other project. Prints the server's JSON, exit 0:
                                {"project", "key", "result": "renamed" | "already renamed", "old", "new", "front", "role", "mandate", "note"}. "already
                                renamed" (200) = OLD is no longer listed and NEW is; the reply carries NEW's front, role and mandate so the caller
                                can check it is the entry it expects. Treat it as done only for a rename you started (a retry after a lost reply):
                                the server keeps no record of OLD, so a mistyped OLD with an existing NEW answers the same. Refused, reason on stderr, exit 1,
                                nothing changed: 409 "<NEW> is already listed on <page>" (OLD still is too) · 404 "<OLD> is not listed on <page>" ·
                                409 NEW belongs to another project, or is a pending agent here · 409 "a rename of <page> is in progress; try again"
                                (another rename of that page is inside gbrain) · 400 a missing field, a bad name, NEW with neither the project's
                                prefix (<project name>-) nor its board's name (<board>-), OLD and NEW the same, an ambiguous slug, a page that is not a hub · 403 not the form · 404 unknown project · 503 the record cannot be written.
                                A page that could not be written is told in the answer's "mirror" (state "failed") and the note: the record is right.
                                --check-only (the body's `check_only: true`) runs every refusal of the real call (the name rule with `[board] name_exempt`,
                                "<NEW> is already listed", "<OLD> is not listed", the gate, the project) and writes nothing: the registry, the page, the
                                timeline and the contacts stay as they are. A refusal is the same status and text as the real call's; a pass is 200
                                {"ok": true, "checked": true, "renamed": false}, and the rename is still to be asked for without the flag.
  client.py post project-agent-retire <project> <name> [--sender <label>]
                                sala retired a session: stackshot takes the agent off its project (<project> = its id, page key or bare slug). The
                                server takes the agent off the project's agents map in the project record (a pending entry of the name goes with it),
                                then adds a timeline line to the page: "<name> retired; its line
                                removed from the agents map". A project with no page of this instance's page store gets no page write.
                                When that leaves the project with no agent (an empty agents map, none pending) and no open item, the project is
                                archived (the record's status first, then the page's `status:` line; the answer adds "archived": true and an
                                "archive_note"; the Projects page then lists the project under Archived). With open items left the project stays as it is and is archived by stackshot's own ten-minute
                                sweep once none is left, however they left (completed or handed to another project); a failed page write is told in
                                the note and does not fail the retire. The board's front agent (front_agent with keeper true) keeps the project's keeper mark; any other marked agent hands it on. Nothing more is asked of the caller.
                                Same gate as post project-agent-rename: --sender must be the label of the key whose pass the call carries
                                (or start with it and a `-`), else 403 (no default label: pass it; a machine token that is not a key is refused).
                                Prints the server's JSON, exit 0: {"project", "key", "result", "agent", "note", ...} with
                                200 "line removed" = the agent was on the project's agents map and is off it, the page written from the record (or the agent is the
                                project's own session, named by its page's display-name, on a one-session project with no agents map: its agents map is now empty) ·
                                200 "dropped" = the agent was only pending here: the pending entry is removed · 200 "not listed" (with a "reason") = the
                                agent is on the project's map nowhere and not pending: nothing was changed (a repeat call after a lost reply is this).
                                The answer carries "mirror" {state, key, note}: "failed" means the page was not written (the record is right; the project's
                                next change writes it), "retired" that the page gets no copy of the record (a shared brain, or [pages] copy_project_lines off). Refused, reason on stderr, exit 1: 404 unknown project · 400 a
                                missing field, a bad name, an ambiguous slug, a page that is not a hub · 403 not the form · 409 "a rename or retire of
                                <page> is in progress; try again" · 503 the record cannot be written.
  client.py post project-agent-move <project> <name> <to_project> [--to-board <board>] [--sender <label>]
                                an agent's entry moves from <project> of this board to <to_project> of the board <to-board> names (a board's name as the
                                roster calls it; leave it out for another project of this board): the same name, front flag, mandate line, role and surface, none left
                                on <project>. The target board is written first, then the entry is taken off <project>; a failed second step takes the first back, or
                                the error says the name is on both boards and the commands that finish it. Same gate as post project-agent-retire (--sender is the label of
                                the key whose pass the call carries, or starts with it and a `-`, else 403). Prints the server's JSON, exit 0: {"moved": true, "name", "front",
                                "mandate", "from", "to", "readback", "lines"}. Refused, reason on stderr, exit 1: 400 a missing field or bad name · 403 not the form ·
                                404 unknown project, agent or board · 409 the target lists the name, a board field names the agent, a move is running · 502 a step failed.
  client.py post for-you-seen --id <row id | all> --sender <label>
                                the web server's write on the For you list (the fleet tool's web server): mark a row (or every row) seen. It is refused (403)
                                unless the call carries a pass of an approved caller key
                                and `--sender` is that key's label or starts with it and a `-`,
                                the same check as the New session form's: a session holding the machine token may not clear his list.
                                There is no default sender: pass the label. Prints the server's JSON, exit 0:
                                {"ok", "seen": [ids marked], "rows": [the unseen rows, as get for-you]} (404 a row not on the list).
                                Exit 1 and the reason on stderr when refused or not reached.
  client.py post state ...      retired: an item stores alive or waiting directly now, so no call sets or clears a state. It prints the refusal (exit 1) that names what to pass through update instead:
                                mover=<who moves it>, until with wait_kind="time" and wait_basis for a park (within the wait cap's days a park needs his recorded words), after=["<board name>#N"] for another item, wait_kind with wait_event, until and mover (who takes it then) for a wait on something
                                outside, needs=["decision"] with ask for @MEMBER@'s call, step=<one line, no command> for his own step. `get items` carries each item's `state` and `state_fields` {carry field: text} when
                                an older item still stores a state, and neither when it stores none (the word an item reads as is not sent: its `list` and `get`'s model line say where it stands). It carries each item's `list` too: the home page's list the item is in, "your-move", "agents" or "waiting", so the items sheet groups as the page does.
  client.py post question --project <key|id|slug> --ask "<ask line>" --subject "<subject>" --request-id <token>
                                [--option "<label>=<line>" ...] [--recommended <label>] [--sender <label>] [--test] [--board <name>]
                                for a script that has hit a question only @MEMBER@ can answer: file it as an open board item that needs
                                his decision, and print its id (refused, exit 1, when the project lives on another board: the text names that board, pass it as --board). The question's text is read from stdin and becomes the item's
                                description, one "- " bullet per line (each clipped as it reads to [description] line_max characters, and a line empty after its marker skipped), followed by the
                                bullet "- Filed by <label> (a script on <machine>)", which the item page and
                                the GitHub issue show @MEMBER@. More lines than the description takes
                                ([description] max_lines, less that one) or more than 8000 characters is refused (exit 1) and the
                                script shortens it. The item
                                is owned by the project's front agent (its -main agent first; a project that lists none: its lead, and the description says so; refused when it has neither), filed
                                under the project's page, with needs = decision, the ask (`Decide: ... · Recommend: ... · Stakes: ... ·
                                By: ...`, one line) and the options (--option "label=line", 2 to 6 of them, repeated; --recommended
                                names the label of the one recommended, which is then required). --subject is required: the item's subject,
                                the action and its object, with no tag in front (the item's group is its project's);
                                omitted, the call is refused; a subject over [subject] max_length (80) is cut to it, not refused: write the action and its object, the rest in the description. <label> = the script's own name (default client.py); the
                                item records "<label> (a script on <machine>)" as its creator, as `message --sender` does. The server
                                runs the create tool's own checks (subject length, ask form, options, one decision per ask, project
                                page, page debt, GitHub mirror), so it refuses what the tool would, with the tool's text. Prints exactly
                                the new item's id (<board name>#N) on stdout, exit 0; the reason on stderr, exit 1, when refused (400 a check of the
                                tool, 404 no such project, 409 no front agent is listed (the board's roster) and the project has no lead), not reached ([0]) or when the project record cannot be read
                                right now (503, nothing filed).
                                --request-id is required, and makes the call safe to
                                repeat: the server remembers (machine, sender, request id) -> item, and the same triple again prints the
                                same item id, exit 0, and files nothing, however the first call ended for the caller (a timeout after the
                                item was filed, a retry). If that item has since been removed, the call files a new one. the fleet tool passes one
                                per parked question (the same token every time that question is filed again) and the same --sender. A
                                different sender, machine or token is a different question.
                                --test marks the item as a test item (a proof's or a live check's): it is set only here, at the filing, and the item is on no
                                home list, count, brief, For you row, Landed record, Slack post or audit pass; `get item-record <id>` still reads it.
                                Read the answer with `client.py get answer <id>`; file a fresh item per question.
  client.py post question-close --request-id <token> [--reason "<why>"] [--sender <label>]
                                retires the question this script filed with `post question`: the item is found by the same (machine,
                                --sender, --request-id) the filing was remembered by, so only that item is touched. It is completed as
                                done with the reason recorded (a reason that starts with "moot" closes it as dropped), and its ask and
                                its need for his decision end. The reason is at most [close] reason_max characters (refused otherwise).
                                Prints "<item> closed" and exits 0; when the item is already closed or gone it prints "<item> already
                                closed", and for a token that filed nothing "no question for that token; nothing closed", both exit 0.
                                Exit 1 and the reason on stderr: no --request-id, a reason too long, a server that does not answer, or
                                another session that still owes a step on the item (the item stays open; retry once that step is done).
                                On a machine that keeps more than one board, a token this machine's own board does not know ("no question for that token") is asked of each other board kept here too, in name order, and the first answer that names the item is printed (a refusal or an error of the own board is not retried elsewhere; --board <name> asks that board only).
  client.py post terminal-prompt open --session <name|id> --question "<one line>" --sender <label>
  client.py post terminal-prompt clear --session <name|id> --sender <label>
                                for sala: a pane waits in its terminal for an answer (a question to @MEMBER@, a guarded file, plan mode) that no hook can give.
                                open files one open item per session, in the Your move list of the member whose `agents` list holds the session (else the first member@FIRST@), and prints its id (exit 0): the subject "Answer
                                <session> in its terminal", p1, mover that member, with the step "Answer <session>'s question in its
                                terminal", next "<that member>: open <the pane's address> and answer: `<question>`" (the address is [client] session_view with the session's permanent id in {id} (its
                                name when the registry does not resolve it), else the words "the pane of <name>"; the question stands as a code span, a backtick in it an apostrophe, and a line
                                over [metadata.next] line_max has the question cut at a word with an ellipsis), filed under the session's project from the sala
                                registry (else the [terminal] fallback_project page), the owner's answer, then its -main agent (the item's `then`), marked metadata.terminal_prompt = the session's name.
                                The question is one line of at most 200 characters (refused otherwise). A second open for a session that has an open item
                                changes its question and files nothing (prints the same id). clear closes the session's open item (outcome done, reason "the
                                pane stopped waiting"); with none open it does nothing and exits 0, printing nothing. --session is a name, an old name, a sala
                                id or a transcript id: the registry resolves it, so all reach one item. --sender (required) is the script's own label; the item
                                records "<label> via a script on <machine>". The row owes no page and tells no session (it is a notification, and it opens and
                                closes with the pane). The server runs the create tool's own checks (subject length, description and next gates, project page,
                                GitHub mirror), except the guard on alarming words, which does not judge a pane's own question. Exit 0 · 1 and the reason on
                                stderr when refused (400 a check, 409 no front agent is listed (the board's roster) to file under), not reached ([0]) or misused (usage).
  client.py post job-gap open <timer> <code> --repo <owner/name> [--project <page>] [--detail "<text>"] [--sender <label>] [--board <name>]
  client.py post job-gap clear <timer> <code> [--sender <label>] [--board <name>]
                                for sala's job-gap watcher: a timer or service of a machine has a gap (<code> = no-description | no-lane | bad-lane | not-git |
                                git-differs; <timer> = the unit's name) or the gap is fixed. open files ONE open item per (timer, code) and prints its id (exit 0): the subject
                                "<the task>", as "Add X-Model-Lane= to <timer>" or "Put <timer> in git" (no tag in front; cut to [subject] max_length), p2, filed under the project page that owns --repo (the repository that holds the job's
                                script: [job_gap.repos] maps "owner/name" to the page, default none; an instance maps its own repos; any other repo is refused with a 400 that names the known ones; --project <page> names the project of the repo, so that open goes to the board that holds it, as any post with --project does: the client reads it to pick the board and does not send it, and --board <name> wins over it; with neither, the call goes to this machine's own board), moved by the project's builder (its background agent
                                whose mandate builds; it is told once, at the create, and is in needs), the project's -main agent its creator (no front agent is woken),
                                next "<builder>: put <timer>'s unit file in <repo> with an X-Model-Lane= line, linked from there" (the fix for the code), the description bullets
                                say the gap and the fix (--detail, at most 600 characters, adds the watcher's own line), marked metadata.job_gap = "<timer>: <code>". A project
                                with no builder moves the item by its -main agent: the item and a line on stderr say so (exit 0). A repeat open of an open (timer, code) changes
                                nothing and prints the same id. clear closes the open item (outcome done, reason within [close] reason_max, the end state in outcome_text, the description unchanged; with a step open besides the server's own fix step, only the fix step is marked done and the item stays open)
                                and prints its id; with none open on this machine's own board it asks each other board kept on this machine too (as job-ok does; --board <name> asks that board only) and prints the ids closed; with none open anywhere it does nothing, prints "no open item" on stderr and exits 0 (exit 1 instead when another board was not reached or answered an error: send it again). --sender is the script's own label
                                (default client.py; sala-unit-gaps): at most 80 characters on one line, never the owner's name (the terminal prompt's gate); the item records
                                "<label> via a script on <machine>". The row owes no page. The server runs the create tool's own checks (subject length, description and next gates,
                                project page, GitHub mirror), except the guard on alarming words. Exit 0 · 1 and the reason on stderr when refused (400 a check, 409 no front agent
                                is listed (the board's roster, else the page) to file under), not reached ([0]) or misused (usage).
  client.py post outside-agent put <name> [--product <text>] [--board <name>]
  client.py post outside-agent end <name> [--board <name>]
  client.py get outside-agents [--json] [--board <name>]
                                the agents you bring from outside the instance, such as a chat app you signed in to the board from: put registers one under a name of your choice (one word, unique on the instance; --product
                                says what it is and is needed the first time), or takes an ended one up again. That app then writes with sender=<name>, and the write records the agent and you. end stops the name; it
                                does not disconnect the app. The machine's token must be a member's (`mint --member`), and that member is whose agent it is. get lists yours, one line each, tab-separated (name,
                                product, member, state); an --operations token of an admin lists everyone's and may end any. Exit 0 · 1 and the reason on stderr when refused, not reached or misused.
  client.py post job put <name> [--class user|operations|server] [--trigger repeating|on-demand|one-off] [--job-board <board>] [--author <member>] [--member <member>] [--runs-as <agent>]
                            [--schedule <expr> ...] [--description <text>] [--description-ko <text>] [--lane <lane>] [--project <page>] [--repo <dir>] [--script <path>] [--args <text>] [--sign-in <name> ...]
                            [--archived yes|no] [--machine <host>] [--scope user|system | --account <user>] [--enabled yes|no [--switched-by <name>]] [--board <name>]
  client.py post job remove <name> [--machine <host>] [--board <name>]
  client.py get jobs [--machine <host> | --all] [--json] [--board <name>]
  client.py get job-drift [--json] [--board <name>]
                                the jobs record: every scheduled job, one record per name, with one row for each machine it is on. put creates it or changes it: a new job needs --class, --trigger and
                                --description, a repeating one --schedule; a later put changes only the fields it names (an empty value clears one). The author is fixed at the first put. Class user has --job-board,
                                a member and --runs-as (an agent of that board); operations has --job-board, no member, --runs-as if wanted; server has none of the three. Who writes: the machine's token must be a member's
                                (`mint --member`); a user job is switched and changed by its member and the board's owner, an operations job is switched by the board's owner and changed by the admin, a server job is the admin's alone
                                (the admin = a --operations token of an admin of the instance), and no put moves a job into or out of class user. A user job's member
                                and a new job's author are the token's member (--member and --author, if given, must name them). --schedule repeats: an `On...=value` line of [Timer], or a bare expression for OnCalendar. --sign-in repeats: the NAME of a sign-in the
                                job may use, never its value. --machine, the account, --enabled and --switched-by are the job's row on one machine: a new job is put on this host under the caller's account
                                (--scope system is root) unless they are named, and a later put touches a machine only when one of them is given. --job-board is the job's board; --board, as on every verb, the
                                board the call goes to (--project does not move it). remove deletes the job; with --machine only its row on that machine. get jobs lists this machine's jobs, one line for each job and
                                machine, tab-separated (machine, account, name, class, trigger, board, member, runs as, schedule, enabled|disabled|archived, description; `-` = none); --json prints {"jobs": [...]}, each record whole, member names in lower case. get job-drift holds the timers of
                                ~/.config/systemd/user and /etc/systemd/system (not a package's, snapd's or a template) against them: unrecorded (a timer made by hand), missing (a repeating job with no timer),
                                schedule, archived (a timer of an archived job), member-left, runs-as-gone. Exit 0 no drift · 3 drift · 1 not checked, refused or misused. It reads the caller's account and root; a system timer
                                also counts for the User= of its service when a record names that account;
                                another account's jobs are checked as that account.
  client.py post catch (- | --hook <name> --id <id> --t <ISO time with offset> --pane <session> --kind <kind> [--sender <raw sender>] [--outcome <text>] [--first <text>])
                                for a front agent's hook: a turn that signed off with a no-ask phrase after a turn a trigger started is one "catch" in the server's catch log. `-` reads the fields
                                as one JSON object on stdin ({"hook","id","t","pane","kind","sender","outcome","first"}, all text; a flag given as well wins). hook = the hook's name, id = the catch's own id
                                (a replay of an id with the same t is safe: it prints "duplicate" and writes nothing more), t = when it happened, ISO 8601 with an offset or Z (from Jan 1st 2020 to two days ahead), pane = the front agent that signed off, kind = how the
                                turn that began it was started (notice, message, script, ...), sender = that turn's raw sender, outcome = what the hook did, first = the first words of the reply (clipped to 200
                                characters). The server works out the source (router notice, stackshot message, background-agent hand-back, front peer, script, other), the project and the day in its own timezone; the first catch
                                of an hour for one pane and sender sends the project's builder one held word that starts no turn. Prints "ok" (or "duplicate") and exits 0; 1 and the reason on stderr when refused (400 a field), not
                                reached ([0]) or misused (usage). The counts per source and day are the audit's `catches` report.
  client.py post anchor-add -   for a plugin hook that has just seen a session make a pull request or an issue: add anchors to a project, or to some of its open items, the way the anchors tool's `add` does. `-` reads one JSON object on
                                stdin: {"project": "<key|slug>", "add": ["<pull request or issue URL>", ...], "items": ["<item id>", ...] (optional: with none the anchors are project-wide), "sender": "<the session or script>"}; project, add and sender are required.
                                The anchors tool's own checks all apply: a project that names no page, an item that is completed or belongs to another project is refused with the tool's text, and a URL that is not https://github.com/<owner>/<repo>/pull/<n> or /issues/<n> is refused (no other anchor shape is taken here). At most 10 URLs of 300 characters and 20 item ids a call; the sender is made one plain line of at most 80 characters. Adding only: the
                                route takes no removal (a `remove` key is refused). The anchor records "<sender> via a script on <machine>". Prints the server's text (the project's anchors, as the tool lists them) and exits 0; 1 and the reason on stderr
                                when refused (400), not reached ([0]) or misused (usage). On a machine that keeps more than one board, the call goes to the board that holds the JSON's project, as this board's roster (`get roster`) says; --board <name> wins, and a roster that is not reached or does
                                not list the project leaves the call on this machine's own board, as ever.
  client.py post agent-state --file <path>
                                for the fleet's session manager: push which registered agents are busy and which idle, the whole fleet in one JSON file that REPLACES the server's last snapshot
                                (`POST /client/agent-state`, machine token; the body is {"schema": 1, "written": <epoch s>, "agents": {<name>: {...}}}). The file's bytes go to the server exactly as they are
                                (never parsed or re-encoded here). A file that is missing, unreadable, not a regular file (a folder, a pipe, a device; a link to a regular file is read) or over 1,000,000 bytes is refused here with one line and exit 1, and nothing is sent; an empty --file value is a usage error. Prints the server's answer,
                                {"ok": true, "agents": N}, and exits 0; on a machine that keeps more than one board (core/boards.py) and with no `--board`, or with `--board all`, the same file goes to every board with that board's token and the answer is {"ok": bool, "boards": {name: {status, result | error}}} (exit 1 when any board did not take it); `--board <name>` posts to that board only; any other answer prints the server's one-line reason on stderr and exits 1, as does a server that is not reached ([0]), no token, or a misuse
                                (usage on stderr).
  client.py post session-state --file <path>
                                for a board's agents VM: report the state of its own sessions, one JSON file that REPLACES this VM's last report (`POST /client/session-state`; docs/client-contract.md has the body).
                                A session's "window" is one of none, permission, question, startup, other, unknown.
                                Set STACKSHOT_CLIENT_PASS to the VM's agent key: the route takes no machine token. A file that is missing, unreadable, not a regular file or over 64,000 bytes is refused here with one
                                line and exit 1, and nothing is sent. Prints the server's answer, {"ok": true, "sessions": N}, and exits 0; any other answer prints the reason on stderr and exits 1.
  client.py post machines --file <path>
                                for the fleet manager: post its machine list, which the server keeps as the last good list (`POST /client/machines`, machine token; the body is {"schema": 1, "written": <epoch s>,
                                "machines": [{"name", "hostname", "letter", "ssh", "addresses", "roles", "retired", "sources"}], "not_read": [<file name>]}; docs/client-contract.md has every limit). Post it when the list
                                changes and at least every few minutes: `written` is the list's age. `--file -` (or a bare `-`) reads the body from standard input. The file's bytes go to the server exactly as they are (never
                                parsed or re-encoded here). A file that is missing, unreadable, not a regular file or over 1,000,000 bytes is refused here with one line and exit 1, and nothing is sent. Prints the server's answer,
                                {"ok": true, "machines": N} (or {"ok": true, "kept": "newer"}: a list of an older `written` arrived late and the stored one stays), and exits 0; any other answer prints the server's one-line reason on
                                stderr and exits 1 (400 a body that does not fit, the last good list stays; 413 a body over the limit), as does a server that is not reached ([0]), no token, or a misuse (usage on stderr). Run it with STACKSHOT_CLIENT_PASS (and, for another board, STACKSHOT_CLIENT_PASS_<BOARD>) unset: the route takes the machine token only.
  client.py post owner claim <session> | set <session> <epoch> <machine> [owned|moving] | rename <session> <epoch> <new name> | release <session> <epoch>
                                for the fleet manager, when sessions can run on more than one machine: which machine owns a session name (`POST /client/owner`, machine token; `get owners` reads the records).
                                Only the owner is handed the session's waiting lines; `release` drops a claim never moved or renamed (epoch 1). Prints the server's JSON answer and exits 0; 3 when the server refuses (the reason on stderr: another machine owns the
                                name, the epoch is old); 1 when the server is not reached or cannot read its records; 2 for a form it does not know.
  client.py post consent-verdict <item> --consent <id> --verdict flag|notice --sender <label> [--summary "<one short line>"]
                                a member who checked a personal source (mail, Drive, a direct message) by hand, because this shared board never reads it, tells the item the verdict: `--consent` is the item id the item's own consent
                                record names (`consent:` in `get`), `--verdict flag` marks the item's wait on that source as arrived and `--verdict notice` writes one timeline line that a verdict arrived; no source text crosses, and
                                `--summary` (one line of at most 400 characters) only when the member ticked a summary for this request (`may_cross` summary), else it is refused. Refused too: a consent that is not on that item or not
                                given (state B), and a `--sender` who is not the consent's member or a session in that member's `[[members]] agents`. Prints the server's line and exits 0; 1 and the reason on stderr otherwise.
  client.py post consent-twin <item> --shared <shared board> --anchor <id> --source "<name>" --condition "<what>" --member <name> --project <page key> --sender <label>
                                on a member's personal board: keep the twin of a shared item whose consent is state A (a row of `get consents` on that shared board: <item> is the row's item, and `--anchor`, `--source`, `--condition` and `--member` are its anchor, source, condition and member). The twin is an item
                                of `--project` that waits on the member's own anchor, so this board's watcher reads that source and the member's check tells the shared item a verdict (post consent-verdict); it holds no text of the source. A repeat
                                for the same shared item answers the twin that exists and files nothing. Refused, nothing written: a board that is not personal or has `[consent] enforce_from` unset, a `--member` who is not this board's, an anchor that is
                                not one of the member's own accounts, a `--sender` who is not the member or a session in the member's `[[members]] agents`, a project with no page or no front agent. Prints the twin's id and whether it was made; 1 and the reason on stderr otherwise.
  client.py post consent-stop <item> --consent <id> --sender <label>
                                on the shared board (`--board <shared board>`): the member, or a session in their `[[members]] agents` on the calling machine, stops a consent that is given (state A or B): the record goes to
                                stopped, nothing may cross after it (a later verdict is refused), one line on the item's timeline says so, and the item goes on. Refused, nothing written: a consent that is not on that item or not given,
                                a `--sender` who is not the consent's member or an agent, or no session of the calling machine, a board whose `[consent] enforce_from` is unset. Prints the server's line and exits 0; 1 and the reason on stderr otherwise.
  client.py post consent-twin-end --shared <shared board> --active <a1,a2 | -> --sender <label>
                                on a member's personal board: end the twins of that shared board whose item is not in `--active` (the item ids `get consents <member> --board <shared board>` lists just before; `-` for none), so a
                                shared item that closed, was stopped or was told its verdict leaves no twin reading the member's source. A twin is completed, and its anchor is taken off the project only when the twin put it there and nothing
                                else waits on it. Log-only until `[consent] end_twins_from` (YYYY-MM-DD) is reached: before it the call prints "<twin> would end (log-only)" and changes nothing. Refused, nothing written: a board that is not
                                personal or has `[consent] enforce_from` unset, a `--sender` who is not the member or an agent, or no session of the calling machine. Exit 0 and one line per twin; 1 and the reason on stderr otherwise.
  client.py post item-open <marker> --project <key|id|slug> --subject "<action and object>" --mover <agent> --step "<agent>: <what it does>" --line "<fact>" [--line "<fact>" ...] [--sender <label>]
                                for a timer's script that finds work for a project's background agent (a project that lists none is a front-only project: the item is filed with its -main agent): open ONE board item for it and print its id (exit 0). <marker> = <kind>:<what> (for example
                                test_trim:stackshot), the item's mark: while an item with that marker is open on the same project a repeat call prints the same id and files nothing; once it is closed a call files a new item. A project holds at most 10 open items filed by this route: past it a new marker is refused until one closes. --mover must be a
                                background agent under `background:` on the project's page (refused otherwise, the refusal names the listed ones; a front-only project lists none, so the mover becomes its -main agent, named in no needs); it is named in needs and told once, at the create. --step is one line that starts
                                with the mover's name and a colon. --subject is the action and its object with no tag in front: the server adds none. Each --line is one fact, a "- " bullet of the
                                description (repeat it; at most [description] max_lines less one, each at most [description] line_max characters as a bullet; too many or too long is refused, never cut); the last bullet is
                                "- Opened by <label> (a script on a client machine)", so no host name reaches the item or its GitHub issue. --sender is the script's own label (default client.py): one word of at most 60 characters, never the owner's
                                name. The project's -main agent is the item's creator (a project with no front agent listed, in the board's roster: its lead, so the item says who keeps it). The server runs the create tool's own checks (subject, description and next gates, project page, GitHub mirror) except the ones that judge a session's write: a description needs no Goal bullet, and the
                                row owes no page. Exit 0 · 1 and the reason on stderr when refused (400 a check, 404 no such project, 409 no front agent is listed (the board's roster) and the project has no background agent to keep the item), not reached ([0]), misused (usage) or when the project record cannot be
                                read right now (503, nothing filed).
  client.py post item-sync <marker> open --project <key|id|slug> --subject "<action and object>" --mover <the person|the project's lead> --then <agent> --step "<what the mover does>" --line "<fact>" [--line "<fact>" ...] [--sender <label>]
  client.py post item-sync <marker> refresh --line "<fact>" [--line "<fact>" ...] [--sender <label>]
  client.py post item-sync <marker> close [--reason "<why>"] [--sender <label>]
                                for a timer's script that keeps ONE board item in step with a condition it checks (open while the condition holds, closed when it is gone). Each call prints one line and exits 0:
                                "<item> opened", "<item> refreshed", "<item> closed", "<item> left open: open steps of others remain" (a close that found another writer's step open) or "no open item for <marker>; nothing was refreshed|closed" (a no-op, no error). <marker> = <kind>:<what> (for example
                                plugin_sync:stackshot), the item's mark and its only key: refresh and close carry no project, and reach only an item this route opened (a machine token can touch no other item through it). open files an item
                                whose mover is --mover: the person's name, or the project's lead for something the lead must read before the person is asked (an approval request, say: the item is on the lead's move with
                                --step as the lead's step, the lead is told, nothing asks the person, --then is checked and not stored, a repeat rewrites the description and sets no step, and close drops the lead's step when it is still as the route wrote it). With the person as mover, `then` is --then (an agent the project's page lists, the lead that keeps the item, or the board's back agent: it takes the item after his step), with --step as his one step (his name goes before it; one you wrote is not
                                doubled), under the project's -main agent as its creator (a project with no front agent listed: its lead; refused with a 409 when it has neither), the state your-step, as the terminal prompt's row; --subject is the action and its object with no tag in front (the server adds none); each --line is one fact, a "- " bullet of the description (repeat it; as for item-open: at most [description] max_lines less one, each at most [description] line_max characters, refused and never cut, and not judged by the Goal-first rule a session's description is; the last bullet
                                is "- Opened by <label> (a script on a client machine)"). While an item with the marker is open a repeat open is a refresh
                                (the description changes, never the subject) that may also set the sent step. Once he has finished or answered on the item (his Done, his note that names no later time, any step of his he marked done)
                                no repeat sets a step on it again, so a script with a version in its step does not bring it back; the close and a new item ask him again. Until then only a step that differs from the one the route last sent is set, so one a session replaced, reworded, dropped
                                or withdrew, is not asked again; a step a wait dropped before he answered it is asked again by the first repeat after the wait. No step is set while the item reads as waiting, while a decision ask to him is pending, for a
                                step of none, clear or - (a first open refuses those), or while an open line of his that is not the route's own stands, unless one of his open lines reads as the sent step: then the item is only made to ask it
                                when it asks him nothing, and a session's current step is never written over. A step not set for one of these reasons is set by a later open once the reason is gone. The route drops no line but its own, and an item that asked the one it drops asks the sent step instead. An item
                                filed before the route kept these records is read from its first step, the line its create wrote; where that line cannot be told from a session's, no newer step is set while a line of his stands.
                                Setting a step makes the person the mover again; a stored then stays, and with
                                none stored the agent that had the item becomes then (or the project's builder in a front agent's place). A repeat's --mover and --then are checked and never written themselves. A refused step changes nothing; the same marker on another project is refused. Once it is closed an open files
                                a new item. A project holds at most 10 open items of this route. refresh rewrites the description of the marker's open item and nothing else. close completes the open item as done through the update tool's own close
                                (--reason is one line, cut to [close] reason_max; the default says the script saw the condition gone), ticks his open steps and says so in the history, and leaves the item open (ticking nothing) while another writer's step is open on it (a script may refresh with a line saying the condition cleared; the close completes once the others are done, or the agent that holds the item completes it). --sender is the script's own label (default client.py): one word of at most 60
                                characters, never the person's name. The server files it through the create tool's own code (its subject and next gates, project page, GitHub mirror; the description's line count and length are the route's own pre-checks), and the row owes no page and tells no session (a lead named as mover is told once). Exit 0 · 1 and the reason on stderr when
                                refused (400 a check, 404 no such project, 409 no front agent is listed (the board's roster, else the page) to file under), not reached ([0]), misused (usage) or when the project record cannot be read right now (503, nothing filed).
  client.py message <to> <text> --sender <label> [--fyi | --question] [--reply-to <m-id>] [--board <name>]
                                for a script: send a message the way a session's `message` tool does. <to> = a session's
                                name or id, or a page key (projects/<slug>), which reaches that project (its router rules
                                it) and is recorded in its routing log (with no --board, a page key held by another board of this machine goes to that board); <text> = the message, or - to read it from stdin; <label> =
                                the script's own name (nightly-job, size-watch). Exit 0 delivered or queued · 1 refused or failed.
                                --question: a front agent asks the session it writes to something; only a reply to it is an
                                answer. Not with --fyi, and not in the owner's own name.
                                Every message has an id (m- and 8 lowercase hex characters, as m-a1b2c3d4): it ends the receiver's header
                                (` · id m-…`); the answer printed here carries a line `message id m-…` (a note about a sender missing from the project's agent list can follow it). --reply-to <m-id>: the message this one
                                answers; the receiver's header then ends ` · re m-…`. Another shape is refused (exit 1).
                                --release green --pr <PR url> (release.sh after a clean deploy): to a pilot project's page, the
                                result is logged, not delivered, and ruled merged by `stackshot (auto)`; the open items anchored
                                to the PR get a comment, and it stays on the routing page.
                                Only with --sender release and a PR of the server checkout's own repository or of one its
                                [released.repos] lists; any other sender or PR, --release red, or none, is delivered as
                                before. Exit 0 logged too.
  client.py recycled [--kind recycle|reboot] [--since <epoch>] [--flag-at <epoch>] [--result ok|partial] [--skipped "<names>"]
                                the fleet tool's end-of-recycle hook, called once per cleared recycle flag: the panes on
                                this machine were relaunched, so the server takes the waits-for-recycle field off the open items
                                that flag covered and tells their owners. --flag-at = the flag's time: an item flagged at or
                                before it is covered, one flagged after it stays (omitted: --since decides, as before). With
                                [client] recycle_env_prefix set, each flag defaults to <prefix>KIND / STARTED / FLAG_AT / RESULT /
                                SKIPPED from the environment, so the hook line needs none; unset, only the flags count.
                                Prints one line; exit 0 whatever happened.
  client.py recycle-wanted      the fleet tool's watchdog: prints "<count> <id>[@<epoch>][~<repo>:pr<N>]…", the open items not on
                                hold that a recycle of this machine would serve now. @<epoch> is the whole second the recycle was
                                asked for; ~<repo>:pr<N> is the pull request anchored to the item (its latest), which the fleet
                                tool waits to see live before it recycles; either is left out when the item has none. Prints
                                nothing when the server cannot be asked. Exit 0 whatever happened.
  client.py puller-lag          the fleet tool's watchdog: one line "<hostname> <reported> <current>" per box
                                whose puller reports a VERSION behind puller.py's; nothing when every box is current or the
                                server cannot be asked. Reads only. Exit 0 whatever happened.
  client.py background-wanted   the fleet tool's timer: one line "<project key> <name prefix> <front agent>" per project whose
                                messages have no background agent to go to and that could use one (the agent is called
                                <name prefix>-<role>); nothing when none, when [background_agent] enabled is off or when the
                                server cannot be asked. Reads only. Exit 0 whatever happened. The timer lists the agent with `post project-agent --back`,
                                a call trusted by the sender's registered key (see there).
  client.py project-activity [--json]
                                for a script that decides whether a project is quiet: per project, when it last heard from outside and when
                                its owner last gave input. Plain output is one line per project, "<project key> <anchor> <owner>", each a
                                whole epoch second or - for none; --json prints {"projects": {"<project key>": {"anchor": <epoch|null>,
                                "owner": <epoch|null>}}}. anchor = the newest anchor notice from outside (an event on a watched thing; not
                                a board notice, a message, a routine event on the fleet's own repository, a log-only anchor or the hub's
                                own warning). owner = the newest of his board actions (an answer, decision, Done, note or comment on an
                                item, on the board or on its GitHub issue; not a step the server settled on a mail) and his front-chat
                                messages (the time he last typed in a front agent's pane; not a notice, a relayed message or a background
                                agent's pane). A sub-page counts for its project. Only projects with either time are listed; a project
                                not listed has had neither. Reads only. Exit 0 and the answer (nothing printed when no project has
                                either) · 1 and the reason on stderr when the server cannot be asked or refuses, so a script never reads
                                a failure as "no activity".
  client.py recycle-due --item <id> | --pr <PR url>
                                for a script: mark a recycle of this machine's panes as due on an existing open item, as a
                                session would with update(recycle=true): the item by id, or the open items whose anchors include
                                that pull request (release.sh does this after a deploy whose session pick is a recycle). It never files an item:
                                when none covers the change, run [fleet] recycle_when_idle "<reason>" if one is set. Running it again changes
                                nothing. One line per item. Exit 0 marked (or already) · 1 refused or not reached.
  client.py released --pr <PR url> --sha <merge commit> [--checked <commit>] [--dry-run]
                                for release.sh, once main's full run passed on a released merge and it recorded it as last-good: the
                                server settles the open items built for that pull request. Refused, with nothing written, when the PR is not
                                merged, --sha is missing or holds no merge of it, or the merge is not in the last-good commit and the
                                checkout's HEAD (a main run still going, a rollback). A PR of another repository counts only when the
                                server's [released.repos] lists it (else refused, naming the ones it lists): its merge must then be an
                                ancestor of that repository's checkout HEAD (it has no last-good; the server reads the checkout the entry
                                names, over ssh when it is on another machine). Only a release step counts: one that says it releases
                                the PR ("release PR #N", "release #N", or "release" before the PR's URL; never "not release", "don't release"
                                or "pre-release"), on an item anchored to the PR or naming its URL. A step is a pure release only when
                                nothing follows the release phrase or only a short parenthetical naming nothing to do ("(in its turn)",
                                "(after #7)"); anything else after it ("and verify the pages", ", restart x", " - check prod", "(needs an
                                ok)") is a follow-up: nothing ticked, nothing closed, the mover told once. A step that only mentions the PR
                                (investigate, review, verify, another repository's PR) is never ticked and never closes the item. An item whose
                                only open steps are that release is completed, outcome done, by the server, with no session turn; an item
                                with any other open step gets the release step ticked done and its mover one real notice ("PR #N is live; its
                                step is ticked; the item's other open steps remain"; none when every other open step is a release of another
                                PR), stamped on the item so a rerun never sends a second. Parked items, whose needs name a decision
                                or a session other than the mover, or completed are left alone, each with why. --dry-run prints what it
                                would do and writes nothing. One line per item. Exit 0 · 1 refused or not reached. The items are looked for on
                                this server's board and on every other board of [board_create] boards_dir on this machine (each asked with its
                                own client config, puller/stackshot.toml of its folder when it has one, a folder that holds only that file
                                too); a line of another board's item reads "stackshot: [<board>] …", a board that cannot be asked is one
                                "skipped" line and never changes the exit, and the "no open item" line names the boards looked on and
                                those not asked. A second board's server reads the last-good record named by its [released] last_good.
                                --checked <commit>: for release.sh after its live check ended "live_check: PASS" at that commit, or, for a PR
                                of a [released.repos] repository, after its deploy left that checkout at <commit> (read there). The same
                                refusals hold (and the PR's merge must be an ancestor of <commit>), nothing is settled and nobody is
                                told: the server writes one timeline line "PR #N live HH:MM (live check passed at <commit>)", or "(deployed
                                at <commit>)" for another repository, and a History line on each open item the PR is tied to, waiting or
                                not, once. One line per item.
                                The other boards are asked with the same --checked, as above. Exit 0 · 1 refused or not reached.
  client.py sweep-released [--dry-run]
                                once, by hand: the same rule for every pull request whose merge is in the last-good commit and in the
                                checkout's HEAD. --dry-run lists what it would close, tick and tell, and writes nothing.
                                Exit 0 · 1 refused or not reached.
  client.py vm-github-tokens [--out <path>]
                                on a VM the server's [vm_github] names, as the user that holds its delivery key: fetch its GitHub tokens with that key into one file (mode 0600, replaced whole; default
                                <secrets>/github-tokens.json). A token lives one hour. On a failure the file is left as it was. Exit 0 written · 1 refused or not reached.
  client.py event --kind recycle|fleet_op [--machine M] [--verb V] [--sessions N] [--result R] [--text "<what happened>"]
                                a fleet script reports an event an item may wait on (an event wait: update(wait_kind="event",
                                wait_event="fleet_op many", until=<backstop day>)). The server turns every open item whose event wait this
                                one ends to its post-wake mover with what happened, and prints the items it woke. fleet_op needs --verb (the
                                op: lane, provision, update, recycle …) and reports --sessions (how many sessions the op covered; "fleet_op
                                many" waits for an op over more than one); --machine is the token's when left off. The
                                fleet tool posts one fleet_op report at the end of every op. job_run is not reported: wait on
                                "job_ok <name>" to come back when a failing job's next run succeeds (client.py job-ok ends it). A
                                recycle (client.py recycled) and a PR's release (client.py released) are reported by their own hooks.
                                Exit 0 reported · 1 refused or not reached.
  client.py job-failed <unit> <host> <ISO-Z time of the failing run> <project>
  client.py job-ok <unit> <host> <ISO-Z time>
                                for a scheduled job's failure hook and its success hook (no --sender: the label is `job alert`). job-failed files ONE board item
                                per (unit, host) for the project's builder (<project> = a project page key, a `scope/project` label, or a single `-` when the unit has none; a `-` or
                                a project this server has no page for is filed under the builder of the general project [job_alert] fallback_project names, and the item says so; none set is refused), or, when that item is open, adds the
                                run's time to it and counts it; prints the item's id, exit 0. job-ok closes the open item of (unit, host) with the run's time as the reason (with any other step open, only the server's own step is marked done and the item stays open), and turns every item that waits on `job_ok <unit>` (the unit with or without .service);
                                with none open (or the success older than the item's latest failed run) it prints nothing and exits 0, and sending it twice closes once. With none open on this machine's own board
                                it asks each other board kept here; when none closes anything and one was not reached or answered an error, it exits 1.
                                A unit `sala-question.<session>.<epoch>` or `sala-promise.…` asks to answer that session: its item opens at once.
                                Exit 1 and the reason on stderr when refused, not reached or misused (usage): a caller that must not fail on it ignores the status,
                                and re-sends a job-ok that did not arrive.
  client.py sweep-step-proof [--dry-run]
                                once, by hand (the server also does it every couple of minutes): every open step that names the event which
                                finishes it (`release PR #N`, `merge PR #N`, or a step_proof on the item) whose event has happened (the pull
                                request is merged, or merged and live with main's tests passed) is ticked by the server, its mover told what
                                the next step is, the item closed when no step is left; a step with a follow-up, or a condition, is not
                                ticked and its mover is told once. --dry-run lists what it would do and writes nothing. One line per item.
                                Exit 0 · 1 refused or not reached.
  client.py backfill-contact [--apply]
                                once, by hand: every open item without a live contact (the front agent the owner talks to about it) gets one, the
                                creator when that was a front agent, else the project's -main agent; an item whose contact is no front agent any
                                more falls to the -main agent too. Without --apply it is a dry run: it lists what it would set and the counts by
                                rule, and writes nothing. Exit 0 · 1 refused or not reached. (tools/backfill_contact.py is the dry run on a copy.)
  client.py decision-canvas [--apply]
                                once, by hand: every open decision whose ask links a canvas of its board gets the canvas field set and the link
                                taken out of the ask (the Decide part stays); an ask that is no ask without the link, or a canvas that is not on
                                the board, is listed as manual and left. Without --apply it is a dry run: before and after of each ask, nothing
                                written. Exit 0 · 1 refused or not reached.
  client.py repoint <from> <to> [--apply]
                                before a session is retired: hand what open items hold under its name to another listed session: mover, then, needs, observers, the open next lines that name it,
                                contact, and tell_him when <to> is a front agent. It also lists the settings and project marks that name <from>, which it does not edit. A new holder that is not a
                                front agent gets one notice. Without --apply it is a dry run: it writes nothing. Exit 0 · 1 refused, not reached or misused.
  client.py setup-result --ok | --failed --step "<step name>" [--reason "<short text>"]
                                for a machine's provisioning script: report how its setup run ended. The server keeps the latest
                                result for this machine (the token's); a failed run shows on the machine's column of the board's
                                Machines panel, with the step named. Prints one line. Exit 0 recorded · 1 refused or not reached.
  client.py post inbox-hold <key> [<key> ...] [--kind msg|hub] [--minutes N] [--board <name> | all]
  client.py post inbox-release <key> [<key> ...] [--kind msg|hub] [--board <name> | all]
                                hold a session's inbox so a line is not handed out while its pane is relaunched, and lift it: the keys are the session's transcript id
                                and its name; without --kind both sources (msg and hub) are named, as the file hold does. The server keeps these holds in a file of their
                                own and honors them together with the ones a tool on its box writes into held-<source>.txt. A hold lasts --minutes (above 0, at most 1440; 0 is refused; without it [client] inbox_hold_minutes,
                                10), and holding again refreshes it; one never released is taken out within a minute after its time is up. At most 500 keys are held at a time. A release lifts only holds made by this call: a key that is held in
                                another tool's file stays held and is named in `held_elsewhere`. Prints the server's JSON ({held, expires} or
                                {released, held_elsewhere?}). Exit 0 · 1 refused or not reached.
                                `--board all`: the call goes to every board this machine keeps; prints {"ok", "boards": {name: {status, result | error}}}; exit 1 when any board refused or was not reached (keep the ledger row).
  client.py get item-record <id> [--board <name>]
                                one item's stored record exactly as the board's file holds it, open or closed, nothing derived, with the anchors that name it: {"id": the store's id, "shown": "<board name>#N", "record":
                                {subject, status, metadata: {steps, phase, mover, wait fields …}, …}, "anchors": [{url, items, added, by, page, pages}], "pr_ref"?: "bx-<8 characters>"}. `pr_ref` is there only for an open item and only when the server has its key: the name a public pull request puts on a line of its own in its body (or ends its head branch with) so the server anchors the pull request to the item; closed item or no key: the key is left out. 400 a bad id, 404 an id that names no item, 503 a file that does not read. Reads only.
  client.py get open-records <session>
                                the stored records of the open items a session moves, takes after an answer or is named on (the items of `get items`, each as `get item-record` gives it, but without `pr_ref`), in one call:
                                {"session", "total": how many open items it has, "truncated": true when the answer left some out (at most 300 records and about 4 MB), "unreadable": [ids of items whose file does not read], "items": [{id, shown, record, anchors}]}.
                                A closed item is not in it. 400 a bad key, 503 an anchors file that does not read. Reads only.
                                With `--board all`: one call for every board of this machine -> {"session", "own": this machine's board, "boards": {name: the answer above}}. The boards are asked side by side. A board that
                                cannot be called or does not answer is not in "boards": the answer also has "unreachable": [names] and "note", and the exit is 1. What that board holds is unknown, never nothing: an item
                                found on a board that answered is held, but "no item" cannot be said. No board answered: the [status] text naming each, exit 1.
  client.py get consents <member>
                                the items whose consent is state A for that member, which the member's personal board watches and tells a verdict (post consent-verdict): {"consents": [{item, anchor, condition, member, source}]},
                                no text of the source. [] while `[consent] enforce_from` is unset, on a personal board and for a member with no `personal_board`. 400 no member. Reads only.
  client.py get autonomy [<person>]
                                the autonomy levels of one member, the board's owner when none is named: {"person", "levels": {<kind of action>: auto | when-told | ask-first | hand-on}}, every kind listed; an unknown person, a missing entry
                                and a file that does not read give hand-on. Wants this board's own machine token (a member's who does not run the instance, or a caller's pass, is refused). Reads only.
  client.py get anchors-record  the anchors map as the board's file holds it: {"anchors": {<project key>: [{url, items, added, by}]}, "truncated": true when a very large map was cut}; {} without a file, 503 when it does not read. Reads only.
  client.py get projects-record the project record alone, the value `get state-files` carries as `projects` (projects.json as the server publishes it, one JSON object), without that read's other files. 503 when it is not there or does not read. Reads only.
  client.py get project-fields <id | page key | slug>
                                what `stackshot projects fields` prints for one project, as the server box answers it; the command calls this read (with all=1 for `--all`) on a
                                box whose server is elsewhere. 404 no such project, 503 a registry or record that does not read. Reads only.
  client.py get agent-listed <name>
                                {"code", "line"}: what `pages.py agent-listed <name>` answers on the server box (0 listed or nothing to check, 3 not listed, 2 cannot tell); that command
                                calls this read on a box that does not read its own copy. 400 no name. Reads only.
  client.py get roster          the board's roster of agents, roster.json as the server publishes it: {"schema": 1, "generated": <UTC>, "board": <this board's name>, "agents": {name: {board, kind, front, aliases, projects: [{project, id, front, roles}]}}, "projects": {key or id: {board, id}}, "drift": [{kind, agent, board, detail}]}.
                                `projects` lists every non-retired page key, sub-pages included, each with the one board that holds its top-level project: look a key up exactly.
                                503 when it is not there or does not read. Reads only.
  client.py get inbox-holds [<key>] [--board <name> | all]
                                what is held: {"holds": [{kind, key, origin (api | file | resume: which file holds it), since, expires}], "now"}, since and expires (epoch, null for none) only for a hold
                                made by post inbox-hold. With a key, that key's rows. Reads only.
                                `--board all`: every board is asked; the rows of all, each with its `board`, and `unreachable` + `note` when a board gave no answer (never read as nothing held); no board answered: the failure of a single read.
  client.py get inbox-waiting <name>[,<transcript id>] [--board <name> | all]
                                does a line wait in the server's inbox for that session (a line whose address, transcript id, name or permanent id is one of the keys),
                                held or not: {"keys", "hub": n, "msg": n, "waiting": bool, "held": {"hub", "msg"}}. Reads only.
                                `--board all`: every board is asked; waiting is true when any board that answered says so, hub and msg add up, `boards` has each answer, and `unreachable` + `note` name a board that gave no answer
                                (never read as nothing waiting); no board answered: the failure of a single read ([status] text, exit 1), so a caller fails safe.
  client.py register            a session's SessionStart hook: tell the server this session exists (the hook's JSON on stdin
                                names it; its name, Remote Control link and version come from the CLI's own registry)
  client.py seen                its Stop hook: a sign of life (the hook's JSON on stdin)
  client.py drain               its UserPromptSubmit hook on a machine with no puller: print what waits in the server's inbox
                                for this session, so it reaches the session with the prompt, and confirm it
                                `drain` drains this machine's own board as ever, and each other board it keeps only when `get inbox-waiting` says a line waits there for the session (so the session is never registered on a board it was not on); it prints what each holds and confirms it to that board. A board that does not answer is named in a line, never read as nothing waiting. All its calls share 8 seconds.
                                The three hook verbs never fail a hook: they answer within a few seconds and exit 0 whatever
                                happened, printing only what the session should read.

Which board: every get, post and message (and the other calls of a server, hook verbs and the commands of this machine's own secrets excepted: they take no flag) goes to one board. `--board <name>` names it, the same on every
call, anywhere on the line: this machine's own board by its name (`<own>`; `main` also reads) or another board kept in `[board_create] boards_dir` (`<other>`), which is called at its own address with its own machine token
(its `puller/stackshot.toml`: [client] url, [paths] secrets, <secrets>/client.token; $STACKSHOT_URL and $STACKSHOT_CLIENT_PASS are this board's and never go to another; $STACKSHOT_CLIENT_PASS_<BOARD> (the name upper-cased, each character that is not a letter or digit turned into `_`, so `my-board` is `STACKSHOT_CLIENT_PASS_MY_BOARD`) is that board's own pass and goes only to it, in place of its token, when set). Without the flag, an item id names the board: `get item-record` and
`get answer` take `<own>#N`, `<other>#N`, `<other>#sN`, `sN` (the board that has such an item: each board is asked, and exactly one may have it, else name it with --board) or a bare `N` (this machine's own board, as ever),
and send the board `board#N`, the form every board reads. A name that is no board of this machine is refused with the list of boards. A 400 or 404 says which board the call went to and the flag to use when the item may be on another.
`client.py get item-record <other>#795`, `client.py get item-record 795 --board <other>`, `client.py message <to> <text> --sender <label> --board <other>`.
`--board all` (the inbox calls get inbox-waiting, get inbox-holds, get holds, post inbox-hold, post inbox-release, and post agent-state) asks every board this machine keeps, own board included; no board may be named `all`. A board that gives no answer is never read as "nothing there". The `held` post (the notices held for a busy session) is asked of every board by the UserPromptSubmit hook, and each board's lines are confirmed to the board they came from; the `ack` post goes to the board its line came from (`drain` and a board's puller).
A post that names its project (`--project` of `post question`, `item-open` and `item-sync`; the project word of `job-failed`; the first word of `post project-agent*`) and no board goes to the board that holds the project, and so does a read keyed by a project (`get project`, `get agent-name`, `get project-fields`, and the
`projects fields` command of a box whose server is elsewhere), so what such a post wrote is read back where it was written. That board is as this board's roster
(`get roster`) says, when that is another board of this machine: `--board` still wins. A roster that is not reached, does not list the project or names a board this machine does not have leaves the call on this machine's own board, as ever, with one
`roster fallback: client <project>` line on stderr (at most once an hour); a machine with no other board reads no roster. That roster is read with this machine's token even when $STACKSHOT_CLIENT_PASS is set (a pass is not opened to reads). A project on a board whose token is not on this machine is refused as `--board <name>` would be.
The server's address: $STACKSHOT_URL, else <secrets>/client.url (one line), else [client] url in stackshot.toml (this machine's own board; another board's is in its own client config, above).
Who the call is from: this machine's token (<secrets>/client.token), unless $STACKSHOT_CLIENT_PASS holds a value: then that value goes as the
Bearer of every call to this machine's own board instead, and the token file is not read. A call to another board sends that board's pass, $STACKSHOT_CLIENT_PASS_<BOARD>, when it holds a value, else that board's token; $STACKSHOT_CLIENT_PASS never goes there. A caller with a key of its own (docs/client-contract.md, *A caller's
own key*) trades a signed claim at POST /keys/pass for a pass (ssp_...) and sets the variable for the New session form's calls (post project-agent,
project-agent-rename, project-agent-retire, project-agent-move) only. The client sends the value as it is; the server decides what a pass opens, and refuses what it does not.
An unset or empty variable changes nothing. The value is never printed, logged or written to a file, and no error text of this client repeats it.
The machine's fetcher is puller.py, next to this file."""
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]
import concurrent.futures, datetime, getpass, glob, hashlib, json, os, re, secrets, shlex, socket, stat, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

from stackshot.core import config as _cfg
from stackshot.core import local_socket as _local
from stackshot.core import machine_names as _mn
from stackshot.core import members as _members
from stackshot.core import retired_inputs as _retired
from stackshot.core import xlock as _xlock

SECRETS = str(_cfg.secrets())
CLIENTS = os.path.join(SECRETS, "clients.json")
TOKENS = os.path.join(SECRETS, "client-tokens")
TOKEN = os.path.join(SECRETS, "client.token")
TOKEN_BYTES = 32                                                                       # the random bytes of a token `mint` makes
TOKEN_SHAPE = re.compile(rf"[A-Za-z0-9_-]{{{len(secrets.token_urlsafe(TOKEN_BYTES))}}}")      # and its exact shape as text
URLF = os.path.join(SECRETS, "client.url")
READS = ("registry", "rules", "brief", "page-ts", "items", "involved", "item-facts", "asks-named", "item-record", "open-records", "consents", "anchors-record", "projects-record", "project-fields", "agent-listed", "roster", "holds", "whoami", "owners", "config", "recycle-wanted", "puller-lag", "background-wanted", "project-activity", "roles", "state-files", "project", "projects", "agent-name", "answer", "notice", "for-you", "your-move", "test-items", "inbox-holds", "inbox-waiting", "search", "jobs", "outside-agents", "decision-time",
         "keys-list", "events", "message-log", "routing-log", "delivery", "brains", "boards", "item-ids", "panel-status", "item-lock", "autonomy")


def _write_private(path: str, text: str) -> None:
    """`text` in `path`, mode 0600: through a temporary file made new for this write, so one left behind with a looser mode is never written into."""
    import tempfile
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


class Unreadable(ValueError):
    """The token record is there and cannot be read, so nothing writes over it."""


RECORD_LOCK = _xlock.XLock("token-record")    # every writer of the token record holds it from its read to its write, so none puts back what another just took out


def _clients() -> dict:
    """The token record; empty only when there is none."""
    try:
        with open(CLIENTS, encoding="utf-8") as f: d = json.load(f)
        if not isinstance(d, dict): raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        if isinstance(e, FileNotFoundError) and not os.path.islink(CLIENTS): return {}
        raise Unreadable(f"the token record {CLIENTS} cannot be read ({type(e).__name__}): it was left as it is. Fix or restore it, then run this again.") from None
    return d


class FormerName(ValueError):
    """A first mint of a name the names table lists as another name of a renamed machine."""


def _mintable(machine: str, member: str, operations: bool, jobs_only: bool) -> None:
    """ValueError for a mint that no token on file could make right."""
    if not machine or machine.startswith("-") or not all(c.isalnum() or c in "-_." for c in machine):
        raise ValueError("machine = its fleet name (letters, digits, - _ . ; it does not start with `-`)")
    if operations and not member: raise ValueError("--operations goes with --member")
    d = _clients()
    if not jobs_only and (d.get(machine) or {}).get("jobs_only"):
        raise ValueError(f"{machine} has a jobs-only token: re-mint it with --rotate --jobs-only, or revoke it first")
    if jobs_only and machine in d and not d[machine].get("jobs_only"):   # it would end that machine's sign-in
        raise ValueError(f"{machine} already holds an ordinary token: revoke it first, or pick another name (as {machine}-jobs)")
    if jobs_only and machine == socket.gethostname():   # it would replace this box's own client.token
        raise ValueError("--jobs-only takes a name of its own, not this box's hostname")
    if machine not in d and machine != socket.gethostname():   # a name that has a token is re-minted as before; this box's own token goes by its hostname
        now = _mn.current_name(machine)
        if now.lower() != machine.lower():
            raise FormerName(f"{machine} is another name of the machine {now} in the names table (paths.fleet_names): mint its token as {now}")


def mint(machine: str, member: str = "", operations: bool = False, jobs_only: bool = False) -> str:
    """A fresh token for `machine` (replacing any earlier one, and its member and operations mark; a jobs-only name stays jobs-only or is refused). → the path of the file that holds it.
    The two commands reach it through `command_mint`, which refuses a replace nobody asked for."""
    machine = machine.strip()
    with RECORD_LOCK:
        _mintable(machine, member, operations, jobs_only)
        d = _clients()
        tok = secrets.token_urlsafe(TOKEN_BYTES)
        d[machine] = {"sha256": hashlib.sha256(tok.encode()).hexdigest(), "created": datetime.datetime.now(_cfg.tz()).isoformat(timespec="seconds"),
                      **({"member": member} if member else {}), **({"operations": True} if operations else {}), **({"jobs_only": True} if jobs_only else {})}
        _write_private(CLIENTS, json.dumps(d, indent=1) + "\n")
        path = os.path.join(TOKENS, machine + ".token"); _write_private(path, tok + "\n")
        if machine == socket.gethostname():                 # the server box is its own first client
            _write_private(TOKEN, tok + "\n")
            _write_private(URLF, f"http://{_cfg.get('server', 'host') or '127.0.0.1'}:{_cfg.get('server', 'port') or 8020}\n")
        return path


class HasToken(ValueError):
    """A mint of a name that has a token, without --rotate."""


def _log_command_mint(name: str, reason: str = "", rotated: bool = False) -> None:
    """The access log line of a command-line mint, in the client API's events (service/outside_reads.py): a refusal when `reason` is given, else a mint. The name only, never a token."""
    from stackshot.core import access_log, behind_door_settings      # at the call: this module runs on boxes with no server
    board = behind_door_settings.settings().board
    if reason:
        access_log.event("client_access_refused", "refused", actor="cli", board=board, reason=reason, tool="client-mint", detail={"name": name})
    else:
        access_log.event("client_token_minted", actor="cli", board=board, detail={"name": name, "rotated": rotated})


def command_mint(name: str, rotate: bool, member: str = "", operations: bool = False, jobs_only: bool = False, named: str = "", keep_marks: bool = False) -> tuple[str, bool]:
    """`mint` behind the refusals of `client.py mint` and `stackshot client mint`. → (the token file's path, whether it replaced one). `named` is the STACKSHOT_CONFIG prefix of a command it prints.
    `keep_marks` takes `member` and `operations` from the record the new one replaces, read under the lock: a caller that read them itself could put back what a revoke just took."""
    name = name.strip()
    try:
        with RECORD_LOCK:      # "has it a token" still holds when the mint writes
            if keep_marks:
                entry = _clients().get(name, {})
                member, operations = entry.get("member", ""), bool(entry.get("operations"))
            had = _may_mint(name, rotate, member, operations, jobs_only, named)
            path = mint(name, member, operations, jobs_only)
    except ValueError as e:
        _log_command_mint(name, "name_taken" if isinstance(e, HasToken) else "former_name" if isinstance(e, FormerName) else "refused")
        raise
    _log_command_mint(name, rotated=had)
    return path, had


def _may_mint(name: str, rotate: bool, member: str, operations: bool, jobs_only: bool, named: str) -> bool:
    """Raises `command_mint`'s refusal; → whether the name has a token."""
    _mintable(name, member, operations, jobs_only)
    path = os.path.join(TOKENS, name + ".token")
    entry = _clients().get(name, {})
    had = name in _clients() or os.path.isfile(path)
    if had and not rotate:
        raise HasToken(f"{name} already has a token ({path}); minting again would make the copy on that machine stop working. Rerun with --rotate to replace it.")
    whose, marked = entry.get("member", ""), bool(entry.get("operations"))
    kind = " --jobs-only" if entry.get("jobs_only") else ""    # without it the printed command is refused in turn
    if whose and not member:    # a new token keeps no member unless it is named
        raise ValueError(f"{name}'s token records the member {whose}: run it again with --rotate --member {shlex.quote(whose)}" + (" --operations" if marked else "") + kind)
    if marked and not operations:    # nor the operations mark unless it is asked for
        raise ValueError(f"{name}'s token has the operations mark: run it again with --rotate --member {shlex.quote(member)} --operations{kind} (to drop the mark, `{named}stackshot client revoke {shlex.quote(name)}` first)")
    return had


def setup_mint(name: str, rotate: str, named: str, member: str, operations: str) -> None:
    """`stackshot client mint` (cli.py cmd_client_mint runs this in a process of its own, so every argument is text; "1" is yes): `command_mint`. Prints one JSON line: {"refused": <why>} for a
    name that has a token and no rotate, else {"path", "rotated"}."""
    name = name.strip()
    try: jobs_only = _clients().get(name, {}).get("jobs_only")
    except Unreadable: jobs_only = False    # `command_mint` below refuses it, and logs that
    if jobs_only:    # that command takes no --jobs-only: name the one that does
        _log_command_mint(name, "refused")
        sys.exit(f"{name} has a jobs-only token, which `stackshot client mint` does not re-mint: run `{named}python3 {shlex.quote(__file__)} mint {name} --rotate --jobs-only` "
                 f"(give --member and --operations again, a re-mint keeps neither), or `{named}stackshot client revoke {name}` first")
    try: path, had = command_mint(name, rotate == "1", member, operations == "1", named=named)
    except HasToken as e: print(json.dumps({"refused": str(e)}))
    except ValueError as e: print(e, file=sys.stderr); sys.exit(1)
    else: print(json.dumps({"path": path, "rotated": had}))


WRITE_USAGE = {"mint": "usage: client.py mint <machine> [--rotate] [--keep-marks | --member <member> [--operations]] [--jobs-only]",
               "revoke": "usage: client.py revoke <machine>", "forget": "usage: client.py forget <machine>"}


def forget(machine: str) -> bool:
    """Delete the machine's record from the server's client state (clients.py `forget`). → True when there was one."""
    from stackshot.fleet import clients as _state
    return _state.forget(machine)


def revoke(machine: str) -> bool:
    """Forget the machine's token and its client-state record (a revoked box leaves no record, so it cannot be named stale later). → True when there was a token."""
    _clients()      # first: a record that cannot be read refuses before anything is forgotten
    forget(machine)
    with RECORD_LOCK:
        d = _clients()      # again: `forget` waits on the client-state lock, and a revoke or mint may land meanwhile
        if machine not in d: return False
        del d[machine]; _write_private(CLIENTS, json.dumps(d, indent=1) + "\n")
        try: os.remove(os.path.join(TOKENS, machine + ".token"))
        except FileNotFoundError: pass
        return True


def command_revoke(machine: str) -> bool:
    """`revoke` for a command line (`client.py revoke`, vm/keys.py), with its access log line when there was a token. The name only, never a token."""
    had = revoke(machine)
    if had:
        from stackshot.core import access_log, behind_door_settings      # at the call, as in `_log_command_mint`
        access_log.event("client_token_revoked", actor="cli", board=behind_door_settings.settings().board, detail={"machine": machine})
    return had


def server_url() -> str:
    if _CALL.get("url"): return str(_CALL["url"])       # another board of this machine: its own address, never $STACKSHOT_URL (that is this board's)
    return _own_url()


def _own_url() -> str:
    """The configured address of this machine's own board."""
    u = os.environ.get("STACKSHOT_URL", "").strip()
    if not u:
        try: u = open(URLF, encoding="utf-8").read().strip()
        except Exception: u = ""
    return (u or str(_cfg.get("client", "url") or "")).rstrip("/")


PASS_ENV = "STACKSHOT_CLIENT_PASS"


def _pass(board: str = "") -> str:
    """The caller's pass from $STACKSHOT_CLIENT_PASS ("" when unset, empty or blanks): sent as the Bearer in place of the machine token. Held only in this process; never printed or written.
    `board`: another board's name: its pass from $STACKSHOT_CLIENT_PASS_<BOARD> (the name upper-cased, each character that is not a letter or digit turned into `_`) instead; the own pass is never read for it."""
    return os.environ.get(PASS_ENV + "_" + re.sub(r"[^A-Z0-9]", "_", board.upper()) if board else PASS_ENV, "").strip()


BOARD_FLAG = "--board"
_CALL: dict = {}     # the board of this process's one command, set by main(): {"cli": True, "board": its name, "url", "token_file"}; url and token_file only for a board that is not this machine's own (empty = this machine's own address and token, as every caller always had)


def _auth(machine: bool = False) -> tuple[str, str, str]:
    """(the pass, the Bearer, why there is none): this machine's own board sends $STACKSHOT_CLIENT_PASS when it is set, else this machine's token; another board of this machine sends $STACKSHOT_CLIENT_PASS_<BOARD> (that board's own pass) when it is set, else that board's token, and never $STACKSHOT_CLIENT_PASS (the pass is this board's).
    `machine`: ignore the pass, for a read the pass is not opened to."""
    if _CALL.get("token_file"):
        pas = "" if machine else _pass(str(_CALL.get("board") or "_"))
        if pas: return pas, pas, ""
        try: return "", open(_CALL["token_file"], encoding="utf-8").read().strip(), ""
        except Exception: return "", "", f"no token for the board {_CALL.get('board')} ({_CALL['token_file']}): that board's client token is not on this machine"
    pas = "" if machine else _pass()
    if pas: return pas, pas, ""
    try: return "", open(TOKEN, encoding="utf-8").read().strip(), ""
    except Exception: return "", "", f"no token on this machine ({TOKEN}): mint one on the server box and provision it"


def _boards() -> tuple[str, list[str], dict]:
    """(this machine's own board's name, its other names, {name: Board} of the other boards kept on this machine): the registry of core/boards.py (a folder of `[board_create] boards_dir` with a `puller/stackshot.toml`
    or a `stackshot.toml`) and core/board_names.py for the own board's name (`<own>`; `main` when it has none). The own board is never in the second map."""
    from stackshot.core import board_names as _bn
    from stackshot.core import boards as _bs
    main = _bn.id_prefix()
    if main == "board":          # a client box's config may not hold the board's name: the last part of [instance] board_url is it (https://<host>/<name>), else `main`
        seg = urllib.parse.urlsplit(str(_cfg.get("instance", "board_url") or "")).path.strip("/").rsplit("/", 1)[-1].lower()
        main = seg if seg and _bn.valid(seg) is None else _bs.MAIN
    alias = [n for n in (*_bn.id_names(), *_bn.OWNER_NAMES, _bs.MAIN) if n not in ("board", main)]
    found, _skipped = _bs.readable_in(_bs.boards_dir(), client_only=True)
    return main, alias, {b.name: b for b in found if b.name != main and b.name not in alias}


def is_own_board(name: str) -> bool:
    """Whether `name` (lower-case) is this machine's own board, by its name or another of its names."""
    main, alias, _others = _boards()
    return name == main or name in alias


def own_board_name() -> str:
    """The name of this machine's own board; "" when neither its config nor its address gives one."""
    from stackshot.core import boards as _bs
    main = _boards()[0]
    return "" if main == _bs.MAIN else main


def get_of(name: str, what: str, key: str, timeout: float) -> tuple[int, str]:
    """`get` from another board kept on this machine, with that board's address and token → (HTTP status, body); 404 when this machine cannot call a board of that name. The calls that follow go where they went before."""
    other = _boards()[2].get(name)
    if other is None: return 404, f"no board named {name} on this machine"
    was = dict(_CALL)
    try:
        why = _activate(name, other)
        return (404, why) if why else get(what, key, timeout=timeout)
    finally:
        _CALL.clear(); _CALL.update(was)


ALL_BOARDS = "all"      # `--board all`: every board this machine keeps (the own board and each of `[board_create] boards_dir`), for the calls of ALL_BOARD_CALLS
ALL_BOARD_CALLS = (("get", "inbox-waiting"), ("get", "inbox-holds"), ("get", "holds"), ("get", "open-records"), ("post", "inbox-hold"), ("post", "inbox-release"), ("post", "agent-state"))     # the calls that take it (tests/all_boards_paths_scenario.py lists every inbox call and why it is or is not here)


def _every_board() -> list[tuple[str, object]]:
    """[(name, Board or None for this machine's own)]: the own board first, then every other board of core/boards.py's listing (client_only) by name."""
    main, _alias, others = _boards()
    return [(main, None), *sorted(others.items())]


def _on_each_board(call, deadline: float = 0.0) -> list[tuple[str, int, object]]:
    """`call()` (a function that makes one get or post and returns (status, answer)) on each board in turn, with that board's address and token → [(board, status, answer)]. A board that cannot be called from here
    (no token or address) or that raises is (board, 0, why): no answer. The process's board is put back after. `deadline` (a time.monotonic() value, 0 = none): a board reached after it is not called (no answer)."""
    was = dict(_CALL); out: list[tuple[str, int, object]] = []
    try:
        for name, b in _every_board():
            if deadline and time.monotonic() > deadline: out.append((name, 0, "not asked: out of time")); continue
            why = _activate(name, b)
            if why: out.append((name, 0, why)); continue
            try: status, d = call()
            except Exception as e: status, d = 0, f"{type(e).__name__}: {str(e)[:120]}"
            out.append((name, int(status), d))
    finally: _CALL.clear(); _CALL.update(was)
    return out


def _fail_text(d: object) -> str:
    return str(d.get("error") if isinstance(d, dict) and d.get("error") else d)[:300]


def _read_each_board(what: str, key: str, timeout: float = 10.0) -> list[tuple[str, int, object]]:
    """One read on every board, the requests side by side so a slow board costs its own wait only → [(board, status, body)], the own board first."""
    ready = _on_each_board(lambda: (200, _get_ready(what, key, timeout)))
    with concurrent.futures.ThreadPoolExecutor(len(ready) or 1) as ex:
        return list(ex.map(lambda r: (r[0], *r[2]()) if r[1] == 200 else r, ready))


def _ask_all(what: str, key: str, timeout: float = 10.0) -> tuple[list[tuple[str, dict]], list[tuple[str, str]], int, str]:
    """One read on every board → (the boards that answered 200 with a JSON object, [(board, why)] of those that did not, the status and text of the first board's failure or 0 and "", the first failure's text).
    A board that did not answer is never read as an empty answer."""
    got: list[tuple[str, dict]] = []; down: list[tuple[str, str]] = []; first = (0, "")
    for name, status, body in _read_each_board(what, key, timeout):
        try: doc = json.loads(body) if status == 200 and isinstance(body, str) else None
        except Exception: doc = None
        if isinstance(doc, dict): got.append((name, doc))
        else:
            down.append((name, f"[{status}] {str(body)[:200]}"))
            if not first[0] and not first[1]: first = (status, str(body))
    return got, down, first[0], first[1]


def _unreachable_note(down: list[tuple[str, str]]) -> dict:
    return {"unreachable": [n for n, _ in down], "note": "no answer from " + ", ".join(f"{n} ({why})" for n, why in down) + ": what waits or is held there is unknown, not nothing"} if down else {}


def inbox_waiting_all(key: str) -> int:
    """`get inbox-waiting <keys> --board all`: waiting is true when any board that answered says so; hub and msg add up; `held` is true per source when any board holds it; `boards` has each answer. A board with no answer is named in
    `unreachable` and `note`; when no board answered, the failure is the one the single-board read prints ([status] text on stdout, exit 1) so a caller fails safe."""
    got, down, status, text = _ask_all("inbox-waiting", key)
    if not got: print(f"[{status}] {text}"); return 1
    out = {"keys": got[0][1].get("keys", []), "hub": sum(int(d.get("hub") or 0) for _, d in got), "msg": sum(int(d.get("msg") or 0) for _, d in got),
           "waiting": any(bool(d.get("waiting")) for _, d in got),
           "held": {s: any(bool((d.get("held") or {}).get(s)) for _, d in got) for s in ("hub", "msg")},
           "boards": {n: d for n, d in got}, **_unreachable_note(down)}
    print(json.dumps(out, ensure_ascii=False)); return 0


def inbox_holds_all(key: str) -> int:
    """`get inbox-holds [<key>] --board all`: the holds of every board that answered, each row with a `board`; `unreachable` and `note` name a board with no answer; no board answered: the single-board failure (exit 1)."""
    got, down, status, text = _ask_all("inbox-holds", key)
    if not got: print(f"[{status}] {text}"); return 1
    rows = [{**r, "board": n} for n, d in got for r in (d.get("holds") or []) if isinstance(r, dict)]
    print(json.dumps({"holds": rows, "now": max((d.get("now") or 0) for _, d in got), **_unreachable_note(down)}, ensure_ascii=False)); return 0


def holds_all() -> int:
    """`get holds --board all`: the open parked items of every board, each board's report under a line naming it; a board with no answer is named in a line (never read as nothing parked). Exit 0 when any board answered; no board answered: the single-board failure ([status] text, exit 1)."""
    out: list[str] = []; down: list[tuple[str, str]] = []; first = (0, "")
    for name, status, body in _read_each_board("holds", ""):
        if status == 200 and isinstance(body, str): out.append(f"board {name}:\n{body.rstrip()}")
        else:
            down.append((name, f"[{status}] {str(body)[:200]}"))
            if not first[0] and not first[1]: first = (status, str(body))
    if not out: print(f"[{first[0]}] {first[1]}"); return 1
    if down: out.append("no answer from " + ", ".join(f"{n} ({why})" for n, why in down) + ": what is parked there is unknown, not nothing")
    print("\n".join(out)); return 0


def open_records_all(key: str) -> int:
    """`get open-records <session> --board all`: the read of every board -> {"session", "own": this machine's board, "boards": {board: that board's answer}}. A board that cannot be called, does not answer 200 or answers
    something else is not in `boards`: it is named in `unreachable` and `note`, and the exit is 1, so a caller that reads the exit status only never takes a part for the whole. No board answered: the failure text alone."""
    boards: dict[str, dict] = {}; down: list[tuple[str, int, str]] = []
    for name, status, body in _read_each_board("open-records", key):
        try: doc = json.loads(body) if status == 200 else None
        except Exception: doc = None
        if isinstance(doc, dict) and isinstance(doc.get("items"), list): boards[name] = doc
        else: down.append((name, status, str(body)[:200]))
    if not boards:
        print(f"[{down[0][1] if down else 0}] " + ("; ".join(f"board {n}: {why}" for n, _, why in down) or "no board to ask")); return 1
    print(json.dumps({"session": key, "own": _boards()[0], "boards": boards, **_unreachable_note([(n, f"[{st}] {why}") for n, st, why in down])}, ensure_ascii=False)); return 1 if down else 0


def _post_all(what: str, body: dict, verb: str, timeout: float) -> int:
    """`post <what> --board all`: the same post to every board → {"ok": bool, "boards": {board: {"status", "result" | "error"}}} on stdout. Exit 0 only when every board took it; 1 when any refused or was not reached (so a caller keeps its ledger row)."""
    boards: dict[str, dict] = {}
    for name, status, d in _on_each_board(lambda: post(what, body, timeout)):
        boards[name] = {"status": status, "result": d} if status == 200 and isinstance(d, dict) else {"status": status, "error": _fail_text(d)}
    ok = bool(boards) and all(v["status"] == 200 for v in boards.values())
    print(json.dumps({"ok": ok, "boards": boards}, ensure_ascii=False))
    if not ok: print(f"stackshot: {verb} on: {', '.join(n for n, v in boards.items() if v['status'] != 200)}", file=sys.stderr)
    return 0 if ok else 1


def _known_line() -> str:
    main, _alias, others = _boards()
    return f"known boards: {', '.join([main, *sorted(others)])}; the flag is {BOARD_FLAG} <name>"


def _wrong_board(status: int, call: dict | None = None) -> str:
    """What a 400 or 404 of the command line says more when this machine holds more than one board: which board the call went to, and the flag that sends it to another. "" for any other call (a library caller's) and any other status."""
    call = _CALL if call is None else call      # a request sent after _CALL moved to another board hands in the one it was made for
    if not call.get("cli") or status not in (400, 404): return ""
    try: main, _alias, others = _boards()
    except Exception: return ""
    if not others: return ""
    return f" [this call went to the board {call.get('board') or main}; if the item or name is on another board, add {BOARD_FLAG} <{'|'.join([main, *sorted(others)])}>]"


def _creds(b) -> tuple[dict, str]:
    """({url, token_file}, "") for the board `b` of core/boards.py as a client of it: its `client_config` (the board's `puller/stackshot.toml`) says [paths] secrets (the folder of its `client.token`, and of an optional `client.url`) and [client] url.
    ({}, what is missing) when it has none, naming the file or the key (never a token)."""
    cfgp = str(b.client_config or "")
    if not cfgp or not os.path.isfile(cfgp): return {}, f"no client config ({cfgp or 'none'}): a client of it reads <boards_dir>/{b.name}/puller/stackshot.toml, with [paths] secrets and [client] url"
    try: doc = _cfg.load(cfgp)
    except Exception as e: return {}, f"its client config {cfgp} does not read ({type(e).__name__})"
    sec = _cfg.get("paths", "secrets", cfg=doc)
    if not sec: return {}, f"its client config {cfgp} has no [paths] secrets (the folder of its client.token)"
    sec = os.path.expanduser(str(sec))
    tok = os.path.join(sec, "client.token")
    if not os.path.isfile(tok): return {}, f"its token file {tok} is missing: mint a token on that board's server box and provision it there"
    try: url = open(os.path.join(sec, "client.url"), encoding="utf-8").read().strip()
    except OSError: url = ""
    url = (url or str(_cfg.get("client", "url", cfg=doc) or "")).rstrip("/")
    if not url: return {}, f"no address: neither {os.path.join(sec, 'client.url')} nor [client] url in {cfgp}"
    return {"url": url, "token_file": tok}, ""


def _activate(name: str, board) -> str:
    """Make this process's calls go to the board `name` (`board`: its core/boards.py entry, None for this machine's own). "" when it is done, else why the board cannot be called from here."""
    _CALL.clear(); _CALL.update(cli=True, board=name)
    if board is None: return ""
    creds, why = _creds(board)
    if why: return f"the board {name} cannot be called from this machine: {why}"
    _CALL.update(creds); return ""


_ITEM_FORM = re.compile(r"(?:(?P<name>[a-z][a-z0-9-]*)#)?(?P<letter>[a-z]?)(?P<num>[1-9][0-9]*)|#(?P<hnum>[1-9][0-9]*)")
SWITCHES = ("--apply", "--back", "--dry-run", "--failed", "--front", "--fyi", "--json", "--ok", "--question", "--test")     # the options that take no value: an argument after any other `--option` is its value
ID_READS = ("item-record", "answer")     # the reads whose key is an item id (the one place a call names the board by an id)
NO_BOARD_FLAG = ("register", "seen", "drain", "mint", "revoke", "forget", "list", "keys", "released", "vm-github-tokens")     # the hook verbs, the commands of this machine's own secrets, and `released` (it asks every board itself)


def _split_item(text: str) -> tuple[str, str, str] | None:
    """(board word, letter, number) of an item id as the tools take it: `<own>#2325`, `<other>#795`, `<other>#s795`, `s795`, `s#795`, `795`, `#795`; None for any other text. A one-letter word before the # is a letter (`s#795`)."""
    m = _ITEM_FORM.fullmatch(text.strip().lower())
    if not m: return None
    if m["hnum"]: return "", "", m["hnum"]
    name, letter, num = m["name"] or "", m["letter"], m["num"]
    if len(name) == 1 and not letter: name, letter = "", name
    return name, letter, num


PROJECT_FIRST = ("project-agent", "project-agent-mandate", "project-agent-rename", "project-agent-retire", "project-agent-move")     # the `post` kinds that take the project as their first word


PROJECT_READS = ("project", "agent-name", "project-fields")     # the `get` reads keyed by a project: each reads what a `post project-agent*` of that project writes, so it asks the same board


def _project_of(a: list[str]) -> str:
    """The project a command names, "" when it names none: a `get` of PROJECT_READS names it as its key; `message`'s receiver when it is a page key (projects/<slug>), `job-failed`'s fourth word (`-` is none), the first word of a `post project-agent*`, else the value of `--project` in a `post` (the value of another option is never read as the option)."""
    cmd = a[1] if len(a) > 1 else ""
    if cmd == "message": return a[2].strip() if len(a) > 2 and "/" in a[2] and not a[2].startswith("--") else ""      # a page key (projects/<slug>) as the receiver; a session's name or id holds no `/`, so it asks no roster
    if cmd == "job-failed": return a[5].strip() if len(a) > 5 and a[5].strip() != "-" else ""
    if cmd == "get": return a[3].strip() if len(a) > 3 and a[2] in PROJECT_READS and not a[3].startswith("--") else ""
    if cmd != "post" or len(a) < 3 or a[2] == "job": return ""      # a job's record is on this machine's own board whatever its --project says
    if a[2] in PROJECT_FIRST: return a[3].strip() if len(a) > 3 and not a[3].startswith("--") else ""
    i = 3
    while i < len(a):
        if a[i] == "--project": return a[i + 1].strip() if i + 1 < len(a) else ""
        i += 1 if a[i] in SWITCHES or not a[i].startswith("--") or "=" in a[i] else 2
    return ""


def _project_board(project: str):
    """(name, Board or None for this machine's own) of the board that holds `project` when it is another board this machine keeps; None when the call stays on this machine's own board: the project is its own, or the roster (the
    own board's `get roster`, asked through core/roster.py's `board_of_project`) is not reached, lists no such project or names a board this machine does not have, each of the last three with the one `roster fallback: client <project>` line of
    projects/roster_read.py. No other board on this machine: no read at all. The read goes with this machine's token, never a pass (`get(machine_token=True)`)."""
    if not project: return None
    try:
        others = _boards()[2]
        if not others: return None
        from stackshot.core import roster as _ro
        from stackshot.projects import roster_read as _rr
    except Exception: return None
    why = "no-roster"
    try:
        status, body = get("roster", timeout=3.0, machine_token=True)
        doc = json.loads(body) if status == 200 else None
        if isinstance(doc, dict) and isinstance(doc.get("projects"), dict):
            ros = _ro.Roster(str(doc.get("board") or ""), projects={str(k): (str(v.get("board") or ""), str(v.get("id") or "")) for k, v in doc["projects"].items() if isinstance(v, dict)})
            board = ros.board_of_project(project)
            if not board: why = "unlisted"
            elif board == ros.board or is_own_board(board.lower()): return None
            elif board.lower() in others: return board.lower(), others[board.lower()]
            else: why = "no-such-board"
    except Exception as e: why = type(e).__name__
    _rr.fell_back("client", project, why)
    return None


def get_project_read(what: str, key: str, **kw) -> tuple[int, str]:
    """`get(what, key, **kw)` for a library call, which has no command line to pick the board: a read keyed by a project (PROJECT_READS) asked of the board that holds it; the process's board is as it was afterwards."""
    held = _project_board(key)
    if not held: return get(what, key, **kw)
    before = dict(_CALL)
    try:
        why = _activate(*held)
        return (0, why) if why else get(what, key, **kw)
    finally:
        _CALL.clear(); _CALL.update(before)


def _select_board(argv: list[str]) -> tuple[list[str], int | None]:
    """The board this command goes to, set before the command runs → (argv without the flag, None) or (argv, the exit code of a refusal). The order: `--board <name>` (the same on every call); else the board named by the item id of a read
    that takes one (`<own>#2325`, `<other>#795`) or the one board that has an id in a letter form (`s795`: each board is asked once, and exactly one must answer); else this machine's own board, as ever. A bare number is this machine's own board's
    unless `--board` says otherwise. An id is sent to the board as `board#N`, the form every board reads. A name no board of this machine has is refused with the list of boards."""
    a = list(argv); flags: list[str] = []
    _CALL.clear()          # a process that runs main() again (a test) starts each command on this machine's own board
    i = 1
    while i < len(a):
        if i > 1 and a[i - 1].startswith("--") and "=" not in a[i - 1] and a[i - 1] not in SWITCHES and a[i - 1] != BOARD_FLAG: i += 1      # the value of another option, whatever it reads like
        elif a[i] == BOARD_FLAG:
            if i + 1 >= len(a) or not a[i + 1].strip() or a[i + 1].startswith("--"):
                print(f"stackshot: {BOARD_FLAG} needs a board name ({_known_line()})", file=sys.stderr); return a, 1
            flags.append(a[i + 1].strip()); del a[i:i + 2]
        elif a[i].startswith(BOARD_FLAG + "="):
            flags.append(a[i].partition("=")[2].strip()); del a[i]
        else: i += 1
    cmd = a[1] if len(a) > 1 else ""
    if cmd in NO_BOARD_FLAG or not cmd:
        if flags: print(f"stackshot: `{cmd}` takes no {BOARD_FLAG} (it works on this machine's own secrets, or asks every board itself)", file=sys.stderr); return a, 1
        return a, None
    if len(flags) > 1: print(f"stackshot: {BOARD_FLAG} is given more than once", file=sys.stderr); return a, 1
    flag = flags[0] if flags else ""
    if not flag and (cmd, a[2] if len(a) > 2 else "") == ("post", "agent-state"):      # the fleet's snapshot is every board's audit input: with no flag it goes to every board this machine keeps, not the own one only
        try: others = _boards()[2]
        except Exception: others = {}
        if others:
            _CALL.clear(); _CALL.update(cli=True, board="", every=True)
            return a, None
    if flag.lower() == ALL_BOARDS:       # every board: only for the inbox calls (the call itself asks each board); no board may be named so (core/board_names.py keeps the word)
        if (("get", "holds") if cmd == "holds" else (cmd, a[2] if len(a) > 2 else "")) not in ALL_BOARD_CALLS:      # `holds` is the short form of `get holds`
            print(f"stackshot: {BOARD_FLAG} {ALL_BOARDS} is for: " + ", ".join(f"{c} {v}" for c, v in ALL_BOARD_CALLS) + f" ({_known_line()})", file=sys.stderr); return a, 1
        _CALL.clear(); _CALL.update(cli=True, board="", every=True)
        return a, None
    pos = 2 if cmd == "file" else 3            # where the item id stands: `get item-record <id>`, `file <id> <file id>`
    key = a[3] if cmd == "get" and len(a) > 3 and a[2] in ID_READS else a[2] if cmd == "file" and len(a) > 2 else ""
    parts = _split_item(key) if key else None
    word = parts[0] if parts and parts[0] and parts[0] != "board" and not parts[0].startswith("board-tmp-") else ""
    letter_form = bool(parts and not parts[0] and parts[1])
    if not (flag or word or letter_form):          # nothing names a board: the board that holds the call's project, else this machine's own, as ever (a bare number is read as its `board#N`)
        _CALL.clear(); _CALL.update(cli=True, board="")
        held = _project_board(_project_of(a))
        if held:
            why = _activate(*held)
            if why: print(f"stackshot: {why}", file=sys.stderr); return a, 1
        if parts and not parts[0] and not parts[1]: a[pos] = f"board#{parts[2]}"      # only a bare number: `board#N` and `board-tmp-<x>#N` pass as typed
        return a, None
    main, alias, others = _boards()
    def lookup(n: str):
        n = n.lower()
        return (main, None) if n == main or n in alias else (n, others[n]) if n in others else None
    def unknown(n: str) -> tuple[list[str], int]:
        print(f"stackshot: no board named {n[:40]!r} on this machine ({_known_line()})", file=sys.stderr); return a, 1
    hit = None
    if flag:
        hit = lookup(flag)
        if not hit: return unknown(flag)
    if word:
        said = lookup(word)
        if not said: return unknown(word)
        if hit and said[0] != hit[0]: print(f"stackshot: the id {key[:60]!r} is of the board {said[0]} but {BOARD_FLAG} says {hit[0]}", file=sys.stderr); return a, 1
        hit = hit or said
    if not hit:           # a letter form (s795): the boards that have such an item are asked, and only one may
        claimed = []
        for n, b in [(main, None), *sorted(others.items())]:
            if _activate(n, b): continue
            if get("item-record", key, timeout=3.0)[0] == 200: claimed.append((n, b))
        if len(claimed) > 1: print(f"stackshot: the id {key[:60]!r} is on more than one board ({', '.join(n for n, _ in claimed)}): name one with {BOARD_FLAG} <name>", file=sys.stderr); return a, 1
        hit = claimed[0] if claimed else (main, None)
    why = _activate(*hit)
    if why: print(f"stackshot: {why}", file=sys.stderr); return a, 1
    if parts and not parts[1] and (word or not parts[0]): a[pos] = f"board#{parts[2]}"      # a bare number, or the name of a board just resolved; `board#N` and `board-tmp-<x>#N` pass as typed
    return a, None


def _scrub(text: str, tok: str) -> str:
    """`text` with the pass taken out, as typed and as an exception's repr writes it: a value that is not a pass, or one the transport refused, never reaches an error text."""
    if not tok: return text
    for form in {tok, repr(tok)[1:-1], ascii(tok)[1:-1], repr(tok.encode("utf-8", "replace"))[2:-1]}:
        if form: text = text.replace(form, "<pass>")
    return text


def _fail(e: Exception, tok: str) -> str:
    """The text of a call that raised. With a pass in use only a network fault (an OSError) says more than its type, and its text has the pass taken out."""
    if tok and not isinstance(e, OSError): return f"{type(e).__name__}: detail withheld while {PASS_ENV} is in use"
    return f"{type(e).__name__}: {_scrub(str(e), tok)[:160]}"


ACCESS_FILE = "~/.config/stackshot/access-token.env"
ACCESS_HEADERS = {"CF_ACCESS_CLIENT_ID": "CF-Access-Client-Id", "CF_ACCESS_CLIENT_SECRET": "CF-Access-Client-Secret"}     # variable → header of a Cloudflare Access service token
_ACCESS_SAID: set[str] = set()


def _access_headers() -> dict[str, str]:
    """The two headers of this machine's Access service token, each value from the environment variable of its name, else from ACCESS_FILE; {} unless both are there. One without the other is said once, by name, never by value."""
    held: dict[str, str] = {}
    try:
        with open(os.path.expanduser(ACCESS_FILE), encoding="utf-8-sig") as f:
            for line in f:
                name, eq, value = line.partition("=")
                if eq: held[name.strip()] = value.strip()
    except (OSError, UnicodeError): pass
    found = {n: os.environ.get(n, "").strip() or held.get(n, "") for n in ACCESS_HEADERS}
    bad = [n for n, v in found.items() if not re.fullmatch(r"[!-~]+", v)]      # an unfit value would be quoted whole by http.client's error
    if not bad: return {ACCESS_HEADERS[n]: v for n, v in found.items()}
    said = f"stackshot: the Cloudflare Access service token is not sent: {' and '.join(bad)} is missing or unfit for a header ({ACCESS_FILE} or the environment)"
    if any(found.values()) and said not in _ACCESS_SAID:
        _ACCESS_SAID.add(said); print(said, file=sys.stderr)
    return {}


def _origin(url: str) -> tuple[str, str | None, int | None]:
    u = urllib.parse.urlsplit(url)
    return u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80)


def _request(url: str, headers: dict[str, str], **kw) -> urllib.request.Request:
    """The request of a client route. The Access headers go only over https to the origin of this machine's configured board, under /<board>/client/, and as unredirected headers: urllib copies none of those onto a redirect."""
    req = urllib.request.Request(url, headers=headers, **kw)
    try: ours = url.startswith("https://") and _origin(url) == _origin(_own_url()) and re.match(r"/[^/]+/client/", urllib.parse.urlsplit(url).path)
    except ValueError: ours = None      # an address urlopen refuses by itself
    if ours:
        for name, value in _access_headers().items(): req.add_unredirected_header(name, value)
    return req


def _access_refusal(req: urllib.request.Request, status: int, answer) -> str:
    """One line when `answer` (a response or an HTTPError) is Cloudflare Access's and not the board's: a redirect to its sign-in, or a page of HTML where a client route answers none. "" for any other."""
    if req.type != "https": return ""
    headers = getattr(answer, "headers", None) or {}
    at = urllib.parse.urlsplit(headers.get("Location") or getattr(answer, "url", "") or "")
    signin = (at.hostname or "").endswith(".cloudflareaccess.com") or at.path.startswith("/cdn-cgi/access/")
    page = status in (200, 403) and headers.get("Content-Type", "").startswith("text/html") and not headers.get("Content-Disposition")
    if not (signin or page): return ""
    sent = "it did not accept the service token" if req.has_header("Cf-access-client-id") else f"no service token was sent ({ACCESS_FILE})"
    return f"Cloudflare Access refused the request [{status}]: {sent}"


def get(what: str, key: str = "", timeout: float = 10.0, *, machine_token: bool = False, raw: bool = False, **extra: str) -> tuple[int, str]:
    """One read from the server with this machine's token (or, when $STACKSHOT_CLIENT_PASS is set, with that pass; for another board, that board's token or $STACKSHOT_CLIENT_PASS_<BOARD>) → (HTTP status, body). 0 = the server could not be reached. `machine_token`: send this
    machine's token even when a pass is set (the roster read that finds a project's board: a pass is not opened to reads). `raw`: a 200 body comes back as its bytes (the event feed). `extra`: further query parameters (item-facts' ids)."""
    if what not in READS: return 404, "no such read: " + " | ".join(READS)
    return _get_ready(what, key, timeout, machine_token, raw, extra)()


def _get_ready(what: str, key: str, timeout: float, machine_token: bool = False, raw: bool = False, extra: dict | None = None):
    """get()'s request made now, for the board _CALL names, and returned as a function that sends it -> (status, body). Only the making reads _CALL, so the sends of several boards can run side by side."""
    pas, tok, why = _auth(machine_token)
    if why: return lambda: (401, why)
    call = dict(_CALL)
    q = {**({"key": key} if key else {}), **{k: v for k, v in (extra or {}).items() if v}}
    url = f"{server_url()}/client/{what}" + ("?" + urllib.parse.urlencode(q) if q else "")
    req = _request(url, {"Authorization": "Bearer " + tok, "User-Agent": "stackshot-client"})
    def send():
        try:
            with _local.urlopen(req, timeout=timeout) as r:
                if refused := _access_refusal(req, r.status, r): return 0, refused      # a sign-in page answered 200: the board was not reached
                return r.status, r.read() if raw else _scrub(r.read().decode("utf-8", "replace"), pas)
        except urllib.error.HTTPError as e:
            try: return e.code, _access_refusal(req, e.code, e) or _scrub(e.read().decode("utf-8", "replace"), pas) + _wrong_board(e.code, call)
            except Exception as cut: return e.code or 0, _fail(cut, pas)      # an error body cut off or stalled: this board's failure, never a crash of the whole read
        except Exception as e: return 0, _fail(e, pas)
    return send


def post(what: str, body: dict, timeout: float = 20.0, raw: bytes | None = None):
    """One write to the server with this machine's token (or, when $STACKSHOT_CLIENT_PASS is set, with that pass; for another board, that board's token or $STACKSHOT_CLIENT_PASS_<BOARD>) → (HTTP status, the decoded JSON answer, or the text when it is not
    JSON). 0 = the server could not be reached. `raw`: the body's bytes, sent exactly as they are in place of `body` (never parsed or encoded again)."""
    pas, tok, why = _auth()
    if why: return 401, why
    req = _request(f"{server_url()}/client/{what}", {"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "stackshot-client"},
                   data=json.dumps(body).encode() if raw is None else raw, method="POST")
    def dec(answer: bytes):
        text = _scrub(answer.decode("utf-8", "replace"), pas)
        try: return json.loads(text)
        except Exception: return text
    try:
        with _local.urlopen(req, timeout=timeout) as r:
            if refused := _access_refusal(req, r.status, r): return 0, refused
            return r.status, dec(r.read())
    except urllib.error.HTTPError as e:
        if refused := _access_refusal(req, e.code, e): return e.code, refused
        d = dec(e.read()); hint = _wrong_board(e.code)
        if hint: d = {**d, "error": str(d.get("error", "")) + hint} if isinstance(d, dict) else str(d) + hint
        return e.code, d
    except Exception as e: return 0, _fail(e, pas)


def held_for(uuid: str, name: str = "", timeout: float = 3.0) -> tuple[str, list[str]]:
    """The notices the server held for this session while it was busy (held.py) → (the text to put in front of its turn, the ids to acknowledge),
    ("", []) when none or when the server cannot be reached. The server leases the lines it returns and offers them again if they are not acknowledged (held_ack): at least
    once, never lost. A UserPromptSubmit hook (pages.py nag) prints the text, then acknowledges."""
    if not uuid: return "", []
    status, d = post("held", {"uuid": uuid, "name": name}, timeout)
    if status != 200 or not isinstance(d, dict): return "", []
    ids = d.get("ids")
    return str(d.get("text") or ""), [str(x) for x in ids] if isinstance(ids, list) else []


def held_all(uuid: str, name: str, show, budget: float = 8.0, skip_own: bool = False) -> None:
    """The held notices of this session on EVERY board this machine keeps: each board in turn is asked (`held_for`), what it hands over goes to `show(text)`, and is acknowledged to that same board (`held_ack`). The own board first, as ever.
    A board that does not answer, or has no record of the session, hands over nothing and is skipped (as the single-board read does); the calls share `budget` seconds, and a board reached after it is not asked.
    `skip_own`: the own board is not asked (the caller found it unreachable a moment ago); the other boards are. A failure on one board (a print that raises, an ack that fails) never stops the next board; a line whose ack failed is offered again after its lease."""
    end = time.monotonic() + budget
    own = _every_board()[0][0]
    def one() -> tuple[int, object]:
        if skip_own and _CALL.get("board") == own: return 0, "not asked: found unreachable"
        left = max(0.0, min(3.0, end - time.monotonic()))
        if left < 0.2: return 0, "not asked: out of time"
        text, ids = held_for(uuid, name, left)
        if text:
            show(text)
            held_ack(uuid, ids, max(0.2, min(3.0, end - time.monotonic())))
        return 200, text
    _on_each_board(one)


def held_ack(uuid: str, ids: list[str], timeout: float = 3.0) -> bool:
    """The hook printed these held lines: tell the server to remove them. False when it could not be told (the lines are offered again after their lease)."""
    if not uuid or not ids: return False
    status, _d = post("held", {"uuid": uuid, "ack": list(ids)}, timeout)
    return status == 200


def message(to: str, text: str, sender: str, timeout: float = 130.0, release: str = "", pr: str = "", fyi: bool = False, question: bool = False, reply_to: str = "") -> tuple[int, str]:
    """Send a message through the server with this machine's token → (HTTP status, the server's answer or its refusal).
    0 = the server could not be reached. The server delivers before it answers, which can take seconds. `release` = green
    (release.sh's result after a clean deploy; `pr` its PR's URL): the server logs it in the project's routing log and rules it
    itself instead of delivering it (it stays on the routing page); any other value is delivered as before. `fyi` = the message asks nothing: a background or a front agent gets it with its next turn
    and no turn of its own (a front agent needs no mark on the first line for it, as for a session's fyi). A front agent whose hook cannot fetch held lines does not get it:
    the server refuses (status 400), so the answer is a failure, never a delivery. `question` = a front agent asks the session it writes to something: only a reply to a message sent with it is an answer
    (the server refuses it beside `fyi` and from the owner's own name). Each message has an id (`m-` and 8 hex characters, in a line `message id m-…` of the answer, which a note about a sender missing from the project's agent list can follow, and in the receiver's header); `reply_to` = the id of the message this one answers
    (the receiver's header then names it; the server refuses another shape)."""
    body = {"to": to, "text": text, "sender": sender}
    if release: body["release"] = release
    if pr: body["pr"] = pr
    if fyi: body["fyi"] = True
    if question: body["question"] = True
    if reply_to: body["reply_to"] = reply_to
    status, d = post("message", body, timeout)
    return status, (str(d.get("result") or d.get("error") or d) if isinstance(d, dict) else str(d))


def page_debt(run: str, deadline: float | None = None, timeout: float = 600.0) -> tuple[int, dict]:
    """The audit run's pages stage (audit_run.py): ask the server to make its page-debt pass for the audit run `run` (its start stamp), none begun after the epoch
    `deadline` → (HTTP status, {"enabled", "mode", "counts"} or {"error"}). 0 = the server could not be reached. The server makes the calls before it answers (one
    per page with debts that moved to its keeper), so `timeout` is the whole stage's. Not a command: a script calls it."""
    body: dict = {"run": run}
    if deadline is not None: body["deadline"] = deadline
    status, d = post("page-debt", body, timeout)
    return status, (d if isinstance(d, dict) else {"error": str(d)})


def orphan_handover(apply: bool = False, timeout: float = 120.0) -> tuple[int, dict]:
    """The audit's check of open items whose mover is gone (successor.py): ask the server for the hand-over to the closest live agent → (HTTP status, {"checked", "mode", "applied", "read", "found", "moved", "left",
    "skipped", "over_cap", "note"} or {"error"}). A dry run (nothing written, nobody told) unless `apply`. 0 = the server could not be reached. Not a command: audit_run.py and `audit.py orphans` call it."""
    status, d = post("orphan-handover", {"apply": bool(apply)}, timeout)
    return status, (d if isinstance(d, dict) else {"error": str(d)})


def recycled(argv: list[str], timeout: float = 20.0) -> int:
    """The fleet tool's end-of-recycle hook: report the recycle to the server and print its answer in one line. Always 0: the
    hook runs detached and must never fail a recycle. The flags win; with [client] recycle_env_prefix set, a flag not given
    is read from <prefix>KIND, STARTED, FLAG_AT, RESULT and SKIPPED in the environment (the stackshot–sala contracts). sala calls it once
    per cleared recycle flag (interface 4, contract version 19): flag_at, the flag's time, goes in the body when given and is left
    out when not (an older sala sends none)."""
    pfx = str(_cfg.get("client", "recycle_env_prefix") or "").strip()
    env = {"kind": "KIND", "since": "STARTED", "flag_at": "FLAG_AT", "result": "RESULT", "skipped": "SKIPPED"}
    v = {k: os.environ.get(pfx + e, "") if pfx else "" for k, e in env.items()}
    a = list(argv)
    for k in env:
        fl = "--" + k.replace("_", "-")
        if fl in a:
            i = a.index(fl); v[k] = a[i + 1] if i + 1 < len(a) else ""
    try: since = float(v["since"] or 0)
    except ValueError: since = 0.0
    try: flag_at = float(v["flag_at"] or 0)
    except ValueError: flag_at = 0.0
    body = {"kind": v["kind"] or "recycle", "started": since, "result": v["result"] or "ok", "skipped": v["skipped"].split()}
    if flag_at > 0: body["flag_at"] = flag_at
    status, d = post("recycled", body, timeout)
    if status == 200 and isinstance(d, dict):
        kept = d.get("kept") or []
        print(f"stackshot: {len(d.get('cleared') or [])} item(s) no longer wait for a recycle ({' '.join(d.get('cleared') or []) or 'none'})"
              + (f"; {len(kept)} kept ({', '.join(x.get('item', '') + ': ' + x.get('why', '') for x in kept)})" if kept else ""))
    else:
        print(f"stackshot: recycle not reported [{status}] {d if not isinstance(d, dict) else d.get('error') or d}"[:300])
    return 0


def recycle_due(argv: list[str], timeout: float = 30.0) -> int:
    """A script marks a recycle as due on an existing item (recycle-due; it never files one) → exit 0
    marked or already, 1 otherwise."""
    a, opt = list(argv), {}
    for k in ("item", "pr"):
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"usage: --{k} needs a value"); return 1
            opt[k] = a[i + 1]; del a[i:i + 2]
    if a or len(opt) != 1:
        idle = " ".join(_cfg.recycle_when_idle())
        print('usage: client.py recycle-due --item <id> | --pr <PR url>' + (f'   (with no item to flag: {idle} "<reason>")' if idle else "")); return 1
    status, d = post("recycle-due", opt, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: recycle not marked [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    for x in d.get("items") or []:
        print(f"stackshot: {x.get('item')} (mover {x.get('owner') or '?'}" + (f", anchored to {d['pr']}" if d.get("pr") else "") + ") "
              + ("already waits for a recycle" if x.get("action") == "already" else "now waits for a recycle")
              + (" — but it is parked, so the watchdog does not count it until it wakes" if x.get("held") else ""))
    return 0


RELEASED_USAGE = "usage: client.py released --pr <PR url> --sha <merge commit> [--checked <commit the live check passed at, or the deployed commit of another repository>] [--dry-run]  (the PR is of this repository, or of one the server's [released.repos] lists; the other boards of [board_create] boards_dir are asked too, a board that cannot be asked is a line)"
SWEEP_RELEASED_USAGE = "usage: client.py sweep-released [--dry-run]"


def _released_lines(d: dict, dry: bool, board: str = "", none_line: bool = True) -> list[str]:
    """One line per item the server settled (or, with --dry-run, would settle). `board` names the board of an item that is not this server's own: its lines read `stackshot: [<board>] …`."""
    out = []
    for x in d.get("items") or []:
        ref = x.get("ref") or (f"PR #{x['pr']}" if x.get("pr") else "PR")
        pr = f"{ref}: " if x.get("pr") else ""
        head = f"stackshot: {f'[{board}] ' if board else ''}{pr}{'would ' if dry else ''}"
        merged = x.get("kind") == "pr_merged"
        what = {"closed": ("close" if dry else "closed") + f" {x.get('item')} (outcome done: {x.get('reason') or ''})",
                "ticked": ("tick" if dry else "ticked") + f" the {'merge' if merged else 'release'} step of {x.get('item')}" + (" (every other open step " + ("waits on another pull request: " if merged else "releases another PR: ") + ("nobody to be told)" if dry else "nobody told)") if x.get("quiet")
                          else " and " + ("tell" if dry else "told") + f" its mover {x.get('told') or x.get('mover') or '(none)'} that the item's other open steps remain"),
                "told": (("tell" if dry else "told") + f" the mover {x.get('told') or x.get('mover') or '(none)'} of {x.get('item')} that {ref} was closed without being merged, so its step can never be ticked by it ({x.get('step') or 'the step'})") if x.get("dead")
                        else ("tell" if dry else "told") + f" the mover {x.get('told') or x.get('mover') or '(none)'} of {x.get('item')} that the PR is {'merged' if merged else 'live'} and its {'merge' if merged else 'release'} step is not ticked (it names a follow-up or a condition, so the step stays open)",
                "left": f"leave {x.get('item')} alone: {x.get('why')}" if dry else f"left {x.get('item')} alone: {x.get('why')}"}.get(str(x.get("action")), f"{x.get('action')} {x.get('item')}")
        out.append(f"{head}{what} — {x.get('subject') or ''}"[:400])
    return out or (["stackshot: no open item has a release step for " + (f"PR {d.get('pr')}" if d.get("pr") else "a pull request that is live")] if none_line else [])


def _released_other(board, opt: dict, dry: bool, timeout: float) -> tuple[list[str], str]:
    """The release lookup on one other board: (its lines, "") or ([], why it was skipped). The call is `client.py released-one` run with the board's own client config (its address and token: the module's are fixed at import to this process's)."""
    cmd = [sys.executable, os.path.abspath(__file__), "released-one", "--pr", opt["pr"], "--sha", opt["sha"], *(["--checked", opt["checked"]] if opt.get("checked") else []), *(["--dry-run"] if dry else [])]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15, env={**{k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", PASS_ENV)}, "STACKSHOT_CONFIG": board.client_config})      # this server's address and pass are not the other board's
        got = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    except Exception as e:
        return [], f"{type(e).__name__}: {str(e)[:120]}"
    d = got.get("d")
    if got.get("status") != 200 or not isinstance(d, dict):
        why = (d.get("error") if isinstance(d, dict) else None) or got.get("error") or r.stderr.strip()[-120:] or "no answer"      # a JSON refusal is in d, any other answer in error
        return [], f"[{got.get('status', 0)}] {str(why)[:300]}"
    if opt.get("checked"): return _live_lines(d, opt, dry, board=board.name), ""
    return _released_lines(d, dry, board=board.name, none_line=False), ""


def _live_lines(d: dict, opt: dict, dry: bool, board: str = "") -> list[str]:
    """One line per item a server wrote (or would write) the live line on, after a live check that passed. `board` names the board of an item that is not this server's own."""
    m = re.search(r"/pull/(\d+)", str(d.get("pr") or opt["pr"]))
    ref = f"PR #{m.group(1)}" if m else "PR"
    out = []
    for x in d.get("live") or []:
        act = x.get("action")
        what = (f"{x.get('item')} shows it live already" if act == "already"
                else f"{d.get('proof') or 'live check passed at ' + opt['checked'][:7]}: {'would write' if act == 'would write' else 'wrote'} the live line on {x.get('item')}")
        out.append(f"stackshot: {f'[{board}] ' if board else ''}{'PR #' + str(x['pr']) if x.get('pr') else ref}: {what} — {x.get('subject') or ''}"[:400])
    return out


def vm_github_tokens(argv: list[str], timeout: float = 90.0) -> int:
    """`vm-github-tokens [--out <path>]`: fetch this VM's GitHub tokens (service/vm_github.py) and put them in one file, mode 0600, replaced whole. On any failure the file is left as it was. No token is printed."""
    usage = "usage: client.py vm-github-tokens [--out <path>]   (default <secrets>/github-tokens.json)"
    opt = _opts(argv, ("out",), usage)
    if opt is None: return 1
    out = os.path.abspath(os.path.expanduser(opt.get("out") or os.path.join(SECRETS, "github-tokens.json")))
    status, d = post("vm-github-tokens", {}, timeout)
    tokens = d.get("tokens") if status == 200 and isinstance(d, dict) else None
    if not isinstance(tokens, dict) or not tokens:
        why = d.get("error") if isinstance(d, dict) else d if status != 200 else "the answer holds no tokens"
        print(_one_line(f"stackshot: GitHub tokens not fetched [{status}] {why}", _secret()), file=sys.stderr); return 1
    try:
        _write_private(out, json.dumps({"tokens": tokens}))
    except OSError as e:
        print(f"stackshot: GitHub tokens not written to {out} ({type(e).__name__})", file=sys.stderr); return 1
    print(f"GitHub tokens for {', '.join(sorted(tokens))} written to {out}"); return 0


def released_one(argv: list[str], timeout: float = 60.0) -> int:
    """The call `released` makes of another board's client config: prints one JSON line {status, d | error} and exits 0."""
    a = list(argv); dry = "--dry-run" in a
    opt = _opts([x for x in a if x != "--dry-run"], ("pr", "sha", "checked"), RELEASED_USAGE)
    if not opt or not opt.get("pr") or not opt.get("sha") or ("checked" in opt and not opt["checked"]): return 1
    status, d = post("released", {**opt, "dry_run": dry}, timeout)
    print(json.dumps({"status": status, "d": d} if isinstance(d, dict) else {"status": status, "error": str(d)[:200]}))
    return 0


def released(argv: list[str], timeout: float = 60.0) -> int:
    """release.sh, after main's tests passed on a released merge: the server settles the items built for that PR → exit 0, 1 refused or not reached (this board's own server: another board that cannot be asked is a line, never a failure).
    The items with a release step are looked for on every board of `[board_create] boards_dir` (core/boards.py) beside this server's own, and a line of another board's item names the board. A board that holds only a `puller/stackshot.toml`
    (a box that pulls its notices) is asked too, with that file's address and token. A board that could not be asked is a "skipped" line, and the "no open item" line names the boards it looked on and the ones it did not ask."""
    a = list(argv); dry = "--dry-run" in a
    a = [x for x in a if x != "--dry-run"]
    opt = _opts(a, ("pr", "sha", "checked"), RELEASED_USAGE)
    if opt is None or not opt.get("pr") or not opt.get("sha") or ("checked" in opt and not opt["checked"]):
        if opt is not None: print(RELEASED_USAGE, file=sys.stderr)
        return 1
    status, d = post("released", {**opt, "dry_run": dry}, timeout)
    rc = 0; lines: list[str] = []
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: {'live line not written' if opt.get('checked') else 'items not settled'} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); rc = 1
    else:
        lines = _live_lines(d, opt, dry) if opt.get("checked") else _released_lines(d, dry, none_line=False)
    from stackshot.core import boards as _boards
    try: others, skipped = _boards.listing(client_only=True)
    except Exception as e: others, skipped = [], [("boards", f"{type(e).__name__}: {str(e)[:120]}")]
    for name, why in skipped: print(f"stackshot: board {name} skipped: {why}"[:400])
    seen = ["main"]; missed = [n for n, _ in skipped]
    for b in (x for x in others if not x.main):
        got, why = _released_other(b, opt, dry, timeout)
        if why.startswith("[400]") and "this board does not release " in why: continue      # read whole by that server (service/released.py): it has nothing to settle. Its other refusals are a setup to mend
        if why: print(f"stackshot: board {b.name} skipped: {why}"[:400]); missed.append(b.name); continue
        seen.append(b.name); lines += got
    if rc == 0 and not lines:
        if opt.get("checked"):
            m = re.search(r"/pull/(\d+)", str(d.get("pr") if isinstance(d, dict) and d.get("pr") else opt["pr"]))
            what = f"{f'PR #{m.group(1)}' if m else 'PR'}: no open item is tied to it"
        else: what = "no open item has a release step for " + (f"PR {d.get('pr')}" if isinstance(d, dict) and d.get("pr") else "a pull request that is live")
        lines = ["stackshot: " + what + (f" (looked on: {', '.join(seen)})" if len(seen) > 1 or missed else "") + (f" (not asked: {', '.join(missed)})" if missed else "")]
    if lines: print("\n".join(lines))
    return rc


EVENT_USAGE = ("usage: client.py event --kind recycle|fleet_op [--machine M] [--verb V] [--sessions N] [--result R] [--text \"<what happened>\"]"
               " (fleet_op needs --verb; a job's run is reported by client.py job-ok)")


def event(argv: list[str], timeout: float = 30.0) -> int:
    """A fleet script reports an event that an event wait waits on → exit 0 (the items woken are printed), 1 refused or not reached."""
    opt = _opts(list(argv), ("kind", "machine", "verb", "name", "sessions", "result", "text"), EVENT_USAGE)
    if opt is None or not opt.get("kind"):
        if opt is not None: print(EVENT_USAGE, file=sys.stderr)
        return 1
    status, d = post("event", opt, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: event not reported [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    woke = d.get("woken") or []
    print(f"stackshot: {d.get('event') or 'event reported'}; " + (f"woke {', '.join(str(x) for x in woke)}" if woke else "no item was waiting on it"))
    return 0


BACKFILL_CONTACT_USAGE = "usage: client.py backfill-contact [--apply]"


def backfill_contact(argv: list[str], timeout: float = 180.0) -> int:
    """By hand: fill in the contact of every open item that has none (a dry run unless --apply) → exit 0, 1 refused or not reached."""
    a = list(argv); apply_ = "--apply" in a
    a = [x for x in a if x != "--apply"]
    opt = _opts(a, (), BACKFILL_CONTACT_USAGE)
    if opt is None:
        return 1
    status, d = post("backfill-contact", {**opt, "apply": apply_}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: backfill not run [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    print("stackshot: " + ("applied" if apply_ else "dry run (nothing written)") + ": " + ", ".join(f"{k} {v}" for k, v in (d.get("counts") or {}).items()))
    for r in d.get("items") or []:
        print(f"{r.get('item')}  {r.get('rule')}  {r.get('was') or '-'} → {r.get('to') or '-'}  ({r.get('project')})")
    if apply_:
        print(f"stackshot: {d.get('written', 0)} item(s) written")
    return 0


DECISION_CANVAS_USAGE = "usage: client.py decision-canvas [--apply]"


def decision_canvas(argv: list[str], timeout: float = 180.0) -> int:
    """By hand: move the canvas link of every open decision from its ask to the canvas field (a dry run unless --apply) → exit 0, 1 refused or not reached."""
    a = list(argv); apply_ = "--apply" in a
    a = [x for x in a if x != "--apply"]
    opt = _opts(a, (), DECISION_CANVAS_USAGE)
    if opt is None:
        return 1
    status, d = post("decision-canvas", {**opt, "apply": apply_}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: decision-canvas not run [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    print("stackshot: " + ("applied" if apply_ else "dry run (nothing written)") + ": " + ", ".join(f"{k} {v}" for k, v in (d.get("counts") or {}).items()))
    for r in d.get("items") or []:
        print(f"{r.get('item')}  {r.get('state')}  canvas {r.get('canvas')}" + (f"  ({r.get('why')})" if r.get("why") else "") + f"\n  before: {r.get('before')}\n  after:  {r.get('after')}")
    if apply_:
        print(f"stackshot: {d.get('written', 0)} item(s) written")
    return 0


REPOINT_USAGE = "usage: client.py repoint <from> <to> [--apply]"


def repoint(argv: list[str], timeout: float = 180.0) -> int:
    """By hand: move what open items hold under one session's name to another (a dry run unless --apply) → exit 0, 1 refused, not reached or misused."""
    apply_ = "--apply" in argv
    names = [x for x in argv if x != "--apply"]
    if len(names) != 2 or any(x.startswith("-") for x in names):
        print(REPOINT_USAGE, file=sys.stderr); return 1
    status, d = post("repoint", {"from": names[0], "to": names[1], "apply": apply_}, timeout)
    if status != 200 or not isinstance(d, dict):
        why = d.get("error") if isinstance(d, dict) else d
        print((f"stackshot: items not moved [{status}] {why}" if status < 500 else f"stackshot: repoint stopped [{status}] {why}; items it wrote before stopping stay moved, run it again to see what is left")[:600]); return 1
    items = d.get("items") or []
    print(f"stackshot: {'applied' if apply_ else 'dry run (nothing written)'}: {d.get('from')} to {d.get('to')}, {len(items)} open item(s) name it" + (f", {d.get('written', 0)} written" if apply_ else ""))
    for r in items:
        print(f"{r.get('item')}  ({r.get('project')})  {', '.join(r.get('changed') or []) or 'nothing to change'}" + "".join(f"  left: {x}" for x in r.get("left") or []))
    if d.get("created"):
        print(f"stackshot: {d['created']} open item(s) were created by {d.get('from')}; the creator is not changed")
    for s in d.get("settings") or []:
        print(f"still names it, not edited here: {s}")
    if d.get("told"):
        print(f"stackshot: {d.get('to')} is sent one notice for {len(d['told'])} item(s)")
    return 0


def sweep_released(argv: list[str], timeout: float = 120.0) -> int:
    """By hand, once: the released rule for the PRs the running server already holds → exit 0, 1 refused or not reached."""
    a = list(argv); dry = "--dry-run" in a
    a = [x for x in a if x != "--dry-run"]
    opt = _opts(a, (), SWEEP_RELEASED_USAGE)
    if opt is None:
        return 1
    status, d = post("sweep-released", {**opt, "dry_run": dry}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: sweep not run [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    print(f"stackshot: last-good {str(d.get('good') or '')[:7]}, live checkout {str(d.get('head') or '')[:7]}" + (" (dry run: nothing written, nobody told)" if dry else ""))
    print("\n".join(_released_lines(d, dry)))
    return 0


SWEEP_STEP_PROOF_USAGE = "usage: client.py sweep-step-proof [--dry-run]"


def sweep_step_proof(argv: list[str], timeout: float = 180.0) -> int:
    """By hand: settle every open step whose proof (a PR merged or released) has happened → exit 0, 1 refused or not reached."""
    a = list(argv); dry = "--dry-run" in a
    a = [x for x in a if x != "--dry-run"]
    opt = _opts(a, (), SWEEP_STEP_PROOF_USAGE)
    if opt is None:
        return 1
    status, d = post("sweep-step-proof", {**opt, "dry_run": dry}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: sweep not run [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    print(f"stackshot: last-good {str(d.get('good') or '')[:7]}, live checkout {str(d.get('head') or '')[:7]}" + (" (dry run: nothing written, nobody told)" if dry else ""))
    print("\n".join(_released_lines(d, dry)))
    return 0


PROJECT_AGENT_USAGE = ('usage: client.py post project-agent <project> <name> --role <role> (--front | --back) [--surface sala|slack] [--scoped] --mandate "<one line>" [--sender <session id | label>]'
                       '\n  --sender: the asking session\'s id (the keeper or a front agent); the New session form\'s key label (the call carries that key\'s pass)')


def project_agent(argv: list[str], timeout: float = 30.0) -> int:
    """List a new agent of a project → exit 0 recorded, 1 refused, not reached or misused. The server allows the
    the agent marked as the project's keeper and its front agents, told by the asking session's id: --sender, else $CLAUDE_CODE_SESSION_ID. Also allowed: the fleet tool's New
    session form (a call that carries a pass of an approved key whose label covers --sender), on any listed project, the fleet tool's timer included."""
    a, opt = list(argv), {}
    for k in ("role", "mandate", "sender", "surface"):
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{PROJECT_AGENT_USAGE}"); return 1
            opt[k] = a[i + 1]; del a[i:i + 2]
    flags = [x for x in a if x in ("--front", "--back")]
    scoped = "--scoped" in a
    a = [x for x in a if x not in ("--front", "--back", "--scoped")]
    if not flags and opt.get("role", "").strip().casefold() == "slack":
        flags = ["--front"]                      # the role slack is a front agent on the surface slack: the side need not be said
    sender = (opt.get("sender") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    if len(a) != 2 or len(flags) != 1 or not opt.get("role", "").strip() or not opt.get("mandate", "").strip():
        print(PROJECT_AGENT_USAGE); return 1
    if not sender: print("no asking session: pass --sender <transcript id | cse_ id>, or run it where $CLAUDE_CODE_SESSION_ID is set (a name is not accepted)"); return 1
    status, d = post("project-agent", {"project": a[0], "name": a[1], "role": opt["role"], "front": flags[0] == "--front", "mandate": opt["mandate"], "sender": sender, **({"surface": opt["surface"]} if "surface" in opt else {}), **({"scoped": True} if scoped else {})}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: agent not listed [{status}] {d.get('error') if isinstance(d, dict) else d}"[:700]); return 1
    print(d.get("note") or f"recorded {a[1]} in {d.get('project')}"); return 0


def _opts(argv: list[str], names: tuple[str, ...], usage: str) -> dict | None:
    """Cut `--name value` pairs out of argv → {name: value}; None (the usage on stderr) when a value is missing or anything else is left."""
    a, opt = list(argv), {}
    for k in names:
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{usage}", file=sys.stderr); return None
            opt[k] = a[i + 1]; del a[i:i + 2]
    if a: print(usage, file=sys.stderr); return None
    return opt


PROJECTS_USAGE = "usage: client.py get projects --scope <scope|all> [--q <search text>]"
PROJECT_NEW_USAGE = "usage: client.py post project --scope <scope> (--key <projects/slug> | --name <name> [--page <page key or link>] [--make-page true|false]) [--title <title>] [--sender <label>]"
PROJECT_LIST_USAGE = "usage: client.py post project-list --key <id | page key | slug> [--scope <scope>] [--sender <label>]"


SEARCH_USAGE = "usage: client.py get search <words> [--limit N]   (N: 1 to 100, 10 unless given)"


def search(argv: list[str], timeout: float = 20.0) -> int:
    """`get search <words> [--limit N]`: the board's items that hold any of the words, as the server's JSON on stdout → exit 0; 1 and the reason on stderr when misused, refused or not reached."""
    words, limit, i = [], "", 0
    while i < len(argv):
        name, eq, value = argv[i].partition("=")
        if name == "--limit":
            if not eq: i += 1; value = argv[i] if i < len(argv) else ""
            if not value.strip() or limit: print(SEARCH_USAGE, file=sys.stderr); return 1
            limit = value.strip()
        elif argv[i].startswith("--"): print(SEARCH_USAGE, file=sys.stderr); return 1
        else: words.append(argv[i])
        i += 1
    q = " ".join(words).strip()
    if not q: print(SEARCH_USAGE, file=sys.stderr); return 1
    status, body = get("search", timeout=timeout, q=q, limit=limit)
    if status != 200: print(f"stackshot: not searched [{status}] {body}"[:700] + "\n" + SEARCH_USAGE, file=sys.stderr); return 1
    print(body.rstrip()); return 0


def projects(argv: list[str], timeout: float = 20.0) -> int:
    """`get projects --scope S [--q TEXT]`: the New session form's project picker, as the server's JSON on stdout → exit 0; 1 and the reason on
    stderr when refused or not reached."""
    opt = _opts(argv, ("scope", "q"), PROJECTS_USAGE)
    if opt is None or not opt.get("scope", "").strip():
        if opt is not None: print(PROJECTS_USAGE, file=sys.stderr)
        return 1
    status, body = get("projects", timeout=timeout, scope=opt["scope"].strip(), q=opt.get("q", "").strip())
    if status != 200: print(f"stackshot: projects not read [{status}] {body}"[:700], file=sys.stderr); return 1
    print(body.rstrip()); return 0


AGENT_NAME_USAGE = "usage: client.py get agent-name <project> <name> [<name> ...]   (at most 20 names, none with a comma)"


def agent_name(argv: list[str], timeout: float = 20.0) -> int:
    """`get agent-name <project> <name>...`: ask whether each name is acceptable for a new agent of the project (the register's checks, nothing written) → the server's JSON on stdout and a `board: <name>` line
    on stderr (the board whose record answered), exit 0 whenever the call answers; 1 and the reason on stderr when refused (an unknown project), misused, or not reached."""
    a = [x.strip() for x in argv]
    if len(a) < 2 or not all(a) or any(x.startswith("--") for x in a) or any("," in x for x in a):
        print(AGENT_NAME_USAGE, file=sys.stderr); return 1
    status, body = get("agent-name", timeout=timeout, key=a[0], names=",".join(a[1:]), **({"board": str(_CALL["board"])} if _CALL.get("board") else {}))      # a board named with --board is the one the server answers from
    if status != 200: print(f"stackshot: agent name not checked [{status}] {body}"[:700], file=sys.stderr); return 1
    print(body.rstrip())
    try: said = json.loads(body).get("board")
    except Exception: said = None
    if isinstance(said, str) and said: print(f"board: {said}", file=sys.stderr)      # which board's record answered (stdout stays the server's JSON)
    return 0


def _post_json(what: str, body: dict, verb: str, timeout: float = 90.0, ok: tuple[int, ...] = (200,)) -> int:
    status, d = post(what, body, timeout)
    if status not in ok or not isinstance(d, dict):
        print(f"stackshot: {verb} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:900], file=sys.stderr); return 1
    print(json.dumps(d, ensure_ascii=False)); return 0


def project_new(argv: list[str]) -> int:
    """`post project --scope S (--key K | --name N [--page P] [--make-page B]) [--title T] [--sender L]`: make a project in the record, and its page when it has one of this instance's page store and one
    is asked for (a file under plain pages, a gbrain page under gbrain) → the server's JSON on stdout, exit 0."""
    opt = _opts(argv, ("key", "name", "page", "make-page", "scope", "title", "sender"), PROJECT_NEW_USAGE)
    if opt is None or not opt.get("scope", "").strip() or not (opt.get("key", "").strip() or opt.get("name", "").strip()):
        if opt is not None: print(PROJECT_NEW_USAGE, file=sys.stderr)
        return 1
    body = {k: v for k, v in opt.items() if v.strip() and k != "make-page"}
    if opt.get("make-page", "").strip():
        mp = opt["make-page"].strip().lower()
        if mp not in ("true", "false"): print(f"--make-page = true | false\n{PROJECT_NEW_USAGE}", file=sys.stderr); return 1
        body["make_page"] = mp == "true"
    return _post_json("project", body, "project not made", 300.0)    # a gbrain write can take minutes


def project_list(argv: list[str]) -> int:
    """`post project-list --key K [--scope S] [--sender L]`: list a hidden project again → the server's JSON on stdout, exit 0."""
    opt = _opts(argv, ("key", "scope", "sender"), PROJECT_LIST_USAGE)
    if opt is None or not opt.get("key", "").strip():
        if opt is not None: print(PROJECT_LIST_USAGE, file=sys.stderr)
        return 1
    return _post_json("project-list", {k: v for k, v in opt.items() if v.strip()}, "project not listed", 30.0)


PROJECT_AGENT_MANDATE_USAGE = 'usage: client.py post project-agent-mandate <project> <name> --mandate "<one line>" [--sender <session id>]'


def project_agent_mandate(argv: list[str]) -> int:
    """`post project-agent-mandate <project> <name> --mandate "…" [--sender ID]`: change the mandate line of a listed agent in the project record (the page follows) → the server's JSON on
    stdout, exit 0; 1 and the reason on stderr when refused, not reached or misused. The server allows the agent marked as the project's keeper and its front agents, told by the asking session's id: --sender,
    else $CLAUDE_CODE_SESSION_ID."""
    a, opt = list(argv), {}
    for k in ("mandate", "sender"):
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{PROJECT_AGENT_MANDATE_USAGE}", file=sys.stderr); return 1
            opt[k] = a[i + 1]; del a[i:i + 2]
    sender = (opt.get("sender") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "").strip()
    if len(a) != 2 or not all(x.strip() for x in a) or any(x.startswith("--") for x in a) or not opt.get("mandate", "").strip():
        print(PROJECT_AGENT_MANDATE_USAGE, file=sys.stderr); return 1
    if not sender: print("no asking session: pass --sender <transcript id | cse_ id>, or run it where $CLAUDE_CODE_SESSION_ID is set (a name is not accepted)", file=sys.stderr); return 1
    return _post_json("project-agent-mandate", {"project": a[0].strip(), "name": a[1].strip(), "mandate": opt["mandate"], "sender": sender}, "mandate not changed", 120.0)     # the page's gbrain read, write and read back


PROJECT_AGENT_RENAME_USAGE = "usage: client.py post project-agent-rename <project> <OLD> <NEW> [--sender <label>] [--check-only]"


def project_agent_rename(argv: list[str]) -> int:
    """`post project-agent-rename <project> <OLD> <NEW> [--sender L] [--check-only]`: rename an agent's entry on the project's page in place → the server's
    JSON on stdout, exit 0 (renamed, or already renamed; with --check-only: nothing is written and the answer is {"ok": true, "checked": true, "renamed": false}); 1 and the reason on stderr when refused, not reached or misused."""
    a, opt = list(argv), {}
    check_only = "--check-only" in a
    a = [x for x in a if x != "--check-only"]
    if "--sender" in a:
        i = a.index("--sender")
        if i + 1 >= len(a): print(f"--sender needs a value\n{PROJECT_AGENT_RENAME_USAGE}", file=sys.stderr); return 1
        opt["sender"] = a[i + 1]; del a[i:i + 2]
    if len(a) != 3 or not all(x.strip() for x in a) or any(x.startswith("--") for x in a):
        print(PROJECT_AGENT_RENAME_USAGE, file=sys.stderr); return 1
    body = {"project": a[0].strip(), "old": a[1].strip(), "new": a[2].strip()}
    if check_only: body["check_only"] = True
    if opt.get("sender", "").strip(): body["sender"] = opt["sender"].strip()
    return _post_json("project-agent-rename", body, "agent not renamed", 300.0)     # gbrain reads, writes and reads back the page (up to 120 s each), as post project waits


PROJECT_AGENT_RETIRE_USAGE = "usage: client.py post project-agent-retire <project> <name> [--sender <label>]"


def project_agent_retire(argv: list[str]) -> int:
    """`post project-agent-retire <project> <name> [--sender L]`: sala retired a session; stackshot removes its line from the project page's agents map
    and adds a timeline line there (or drops the agent's pending entry); the project is archived when that leaves it no agent and no open item (stackshot's sweep does it later
    when open items are left) → the server's JSON on stdout, exit 0 (200 line removed, dropped or not listed);
    1 and the reason on stderr when refused, not reached or misused."""
    a, opt = list(argv), {}
    if "--sender" in a:
        i = a.index("--sender")
        if i + 1 >= len(a): print(f"--sender needs a value\n{PROJECT_AGENT_RETIRE_USAGE}", file=sys.stderr); return 1
        opt["sender"] = a[i + 1]; del a[i:i + 2]
    if len(a) != 2 or not all(x.strip() for x in a) or any(x.startswith("--") for x in a):
        print(PROJECT_AGENT_RETIRE_USAGE, file=sys.stderr); return 1
    body = {"project": a[0].strip(), "name": a[1].strip()}
    if opt.get("sender", "").strip(): body["sender"] = opt["sender"].strip()
    return _post_json("project-agent-retire", body, "agent not retired", 300.0)     # gbrain reads, writes and reads back the page, then adds the timeline line (up to 120 s each)


PROJECT_AGENT_MOVE_USAGE = "usage: client.py post project-agent-move <project> <name> <to_project> [--to-board <board>] [--sender <label>]"


def project_agent_move(argv: list[str]) -> int:
    """`post project-agent-move <project> <name> <to_project> [--to-board B] [--sender L]`: the agent's entry moves to a project of another board (or another project of this one), keeping its name,
    front flag, mandate line and role → the server's JSON on stdout, exit 0; 1 and the reason on stderr when refused, not reached or misused."""
    a, opt = list(argv), {}
    for flag, key in (("--sender", "sender"), ("--to-board", "to_board")):
        if flag in a:
            i = a.index(flag)
            if i + 1 >= len(a): print(f"{flag} needs a value\n{PROJECT_AGENT_MOVE_USAGE}", file=sys.stderr); return 1
            opt[key] = a[i + 1]; del a[i:i + 2]
    if len(a) != 3 or not all(x.strip() for x in a) or any(x.startswith("--") for x in a):
        print(PROJECT_AGENT_MOVE_USAGE, file=sys.stderr); return 1
    body = {"project": a[0].strip(), "name": a[1].strip(), "to_project": a[2].strip()}
    for k in ("sender", "to_board"):
        if opt.get(k, "").strip(): body[k] = opt[k].strip()
    return _post_json("project-agent-move", body, "agent not moved", 600.0)     # a child process on the target board, then this board's write and page mirror


FORYOU_SEEN_USAGE = "usage: client.py post for-you-seen --id <row id | all> --sender <label>"


def for_you_seen(argv: list[str]) -> int:
    """`post for-you-seen --id <n|all> --sender L`: the web server marks a row (or all) seen → the server's JSON on stdout, exit 0."""
    opt = _opts(argv, ("id", "sender"), FORYOU_SEEN_USAGE)
    if opt is None: return 1
    rid = opt.get("id", "").strip()
    if not (rid == "all" or (rid.isascii() and rid.isdigit())):
        print(FORYOU_SEEN_USAGE, file=sys.stderr); return 1
    body = {"id": rid if rid == "all" else int(rid)}
    if opt.get("sender", "").strip(): body["sender"] = opt["sender"].strip()
    return _post_json("for-you/seen", body, "not marked seen", 30.0)


INBOX_HOLD_USAGE = "usage: client.py post inbox-hold <key> [<key> ...] [--kind msg|hub] [--minutes N]   (the keys: the session's transcript id and its name)"
INBOX_RELEASE_USAGE = "usage: client.py post inbox-release <key> [<key> ...] [--kind msg|hub]"


def _inbox_keys(argv: list[str], names: tuple[str, ...], usage: str) -> tuple[list[str], dict] | None:
    """Positional keys and `--name value` options of an inbox hold call → (keys, options); None (the usage on stderr) when a value is missing, a key is empty or none is given."""
    a, opt = list(argv), {}
    for k in names:
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{usage}", file=sys.stderr); return None
            opt[k] = a[i + 1]; del a[i:i + 2]
    if not a or any(not x.strip() or x.startswith("--") for x in a): print(usage, file=sys.stderr); return None
    return [x.strip() for x in a], opt


def inbox_hold(argv: list[str]) -> int:
    """`post inbox-hold <key>... [--kind K] [--minutes N]`: hold a session's inbox on the server → the server's JSON on stdout, exit 0; 1 and the reason on stderr when refused, misused or not reached."""
    got = _inbox_keys(argv, ("kind", "minutes"), INBOX_HOLD_USAGE)
    if got is None: return 1
    keys, opt = got
    body: dict = {"keys": keys}
    if opt.get("kind"): body["kinds"] = [opt["kind"]]
    if opt.get("minutes"): body["minutes"] = opt["minutes"]
    if _CALL.get("every"): return _post_all("inbox-hold", body, "hold not made", 30.0)
    return _post_json("inbox-hold", body, "hold not made", 30.0)


def inbox_release(argv: list[str]) -> int:
    """`post inbox-release <key>... [--kind K]`: lift a hold on a session's inbox → the server's JSON on stdout, exit 0; 1 and the reason on stderr when refused, misused or not reached."""
    got = _inbox_keys(argv, ("kind",), INBOX_RELEASE_USAGE)
    if got is None: return 1
    keys, opt = got
    body: dict = {"keys": keys}
    if opt.get("kind"): body["kinds"] = [opt["kind"]]
    if _CALL.get("every"): return _post_all("inbox-release", body, "hold not lifted", 30.0)
    return _post_json("inbox-release", body, "hold not lifted", 30.0)


def state_set(argv: list[str]) -> int:
    """`post state ...`: retired (no state to set or clear), so nothing is sent: the refusal that names what update takes instead → stderr, exit 1."""
    print(_retired.client_refusal(_cfg.owner()), file=sys.stderr)
    return 1


QUESTION_USAGE = ('usage: client.py post question --project <key|id|slug> --ask "<ask line>" --subject "<subject>" --request-id <token> '
                  '[--option "<label>=<line>" ...] [--recommended <label>] [--sender <label>] [--test] [--board <name>]   (the question on stdin; --board: the board it is filed on, this machine\'s own without it)')


def question(argv: list[str], timeout: float = 60.0, text: str | None = None) -> int:
    """A script files a question for the owner as a needs=decision item (the text on stdin) -> exit 0 and the item's id on stdout; 1 and the
    reason on stderr when refused, not reached or misused."""
    a, opt, options = list(argv), {}, []
    test = "--test" in a            # a proof's or a live check's question: the item is marked test, so no person's list, count, notice or Slack post shows it
    a = [x for x in a if x != "--test"]
    for k in ("project", "ask", "sender", "subject", "recommended", "option", "request-id"):
        while "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{QUESTION_USAGE}", file=sys.stderr); return 1
            if k == "option": options.append(a[i + 1])
            else: opt[k] = a[i + 1]
            del a[i:i + 2]
    if a or not opt.get("project", "").strip() or not opt.get("ask", "").strip() or not opt.get("request-id", "").strip():
        print(QUESTION_USAGE, file=sys.stderr); return 1
    opts = []
    for o in options:
        label, eq, line = o.partition("=")
        if not eq or not label.strip() or not line.strip():
            print(f'--option "{o[:60]}" is not <label>=<line>\n{QUESTION_USAGE}', file=sys.stderr); return 1
        opts.append({"label": label.strip(), "line": line.strip(), "recommended": False})
    rec = opt.get("recommended", "").strip()
    if rec:
        hit = [x for x in opts if x["label"].lower() == rec.lower()]
        if not hit: print(f'--recommended "{rec}" is none of the --option labels\n{QUESTION_USAGE}', file=sys.stderr); return 1
        hit[0]["recommended"] = True
    text = sys.stdin.read() if text is None else text
    if not text.strip(): print("the question's text is empty: write it on stdin\n" + QUESTION_USAGE, file=sys.stderr); return 1
    body = {"project": opt["project"], "ask": opt["ask"], "text": text, "sender": opt.get("sender", "").strip(), "subject": opt.get("subject", "").strip()}
    body["request_id"] = opt["request-id"].strip()
    if opts: body["options"] = opts
    if test: body["test"] = True
    status, d = post("question", body, timeout)
    if status != 200 or not isinstance(d, dict) or not d.get("item"):
        print(f"stackshot: question not filed [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d["item"]); return 0


QUESTION_CLOSE_USAGE = 'usage: client.py post question-close --request-id <token> [--reason "<why>"] [--sender <label>]'


def question_close(argv: list[str], timeout: float = 60.0) -> int:
    """A script retires the question it filed with `post question` (found by the same sender and request id) -> exit 0 and "<item> closed", "<item> already closed" or "no question for that
    token; nothing closed" on stdout; 1 and the reason on stderr when refused, not reached or misused."""
    opt = _opts(argv, ("request-id", "reason", "sender"), QUESTION_CLOSE_USAGE)
    if opt is None: return 1
    rid, reason, sender = opt.get("request-id", "").strip(), opt.get("reason", "").strip(), opt.get("sender", "").strip()
    if not rid: print(QUESTION_CLOSE_USAGE, file=sys.stderr); return 1
    body = {"request_id": rid}
    if reason: body["reason"] = reason
    if sender: body["sender"] = sender
    status, d = post("question-close", body, timeout)
    if _CALL.get("cli") and not _CALL.get("board") and status == 200 and isinstance(d, dict) and not d.get("item"): status, d = _question_elsewhere(body, timeout, status, d)      # the board answered "no question for that token": it may have been filed on another board
    if status != 200 or not isinstance(d, dict) or not d.get("note"):
        print(f"stackshot: question not closed [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d["note"]); return 0


TERMINAL_PROMPT_USAGE = ('usage: client.py post terminal-prompt open --session <name|id> --question "<one line, at most 200 characters>" --sender <label>\n'
                         '       client.py post terminal-prompt clear --session <name|id> --sender <label>')
TERMINAL_PROMPT_Q_MAX = 200


def terminal_prompt(argv: list[str], timeout: float = 60.0) -> int:
    """`post terminal-prompt open|clear --session S [--question Q] --sender L`: sala says a pane waits in its terminal (open: one item in the Your move list of the member whose `agents` list holds the session, else the first member, a second open
    for the session changes its question) or has stopped waiting (clear: the item closes, no item open is no error) -> exit 0 (open prints the item's id); 1 and the reason on
    stderr when refused, not reached or misused."""
    verb = argv[0] if argv else ""
    if verb not in ("open", "clear"): print(TERMINAL_PROMPT_USAGE, file=sys.stderr); return 1
    opt = _opts(argv[1:], ("session", "question", "sender") if verb == "open" else ("session", "sender"), TERMINAL_PROMPT_USAGE)
    if opt is None: return 1
    session, sender, question = opt.get("session", "").strip(), opt.get("sender", "").strip(), opt.get("question", "").strip()
    if not session or not sender or (verb == "open" and not question):
        print(TERMINAL_PROMPT_USAGE, file=sys.stderr); return 1
    if verb == "open" and ("\n" in question or "\r" in question):
        print("the question must be one line: shorten it, the pane has the rest\n" + TERMINAL_PROMPT_USAGE, file=sys.stderr); return 1
    if verb == "open" and len(question) > TERMINAL_PROMPT_Q_MAX:
        print(f"the question is {len(question)} characters and at most {TERMINAL_PROMPT_Q_MAX} are taken: shorten it, the pane has the rest\n" + TERMINAL_PROMPT_USAGE, file=sys.stderr); return 1
    body = {"action": verb, "session": session, "sender": sender}
    if verb == "open": body["question"] = question
    status, d = post("terminal-prompt", body, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: terminal prompt not {'opened' if verb == 'open' else 'cleared'} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    if verb == "open": print(d.get("item") or ""); return 0 if d.get("item") else 1
    return 0


JOB_GAP_USAGE = ('usage: client.py post job-gap open <timer> <code> --repo <owner/name> [--project <page>] [--detail "<text, at most 600 characters>"] [--sender <label>] [--board <name>]\n'
                 '       client.py post job-gap clear <timer> <code> [--sender <label>] [--board <name>]')
JOB_GAP_DETAIL_MAX = 600


def job_gap(argv: list[str], timeout: float = 60.0) -> int:
    """`post job-gap open <timer> <code> --repo R [--project P] [--detail T] [--sender L]` / `clear <timer> <code> [--sender L]`: sala's job-gap watcher says a timer or service of the host has a gap
    (open: one board item per timer and code, moved by the builder of the repo's project; a repeat open answers the same item) or that the gap is fixed (clear: the item closes, none open is
    no error) -> exit 0 (open prints the item's id, clear the ids it closed). --project is read by the client only, to pick the board that holds that project (it is not sent); a clear that closed nothing on this machine's own board is tried on each other board kept here. 1 and the reason on stderr when refused, not reached or misused."""
    verb = argv[0] if argv else ""
    if verb not in ("open", "clear"): print(JOB_GAP_USAGE, file=sys.stderr); return 1
    if len(argv) < 3 or argv[1].startswith("--") or argv[2].startswith("--"): print(JOB_GAP_USAGE, file=sys.stderr); return 1
    timer, code = argv[1].strip(), argv[2].strip()
    opt = _opts(argv[3:], ("repo", "project", "detail", "sender") if verb == "open" else ("sender",), JOB_GAP_USAGE)
    if opt is None: return 1
    repo, detail, sender = opt.get("repo", "").strip(), opt.get("detail", "").strip(), opt.get("sender", "").strip()
    if not timer or not code or (verb == "open" and not repo):
        print(("--repo <owner/name> is required: the repository that holds the job's script\n" if verb == "open" and timer and code else "") + JOB_GAP_USAGE, file=sys.stderr); return 1
    if len(detail) > JOB_GAP_DETAIL_MAX:
        print(f"the detail is {len(detail)} characters and at most {JOB_GAP_DETAIL_MAX} are taken: shorten it\n" + JOB_GAP_USAGE, file=sys.stderr); return 1
    body = {"action": verb, "timer": timer, "code": code}
    if sender: body["sender"] = sender
    if verb == "open":
        body["repo"] = repo
        if detail: body["detail"] = detail
    status, d = post("job-gap", body, timeout)
    if verb == "clear" and not _CALL.get("board") and not (status == 200 and isinstance(d, dict) and d.get("cleared")): status, d = _ok_elsewhere(body, timeout, status, d, "job-gap", "cleared")      # the item may sit on another board (the gap's repo is not this one's)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: job gap not {'opened' if verb == 'open' else 'cleared'} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    if verb == "open":
        if not d.get("item"): print("stackshot: job gap not opened [200] the server answered no item id", file=sys.stderr); return 1
        if d.get("fallback"): print(f"stackshot: {d.get('project')} lists no builder, so {d.get('item')} is with {d.get('mover')}, its front agent", file=sys.stderr)
        print(d["item"]); return 0
    for gid in d.get("cleared") or []: print(gid)
    if not d.get("cleared"): print(f"stackshot: {d.get('note') or 'no open item for that gap; nothing was closed'}", file=sys.stderr)
    return 0


JOB_USAGE = ('usage: client.py post job put <name> [--class user|operations|server] [--trigger repeating|on-demand|one-off] [--job-board <board>] [--author <member>] [--member <member>] [--runs-as <agent>]\n'
             '                           [--schedule <expr> ...] [--description <text>] [--description-ko <text>] [--lane <lane>] [--project <page>] [--repo <dir>] [--script <path>] [--args <text>] [--sign-in <name> ...]\n'
             '                           [--archived yes|no] [--machine <host>] [--scope user|system | --account <user>] [--enabled yes|no [--switched-by <name>]] [--board <name>]\n'
             '       client.py post job remove <name> [--machine <host>] [--board <name>]\n'
             '       client.py get jobs [--machine <host> | --all] [--json] [--board <name>]\n'
             '       client.py get job-drift [--json] [--board <name>]')
JOB_PUT_FLAGS = {"--class": "class", "--trigger": "trigger", "--job-board": "board", "--author": "author", "--member": "member", "--runs-as": "runs_as", "--description": "description",
                 "--description-ko": "description_ko", "--lane": "lane", "--project": "project", "--repo": "repo", "--script": "script", "--args": "args", "--switched-by": "switched_by"}
JOB_LIST_FLAGS = {"--schedule": "schedule", "--sign-in": "sign_ins"}
JOB_BOOL_FLAGS = {"--archived": "archived", "--enabled": "enabled"}


def _this_host() -> str:
    return socket.gethostname().split(".")[0].lower()


def job(argv: list[str], timeout: float = 20.0) -> int:
    """`post job put|remove <name> ...`: write the record of one scheduled job (the server's rules: registry/jobs.py) -> exit 0 and one line per thing said; 1 and the reason on stderr when refused, not reached or misused.
    `here` (this host, the caller's account) is where a new job goes when the call names no machine or account. --job-board is the job's board (--board is the board the call goes to)."""
    verb = argv[0] if argv else ""
    if verb not in ("put", "remove") or len(argv) < 2 or argv[1].startswith("--"): print(JOB_USAGE, file=sys.stderr); return 1
    body: dict = {"action": verb, "name": argv[1]}
    scope, flags = "", argv[2:]
    for i in range(0, len(flags), 2):
        flag, value = flags[i], flags[i + 1] if i + 1 < len(flags) else None
        if value is None or (verb == "remove" and flag != "--machine"): print(JOB_USAGE, file=sys.stderr); return 1
        if flag == "--machine" and not value.strip(): print("stackshot: --machine is empty; name a machine, or leave the flag out", file=sys.stderr); return 1
        if flag in ("--machine", "--account"): body[flag[2:]] = value
        elif flag == "--scope": scope = value
        elif flag in JOB_LIST_FLAGS: body.setdefault(JOB_LIST_FLAGS[flag], []).append(value)
        elif flag in JOB_BOOL_FLAGS and value in ("yes", "no"): body[JOB_BOOL_FLAGS[flag]] = value == "yes"
        elif flag in JOB_PUT_FLAGS: body[JOB_PUT_FLAGS[flag]] = value
        else: print(JOB_USAGE, file=sys.stderr); return 1
    if scope not in ("", "user", "system") or (scope and "account" in body) or ("switched_by" in body and "enabled" not in body): print(JOB_USAGE, file=sys.stderr); return 1
    if scope: body["account"] = "root" if scope == "system" else getpass.getuser()
    if verb == "put": body["here"] = {"machine": _this_host(), "account": getpass.getuser()}
    status, d = post("job", body, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: job not {'recorded' if verb == 'put' else 'removed'} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    on = f" from {body['machine'].lower()}" if "machine" in body else ""
    if verb == "remove":
        print(f"removed {argv[1]}{on}" if d.get("removed") else f"no record of {argv[1]}{on}"); return 0
    r = d.get("job") or {}
    said = [f"class {r.get('class')}", *(f"{word} {r[k]}" for word, k in (("board", "board"), ("member", "member"), ("runs as", "runs_as")) if r.get(k)),
            "on " + " ".join(f"{m['machine']}/{m['account']}" for m in r.get("machines") or [])]
    print(f"{'recorded' if d.get('created') else 'updated'} {r.get('name')}: {', '.join(said)}")
    for note in d.get("notes") or []: print(note)
    return 0


def _job_records(machine: str) -> tuple[list | None, str]:
    status, body = get("jobs", machine=machine)
    if status != 200: return None, f"[{status}] {body}"
    try: return list(json.loads(body)["jobs"]), ""
    except (ValueError, KeyError, TypeError): return None, "the server's answer is not the jobs record"


def jobs_list(argv: list[str]) -> int:
    """`get jobs [--machine H | --all] [--json]`: the records of this machine (or of H, or of every machine), one line each.
    --json: `{"jobs": [...]}`, each record with every field as the server answers it, but `member` and `member_now` in lower case (the same member: names match without case)."""
    as_json, argv = "--json" in argv, [x for x in argv if x != "--json"]
    if argv not in ([], ["--all"]) and not (len(argv) == 2 and argv[0] == "--machine"): print(JOB_USAGE, file=sys.stderr); return 1
    rows, why = _job_records("" if argv == ["--all"] else argv[1] if argv else _this_host())
    if rows is None: print(f"stackshot: jobs not read {why}"[:1200], file=sys.stderr); return 1
    if as_json: print(json.dumps({"jobs": [{**r, **{k: r[k].lower() for k in ("member", "member_now") if r.get(k)}} for r in rows]}, ensure_ascii=False)); return 0
    for r in rows:
        member = f"{r['member_now'] or 'nobody'} (was {r['member']})" if r.get("member_left") else r["member"]
        runs_as = r["runs_as"] + " (not an agent of the board)" if r.get("runs_as_gone") else r["runs_as"]
        for m in r["machines"]:
            state = "archived" if r["archived"] else "enabled" if m["enabled"] else "disabled"
            print("\t".join(x or "-" for x in (m["machine"], m["account"], r["name"], r["class"], r["trigger"], r["board"], member, runs_as, ", ".join(r["schedule"] or []), state, r["description"])))
    if not rows: print("no job is recorded")
    return 0


OUTSIDE_USAGE = ('usage: client.py post outside-agent put <name> [--product <text>] [--board <name>]\n'
                 '       client.py post outside-agent end <name> [--board <name>]\n'
                 '       client.py get outside-agents [--json] [--board <name>]')


def outside_agent(argv: list[str], timeout: float = 20.0) -> int:
    """`post outside-agent put|end <name>`: register an agent the token's member brings from outside the instance, or end it (the server's rules: registry/outside_agents.py) -> exit 0; 1 and the reason on stderr when refused, not reached or misused."""
    verb, name, rest = (argv[0], argv[1], argv[2:]) if len(argv) > 1 else ("", "", [])
    if verb not in ("put", "end") or name.startswith("--") or rest and (verb == "end" or len(rest) != 2 or rest[0] != "--product"): print(OUTSIDE_USAGE, file=sys.stderr); return 1
    status, d = post("outside-agent", {"action": verb, "name": name, **({"product": rest[1]} if rest else {})}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: outside agent not {'registered' if verb == 'put' else 'ended'} [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    if verb == "end":
        print(f"ended {name}" if d.get("ended") else f"{name} was ended already"); return 0
    r = d.get("agent") or {}
    print(f"{'registered' if d.get('created') else 'updated'} {r.get('name')}: {r.get('product')}, acts for {r.get('member')}")
    return 0


def outside_agents_list(argv: list[str]) -> int:
    """`get outside-agents [--json]`: the outside agents the token's member may see, one tab-separated line each (name, product, member, in use | ended | the name is an agent's of this instance)."""
    if argv not in ([], ["--json"]): print(OUTSIDE_USAGE, file=sys.stderr); return 1
    status, body = get("outside-agents")
    if status != 200: print(f"stackshot: outside agents not read [{status}] {body}"[:1200], file=sys.stderr); return 1
    try: rows = list(json.loads(body)["agents"])
    except (ValueError, KeyError, TypeError): print("stackshot: the server's answer is not the record of outside agents", file=sys.stderr); return 1
    if argv: print(json.dumps({"agents": rows}, ensure_ascii=False)); return 0
    for r in rows:
        state = "ended" if r["ended"] else "no effect: an agent of this instance has the name" if r.get("taken_inside") else "in use" if r.get("taken_inside") is False else "in use (not checked against the names of this instance)"
        print("\t".join((r["name"], r["product"], r["member"], state)))
    if not rows: print("no outside agent is registered")
    return 0


def job_drift_check(argv: list[str]) -> int:
    """`get job-drift [--json]`: this machine's installed timers (the caller's account and the system's) against the record -> exit 0 none, 3 drift (one line each), 1 not checked.
    A job this machine cannot check (`not-checked`) is listed and is not drift."""
    if argv not in ([], ["--json"]): print(JOB_USAGE, file=sys.stderr); return 1
    from stackshot.fleet import job_drift as _drift
    machine, account = _this_host(), getpass.getuser()
    rows, why = _job_records(machine)
    if rows is None: print(f"stackshot: job drift not checked {why}"[:1200], file=sys.stderr); return 1
    timers = _drift.under_users(rows, _drift.installed(_drift.USER_DIR, _drift.SYSTEM_DIR, account), _drift.SYSTEM_DIR)
    every = _drift.drift(rows, timers, (account, "root"))
    found, unread = [x for x in every if x[0] != "not-checked"], [x for x in every if x[0] == "not-checked"]
    others = sorted({m["account"] for r in rows for m in r["machines"] if (m["account"], r["name"]) not in timers} - {account, "root"})
    if others: print(f"stackshot: not checked here: the jobs of {', '.join(others)} (run it as that account)", file=sys.stderr)
    if argv: print(json.dumps({"machine": machine, "timers": len(timers), "drift": [dict(zip(("kind", "account", "name", "detail"), x)) for x in found], "not_checked": others, "unread": [{"account": who, "name": name} for _, who, name, _ in unread]}, ensure_ascii=False))
    else:
        for kind, who, name, detail in every: print(f"{kind}\t{who}/{name}\t{detail}")
        print(f"{len(timers)} timers on {machine}, {len(found)} drift" + (f", {len(unread)} not checked" if unread else ""))
    return 3 if found else 0


CATCH_USAGE = ('usage: client.py post catch - < catch.json     (one JSON object: hook, id, t, pane, kind, and sender, outcome, first)\n'
               '       client.py post catch --hook <name> --id <id> --t <ISO time with offset> --pane <session> --kind <kind> [--sender <raw sender>] [--outcome <text>] [--first <text>]')


def catch(argv: list[str], timeout: float = 20.0, text: str | None = None) -> int:
    """`post catch -` (the fields as one JSON object on stdin) or `post catch --hook H --id I --t T --pane P --kind K [--sender S] [--outcome O] [--first F]` (a flag wins over the JSON): a hook's catch of a turn that
    signed off with a no-ask phrase after a trigger-started turn, sent to the server's catch log -> exit 0 and "ok" or "duplicate" on stdout; 1 and the reason on stderr when refused, not reached or misused."""
    a = list(argv)
    from_stdin = "-" in a
    a = [x for x in a if x != "-"]
    opt = _opts(a, ("hook", "id", "t", "pane", "kind", "sender", "outcome", "first"), CATCH_USAGE)
    if opt is None: return 1
    body: dict = {}
    if from_stdin:
        try: body = json.loads(sys.stdin.read() if text is None else text)
        except ValueError: print("the JSON on stdin does not parse: send one object\n" + CATCH_USAGE, file=sys.stderr); return 1
        if not isinstance(body, dict): print("the JSON on stdin is not an object\n" + CATCH_USAGE, file=sys.stderr); return 1
    body.update(opt)
    if not all(isinstance(body.get(k), str) and body[k].strip() for k in ("hook", "id", "t", "pane", "kind")):
        print("hook, id, t, pane and kind are required, as text\n" + CATCH_USAGE, file=sys.stderr); return 1
    status, d = post("catch", body, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: catch not recorded [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print("duplicate" if d.get("duplicate") else "ok"); return 0


ANCHOR_ADD_USAGE = ('usage: client.py post anchor-add - < anchors.json     (one JSON object: project, add (a list of 1 to 10 pull request or issue URLs), sender, and optionally items (a list of item ids))\n'
                    '       {"project": "projects/<slug>", "add": ["https://github.com/<owner>/<repo>/pull/<n>"], "items": ["<item id>"], "sender": "<the session or script>"}')


def anchor_add(argv: list[str], timeout: float = 20.0, text: str | None = None) -> int:
    """`post anchor-add -` (the fields as one JSON object on stdin): add anchors to a project, or to some of its open items, as the anchors tool's add does -> exit 0 and the server's text (the project's anchors
    as the tool lists them) on stdout; 1 and the reason on stderr when refused, not reached or misused. Only adds: this route takes no removal."""
    if argv != ["-"]: print(ANCHOR_ADD_USAGE, file=sys.stderr); return 1
    try: body = json.loads(sys.stdin.read() if text is None else text)
    except ValueError: print("the JSON on stdin does not parse: send one object\n" + ANCHOR_ADD_USAGE, file=sys.stderr); return 1
    if not isinstance(body, dict): print("the JSON on stdin is not an object\n" + ANCHOR_ADD_USAGE, file=sys.stderr); return 1
    add = body.get("add")
    if not all(isinstance(body.get(k), str) and body[k].strip() for k in ("project", "sender")) or not (isinstance(add, list) and add):
        print("project and sender are required, as text, and add as a non-empty list\n" + ANCHOR_ADD_USAGE, file=sys.stderr); return 1
    if _CALL.get("cli") and not _CALL.get("board"):      # no --board: the board that holds the JSON's project (the command line cannot name it: it is read from stdin here), else this machine's own, as ever
        held = _project_board(body["project"].strip())
        why = _activate(*held) if held else ""
        if why: print(f"stackshot: {why}", file=sys.stderr); return 1
    status, d = post("anchor-add", body, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: anchors not added [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d.get("result") or "ok"); return 0


AGENT_STATE_USAGE = "usage: client.py post agent-state --file <path>     (the file is the snapshot's JSON body, at most 1,000,000 bytes)"
AGENT_STATE_MAX = 1_000_000     # the server's limit for the body (stackshot/service/agent_state.py MAX_BYTES): a larger file is refused here, before anything is sent


def _one_line(text: str, tok: str = "", limit: int = 900) -> str:
    """`text` as one line: the secret `tok` taken out, every control character (a newline in a path, an escape) and every run of blanks collapsed to one space, cut at `limit`."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", _scrub(str(text), tok)).split())[:limit]


def _secret() -> str:
    """What this process sends as its Bearer, for taking it out of a text: the pass in use ($STACKSHOT_CLIENT_PASS for this machine's own board, $STACKSHOT_CLIENT_PASS_<BOARD> for another), else the token of the board called ("" when there is none)."""
    return _auth()[1]


def _post_file(what: str, noun: str, argv: list[str], usage: str, limit: int, timeout: float, stdin_ok: bool = False) -> int:
    """`post <what> --file <path>` for a verb whose whole body is one JSON file the caller wrote: the file's bytes go to `POST /client/<what>` exactly as they are, never parsed here. With `stdin_ok`, the path `-` is
    standard input (read the same way, to the same limit). Prints the server's answer as JSON and exits 0 (an answer `{"kept": "newer"}`, a list the server did not store, also puts the line `kept: the server holds a newer list` on stderr); 1 and one line on stderr for a file that is missing, unreadable, not a regular file (a folder, a pipe, a
    device) or over `limit` bytes (nothing is sent), a refusal (the server's reason), a server that is not reached ([0]) or a misuse (usage). A path or a server text in that line has control characters collapsed and
    this machine's token (or the pass in use) taken out."""
    opt = _opts(argv, ("file",), usage)
    if opt is None: return 1
    if not opt.get("file", "").strip(): print(usage, file=sys.stderr); return 1
    path, sec = opt["file"], _secret()
    from_stdin = stdin_ok and path == "-"
    def refuse(why: str) -> int: print(_one_line(f"stackshot: {noun} not sent: {'standard input' if from_stdin else path} {why}", sec), file=sys.stderr); return 1
    try:
        fd = 0 if from_stdin else os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))      # non-blocking: a pipe with no writer opens at once instead of waiting for one
    except OSError as e: return refuse(f"is not readable ({type(e).__name__})")
    try:
        if not from_stdin and not stat.S_ISREG(os.fstat(fd).st_mode): return refuse("is not a regular file")
        chunks, left = [], limit + 1
        while left > 0:
            chunk = os.read(fd, min(left, 1 << 20))
            if not chunk: break
            chunks.append(chunk); left -= len(chunk)
        data = b"".join(chunks)
    except OSError as e: return refuse(f"is not readable ({type(e).__name__})")
    finally:
        if not from_stdin: os.close(fd)
    if len(data) > limit: return refuse(f"is over the {limit}-byte limit")
    if _CALL.get("every"):      # `--board all`, or no flag on a machine with more than one board (agent-state): the same bytes to every board, each with its own token
        boards: dict[str, dict] = {}
        for name, st, ans in _on_each_board(lambda: post(what, {}, timeout, raw=data)):
            boards[name] = {"status": st, "result": ans} if st == 200 and isinstance(ans, dict) else {"status": st, "error": _one_line(_fail_text(ans), sec, 200)}
        bad = [n for n, v in boards.items() if v["status"] != 200]
        print(json.dumps({"ok": not bad, "boards": boards}, ensure_ascii=False))
        if bad: print(_one_line(f"stackshot: {noun} not sent to: {', '.join(bad)}", sec), file=sys.stderr)
        return 1 if bad else 0
    status, d = post(what, {}, timeout, raw=data)
    if status != 200 or not isinstance(d, dict):
        err = d.get("error") if isinstance(d, dict) else None
        reason = _one_line(err, sec) if err else _one_line(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False, default=str), sec, 200)      # no `error` key: the body's first 200 characters
        print(_one_line(f"stackshot: {noun} not sent [{status}] {reason}", sec), file=sys.stderr); return 1
    if d.get("kept") == "newer": print("kept: the server holds a newer list", file=sys.stderr)      # answered 200 but not stored: said once on stderr, exit 0 (the answer is still printed)
    print(json.dumps(d, ensure_ascii=False)); return 0      # (an answer of {"kept": "newer"} also said its line on stderr above)


def agent_state(argv: list[str], timeout: float = 60.0) -> int:
    """`post agent-state --file <path>`: the fleet's session manager pushes which registered agents are busy and which idle, this machine's agents in one JSON file that REPLACES its last snapshot
    (`POST /client/agent-state`). The file's bytes go to the server as they are, never parsed here. Prints the server's answer ({"ok": true, "agents": N}) and exits 0; 1 and one line on stderr
    for a file that is missing, unreadable, not a regular file (a folder, a pipe, a device) or over the limit (nothing is sent), a refusal (the server's reason), a server that is not reached ([0]) or a
    misuse (usage). A path or a server text in that line has control characters collapsed and this machine's token taken out."""
    return _post_file("agent-state", "agent state", argv, AGENT_STATE_USAGE, AGENT_STATE_MAX, timeout)


SESSION_STATE_USAGE = "usage: client.py post session-state --file <path>     (the file is the report's JSON body, at most 64,000 bytes; STACKSHOT_CLIENT_PASS holds the VM's agent key)"
SESSION_STATE_MAX = 64_000     # the server's limit for the body (stackshot/service/session_state.py MAX_BYTES): a larger file is refused here, before anything is sent


def session_state(argv: list[str], timeout: float = 60.0) -> int:
    """`post session-state --file <path>`: a board's agents VM reports the state of its own sessions (`POST /client/session-state`), with its agent key as the pass ($STACKSHOT_CLIENT_PASS), never printed. The file's
    bytes go to the server as they are. Prints the server's answer and exits 0; 1 and one line on stderr otherwise (see `_post_file`)."""
    return _post_file("session-state", "session state", argv, SESSION_STATE_USAGE, SESSION_STATE_MAX, timeout)


MACHINES_USAGE = ("usage: client.py post machines --file <path>     (the file is the machine list's JSON body, at most 1,000,000 bytes; `--file -` or a bare `-` reads standard input)\n"
                  '       {"schema": 1, "written": <epoch s>, "machines": [{"name", "hostname", "letter", "ssh", "addresses": [...], "roles": ["sala-host" | "stackshot-host"], "retired": false, "sources": [...], optional: "online": true|false|null, "last_seen": <epoch s>|null, "versions": {...}|null, "checked": <epoch s>|null}], "not_read": [...]}\n'
                  '       the answer, with a "dropped" list naming a reading the server left out of a machine, is printed on stdout only; nothing is said on stderr for it')
MACHINES_BODY_MAX = 1_000_000     # the server's limit for the body (stackshot/service/machines_list.py MAX_BYTES): a larger file is refused here, before anything is sent


def machines(argv: list[str], timeout: float = 60.0) -> int:
    """`post machines --file <path>` (or `--file -`, or a bare `-`, for standard input): the fleet manager posts its machine list (`POST /client/machines`), which the server keeps as the last good list. The file's
    bytes go to the server as they are, never parsed here. Prints the server's answer ({"ok": true, "machines": N}) and exits 0, with one line on stderr, `kept: the server holds a newer list`, when the answer is {"ok": true, "kept": "newer"} (the list was not stored); 1 and one line on stderr for a file that is missing, unreadable, not a regular
    file or over 1,000,000 bytes (nothing is sent), a refusal (the server's reason: 400 a body that does not fit, 413 a body over the limit), a server that is not reached ([0]) or a misuse (usage)."""
    return _post_file("machines", "machine list", ["--file", "-"] if argv == ["-"] else argv, MACHINES_USAGE, MACHINES_BODY_MAX, timeout, stdin_ok=True)


OWNER_USAGE = "usage: client.py post owner claim <session> | set <session> <epoch> <machine> [owned|moving] | rename <session> <epoch> <new name> | release <session> <epoch>"


def owner(argv: list[str], timeout: float = 20.0) -> int:
    """`post owner …`: one change of a session's owner record (fleet/owners.py). → 0 done (the answer's JSON printed), 3 the server refused, 1 no answer, 2 misuse (nothing sent)."""
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    if op == "claim" and len(rest) == 1:
        body = {"op": op, "name": rest[0]}
    elif op == "set" and len(rest) in (3, 4) and rest[1].isdigit():
        body = {"op": op, "name": rest[0], "epoch": int(rest[1]), "to": rest[2], "state": rest[3] if len(rest) == 4 else "owned"}
    elif op == "rename" and len(rest) == 3 and rest[1].isdigit():
        body = {"op": op, "name": rest[0], "epoch": int(rest[1]), "new": rest[2]}
    elif op == "release" and len(rest) == 2 and rest[1].isdigit():
        body = {"op": op, "name": rest[0], "epoch": int(rest[1])}
    else:
        print(OWNER_USAGE, file=sys.stderr); return 2
    status, ans = post("owner", body, timeout)
    if status == 200:
        print(json.dumps(ans)); return 0
    why = ans.get("error") if isinstance(ans, dict) else ans
    print(f"stackshot: owner record not written [{status}] {str(why)[:300]}", file=sys.stderr)
    return 3 if status in (400, 403, 409) else 1


JOB_FAILED_USAGE = "usage: client.py job-failed <unit> <host> <ISO-Z time of the failing run, 2026-11-23T02:15:00Z> <project: a page key, a scope/project label, or - for none>"
JOB_OK_USAGE = "usage: client.py job-ok <unit> <host> <ISO-Z time of the successful run, 2026-11-23T02:15:00Z>"


def _on_board(name: str, what: str, body: dict, timeout: float, refused: tuple | None) -> tuple:
    """`post(what, body)` to the other board `name` kept on this machine, with that board's address and token → (status, answer); `refused` (the answer already had) when this machine cannot call it, else (0, why). The calls that follow go where they went before."""
    other = _boards()[2].get(name)
    was = dict(_CALL)
    try:
        why = _activate(name, other) if other is not None else f"no board named {name} on this machine"
        if why: print(f"stackshot: {what} not sent to board {name}: {why}"[:400], file=sys.stderr); return refused or (0, why)
        return post(what, body, timeout)
    finally:
        _CALL.clear(); _CALL.update(was)


def _ok_elsewhere(body: dict, timeout: float, status: int, d, what: str = "job-ok", key: str = "closed") -> tuple:
    """A job-ok (or a job-gap clear: `what`, its ids under `key`) that closed nothing on this machine's own board is sent to each other board kept here too (the item sits on the board of its project, which the call does not name; none open there is a no-op) → (200, {key: ids}) with the ids those boards closed, else the own board's (status, answer).
    When nothing was closed anywhere and a board was not reached or answered an error, that board's (status, error) stands in for the own board's 200: the command fails, and its caller sends it again."""
    closed: list = []; failed = None
    for name in sorted(_boards()[2]):
        st, got = _on_board(name, what, body, timeout, (200, {}))     # a board with no address or token on this machine is skipped, not failed: sending again would not reach it
        if st == 200 and isinstance(got, dict): closed += [str(x) for x in got.get(key) or []]
        elif st != 200:
            why = got.get("error") if isinstance(got, dict) else got
            print(f"stackshot: {what} not sent to board {name} [{st}] {why}"[:400], file=sys.stderr)
            failed = failed or (st, {"error": f"board {name}: {why}"})
    if closed: return 200, {key: closed}
    return failed if failed and status == 200 else (status, d)


def _question_elsewhere(body: dict, timeout: float, status: int, d) -> tuple:
    """A question-close that the own board answered "no question for that token" (a 200 with no item: the one answer that says the token is unknown there; a refusal, an unreached board or an item already closed is never tried elsewhere)
    is sent to each other board kept here, in name order → the first answer that names an item (closed now or already closed), else the own board's (status, answer). A board that cannot be called, or answers an error, is said on stderr and skipped."""
    for name in sorted(_boards()[2]):
        st, got = _on_board(name, "question-close", body, timeout, None)
        if st == 200 and isinstance(got, dict):
            if got.get("item") and got.get("note"): return st, got
        elif st != 200: print(f"stackshot: question-close not sent to board {name} [{st}] {got.get('error') if isinstance(got, dict) else got}"[:400], file=sys.stderr)
    return status, d


def _job_alert(what: str, argv: list[str], keys: tuple[str, ...], usage: str, timeout: float) -> int:
    """`job-failed <unit> <host> <time> <project>` / `job-ok <unit> <host> <time>`: positional only (a project of `-` is a value, never an option) -> exit 0 (job-failed prints the item's id, job-ok the ids it
    closed, none when none was open), 1 and the reason on stderr when refused, not reached or misused."""
    if len(argv) != len(keys) or any(not a.strip() for a in argv): print(usage, file=sys.stderr); return 1
    body = dict(zip(keys, (a.strip() for a in argv)))
    status, d = post(what, body, timeout)
    if what == "job-failed" and status == 409 and isinstance(d, dict) and d.get("board"): status, d = _on_board(str(d["board"]), what, dict(body, project=str(d.get("project") or body["project"])), timeout, (status, d))      # the project's live page is another board's: the call goes there, once, under its key there
    if what == "job-ok" and not _CALL.get("board") and not (status == 200 and isinstance(d, dict) and d.get("closed")): status, d = _ok_elsewhere(body, timeout, status, d)      # the item may sit on another board (the job's project is not this one's)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: {what} not sent [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    if what == "job-failed":
        if d.get("action") == "pending": print(f"stackshot: job-failed noted, no item yet ({d.get('failures')} failed run(s) so far): the item opens if the unit stays failed past its grace period", file=sys.stderr); return 0
        if not d.get("item"): print("stackshot: job-failed not filed [200] the server answered no item id", file=sys.stderr); return 1
        if d.get("fallback"): print(f"stackshot: {d['item']} is with {d.get('mover')}: the job's project was not its own builder's", file=sys.stderr)
        print(d["item"]); return 0
    for gid in d.get("closed") or []: print(gid)
    if not d.get("closed") and "older" in str(d.get("note") or ""): print(f"stackshot: {d['note']}", file=sys.stderr)
    return 0


def job_failed(argv: list[str], timeout: float = 30.0) -> int:
    return _job_alert("job-failed", argv, ("unit", "host", "time", "project"), JOB_FAILED_USAGE, timeout)


def job_ok(argv: list[str], timeout: float = 30.0) -> int:
    return _job_alert("job-ok", argv, ("unit", "host", "time"), JOB_OK_USAGE, timeout)


ITEM_OPEN_USAGE = ('usage: client.py post item-open <kind>:<what> --project <key|id|slug> --subject "<action and object>" [--mover <agent>] --step "[<agent>: ]<what it does>" '
                   '--line "<fact>" [--line "<fact>" ...] [--sender <label>]')


def item_open(argv: list[str], timeout: float = 60.0) -> int:
    """`post item-open <marker> --project P --subject S [--mover M] --step "[M: ]..." --line L [--line L ...] [--sender L]`: a script asks for one board item for a background agent of a project
    (one open item per marker; a repeat answers the same item) -> exit 0 and the item's id on stdout; 1 and the reason on stderr when refused, not reached or misused."""
    if not argv or argv[0].startswith("--"): print(ITEM_OPEN_USAGE, file=sys.stderr); return 1
    marker, a, opt, lines = argv[0].strip(), list(argv[1:]), {}, []
    for k in ("project", "subject", "mover", "step", "line", "sender"):
        while "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{ITEM_OPEN_USAGE}", file=sys.stderr); return 1
            if k == "line": lines.append(a[i + 1])
            else: opt[k] = a[i + 1]
            del a[i:i + 2]
    if a or not marker or not all(opt.get(k, "").strip() for k in ("project", "subject", "step")) or not lines:
        print(ITEM_OPEN_USAGE, file=sys.stderr); return 1
    body = {"marker": marker, "project": opt["project"], "subject": opt["subject"], "step": opt["step"], "description": lines}
    if opt.get("mover", "").strip(): body["mover"] = opt["mover"]
    if opt.get("sender", "").strip(): body["sender"] = opt["sender"].strip()
    status, d = post("item-open", body, timeout)
    if status != 200 or not isinstance(d, dict) or not d.get("item"):
        print(f"stackshot: item not opened [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d["item"]); return 0


CONSENT_VERDICT_USAGE = ('usage: client.py post consent-verdict <item> --consent <the item id its consent record names> --verdict flag|notice --sender <the member or one of the member\'s agents> [--summary "<one short line>"]\n'
                         '       the member checked a personal source by hand (consent state B) and tells the shared item the verdict, nothing else; --summary only when the member ticked it for this request')


def consent_verdict(argv: list[str], timeout: float = 20.0) -> int:
    """`post consent-verdict <item> --consent C --verdict flag|notice --sender S [--summary T]`: the verdict of a member's own check of a personal source crosses to the shared item (a flag marks its wait arrived, a
    notice writes one timeline line); no source text goes, and a summary only where the member ticked it -> exit 0 and the server's line on stdout; 1 and the reason on stderr when refused, not reached or misused."""
    if not argv or argv[0].startswith("--"): print(CONSENT_VERDICT_USAGE, file=sys.stderr); return 1
    opt = _opts(list(argv[1:]), ("consent", "verdict", "sender", "summary"), CONSENT_VERDICT_USAGE)
    if opt is None: return 1
    if not argv[0].strip() or not all(opt.get(k, "").strip() for k in ("consent", "verdict", "sender")): print(CONSENT_VERDICT_USAGE, file=sys.stderr); return 1
    body = {"item": argv[0].strip(), "consent": opt["consent"].strip(), "verdict": opt["verdict"].strip(), "sender": opt["sender"].strip()}
    if "summary" in opt: body["summary"] = opt["summary"]
    status, d = post("consent-verdict", body, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: verdict not sent [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d.get("result") or "ok"); return 0


CONSENT_TWIN_USAGE = ('usage: client.py post consent-twin <item> --shared <shared board> --anchor <id> --source "<name>" --condition "<what>" --member <name> --project <page key> --sender <the member or one of the member\'s agents>\n'
                      '       on the member\'s personal board: keep the twin of a shared item whose consent is state A (a row of `get consents`); a repeat answers the twin that exists')


def consent_twin(argv: list[str], timeout: float = 30.0) -> int:
    """`post consent-twin <item> --shared B --anchor A --source S --condition C --member M --project P --sender X`: on a personal board, keep the twin of a shared item (state A row of `get consents`) -> exit 0 and
    "<twin id> made|exists" on stdout; 1 and the reason on stderr when refused, not reached or misused. The body's `state` is always A: the caller runs this for a row `get consents` returned, and the shared board stays the authority."""
    if not argv or argv[0].startswith("--"): print(CONSENT_TWIN_USAGE, file=sys.stderr); return 1
    names = ("shared", "anchor", "source", "condition", "member", "project", "sender")
    opt = _opts(list(argv[1:]), names, CONSENT_TWIN_USAGE)
    if opt is None: return 1
    if not argv[0].strip() or not all(opt.get(k, "").strip() for k in names): print(CONSENT_TWIN_USAGE, file=sys.stderr); return 1
    body = {"item": argv[0].strip(), "state": "A", "board": opt["shared"].strip(), **{k: opt[k].strip() for k in names if k != "shared"}}
    status, d = post("consent-twin", body, timeout)
    if status != 200 or not isinstance(d, dict) or not d.get("twin"):
        print(f"stackshot: twin not kept [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(f"{d['twin']} {'made' if d.get('made') else 'exists'}"); return 0


CONSENT_STOP_USAGE = ('usage: client.py post consent-stop <item> --consent <the item id its consent record names> --sender <the member or one of the member\'s agents> --board <shared board>\n'
                      '       the member stops a consent that is given (state A or B) on the shared item: nothing crosses after it, the item goes on, and the member\'s personal board drops its twin on its next `post consent-twin-end`')


def consent_stop(argv: list[str], timeout: float = 20.0) -> int:
    """`post consent-stop <item> --consent C --sender S`: the member stops a consent that is given -> exit 0 and the server's line on stdout; 1 and the reason on stderr when refused, not reached or misused."""
    if not argv or argv[0].startswith("--"): print(CONSENT_STOP_USAGE, file=sys.stderr); return 1
    opt = _opts(list(argv[1:]), ("consent", "sender"), CONSENT_STOP_USAGE)
    if opt is None: return 1
    if not argv[0].strip() or not all(opt.get(k, "").strip() for k in ("consent", "sender")): print(CONSENT_STOP_USAGE, file=sys.stderr); return 1
    status, d = post("consent-stop", {"item": argv[0].strip(), "consent": opt["consent"].strip(), "sender": opt["sender"].strip()}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: consent not stopped [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(d.get("result") or "ok"); return 0


CONSENT_TWIN_END_USAGE = ('usage: client.py post consent-twin-end --shared <shared board> --active <the item ids `get consents` lists now, comma-separated, or - for none> --sender <the member or one of the member\'s agents>\n'
                          '       on the member\'s personal board: end the twins of that shared board whose item is not in the list (closed, stopped, told its verdict); log-only until [consent] end_twins_from is reached')


def consent_twin_end(argv: list[str], timeout: float = 60.0) -> int:
    """`post consent-twin-end --shared B --active a1,a2|- --sender X`: on a personal board, end the twins whose shared item no longer holds a given consent -> exit 0 and one line per twin on stdout;
    1 and the reason on stderr when refused, not reached or misused. Run it with the list `get consents <member> --board B` gave just before."""
    opt = _opts(list(argv), ("shared", "active", "sender"), CONSENT_TWIN_END_USAGE)
    if opt is None: return 1
    if not all(opt.get(k, "").strip() for k in ("shared", "active", "sender")): print(CONSENT_TWIN_END_USAGE, file=sys.stderr); return 1
    act = [] if opt["active"].strip() == "-" else [x.strip() for x in opt["active"].split(",") if x.strip()]
    status, d = post("consent-twin-end", {"board": opt["shared"].strip(), "active": act, "sender": opt["sender"].strip()}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: twins not ended [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    for t in d.get("ended") or []: print(f"{t} ended")
    for t in d.get("would_end") or []:
        if t not in (d.get("ended") or []): print(f"{t} would end (log-only)")
    for f in d.get("failed") or []: print(f"{f.get('twin')} not ended: {f.get('why')}", file=sys.stderr)
    if not d.get("would_end"): print("no twin to end")
    return 0


ITEM_SYNC_USAGE = ('usage: client.py post item-sync <kind>:<what> open --project <key|id|slug> --subject "<action and object>" --mover <the person|the project\'s lead> --then <agent> --step "<what the mover does>" '
                   '--line "<fact>" [--line "<fact>" ...] [--sender <label>]\n'
                   '       client.py post item-sync <kind>:<what> refresh --line "<fact>" [--line "<fact>" ...] [--sender <label>]\n'
                   '       client.py post item-sync <kind>:<what> close [--reason "<why>"] [--sender <label>]')
ITEM_SYNC_OPTS = {"open": ("project", "subject", "mover", "then", "step", "line", "sender"), "refresh": ("line", "sender"), "close": ("reason", "sender")}


def item_sync(argv: list[str], timeout: float = 60.0) -> int:
    """`post item-sync <marker> open|refresh|close …`: a script keeps one board item in step with a condition it checks (open while it holds, refreshed on every run that still finds it, closed when it is gone)
    -> exit 0 and one line on stdout ("<item> opened | refreshed | closed", or that no item was open); 1 and the reason on stderr when refused, not reached or misused."""
    if len(argv) < 2 or argv[0].startswith("--") or argv[1] not in ITEM_SYNC_OPTS: print(ITEM_SYNC_USAGE, file=sys.stderr); return 1
    marker, verb, a, opt, lines = argv[0].strip(), argv[1], list(argv[2:]), {}, []
    for k in ITEM_SYNC_OPTS[verb]:
        while "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{ITEM_SYNC_USAGE}", file=sys.stderr); return 1
            if k == "line": lines.append(a[i + 1])
            else: opt[k] = a[i + 1]
            del a[i:i + 2]
    if a or not marker or (verb == "open" and not all(opt.get(k, "").strip() for k in ("project", "subject", "mover", "then", "step"))) or (verb != "close" and not lines):
        print(ITEM_SYNC_USAGE, file=sys.stderr); return 1
    body: dict = {"action": verb, "marker": marker}
    for k, v in opt.items():
        if v.strip(): body[k] = v
    if lines: body["description"] = lines
    status, d = post("item-sync", body, timeout)
    if status != 200 or not isinstance(d, dict) or not (d.get("item") or d.get("action") == "none"):
        print(f"stackshot: item not synced [{status}] {d.get('error') if isinstance(d, dict) else d}"[:1200], file=sys.stderr); return 1
    print(f"{d['item']} {d.get('note') or d.get('action')}" if d.get("item") else str(d.get("note") or f"no open item for {marker}; nothing was done")); return 0


PROJECT_ACTIVITY_USAGE = "usage: client.py project-activity [--json]"


def project_activity(argv: list[str], timeout: float = 20.0) -> int:
    """`project-activity [--json]`: per project the epoch of its newest anchor notice from outside and of its owner's newest input, as one line each
    ("<project key> <anchor|-> <owner|->") or, with --json, the server's {"projects": {key: {"anchor", "owner"}}} → exit 0 (nothing printed when no
    project has either time); 1 and the reason on stderr when the server is not reached or refuses (never an empty answer for a failure), 1 on misuse."""
    if any(a != "--json" for a in argv) or len(argv) > 1: print(PROJECT_ACTIVITY_USAGE, file=sys.stderr); return 1
    status, body = get("project-activity", timeout=timeout)
    try: rows = json.loads(body)["projects"] if status == 200 else None
    except Exception: rows = None
    if not isinstance(rows, dict): print(f"stackshot: project activity not read [{status}] {body}"[:600], file=sys.stderr); return 1
    if argv: print(json.dumps({"projects": rows}, ensure_ascii=False, sort_keys=True)); return 0
    for key in sorted(rows):
        r = rows[key] if isinstance(rows[key], dict) else {}
        print(key, *(r[k] if isinstance(r.get(k), int) and not isinstance(r.get(k), bool) else "-" for k in ("anchor", "owner")))
    return 0


def answer(item: str, timeout: float = 20.0) -> int:
    """The owner's latest board answer on an item, as the server's one line (<option label> TAB <text>) -> exit 0 (nothing printed while
    he has not answered), 1 when the item is not found, the server is not reached or the id is misused."""
    if not item.strip(): print("usage: client.py get answer <<board name>#N | sN | N> [--board <name>]", file=sys.stderr); return 1
    status, body = get("answer", item.strip(), timeout)
    if status != 200: print(f"stackshot: no answer read [{status}] {body}"[:600], file=sys.stderr); return 1
    if body.strip(): print(body.rstrip("\n"))
    return 0


SETUP_USAGE = 'usage: client.py setup-result --ok | --failed --step "<step name>" [--reason "<short text>"]'


def setup_result(argv: list[str], timeout: float = 20.0) -> int:
    """A provisioning script reports its run's end → exit 0 recorded, 1 refused, not reached or misused."""
    a, opt = list(argv), {}
    for k in ("step", "reason"):
        if "--" + k in a:
            i = a.index("--" + k)
            if i + 1 >= len(a): print(f"--{k} needs a value\n{SETUP_USAGE}"); return 1
            opt[k] = a[i + 1]; del a[i:i + 2]
    flags = [x for x in a if x in ("--ok", "--failed")]
    if len(flags) != 1 or len(a) != 1 or (flags[0] == "--failed" and not opt.get("step", "").strip()):
        print(SETUP_USAGE); return 1
    ok = flags[0] == "--ok"
    status, d = post("setup-result", {"ok": ok, "step": "" if ok else opt.get("step", ""), "reason": opt.get("reason", "")}, timeout)
    if status != 200 or not isinstance(d, dict):
        print(f"stackshot: setup result not recorded [{status}] {d.get('error') if isinstance(d, dict) else d}"[:600]); return 1
    s = d.get("setup") or {}
    print(f"stackshot: setup result recorded for {d.get('machine')}: " + ("ok" if s.get("ok") else f"failed at {s.get('step')}"))
    return 0


# ---------------------------------------------------------------------------- the hooks' verbs
REGISTRY = os.path.join(os.path.expanduser("~"), ".claude", "sessions")     # the CLI's own registry of live sessions


def os_user() -> str:
    """This machine's OS username, lowercased: the CLI makes its placeholder session names from it ("demo-3f"), so the server
    can tell one by its shape. Empty when it cannot be found."""
    try: return getpass.getuser().strip().lower()
    except Exception: return ""


def _hook_session() -> dict:
    """The session a hook runs in: the hook's JSON on stdin names its transcript id; the CLI's registry adds the rest."""
    try: payload = json.loads(sys.stdin.read() or "{}")
    except Exception: payload = {}
    sid = str(payload.get("session_id") or payload.get("sessionId") or "").lower()
    out = {"uuid": sid, "user": os_user()}
    best = None
    for f in glob.glob(os.path.join(os.environ.get("STACKSHOT_CLI_REGISTRY") or REGISTRY, "*.json")):
        try: r = json.load(open(f, encoding="utf-8"))
        except Exception: continue
        if str(r.get("sessionId") or "").lower() == sid and (best is None or float(r.get("updatedAt") or 0) > float(best.get("updatedAt") or 0)): best = r
    if best:
        out.update({"name": str(best.get("name") or ""), "name_source": str(best.get("nameSource") or ""), "bridge": str(best.get("bridgeSessionId") or ""),
                    "cli": str(best.get("version") or ""), "status": str(best.get("status") or "")})
    return out


def _drain_one(s: dict, left) -> bool:
    """The drain of the board the process is on now: print what waits for the session and confirm it to that same board. `left()`: the seconds of the budget still left, each call's timeout. False when the drain call itself
    did not answer 200 (its lines, if any, are not known to be taken)."""
    status, d = post("drain", {"uuid": s["uuid"], "name": s.get("name", "")}, left())
    ids = []
    for x in (d.get("deliveries") or []) if status == 200 and isinstance(d, dict) else []:
        print(x.get("text") or ""); ids += x.get("ids") or []
    if ids and left() > 0: post("ack", {"delivered": ids, "failed": []}, left())      # no time left: not confirmed, so offered again at the next prompt (at least once)
    return status == 200 and isinstance(d, dict)


DRAIN_BUDGET = 8.0      # seconds in all for every call of the drain, the own board's included: each call's timeout is what is left of it, and a board reached when none is left is named, not asked


def _drain_boards(s: dict, timeout: float) -> None:
    """`drain` for the session on every board this machine keeps. The own board drains as ever. Another board is asked first, by the read `get inbox-waiting`, whether anything waits for the session, and drained only when
    something does: the server's drain registers a session it does not know, and the session is not to be registered on a board it was never on. A board that says nothing waits is skipped; one that does not answer (or that is
    left when the budget is gone) is named in a line, never read as "nothing waits"."""
    end = time.monotonic() + DRAIN_BUDGET
    def left() -> float: return max(0.0, min(timeout, end - time.monotonic()))
    try: _drain_one(s, left)                  # the own board, as ever: a fault in listing the others never keeps its lines back
    except Exception: pass
    try: others = sorted(_boards()[2].items())
    except Exception: return
    keys = ",".join(k for k in (str(s.get("name") or "").strip(), s["uuid"]) if k)
    silent: list[str] = []
    was = dict(_CALL)
    try:
        for name, b in others:
            try:
                if left() < 0.2 or _activate(name, b): silent.append(name); continue
                status, body = get("inbox-waiting", keys, timeout=left())
                doc = json.loads(body) if status == 200 else None
                if not isinstance(doc, dict): silent.append(name); continue
                if doc.get("waiting") and not (left() > 0 and _drain_one(s, left)): silent.append(name)      # a line waits there and was not drained: named, not forgotten
            except Exception: silent.append(name)
    finally: _CALL.clear(); _CALL.update(was)
    if silent: print(f"[stackshot: no answer from the board {', '.join(silent)}: a line waiting there is not known, it is not nothing]")


def hook(verb: str, timeout: float = 4.0) -> int:
    """register · seen · drain, called from a session's hooks. Always 0: a hook must never stall or fail a session because
    the server is away."""
    try:
        s = _hook_session()
        if not s.get("uuid"): return 0
        if verb == "register": post("register", s, timeout)
        elif verb == "seen": post("seen", {"uuid": s["uuid"]}, timeout)
        elif verb == "drain":
            _drain_boards(s, timeout)
    except Exception:
        pass
    return 0


FILE_USAGE = ("usage: client.py file <item> <file id> [--out DIR] [--region x,y,w,h]   (<item> as `get item-record` takes it: <board name>#N, #N or N; <file id> the 32 hex characters between /files/ and the name in the address `get` lists under files:)")
FILE_MAX = 64 << 20          # bytes of a file this verb reads (the board keeps a file to 10 MB; this is a stop for a server that sends more)
FILE_COPY = 3 << 20          # bytes of one image file written as a copy (overview, tile or crop)
_FILE_ID = re.compile(r"[0-9a-f]{32}")


def _item_key(text: str) -> str:
    """The item's key in the file route (`/client/items/<key>/files/...`), as the address `get` lists it: the number of `board#N` / `#N` / `N`, `s795` for a letter form, `board-tmp-<machine>-3` for a temporary id; "" for text that is no item id."""
    parts = _split_item(text)
    if not parts: return ""
    name, letter, num = parts
    return f"{name}-{num}" if name.startswith("board-tmp-") else f"{letter}{num}"


def _file_name(headers, fid: str) -> str:
    """The file's name from the Content-Disposition of the answer (`filename*=UTF-8''<percent-encoded>`), cut to a safe name for a path: letters, digits, dot, dash and underscore; the id's first 8 characters when nothing is left."""
    m = re.search(r"filename\*=UTF-8''([^;]+)", headers.get("Content-Disposition", "") if headers else "")
    raw = urllib.parse.unquote(m.group(1)) if m else ""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(raw.replace("\\", "/")))[:80].lstrip(".")
    return name or fid[:8]


def fetch_file(key: str, fid: str, timeout: float = 120.0) -> tuple[int, bytes | str, str]:
    """One file of an item from the server with this machine's token (or pass) -> (HTTP status, the file's bytes on 200 else the answer's text, the file's name). 0 = the server could not be reached."""
    pas, tok, why = _auth()
    if why: return 401, why, ""
    url = f"{server_url()}/client/items/{urllib.parse.quote(key, safe='')}/files/{fid}/file"      # the route finds the file by its id; the last segment is only the name
    req = _request(url, {"Authorization": "Bearer " + tok, "User-Agent": "stackshot-client"})
    try:
        with _local.urlopen(req, timeout=timeout) as r:
            if refused := _access_refusal(req, r.status, r): return 0, refused, ""
            data = r.read(FILE_MAX + 1)
            if len(data) > FILE_MAX: return 413, f"the file is over {FILE_MAX >> 20} MB", ""
            return r.status, data, _file_name(r.headers, fid)
    except urllib.error.HTTPError as e: return e.code, _access_refusal(req, e.code, e) or _scrub(e.read(2000).decode("utf-8", "replace"), pas) + _wrong_board(e.code), ""
    except Exception as e: return 0, _fail(e, pas), ""


def _write_file(folder: str, name: str, data: bytes) -> str:
    """`data` as <folder>/<name> (0600, replacing a file of that name) -> its path."""
    path = os.path.join(folder, name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(data)
    return path


def _piece(it, folder: str, name: str, label: str, im, box: tuple[int, int, int, int]) -> str:
    """One image copy written as a JPEG -> its line: path TAB label, pixel size, box in original pixels, native pixels or the scale."""
    jpg, shown, _q = it.encode(im, FILE_COPY)
    x, y, w, h = box
    how = "native pixels" if shown.size == (w, h) else f"shown at scale {shown.size[0] / w:.2f}"
    return f"{_write_file(folder, name, jpg)}\t{label}, {shown.size[0]} x {shown.size[1]} px, box {x},{y},{w},{h}, {how}"


def file_cmd(argv: list[str], timeout: float = 120.0) -> int:
    """`file <item> <file id> [--out DIR] [--region x,y,w,h]`: the file's original bytes from the item-file route, written into DIR (default: a new folder under the system temp dir, 0700), and one line per file written -> exit 0, 1 when the call
    is misused, the file is not found or not reached. An image that loses detail at the size the Read tool shows (the limits of web/tools/files.py, from core/imagetiles.py) also gets its overview and native-pixel tiles as JPEG files, or with
    --region one native crop; any other file is saved as it is. Needs Pillow only to cut an image. Reads one file; writes nothing to the board."""
    a, opt, pos, i = list(argv), {}, [], 0
    while i < len(a):
        if a[i] in ("--out", "--region"):
            if i + 1 >= len(a): print(f"{a[i]} needs a value\n{FILE_USAGE}", file=sys.stderr); return 1
            opt[a[i][2:]] = a[i + 1]; i += 2
        else: pos.append(a[i]); i += 1
    key = _item_key(pos[0]) if len(pos) == 2 else ""
    fid = pos[1].strip().lower() if len(pos) == 2 else ""
    if not key or not _FILE_ID.fullmatch(fid): print(FILE_USAGE, file=sys.stderr); return 1
    status, data, name = fetch_file(key, fid, timeout)
    if status != 200 or not isinstance(data, bytes): print(f"stackshot: file not fetched [{status}] {data if isinstance(data, str) else ''}"[:600], file=sys.stderr); return 1
    try:
        if opt.get("out"): os.makedirs(opt["out"], mode=0o700, exist_ok=True); folder = opt["out"]
        else:
            import tempfile
            folder = tempfile.mkdtemp(prefix="stackshot-file-")          # 0700
    except OSError as e: print(f"stackshot: cannot make the folder ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    stem = name.rsplit(".", 1)[0] if "." in name.lstrip(".") else name
    if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")) and not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        if opt.get("region"): print("stackshot: --region is for an image; this file is not one", file=sys.stderr); return 1
        print(f"{_write_file(folder, name, data)}\t{len(data)} bytes, not an image, saved as it is"); return 0
    try: from stackshot.core import imagetiles as it; import PIL    # noqa: F401  Pillow only cuts an image: without it the original is saved and the way to get it is said
    except ImportError:
        print(f"{_write_file(folder, name, data)}\t{len(data)} bytes, image, saved as it is")
        print("stackshot: Pillow is not installed, so the image is not cut: run `uv run --with pillow python3 stackshot/fleet/client.py file ...` (the same command)", file=sys.stderr); return 1
    try:
        im = it.open_upright(data)
        w, h = im.size
        rgb = it.to_rgb(im)
        if opt.get("region"):
            box, note = it.clamp(opt["region"], w, h)
            crop = it.crop(rgb, box)
            print(_piece(it, folder, f"{stem}-region-{box[0]}_{box[1]}_{box[2]}_{box[3]}.jpg", f"region of the original {w} x {h} px{note}", it.shrink(crop, it.fit_size(*crop.size)), box)); return 0
        print(f"{_write_file(folder, name, data)}\toriginal, {w} x {h} px, box 0,0,{w},{h}, {len(data)} bytes" + ("" if it.fits(w, h) else ", the Read tool shows it smaller: open the pieces below"))
        if it.fits(w, h): return 0
        print(_piece(it, folder, f"{stem}-overview.jpg", "overview", it.shrink(rgb, it.fit_size(w, h)), (0, 0, w, h)))
        tiles = it.grid(w, h)
        if tiles is None:
            print(f"stackshot: the image would need more than {it.TILES_MAX} tiles: ask for the part you need with --region x,y,w,h (pixels of the original, {w} x {h})", file=sys.stderr); return 0
        for k, b in enumerate(tiles, 1):
            print(_piece(it, folder, f"{stem}-tile-{k:02d}of{len(tiles):02d}.jpg", f"tile {k}/{len(tiles)}", it.crop(rgb, b), b))
        return 0
    except it.RegionError as e: print(f"stackshot: {e}", file=sys.stderr); return 1
    except it.ImageError as e: print(f"stackshot: not cut, {e}; the file is saved as it is: {_write_file(folder, name, data)}", file=sys.stderr); return 1


def _usage() -> str:
    """The module's usage text with the member the sentence is about named (@MEMBER@: the name on a board of one member, "the item's member" on a board of several; @FIRST@: ", <name>" on a board of one, nothing on several) and, when the owner runs steps in PowerShell or in sala's Shell ([steps] owner_shell), where a command runs (@WHERE@)."""
    alone = len(_members.members()) == 1
    mode = _cfg.owner_shell_mode()
    host = _cfg.STEPS_BASH_HOST.value()
    name = _cfg.STEPS_SHELL_NAME.value()
    never = "never a `! ` line, the pane form, which the server refuses"
    if mode == "sala-shell":
        place = "sala's Shell" + (f" (the session `{name}`)" if name else "")
        where = f" as typed in {place}, bash on {host or 'a Linux host'}, and `ssh <host> '<command>'` for another machine; he pastes there with Shift+Insert, not Ctrl+V; {never}"
    elif mode == "powershell":
        where = f' with where it runs ("In PowerShell: …", {host or "a Linux host"} as `ssh -t {host or "<host>"} \'<command>\'`; {never})'
    else:
        where = f" ({never})"
    return (__doc__ or "").replace("@FIRST@", f", {_members.first_name()}" if alone else "").replace("@MEMBER@", _members.first_name() if alone else "the item's member").replace("@WHERE@", where)


def _names_a_member(name: str) -> bool:
    """Whether `name` is the name, an alias or a sign-in address of a member of a board of this instance, or of an instance admin (compared as service/member_scope.has_board does)."""
    from pathlib import Path
    from stackshot.core import boards as _boards_core
    def plain(text: str) -> str:
        return " ".join(text.split()).casefold()
    people = [*_members.members(), *_members.instance_admins()]
    for b in _boards_core.listing()[0]:
        if not b.config: continue
        try: people += _members.build(_cfg.load(Path(b.config)))
        except Exception as e: print(f"members of board {b.name} not read: {e.__class__.__name__}", file=sys.stderr)
    return any(p.declared and plain(name) in {plain(t) for t in (p.name, *p.aliases, *p.emails)} for p in people)


_ACCESS_USAGE = {"keys-approve": "usage: client.py post keys-approve <fingerprint>", "client-mint": "usage: client.py post client-mint <name> --out <file>",
                 "delivery-points": 'usage: client.py post delivery-points < {"days": n, "points": {"<item>": [epoch]}}'}


def _post_access(what: str, args: list[str]) -> int:
    """The writes of service/outside_reads.py. A minted token goes to `--out` (0600) and is never printed."""
    out = ""
    if what == "delivery-points" and not args:
        try: body = json.loads(sys.stdin.read())
        except ValueError: body = None
        if not isinstance(body, dict): print(_ACCESS_USAGE[what], file=sys.stderr); return 1
    elif what == "keys-approve" and len(args) == 1:
        body = {"prefix": args[0]}
    elif what == "client-mint" and len(args) == 3 and args[1] == "--out":
        body, out = {"name": args[0]}, os.path.abspath(args[2])
        os.makedirs(os.path.dirname(out), mode=0o700, exist_ok=True)
        if not os.access(os.path.dirname(out), os.W_OK) or os.path.isdir(out):      # found before the mint: a token that cannot be kept is lost
            print(f"{out} cannot be written. Nothing was minted", file=sys.stderr); return 1
    else:
        print(_ACCESS_USAGE[what], file=sys.stderr); return 1
    status, d = post(what, body, timeout=600.0 if what == "delivery-points" else 20.0)
    if status != 200 or not isinstance(d, dict):
        print(f"[{status}] {d.get('error', d) if isinstance(d, dict) else d}"); return 1
    if out:
        _write_private(out, str(d.pop("token")) + "\n")
        d["token_file"] = out
    print(json.dumps(d)); return 0


def main(argv: list[str]) -> int:
    argv, refused = _select_board(argv)
    if refused is not None: return refused
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd in ("register", "seen", "drain"): return hook(cmd)
    if cmd == "recycle-wanted":
        try:
            status, body = get("recycle-wanted", timeout=8.0)
            if status == 200: print(body.strip())
        except Exception: pass
        return 0
    if cmd == "holds" and _CALL.get("every"): return holds_all()
    if cmd == "holds":
        status, body = get("holds")
        print(body.rstrip() if status == 200 else f"[{status}] {body}"); return 0 if status == 200 else 1
    if cmd == "puller-lag":
        try:
            status, body = get("puller-lag", timeout=8.0)
            if status == 200 and body.strip(): print(body.strip())
        except Exception: pass
        return 0
    if cmd == "project-activity":
        try: return project_activity(argv[2:])
        except Exception as e: print(f"stackshot: project activity not read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "background-wanted":
        try:
            status, body = get("background-wanted", timeout=8.0)
            if status == 200 and body.strip(): print(body.strip())
        except Exception: pass
        return 0
    if cmd == "recycled":
        try: return recycled(argv[2:])
        except Exception as e: print(f"stackshot: recycle not reported ({type(e).__name__})"); return 0
    if cmd == "recycle-due":
        try: return recycle_due(argv[2:])
        except Exception as e: print(f"stackshot: recycle not marked ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "released-one":
        try: return released_one(argv[2:])
        except Exception as e: print(json.dumps({"status": 0, "error": f"{type(e).__name__}: {str(e)[:160]}"})); return 0
    if cmd == "vm-github-tokens":
        return vm_github_tokens(argv[2:])
    if cmd == "released":
        try: return released(argv[2:])
        except Exception as e: print(f"stackshot: items not settled ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "event":
        try: return event(argv[2:])
        except Exception as e: print(f"stackshot: event not reported ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "job-failed":
        try: return job_failed(argv[2:])
        except Exception as e: print(f"stackshot: job-failed not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "job-ok":
        try: return job_ok(argv[2:])
        except Exception as e: print(f"stackshot: job-ok not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "sweep-step-proof":
        try: return sweep_step_proof(argv[2:])
        except Exception as e: print(f"stackshot: sweep not run ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "backfill-contact":
        try: return backfill_contact(argv[2:])
        except Exception as e: print(f"stackshot: backfill not run ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "decision-canvas":
        try: return decision_canvas(argv[2:])
        except Exception as e: print(f"stackshot: decision-canvas not run ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "repoint":
        try: return repoint(argv[2:])
        except Exception as e: print(f"stackshot: items not moved ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "sweep-released":
        try: return sweep_released(argv[2:])
        except Exception as e: print(f"stackshot: sweep not run ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "events":      # bytes, written as they came: the feed's offsets count bytes
        status, body = get("events", argv[3] if len(argv) > 3 else "", timeout=60.0, raw=True)
        if status != 200: print(f"[{status}] {body}"); return 1
        sys.stdout.buffer.write(body); return 0
    if cmd == "get" and len(argv) > 2 and argv[2] == "delivery":      # reads the store's git: minutes on a large board
        status, body = get("delivery", argv[3] if len(argv) > 3 else "", timeout=600.0)
        print(body if status == 200 else f"[{status}] {body}"); return 0 if status == 200 else 1
    if cmd == "post" and len(argv) > 2 and argv[2] in ("keys-approve", "client-mint", "delivery-points"):
        return _post_access(argv[2], argv[3:])
    if cmd == "post" and len(argv) > 2 and argv[2] == "project-agent":
        try: return project_agent(argv[3:])
        except Exception as e: print(f"stackshot: agent not listed ({type(e).__name__}: {str(e)[:160]})"); return 1
    for verb, fn, what in (("project", project_new, "project not made"), ("project-list", project_list, "project not listed"),
                          ("project-agent-mandate", project_agent_mandate, "mandate not changed"),
                          ("project-agent-rename", project_agent_rename, "agent not renamed"), ("project-agent-retire", project_agent_retire, "agent not retired"), ("project-agent-move", project_agent_move, "agent not moved"), ("for-you-seen", for_you_seen, "not marked seen"),
                          ("inbox-hold", inbox_hold, "hold not made"), ("inbox-release", inbox_release, "hold not lifted")):
        if cmd == "post" and len(argv) > 2 and argv[2] == verb:
            try: return fn(argv[3:])
            except Exception as e: print(f"stackshot: {what} ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "projects":
        try: return projects(argv[3:])
        except Exception as e: print(f"stackshot: projects not read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "search":
        try: return search(argv[3:])
        except Exception as e: print(f"stackshot: not searched ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "agent-name":
        try: return agent_name(argv[3:])
        except Exception as e: print(f"stackshot: agent name not checked ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "state":
        try: return state_set(argv[3:])
        except Exception as e: print(f"stackshot: state not set ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "question":
        try: return question(argv[3:])
        except Exception as e: print(f"stackshot: question not filed ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "question-close":
        try: return question_close(argv[3:])
        except Exception as e: print(f"stackshot: question not closed ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "terminal-prompt":
        try: return terminal_prompt(argv[3:])
        except Exception as e: print(f"stackshot: terminal prompt not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "job-gap":
        try: return job_gap(argv[3:])
        except Exception as e: print(f"stackshot: job gap not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "job":
        try: return job(argv[3:])
        except Exception as e: print(f"stackshot: job not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] in ("jobs", "job-drift"):
        try: return (jobs_list if argv[2] == "jobs" else job_drift_check)(argv[3:])
        except Exception as e: print(f"stackshot: jobs not read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "outside-agent":
        try: return outside_agent(argv[3:])
        except Exception as e: print(f"stackshot: outside agent not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "outside-agents":
        try: return outside_agents_list(argv[3:])
        except Exception as e: print(f"stackshot: outside agents not read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "catch":
        try: return catch(argv[3:])
        except Exception as e: print(f"stackshot: catch not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "anchor-add":
        try: return anchor_add(argv[3:])
        except Exception as e: print(f"stackshot: anchors not added ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "agent-state":
        try: return agent_state(argv[3:])
        except Exception as e: print(f"stackshot: agent state not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "session-state":
        try: return session_state(argv[3:])
        except Exception as e: print(f"stackshot: session state not sent ({type(e).__name__})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "owner":
        return owner(argv[3:])
    if cmd == "post" and len(argv) > 2 and argv[2] == "machines":
        try: return machines(argv[3:])
        except Exception as e: print(f"stackshot: machine list not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "item-open":
        try: return item_open(argv[3:])
        except Exception as e: print(f"stackshot: item not opened ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "consent-verdict":
        try: return consent_verdict(argv[3:])
        except Exception as e: print(f"stackshot: verdict not sent ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "consent-twin":
        try: return consent_twin(argv[3:])
        except Exception as e: print(f"stackshot: twin not kept ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "consent-stop":
        try: return consent_stop(argv[3:])
        except Exception as e: print(f"stackshot: consent not stopped ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "consent-twin-end":
        try: return consent_twin_end(argv[3:])
        except Exception as e: print(f"stackshot: twins not ended ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "post" and len(argv) > 2 and argv[2] == "item-sync":
        try: return item_sync(argv[3:])
        except Exception as e: print(f"stackshot: item not synced ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "get" and len(argv) > 2 and argv[2] == "answer":
        try: return answer(argv[3] if len(argv) > 3 else "")
        except Exception as e: print(f"stackshot: no answer read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "file":
        try: return file_cmd(argv[2:])
        except Exception as e: print(f"stackshot: file not read ({type(e).__name__}: {str(e)[:160]})", file=sys.stderr); return 1
    if cmd == "setup-result":
        try: return setup_result(argv[2:])
        except Exception as e: print(f"stackshot: setup result not recorded ({type(e).__name__}: {str(e)[:160]})"); return 1
    if cmd == "message":
        a = argv[2:]
        opt = {}
        fyi = "--fyi" in a
        a = [x for x in a if x != "--fyi"]
        asks = "--question" in a
        a = [x for x in a if x != "--question"]
        for f in ("--sender", "--release", "--pr", "--reply-to"):
            opt[f] = a.pop(a.index(f) + 1) if f in a and a.index(f) + 1 < len(a) else ""
            a = [x for x in a if x != f]
        sender = opt["--sender"]
        if len(a) != 2 or not sender or opt["--release"] not in ("", "green", "red") or (fyi and asks):
            print("usage: client.py message <to> <text | -> --sender <label> [--fyi | --question] [--reply-to <m-id>] [--release green|red --pr <PR url>] [--board <name>]\n"
                  "  --reply-to: the id of the message this one answers (m- and 8 lowercase hex characters, as m-a1b2c3d4): every message has one, in its header (` · id m-…`) and in a line `message id m-…` of the answer to its send (a note about a sender missing from the project's agent list can follow it); the receiver's header then names it. Any other shape is refused.\n"
                  "  --board: the board the message is sent on (the receiver is of that board); without it a page key (projects/<slug>) held by another board of this machine goes to that board, anything else to this machine's own board.\n"
                  "  --fyi: the message asks nothing of its receiver (news, a result). A background agent or a front agent gets it with its next turn, not a turn of its own, "
                  "and a front agent needs no mark on the first line for it; a front agent whose hook cannot fetch held lines does not get it, and the call fails (exit 1); without --fyi a message to a front agent that is marked for the person and names an open item of his is delivered as a turn only while he talks with that agent, else written onto the item (held for its next turn when no item can take it) and starts no turn; any other goes to the project's background agent.\n"
                  "  --question: a front agent asks the session it writes to something; only a reply to a message sent with it is an answer. Not with --fyi, and not in the owner's own name."); return 1
        text = sys.stdin.read() if a[1] == "-" else a[1]
        status, body = message(a[0], text, sender, release=opt["--release"], pr=opt["--pr"], fyi=fyi, question=asks, reply_to=opt["--reply-to"])
        print(body if status == 200 else f"[{status}] {body}"); return 0 if status == 200 else 1
    dashed = cmd in ("revoke", "forget") and argv[2:3] == ["--"]     # the one way to name a token that starts with `-`
    if dashed: argv = argv[:2] + argv[3:]
    if cmd in WRITE_USAGE and {"-h", "--help"} & set(argv[3 if dashed else 2:]):     # after `--` the first word is the name, `-h` too
        print(WRITE_USAGE[cmd]); return 0
    if cmd == "mint" and len(argv) > 2:
        rest, member, operations, jobs_only, rotate, keep_marks = argv[3:], "", False, False, False, False
        while rest:
            if rest[0] == "--rotate": rotate, rest = True, rest[1:]
            elif rest[0] == "--operations": operations, rest = True, rest[1:]
            elif rest[0] == "--keep-marks": keep_marks, rest = True, rest[1:]
            elif rest[0] == "--jobs-only": jobs_only, rest = True, rest[1:]
            elif rest[0] == "--member" and len(rest) > 1 and rest[1].strip(): member, rest = rest[1].strip(), rest[2:]
            else: print(WRITE_USAGE["mint"]); return 1
        if keep_marks and (member or operations): print(WRITE_USAGE["mint"]); return 1
        try: path, _ = command_mint(argv[2], rotate, member, operations, jobs_only, keep_marks=keep_marks)
        except ValueError as e: print(e); return 1
        print(f"minted a token for {argv[2]} → {path} (0600; not shown). The server knows it at once."); return 0
    if cmd == "keys":
        from stackshot.fleet import caller_keys as _keys
        verb = argv[2] if len(argv) > 2 else ""
        try:
            if verb == "list" and len(argv) == 3:
                rows = _keys.listing()
                print("\n".join(rows) if rows else "no key is enrolled"); return 0
            if verb == "approve" and (len(argv) == 4 or (len(argv) == 6 and argv[4] == "--member" and argv[5].strip())):
                member = argv[5].strip() if len(argv) == 6 else ""
                if member and not _names_a_member(member):      # its passes would all be refused
                    print(f"no board here has a member {member!r}: give a member's name, alias or sign-in address. Nothing was changed"); return 1
                if not member and len(_members.members()) > 1 and _keys.unheld(argv[3]):
                    print("this board has several members: say whose machine holds the key, with --member <member>. Nothing was changed"); return 1
                fp, e = _keys.approve(argv[3], member=member)
                if not fp:
                    print("no one pending key starts with that (at least 8 hex characters; `keys list` shows them)"); return 1
                what = [f"  {_keys.member_grant(e['member'])}"] if e.get("member") else [f"  it can now {g}" for g in _keys.grants(str(e['sender']))]
                print("\n".join([f"approved {_keys.short(fp)}  {e['sender']}  {e['label']}", *what])); return 0
            if verb == "revoke" and len(argv) == 4:
                fp, kind = _keys.revoke(argv[3])
                print(f"revoked {_keys.short(fp)} ({kind})" if fp else "no one key starts with that (at least 8 hex characters; `keys list` shows them)"); return 0 if fp else 1
        except _keys.KeysFileError as e:
            print(str(e), file=sys.stderr); return 1
        print("usage: client.py keys list | approve <fingerprint> [--member <member>] | revoke <fingerprint>", file=sys.stderr); return 1
    if cmd == "revoke" and len(argv) > 2:
        try: had = command_revoke(argv[2])
        except Unreadable as e: print(e, file=sys.stderr); return 1
        print("revoked" if had else "no token for that machine"); return 0
    if cmd == "forget" and len(argv) > 2:
        print("forgotten" if forget(argv[2]) else "no record for that machine"); return 0
    if cmd == "list":
        try: held = _clients()
        except Unreadable as e: print(e, file=sys.stderr); return 1
        for name, v in sorted(held.items()): print(f"{name}  since {str(v.get('created', ''))[:16]}" + ("  jobs-only" if v.get("jobs_only") else ""))
        return 0
    if cmd == "get" and len(argv) > 2 and _CALL.get("every"):      # --board all (_select_board let only the reads of ALL_BOARD_CALLS through)
        if argv[2] == "holds": return holds_all()
        if argv[2] == "open-records": return open_records_all(argv[3] if len(argv) > 3 else "")
        return (inbox_waiting_all if argv[2] == "inbox-waiting" else inbox_holds_all)(argv[3] if len(argv) > 3 else "")
    if cmd == "get" and len(argv) > 2:
        status, body = get(argv[2], argv[3] if len(argv) > 3 else "")
        print(body if status == 200 else f"[{status}] {body}"); return 0 if status == 200 else 1
    print(_usage()); return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
