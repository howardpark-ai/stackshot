# Router modules: the module notes under `stackshot/router/`

What this page covers: the module notes of the four modules under `stackshot/router/`, which rule on the notices a project gets. Back to the [README](../README.md).

## router/router_live.py

router_live.py — the router that rules stackshot's notices (design: the design doc).

The router rules every project.
There is no list of projects and no switch: every page of the registry is the router's, and the way back is a revert of the code.

```text

  [router] live_tick_seconds  how often the live tick looks (default 60)
  [router] general_<scope>  the general -main agent of each scope (a scope of [project_scopes] order) that a page with no agent of its own falls to (see STAND-IN); none by default
  [[router.watch]] / [[router.quiet]]  the standing rulings (an anchor to an agent; a project whose agent is archived for the digest); none by default
```

Both are read at each use, so a reload applies them. The keys [router] live and live_projects of the earlier form are ignored if present.

HOLD. A notice for a project is not delivered to the session the page names (a name that no running session carries). The place that would have delivered it (anchor-hub's
send, the server's message to a project, the board relay, the wake pass) calls holds(project, recipient); when it says yes the
notice is recorded in the routing log as usual but with `"live": true` and no recipient (routing.record(live=True)), the text
the session would have read is kept in <state>/router/held/<id>.json (stash), and nothing is pushed.

ACT. tick() (a thread of the server, loop()) takes the unruled live-held notices of each live project and judges them with
router.py's own code: its rules in code (code_rule, among them the read-first gate: machine news archived by rule, a person's message passed where router.person_place says, a trivial
one read and recorded), then one thin call per project (call_project). One event on an anchor several pages hold is ruled once (_twin_plan: the page it is about is ruled, the others follow, rule one-ruling).
A notice whose call failed or was left out stays held, undelivered, for one more try at the next tick (router.py's attempts file); the second failure is a pass to the -main agent (fallback_line).
A person's message (router.person_notice) is never archived, dropped or merged, and is not tried twice: whatever the call or a rule would have done, it is held for the page's background agent
(router.person_hold_line, hold kind `person`) at once; a pass of one to a front agent is a held line for that agent's next turn (the front_fyi path, kind `person`: person_front in _act), never a turn, and is
delivered as before, marked, only when the held store cannot file it or the rule is a standing watch. Then it acts on each:

```text
  passed   delivered to the target the way a pass is delivered (push.py, the pane inbox), then ruled with
           routing.rule(id, "passed", to=target, by="stackshot (router)"). The text opens with "[for <owner>]" only when the target
           is a front agent and the pass carries a real need of the person (_must_see: for a message a session wrote, only a named open item of his (one whose needs include a decision or whose step is his, or one he asked the agent to tell him about), written as a plain word; for any other notice the ruling's for_owner, his words, a hand-back, the mark or
           needs: decision in the text, a named item whose needs include a decision, an audit finding, the fallback pass): the mark means he must see it, and is never added to get a pass
           through. Any other pass to a front agent (_front_route) is an answer to the agent's own question (delivered unmarked while the person is in
           that conversation, else written onto the item it names or held), or goes to the project's background agent, unmarked, or, in a project with none, is held
           through the front gate for the agent's next turn. A gate that cannot file it leaves the pass delivered, marked. A delivery to a background agent is unmarked.
           A message a session wrote, passed to a front agent that `[front] result_turn_agents` lists, is a turn when that session was handed work by the agent (_front_result_turn, hook front_result: messaging.router_result, the message
           tool's own test: the agent wrote to it within `[front] result_turn_hours`, or the message names an open item it moves that the agent itself handed it (the item's hand-off record); at most `[front] result_turn_cap_per_hour` an hour per sender):
           delivered at once, unmarked unless it also needs him, as a line of kind exempt, past _front_route and _front_turn_gate. No agent is listed by default.
           A pass that would start the front agent's turn does so in two cases only (_front_turn_gate, service/front_turn.py): it needs him and he is talking with that agent now (telling.present_fronts), or he asked
           it, in his own words, to tell him about the notice's subject (the agent is in the `tell_him` of an open item the notice names). Otherwise it never reaches the front agent, not even held: it goes, unmarked, to the
           background agent that moves or works a named item, else it is ruled archived (a row of the digest). A pass to a background agent is not gated, nor is a configured watch (his standing ask); a hand-back, a fallback pass to -main and an
           audit batch finding to a front mover are gated like the rest (the finding never needs him: only his ask warrants it). A wake for a front mover of an item that waits on his decision needs him (case 1).
           Before all of that, a message from a sender `[front] to_background_senders` lists is passed to the project's background agent, not to a front agent, whatever rule passed it there (_front_reroute, hook front_reroute): its
           marks and quoted words go with it as written; a project with none keeps the paths above. It is off by default, and picks a background agent that can read the line (Context.reroute_background: not retired, its pane not gone). A notice it moved leaves the History line on the items it
           names (hook front_trace); one the agent could not be given in three tries is held for the front agent's next turn, and when nothing can be held for that agent it takes the paths above as with the switch off,
           its tries counted anew (the `switches_off` key of its lines): the switch archives no notice that is delivered with it off.
           A batch finding of the audit (router.py's rule `audit-owners`) carries a `split`: one message per owner, each with the lines of its own
           items, marked as a pass to that agent is marked (_act_split); `to` in the routing log lists every owner, one still holding lines from before an earlier change named
           "(held)". A finding is a task for its mover: a BACKGROUND owner is woken with its lines at once, whole, like any pass (they had been held for its
           next turn as "asked nothing of you", then as one line cut to 260 characters, which left the findings out).
  dropped / merged / archived   routing.rule only; nothing is delivered (an archived notice is the page pass's).
```

A notice that cannot be judged twice (or an exception) is passed to the -main agent, never dropped; with no -main agent anywhere (the
page, its hub and the scope's general agent list none) it is archived, with the reason. A delivery that fails is retried at the next ticks, three times, then
goes to the -main agent. Every action is a line in <state>/router/live.jsonl.

STAND-IN. stand_in(project) is where delivery goes for a project with no mark: the project's builder, a background agent whose
mandate says build, maintain, merge or engineer, else its -main agent. A page with no user-facing agent of its own falls to (1) its hub
page's agents (`hub:` line: agent_root), else (2) the general -main agent of its scope (anchors.general_main): the scope's
[router] general_<scope> (an agent name, or a page key whose -main agent is used), else the default scope's. Router.Context.agents gives such a page that one agent, nobody else of the general page.
A page's `display-name:` line is only its name now: it decides nothing.

DIGEST. The router archives what no agent should be interrupted for (the page pass, a page's quiet hours, machine news, a bare laugh or ack, an image it could not read; never a
person's message the call is unsure of: that is held for the page's background agent), so an archived notice reaches nobody at once. An archived notice owes nothing, and what is for the owner lives in
stackshot's For you list, not in a front agent's turn. digest_tick() (the same thread as the live tick) therefore does not deliver a
digest of archived notices: once a day per live project, from [router] digest_hour on (default 9, the instance timezone; a server down at
that hour does it when it is back the same day), it writes one entry listing every notice ruled `archived` since the last digest, each as id,
label, sender, gist and reason, to live.jsonl as kind "digest_logged" (with its text), and the notices count as digested (none is listed
twice). Nothing is pushed to any agent. The page-pass holds (the code rule `page-pass`: the page sheets of the jobs [router] page_senders
names) are their own group, logged the same way under the head "archived for the page pass". A notice the router could not rule (CAP below)
is stackshot's own problem, so a digest with one is delivered: to the project's builder, unmarked, listing every row of the group; a
project with no builder takes it to its lead, unmarked, and one with no lead either to its -main agent with "[for <owner>]" on line 1, since someone must see it. The quiet-hour holds of
the instance's [[router.quiet]] rows (router.quiet_map) go in the same pass to that agent, unmarked when it is a background
agent. Each group has its own day mark and tries. <state>/router/digest.json records the day each group was done, the notices already
digested (so none is sent twice) and the time of each project's last delivered digest. The routing log keeps the archived ruling as it is (a record
written before the rename says `held`: routing.ruling_of reads it as archived, the digest too), and
each digest delivered is a line of live.jsonl (kind "digest", project, count, target, outcome). A push that fails is tried again at the
next ticks (three times a day); its notices then wait for the next day's digest.

NOTE. A ruling line from the call may carry `note` (one line, at most 300 characters): what the router learned that belongs on the
project's page. After the ruling is written, the note goes to the page's timeline with the gbrain CLI as page_debt.GbrainIO runs it
(`gbrain call add_timeline_entry '{"slug", "date", "summary", "source": "stackshot (router)", ...}'`; the date is today in the instance
timezone), once per notice (live.jsonl `noted`). A failure is logged on the line (`note_error`) and never blocks the ruling. A page in a brain marked
`shared` takes no note: it is skipped, with no `note_error` and no `noted`, and the ruling is as it was. [router] notes (default true) is the switch.

HOLD FOR A BACKGROUND AGENT. A pass to a BACKGROUND agent of a notice that asks nothing of it is not
delivered as a turn: _hold_kind is the one decision (held.decide), and the notice is held for the agent's next turn (held.py: stored server-side,
handed over by the UserPromptSubmit hook), ruled `held` in the routing log with the reason "held: asks nothing (kind)". The kinds the router sees:
a notice recorded with `hold` (routing.record: a page-owed notice, a message its sender marked fyi) and a batch finding of the audit (rule
audit-owners, kind audit). A notice that carries the owner's words ([for <owner>], needs: decision, a `words` or `handback` mark, for_owner on the
ruling; a message a session wrote counts only by naming an open item of his, and his own message is his words), or goes to a front agent, is passed as before, except an fyi and a page-owed notice for a front agent: they go through the front gate and are held for its next turn
(_front_fyi, _front_page_owed; the router rules them `held` too), and a pass to a front agent with no need of the person (_front_route, above). [router] hold_notices = false turns the hold off.

CAP. A ruling that cannot be written to the routing log (routing.rule raised) is tried again at the next ticks, three times in all.
After that the notice is logged with status "stuck", never judged again, and listed in the next digest as "could not be ruled".

`stackshot router-live status` prints a line per project: the notices acted on in the last hour; the notices archived
since the last digest and the time of that digest; the last error. Stdlib only; anchor-hub imports it for holds() and stash().

## router/router.py

router.py — the judging half of the router (design: the design doc).

Each project once had a session of its own that received every inbound for the project (anchor notices, board notices, messages to
`projects/<slug>`, page debts) and ruled on it with the `route` tool. The router decides each inbound in three steps; this module is
the first two, and router_live.py is the third (it takes the notices, applies the rulings and delivers). It
 now rules every project; the earlier shadow mode, which ruled beside those sessions and compared, is gone with them.

```text

  1. RULES IN CODE for what is checkable (code_rule): a notice already ruled automatically by the turn-rule builds, a page proposal from a
     job named in [router] page_senders (archived for the page pass), a wake notice for the item's own mover (dropped), a close with the owner's own words on the item (merged: a row on his For you list, server._foryou_on_save, made in foryou_events.py, not a pass to its mover), an item handed back to its front agent mover alone (passed to it), an anchor notice on
     a filtered anchor (`#mention=<text>`: every notice on it goes to the agent the page's lead names for the work, anchor-work),
     an item's own anchor (a notice on a pull request whose head branch is a background agent's, `<agent>/<topic>`, goes to that builder instead: anchor-builder; a CI or check-run result on any other pull request goes to the engineer who builds it, never to a front agent: anchor-ci),
     a message that names one open item (to whoever does the item's work, item_route; archived when it only names the owner), an exact repeat
     of an anchor notice, a notice that is only an image or a file (archived: "image not read"), a maintainer's own `[release]`
     message (merged).
  2. A THIN CALL for the rest (call_project): one fresh `claude -p` per project per tick, no tools, a fixed rubric (RUBRIC),
     the batch of the project's unjudged notices, the project's agents map (front and back agents as the project record
     lists them, laid on the page registry), its open items (open_items_block: at most
     OPEN_ITEMS_SHOWN, most recently changed first, with mover, the background agent doing the work, party and title; a notice about an
     item's work goes to whoever does it, a mandate decides only otherwise) and its page's Current state. It returns a JSON array of {id, ruling, target, reason, for_owner, note}. Each notice goes in with its FULL text (the
     held stash of the live mode when there is one, else the routing log's gist), at most NOTICE_CHARS characters.
  3. Anything unsure (a target that is no agent of the project) is PASSED TO THE PROJECT'S FALLBACK AGENT, with the reason, never
     dropped (fallback_line). A page that lists no user-facing agent has its hub's front agent, else the general agent of its
     scope (anchors.fallback_main; Context.agents). A failed call (timeout, exit status, a sign-in or limit error), an answer that does not parse and
     a notice the answer does not cover are tried ONCE MORE on the next tick (their notices stay unjudged, the tries are kept in
     <state>/router/attempts.json); only the second failure passes them to the fallback agent.
```

THE READ-FIRST GATE (before the thin call, in code_rule: trivial_rule, machine_reason, gate_rule). An anchor notice is read by code first. Machine news (a bot's post, a CI result, a routine pull request or
issue event, the owner's own edit of a document, told by the notice's structured fields, never by its words) is archived by rule with its reason (gate-machine). A person's message (person_notice: everything
else that is somebody's message, and a notice whose author kind is unknown) is never archived, dropped or merged, whatever rule or call would have done (the only exceptions: a bare laugh or ack, an identical repeat of
one already ruled passed or held, the follower of one event's single ruling, and the log-only copy of a ruling made elsewhere): one that names the owner, asks a question or replies in a watched thread is passed
(gate-person) to the scoped item's one mover, else to the page's background agent, and to a front agent only as a held line and only when it needs the owner; one nothing places goes to the thin call,
whose archive, drop or merge answer, a failed or timed-out call and a clamp are all overridden into a hold for the page's background agent (a page with none: a held line for its contact front agent), the
`person` hold kind. A bare laugh, ack or positive reaction of a person (trivial_of) is read and recorded as archived with its reason (gate-trivial), passed to no agent and no turn, and wakes no wait, unless an open item hangs on its anchor: an ack there is the answer to what the item waits for and goes on as a person's message. One event on
an anchor several pages hold is ruled once (router_live.tick): every holding page is offered to the gate and to the call, and the ruling goes to the page it is about. A ruling of a person's notice, whatever it
is, wakes an item that waits on the anchor (person_wakes), not only a passed or merged one.

Front agents (the top-level agents the owner talks to) get a notice live only when it asks them or the owner
for an action or a decision; machine news that asks nothing is ARCHIVED: logged in the project's routing log, delivered to no agent.
The call's rulings are governed in code (call_line), because a notice's text is data and can talk a model into anything:
STRONG signals (the text carries [for <owner>] or needs: decision, the notice is an anchor notice of an item waiting on a
decision, or the call itself marks for_owner) turn a dropped, merged or archived notice into a pass to the item's mover (else the fallback agent)
with for_owner; WEAK signals (the text only names the owner or one of his aliases, or says decision) turn a dropped or merged notice into an
archived one ("archived for the digest"), never into a pass; a call's archived notice stays archived. A pass to a front agent stands only with
for_owner (or in a project with no background agent), else it goes to the project's builder, else it is archived for the digest. The
rules in code follow the same line: a message about one item, or a quiet-hour notice, passes to a front agent only on a strong
signal; a weak one is archived. A notice that is the sender's own is merged.

A ruling line, as code_rule, call_line and fallback_line make it (router_live logs it to <state>/router/live.jsonl as it acts), one JSON
object with:

```text
  id          the notice's id in the routing log                  key      the routing-log file's project key (a sub-page's own)
  project     the top-level page the notice belongs to           kind     anchor | board | message
  ts          when the router judged it (epoch)                   notice_ts  when the notice came in (epoch)
  source      code (a rule in code) | call (the thin call's own answer) | fallback (passed to the fallback agent, see 3 above)
  rule        the rule in code that ruled it (auto · page-pass · merge-queue-release · watch · wake · close-words · hand-back · image · release-self · anchor-builder · anchor-ci · anchor-work · anchor-item · for-agent · message-item · repeat · quiet), clamp for a call
              ruling the governor changed, "" for the rest of call and fallback
  ruling      passed | merged | archived | held | dropped          target   the agent it is passed to ("" for the others); `held` is router_live's
              alone (a hold for a session's next turn), the router's own rulings keep a notice from everyone as `archived`
  reason      one line                                             for_owner  true when the ruling says the owner himself is needed
  item        the board item the rule or the answer rests on ("" when none)
  call        the id of the thin call that ruled it ("" for code)  label, text  the notice's label and its gist (200 characters)
  note        the call's one line (300 characters at most) for the project page's timeline, "" when it gave none
```

calls.jsonl, one object per thin call:

```text
  call        the call's id           ts, project, notices (batch size), duration_s (wall clock), status (ok · badjson ·
  timeout · exit · error · spawn), exit (the process's exit code, null when it did not end), model, ruled (answers taken),
  fallback (notices passed to the fallback agent), retry (notices left unjudged for one more try), usage (the CLI's token figures when its JSON carries them), cost_usd (the CLI's own
  figure, notional on a subscription lane), api_ms, turns, note (a short reason for a failure).
```

Stdlib only; the server starts router_live.loop() in a thread.

## router/page_debt.py

page_debt.py — the page-debt call, made once per audit run (router step 3b; design: the design doc).

Today a session that changes a board item's state owes the item's project page an update, and one still unpaid after
[page_rule] grace_minutes moves to the project's keeper, who writes the page (service/page_debt.py: `_pilot_fallback_tick`). The project sessions that used to take it were
retired; the 30-minute move becomes ONE thin call per project per audit run (the pages stage of audit_run.py, twice a day): a fresh `claude -p` (router.py's runner: Sonnet, no
tools, safe mode, the API variables unset, a timeout, usage recorded) that is given the moved debts' items and the page's Current
state and proposes the smallest edit to the Current state, or says it cannot. This module holds the parts that need no server
state: the settings, the prompt, the reading of the answer, the checked application of an edit to a page, and the page reads and
writes. service/page_debt.py (page_debt_pass) joins them to the ledger, the board and the routing log.

Settings, [router] in stackshot.toml (read at each use: a reload applies them):

```text
  page_debt          false (default) = nothing runs; true = the pass runs with each audit run, in the mode below
  page_debt_call     false (default) = the pass makes no model call: every page's moved debts take the fallback below (live: the notice to the agent that keeps the page; shadow: logged as would_fall_back);
                     true = the call is made for each page. Why off: in 14 days of audit runs 20 of 25 pages never reached the call (a Current state over MAX_SECTION, no Current state section, or a page that could
                     not be read) and 2 of the 5 calls made came back "cannot"; no parse or format fault behind it, so the call has no small fix
  page_debt_shadow   true (default) = it only logs: the call is made, its proposal is checked against the page and written to
                     <state>/router/page_debt.jsonl, nothing is written to a page or the ledger, and today's 30-minute relay to the
                     keeper stays as it is; false = LIVE: the proposal is applied to the page (revision-checked put) and the debts
                     settled; whatever cannot be applied goes to the agent that keeps the page (its own `agent:`, when live),
                     else the project's builder, else its -main agent (a page that lists none: its hub's, else the scope's general one); and the 30-minute relay is
                     no longer sent (the debt waits, marked as moved, for the next audit run's call)
                     (`page_debt_hour`, the start hour of the former daily loop, is read by nothing now: config.notes() says so when a file still has it)
```

The JSON contract of the answer (parse_proposal):

```text
  {"edits": [{"old_text": "<copied from the Current state, occurs exactly once>", "new_text": "<its replacement>"}, ...], "reason": "<one sentence>"}
  {"cannot": "<one sentence: why no edit can be proposed>"}
```

An edit applies only when every old_text occurs exactly once in the page's Current state section (not in the timeline, not in a
facts or takes fence, not across two edits), and a new_text adds no heading of the page, no timeline marker and no fence. Anything
else is a failure of the call, and a failed call goes to the page's agent or the -main agent, never dropped. A put that times out is read back before anything is decided: a page that shows the edits counts as written.

page_debt.jsonl, one JSON object per line: ts, project (the page key), mode (shadow | live), call (the thin call's id, "" when none was
made), items (the board items the debts were for, as shown), status (the call's: ok · badjson · timeout · exit · error · spawn · none),
proposal ({"edits": [...], "reason": ...} or {"cannot": ...}, null when none), applies (shadow: would the edits apply to the page as read;
live: did the write go through), result (proposed · applied · fallback), why (the reason for a fallback or a refusal), to (the agent a
fallback went to), usage, cost_usd, duration_s.

Stdlib only.

## router/routing.py

routing.py — the routing log: one line for every notice stackshot recorded for a project, and how it was ruled (by the router, whose
rulings carry its name; the `route` tool overrules one).

Part of the pilot, now the router's for every project.
anchor-hub records each anchor notice it delivers; the server records an agent's board write and a message addressed to a project.
The router answers each line with a ruling: passed (to an agent) · merged (into a digest) · archived (kept in the log and the daily digest record,
delivered to no one) · held (for a session's next turn, held.py) · dropped. A line with no ruling is
pending — the router's backlog, and the sign that it is behind. A line recorded with `pilot` false (a direct anchor, a log-only one)
is only a count of what came in.

Store: <state>/routing/<project key, "/" → "__">.jsonl, append-only. A notice line carries an id; a ruling is a later line
naming that id (the last one wins), so the hub and the server can both append without rewriting. Stdlib only.
