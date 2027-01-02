"""member_reach.py: what a member who is no admin of the instance (service/member_scope.py `restricted`) reaches at all. The lists below are closed: a tool, a route or a client verb that is not written
here refuses such a member until someone adds it, having looked at what it gives them. Being listed only lets the call through to the tool or route, whose own checks still answer
(an owner's or admin's page stays theirs). tests/member_reach_scenario.py fails on a route or tool of the server that is not listed here."""
from __future__ import annotations

import sys

# `message` is listed so that the relay answers it (service/messaging.py): its own refusal, a VM's cos pair (member_scope.vm_pair) and a member writing to their own cos back (member_scope.own_back) aside.
TOOLS = frozenset({
    "anchors", "autonomy", "brief", "bump_versions", "canvas", "complete", "confirm", "create", "get", "get_file", "invite", "message", "route", "rules", "sessions", "slack_post", "start", "update",
})

# The writes and reads of /client/{what} for a member's machine token or key pass. A write that is the whole fleet's is refused by its own flag and is not listed.
CLIENT_WRITES = frozenset({
    "ack", "anchor-add", "answer", "bare-board-id", "catch", "client-mint", "consent-stop", "consent-twin", "consent-twin-end", "consent-verdict",
    "delivery-points", "drain", "event", "held", "inbox-hold", "inbox-release", "item-open", "job", "job-failed", "job-gap", "job-ok",
    "keys-approve", "may-sign-in", "message", "migrate", "orphan-handover", "outside-agent", "poll", "project", "project-agent", "project-agent-mandate", "project-agent-move",
    "project-agent-rename", "project-agent-retire", "project-list", "question", "question-close", "rebullet", "recycle-due", "recycled", "register",
    "said-vouch", "seen", "setup-result", "state", "terminal-prompt",
})
CLIENT_READS = frozenset({
    "agent-listed", "agent-name", "anchors-record", "answer", "asks-named", "background-wanted", "brief", "config", "consents", "decision-time", "for-you",
    "holds", "inbox-holds", "inbox-waiting", "involved", "item-facts", "item-record", "items", "jobs", "notice", "open-records", "outside-agents", "page-ts", "project",
    "project-activity", "project-fields", "projects", "projects-record", "puller-lag", "recycle-wanted", "registry", "requests", "roles", "roster", "rules",
    "search", "state-files", "test-items", "whoami", "your-move",
})

# What a board-held machine token (service/member_scope.py `_board_only`: a call by the board's name, or a machine [vm_github] names) may call, and nothing else: every other
# /client route, one added later included, is refused until it is named here. Each is (method, the `what` of /client/{what}, or the route as declared).
VM_TOKEN_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("POST", "poll"),                 # its puller takes the lines for the sessions assigned to it
    ("POST", "ack"),                  # ... and confirms what it delivered
    ("POST", "job-failed"),           # a job of its own host failed: that host's alert item
    ("POST", "job-ok"),               # ... and the job's next run closes it
    ("POST", "/client/jobs"),         # the board's job VM takes its model jobs (core/vm_jobs.py, which asks for [vm_jobs]'s machine and address besides)
    ("POST", "/client/job-result"),   # ... and answers them
    ("GET", "registry"),              # a session's hooks: which pages are projects
    ("GET", "project"),               # one project's record
    ("GET", "projects-record"),       # which agent is on which project
    ("GET", "roster"),                # the board's agents
    ("GET", "roles"),                 # each agent's role
    ("GET", "items"),                 # what a session still moves, at the end of its turn
    ("GET", "item-facts"),            # ... and what its report says of an item
    ("GET", "item-record"),           # one item in full
    ("GET", "asks-named"),            # the standing asks a message named
    ("GET", "page-ts"),               # whether a project page is owed a write
    ("GET", "inbox-waiting"),         # whether a line waits for a session it takes lines for, yes or no (service/client_reads.py refuses any other key)
})
# All the page token ([web] page_token) may call of /client on a call that came in at the board's own name: these reads, and none of VM_TOKEN_ROUTES. Its two other calls are not client routes of a token:
# `POST /keys/pass` (web/app.py BoardAddress), whose pass opens `POST /client/answer` and `POST /client/said-vouch` there (web/client_answer.py).
PAGE_TOKEN_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("GET", "your-move"),             # the first member's rows only (service/client_reads.py)
    ("GET", "requests"),              # ... the same
    ("GET", "/client/items/{key}"),
    ("GET", "/client/canvases/{n}"),
    ("GET", "item-facts"),            # one id and four fields of the first member's own or shared item; `key` is not read (service/client_reads.py)
})
VM_TOKEN_CLOSED = "Refused: this call is not open to a VM's board token."

# All a VM's delivery key may call, each a POST of /client/<name> (web/delivery_gate.py refuses it everything else, and no other token is held by this list).
DELIVERY_ROUTES: tuple[str, ...] = ("vm-github-tokens", "vm-release-autonomy", "vm-release-state", "review-verdicts")
DELIVERY_CLOSED = "Refused: this call is not open to a VM's delivery key."

# All a reviewer's key may call (core/review_verdicts.py), held the same way.
REVIEWER_ROUTES: tuple[str, ...] = ("review-verdict",)
REVIEWER_CLOSED = "Refused: this call is not open to a reviewer's key."

# All a deployer's key may call (service/release_state.py), held the same way.
DEPLOYER_ROUTES: tuple[str, ...] = ("release-state",)
DEPLOYER_CLOSED = "Refused: this call is not open to a deployer's key."

# /client/vm-github-tokens and /client/vm-release-autonomy are not in VM_TOKEN_ROUTES: they are for a delivery key alone (service/vm_github.py).
# Not listed in ROUTES on purpose: /client/vm-github-tokens. It hands out write tokens of the instance's GitHub App, and never to a member who is no admin,
# so a key that names such a member is refused here even when it is the named one. /client/vm-release-autonomy, the same key's one read, is closed to such a member the same way.
# Nor are /client/review-verdict and /client/review-verdicts: each is for one kind of key (service/review_verdicts.py). /review-verdicts/allow is listed: it answers the board's owner alone.
# Nor are /client/jobs and /client/job-result: they are the job VM's alone (core/vm_jobs.py), and a job's text is the board's.
# Nor are /client/release-state (the deployer's key alone) and /client/vm-release-state (a delivery key's read) (service/release_state.py).
# the templates as they are declared (custom_route). The routes that serve sessions answer to their own guards; they are listed so that those give the refusal.
ROUTES: frozenset[str] = frozenset({
    "/review-verdicts/allow",
    "/", "/.well-known/assetlinks.json", "/agents", "/answer-tokens", "/api", "/api/{rest:path}", "/app-signin", "/app-signin/start", "/app-signin/{rest:path}", "/app-update",
    "/app-update/{rest:path}", "/audit/status", "/audits", "/board", "/boards", "/canvas", "/canvas/{n}", "/canvas/{n}/raw", "/canvas/{n}/revision",
    "/canvas/{n}/versions/{id}", "/canvas/{n}/versions/{id}/raw", "/chat", "/client/canvases/{n}", "/client/colors/combos", "/client/colors/combos/delete",
    "/client/for-you/seen", "/client/items/{key}", "/client/items/{key}/files/{id}/{name}", "/client/{what}", "/closed", "/colors/combos", "/colors/combos/delete",
    "/drive", "/find", "/for-you/seen", "/fragment-routes.json", "/frontdoor/home-rows", "/frontdoor/owns", "/frontdoor/page-written", "/frontdoor/search",
    "/frontdoor/verify", "/harness", "/hook/github", "/index.html", "/items/{key}/answer", "/items/{key}/answer-frame", "/items/{key}/brief", "/items/{key}/files",
    "/items/{key}/files-up/{token}", "/items/{key}/files/{id}/{name}", "/items/{key}/send-report", "/jobs", "/jobs/{name}", "/jobs/{name}/on/{machine}", "/join",
    "/keys/enroll", "/keys/pass", "/landed", "/landed/clear", "/landed/seen", "/landed/unclear", "/lane/{lane}", "/machines", "/new", "/not-set-up/{row}", "/open",
    "/open-counts.json", "/overview", "/prefs/frame-origins", "/prefs/lang", "/prefs/panel-open", "/prefs/panel-order", "/projects", "/render-stamp",
    "/routing/{key:path}", "/runners", "/runners.json", "/runners/switch", "/s/{name}", "/search", "/search.json", "/sessions", "/sessions/{rest:path}", "/shell", "/side",
    "/static/{name}", "/ui/callback", "/ui/login", "/ui/logout", "/usage", "/{name:path}",
})


CLIENT_CLOSED = "Refused: this call is not open to a member who is no admin of the instance."


def log_client_refusal(who: str, method: str, what: str) -> None:
    """The one log line of a refused client write or read. `who` is `machine:<name>`; the name asked for is clipped and quoted, so it cannot write a second line."""
    print(f"member refused: {method} /client/{what[:60]!r} by {who!r}", file=sys.stderr, flush=True)


def tool_refusal(name: str) -> str:
    return "" if name in TOOLS else f"Refused: {name!r} is not open to a member who is no admin of the instance."
