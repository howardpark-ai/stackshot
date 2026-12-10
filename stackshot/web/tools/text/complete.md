## param description
Deprecated, pass outcome_text. Still accepted for callers that predate it: what is passed here with a close is stored
as the outcome text and never replaces the item's description (a text equal to the stored description is ignored).

## description complete
Close an item; it works on a parked item too. Right call (item_id is <board name>#N, and board#N still reads; a bare number N or #N is read as <board name>#N; the reply says so and names the item by its subject):
complete(item_id="<board name>#N", sender="my-x", outcome="done", reason="Export shipped in PR 12", outcome_text="- PR 12
merged\n- live on the box", happened="Shipped the export in PR 12, so the nightly run ends in 40 seconds") (outcome_text: short `- ` bullets, every line `- ` included at most {{DESC_LINE_MAX}} characters; happened: one sentence on what happened and why, for the item's timeline, and a close without it gets a hint, never a refusal); not
planned: complete(item_id="<board name>#N", sender="my-x", outcome="dropped", reason="No longer needed", outcome_text="- The
export moved to another team"); replaced: complete(item_id="<board name>#N", sender="my-x", outcome="superseded",
superseded_by="<board name>#M", reason="Merged into <board name>#M", outcome_text="- Scope moved to <board name>#M"); outcome, reason and
outcome_text go together (except for an item with no open step and at least one step done, below: there a missing reason or outcome_text is filled in, also when you sent outcome="done" alone). {{CLOSE_FORM}}A close settles no mover and ends no hand-off line: it drops the mover,
then and any wait, and a closed item shows no hand-off. Never delete items. The reply shows the closed item and lists
the project anchors that were scoped to this item and now have no open item left, for the project's builder, else the
front agent, to keep (project-wide) or drop — nothing is removed by a completion. sender = your own session (name or
cse_… id) when you close an item you do not own; a session named in the item's needs always passes sender=<itself>, so
that the mover is told of the close. {{SENDER_MIRROR_STRIPPED}} An argument this tool does not take is refused with its list; a near miss gets "did you mean": id is item_id.

## description confirm
Mark an item still true, as it stands: confirm(item_id="<board name>#N", sender="my-x") and it reads fresh again. An active
item reads stale after {{CALL_DAYS}} d without a state change or a confirm when it needs {{OWNER}}'s call,
{{AGENT_DAYS}} d on agent, {{EXTERNAL_DAYS}} d when it waits on others; a parked item never does. Changes nothing
else: no field, no state clock, no page owed, nobody told. Stale means unverified, not wrong: re-read the item against
its project page, then confirm, update or complete it. sender = your own session (name or cse_… id). item_id = <board name>#N
(a bare number N or #N is read as <board name>#N). {{SENDER_MIRROR_STRIPPED}}
