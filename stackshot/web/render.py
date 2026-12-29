"""render.py — the stackshot board's text renderer (markdown · brief) and the helpers the server, the tools and the search index read. render(data_dir, mode) returns the text;
render_all() returns both from one load. Shape: pure text helpers at module level, and a Board that loads the store, the fleet state and the hub status ONCE and carries the model
(sessions, projects, anchors). The two emitters, markdown and brief, are web/board_text.py; item text's links and markdown are
web/item_markdown.py, the History web/history_view.py, the icon and font addresses web/asset_urls.py. The board's web pages are drawn by ui/render.py."""
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]
import json, os, sys, datetime, re, html as H
from urllib.parse import quote
from stackshot.core.store import load_dir   # a letter folder's items by id, through the cached reader
from stackshot.core import board_fields as _bf
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.core import datewords as _datewords   # a date in words, and when it says its year
from stackshot.core import behind_door_members as _bdm   # the name this board is shown under: the header's and the tab's title
from stackshot.fleet import fleet as _fleet   # the session and machine view, and the one rule for a session's presence (running / present)
from stackshot.model import title_label as _tl   # the leading tag an older title still carries, hidden wherever a title is shown (title_label.py)
from stackshot.model.ask_shape import (ASK_FORM, ASK_MAX, ASK_RE, OPTION_LABEL_MAX, OPTION_LINE_MAX, OPTIONS_MAX, OPTIONS_MIN, _HOST_RX,   # the ask line, its options
                                        mockup_hit as mockup_hit, mockup_hosts, options_of, parse_ask as parse_ask)   # and the mockup rule (ask_shape.py)
from stackshot.github import ghsync as _gh   # how an id is written for a person (board-tmp-<machine>#3) and its page address (/items/<n>)
from stackshot.waits import waiting as _wt   # what an item waits on and whose move it is (waiting.py)
from stackshot.anchors import anchor_scope as _ascope   # which anchors count for an item, from every project's page (anchor_scope.py)
from stackshot.model import model as _model   # the item model: dead, alive or waiting, the mover and the wait (model.py)
from stackshot.model import said_wait as _saidwait   # an alive item whose next line says it waits reads waiting (said_wait.py)
from stackshot.model import queued as _queued   # a mover busy on another item: its other items on an agent read waiting, queued behind it (queued.py)
from stackshot.web import i18n as _i18n   # the languages the pages' string table names (LANGS)
from stackshot.web.ui import kit as _kit   # the state words: the heading the home page draws over each list (kit.title)
from stackshot.web.ui.lookup_shared import SharedLookups   # the names and lookups both renderers share
from stackshot.web.board_text import TextViews, link_label, m_link, open_ask, WATCH   # noqa: F401  board.md and the brief (board_text.py); the moved names, still importable from here
from stackshot.web.ui.text_shared import (split_outside, next_steps, sentences, _sent, anchor_key, dur, cli_behind, esc, _CODE, _LINK_OR_CODE, _code, BARE_TLDS, BARE_TLD_NEEDS_PATH, CODE_RECEIVERS,      # noqa: F401  the moved names, still importable from here
    _ADDR_RX, _addresses, _board_host, _url_own, _own_target, _a_html, _PLAIN_LINK, _md_drop_bad_links, _md_text, _md_own_links, _md_link_open, _md_link_close,
    _MD_LIST, _MD_FENCE, _md_prep, badge)   # the text helpers both renderers share (ui/text_shared.py)
from stackshot.web.item_markdown import (nested_html, linkify, md_block, md_inline,      # noqa: F401  the item text's links and markdown; the moved names, still importable from here
    _bare_link, _linkify_run, _linkify_plain, _md_bare_urls, _md_image, _md_make, _md)
from stackshot.web.asset_urls import ICON_DIR, asset_version, ICON_V, icon_href, FONT_DIR, FONT_FAMILY, font_slices, FONT_SLICES, font_href      # noqa: F401  the icons' and the font's addresses; importable from here
from stackshot.web.history_view import HistoryViews, WHOSE, _OWNER, HISTORY_CAP, HIST_NEXT_CLIP   # noqa: F401  an item's History; the moved names, still importable from here
from stackshot.web import home as _home   # the home page's three lists on that model: Your move, On agent, Waiting (home.py); board.md and the brief count from them
from stackshot.core import instance as _inst   # the board's address (the brief renders on a client machine with the standard library alone: no model/ids.py here, which needs fastmcp)
from stackshot.projects import projects as _prj   # the project record: an agent registered there whose page line is still owed (with_pending)
from stackshot.model import model as _model   # the item model: dead, alive or waiting, the mover and the wait (model.py)
from stackshot.fleet import sessions_registry as _sr   # the permanent session id: a stored id is shown as the session's name now, and two forms of one session read as one


def fleet_names():
    """letter → fleet name: session-names.tsv first (a box with no fleet state yet), then the fleet state's own `fleet` name (fleet.names)."""
    from stackshot.fleet import fleet as _fl
    return _fl.names()


def render(data_dir: str, mode: str = "full") -> str:
    """The board as text: mode = full (markdown) · brief."""
    return Board(data_dir).render({mode})[mode]


def render_all(data_dir: str) -> dict:
    """brief and full from ONE load of the store."""
    return Board(data_dir).render({"brief", "full"})


def your_move(data_dir: str) -> list:
    """The owner's whole Your move group, one dict per item (Board.your_move), for the client read `your-move`."""
    return Board(data_dir).your_move()


def your_move_group() -> dict:
    """The name of the Your move group in each language of the string table, {code: the heading the home page draws over the list}. It is `kit.title`, the lookup the page itself uses, asked once per language, so the
    words are the page's own and none is copied here. A language with no catalog on this install gives what the page gives in that case: the English text."""
    return {lang: _kit.title(_kit.YOUR_MOVE, lang) for lang in _i18n.LANGS}


# ---------------- text helpers (pure: no board state) ----------------
def server_mark(r):
    """" (set by the server)" beside a wait's date that the server stored because the call gave none (model.server_end: only while the date is still that day), "" otherwise: the agent reads
    (board.md's parked mark, the brief's newly parked line) tell it from a date the caller gave."""
    return f" {_model.SERVER_SET}" if _model.server_end(r.get("metadata") or {}) else ""


def recycle_due(r, open_after):
    """The item is one a pane recycle would serve now, as far as the item itself says: open, flagged
    (waits_recycle), and either not on hold or on hold for the recycle alone (held_only_for_recycle). Both the server's
    recycle-wanted (the fleet tool's watchdog, which adds its per-machine filters) and the board's "Pane recycle pending" line use it,
    so the two never disagree about which items wait."""
    if r.get("status") != "open" or not waits_recycle(r): return False
    if _wt.stored_until(r.get("metadata") or {}) and _wt.kind_of(r.get("metadata") or {}) in ("time", "item"): return False      # parked on a date or on an open item (the one until, no hold beside it): held for something else too
    return not is_held(r) or held_only_for_recycle(r, open_after)
def open_options(r):
    """The options while they are an open choice: an open item that still needs his decision (an
    item whose decision had left its needs still drew its options and read as waiting on him). [] otherwise; the item page
    keeps them in its History, on the line where the decision left the needs."""
    return options_of(r) if r.get("status") != "completed" and needs_kind(r) == "call" else []
def when_words(t, clock=True, today=None):
    """"Thu Mar 5th 18:30" (clock=False: "Thu Mar 5th"), with the year when it is not the current one ("Fri Mar 5th 2027 18:30"): the rulebook's form for a date a person reads. t = an aware datetime
    (drawn in its own zone) or a date (no clock); today = the caller's own now (core/datewords). Board.when and the server's replies use it."""
    return _datewords.when_words(t, today, clock)
def age_words(seconds):
    """An age in words: "12 min", "5 h", "2 d" (minutes below 90 min, hours below 36 h, days from then on)."""
    m = int(max(0.0, float(seconds)) // 60)
    return f"{m} min" if m < 90 else (f"{m // 60} h" if m < 60 * 36 else f"{m // 1440} d")
def id_href(g): return _gh.item_path(g)                # an item's own page: /items/s5,
def item_href(r): return id_href(r["gid"])                         # an issue-numbered item's at /items/<n>, a temporary one's at /items/board-tmp-<machine>-3
def ago(s): return "just now" if s < 60 else dur(s) + " ago"
# what a mention never reaches in escaped HTML (Board.mentions): an existing link, code, a tag (its attributes, an href), a
# `backticked` span (within one text run: a stray backtick never pairs across cells) and an entity (&#x27; would read as the
# id x27); left to right, so the first match wins
_MSKIP = r"<a\b[^>]*>.*?</a>|<(?P<raw>code|pre|script|style)\b[^>]*>.*?</(?P=raw)>|<[^>]*>|`[^`<>\n]+`|&#?\w+;"
_BOARD_MENTION = r"board-tmp-[a-z0-9-]*[a-z0-9]#[1-9]\d*|<B>#[1-9]\d*"   # an issue-numbered or temporary id as a person writes it (<B>: board or this board's own name, ghsync.id_word)


from stackshot.anchors.anchors import KINDS as _KIND     # an anchor id's prefix → its type; the one table, shared with anchor-hub
from stackshot.anchors import anchors as _anc   # roles.json's live flag per session (roles_live)
from stackshot.web.ui.state_shared import (receiver_type as receiver_type, due_of as due_of, sort_key, needs_of as needs_of, needs_sessions as needs_sessions, needs_kind, shown_ref as shown_ref, same_ref, after_of, state_words as state_words, after_open, is_parked, is_verifying as is_verifying, is_held,
    wake_of, wait_date_of as wait_date_of, wake_key, HOLD_WHY as HOLD_WHY, clean_anchor_entries, hold_whys, hold_set_of, hold_at, hold_by, provision_lag, waits_recycle,
    held_only_for_recycle, answers_of as answers_of, yesno_options as yesno_options, option_lines as option_lines, confirmed_at as confirmed_at, freshness, ask_of as ask_of, _vtime as _vtime, shown_full as shown_full, shown, rid_full, proj_key, proj_top as proj_top,
    NO_OUTCOME as NO_OUTCOME, outcome_word as outcome_word, outcome_of as outcome_of)   # the item state helpers both renderers share (ui/state_shared.py)
_KIND_ORDER = ["Slack", "Notion", "Gmail", "Drive", "GitHub", "Link"]
# The Board's class-level constants live here, at module level, and the class names them back (`Board.NAME is NAME`), so an edit of one binds that name
# and not the class (tests/suitemap.py picks the suites that read it, not every suite that ran a Board scope). Board's own methods read the module name.
NO_AGENT = "no agent"      # D7: the group of an open item that sits under no agent (it is the owner's and its `then` names none)
_SENT = {"decision": ("ok", "Sent: your answer is on the item, it has left your queue, and the agent on it has been told."),
         "comment": ("ok", "Sent: your comment is on the item and the agent on it has been told."),
         "empty": ("warn", "Nothing sent: write something in the box, or pick an option."),
         "emptynote": ("warn", "Nothing sent: write a note to send it."),
         "toolong": ("warn", "Nothing sent: the text is too long."),
         "stale": ("warn", "Nothing sent: the item no longer asks this (its question, options or needs changed). Read it again below.",
                   "Nothing sent: the ask changed before your answer arrived; open the item to read it again."),
         "stalenote": ("ok", "Sent as a comment: the item no longer asks this, so your note is on it as a comment. Read the item again below.",
                       "Sent as a comment: the ask changed before your answer arrived, so your note is on the item as a comment; open the item to read it again."),
         "closednote": ("ok", "Sent as a comment: the item is closed, and your note is on it."),
         "closed": ("warn", "Nothing sent: the item is closed."),
         "done": ("ok", "Done: the item goes on to its next mover."),
         "donenote": ("ok", "Done: the item goes on to its next mover, and your note went along."),
         "stepreply": ("ok", "Sent: your note is on the item and its next mover has it. It decides whether the step is done, and hands the item back to you if it was a question."),      # the item page names who: sent_html(taken_by=)
         "nomover": ("warn", "Nobody is set to take this item next, so nothing was recorded. Write a comment instead."),
         "nostep": ("warn", "Nothing sent: the item has no step for you any more. Read it again below.",
                    "Nothing sent: the item has no step for you any more; open the item to read it again.")}


class Board(HistoryViews, TextViews, SharedLookups):
    """The board's data, read once: items, sessions, projects, anchors, versions, the hub's status — and what is drawn from it."""

    def __init__(self, data_dir: str, now=None):
        ZONE = _cfg.tz(); now = now or datetime.datetime.now(ZONE)
        PUB = _fleet.publisher()                                                 # the box that runs the server: first column, always live
        FLEET = fleet_names()                                                    # letter → fleet name
        TITLE = _bdm.site_title() or str(_cfg.get("instance", "title") or _cfg.get("instance", "name") or "stackshot")      # the board's record first (core/behind_door_members.py), the config for a board with none
        _PKGS = list(_cfg.MACHINES_PANEL_PACKAGES.value())
        PKG_ORDER = [x["name"] for x in _PKGS]                                   # rows of the Machines panel, top to bottom
        OWNER = {x["name"]: x["owner"] for x in _PKGS if x.get("owner")}         # the session with jurisdiction over a package; its card links to it
        ANCH_STATUS_FILE = str(_cfg.state("anchor-hub", "status.json")); VERSIONS_FILE = str(_cfg.state("site", "versions.json"))

        rows, urls = [], {}
        SESS = {}                      # session objects by id (transcript UUID / cse_…) and by "name:<label>"
        # sessions (heartbeat, the fleet tool): the LIVE store outside git (fleet.py), {id: {name, url, seen, machine}}
        # keyed by the pane's transcript UUID; a LEGACY {name: url} shape is still accepted. urls[L] keeps name → url, SESS
        # collects session objects by id and by name. Items stay in board-data/<letter>/ in git.
        for L in _fleet.letters():
            urls[L] = {}
            for k, v in _fleet.read(L, "sessions").items():
                if isinstance(v, dict):
                    v = {"id": k, "kind": "pane", "machine": v.get("machine") or L, **v}
                    SESS[k] = v
                    if v.get("name"): urls[L][v["name"]] = v.get("url") or ""
                else:
                    urls[L][k] = v; SESS.setdefault("name:" + k, {"id": "", "kind": "pane", "machine": L, "name": k, "url": v})
        # by name: the running session first, then the one gone most recently. A gone row keeps a session's identity (name,
        # link, machine) so its items still name their owner; it never takes a name from a live one.
        for v in sorted([x for x in SESS.values() if x.get("id") and x.get("name")], key=lambda x: (0 if _fleet.running(x) else 1, _fleet.gone_for(x))):
            SESS.setdefault("name:" + v["name"], v)
        letters = sorted(x for x in os.listdir(data_dir) if len(x) == 1 and os.path.isdir(os.path.join(data_dir, x))) if os.path.isdir(data_dir) else []
        for L in letters:
            d = os.path.join(data_dir, L)
            urls.setdefault(L, {})
            merged = load_dir(d)
            for t in merged.values():
                if t.get("status") == "deleted": continue
                t["metadata"] = t.get("metadata") or {}
                if t.get("status") == "on_hold": t["status"] = "open"; t["metadata"]["hold"] = True   # the retired status
                t["L"] = L; t["gid"] = f"{L}{t['id']}"
                t["owner"] = t["metadata"].get("owner") or t.get("owner") or ""   # metadata.owner is what the server writes; a top-level key is CLI-era legacy (it masked an owner change)
                t["_updated"] = datetime.datetime.fromtimestamp(float(t.get("updated") or os.path.getmtime(t["_path"])), ZONE)   # item clock first, file mtime for legacy items
                rows.append(t)
        open_ids = {r["gid"] for r in rows if r.get("status") != "completed"}
        for t in rows:
            t["_after"] = [g for g in after_of(t) if g in open_ids and g != t["gid"]] if t.get("status") != "completed" else []   # the open items it waits on
        for t in rows:
            t["_fresh"], t["_age"] = freshness(t, now)   # "fresh" | "stale" | "held", seconds since last confirmed; for the queue's ⚠ (drawn by the board side)

        _PROJ = {}
        try: _PROJ = json.load(open(os.path.join(data_dir, "projects.json"), encoding="utf-8")).get("pages", {})
        except Exception: _PROJ = {}
        _PROJ = _prj.with_pending(_prj.with_record(_PROJ))               # A form-made agent showed under Unregistered: one whose page line is still owed is the project's agent here too (the page wins; a retired project gains none)
        live    = [r for r in rows if r.get("status") != "completed" and not is_parked(r)]   # active open items; parked ones (on hold, or after an open item) are kept apart (below)
        held    = sorted([r for r in rows if is_parked(r)], key=lambda r: (wake_key(r), sort_key(r)))
        needs   = sorted([r for r in live if needs_kind(r)], key=sort_key)
        n_call  = [r for r in needs if needs_kind(r) == "call"]
        n_relay = [r for r in needs if needs_kind(r) == "relay"]
        agent   = sorted([r for r in live if not needs_kind(r)], key=sort_key)   # the next move is a session's (status is open|completed, no in-progress)
        done    = sorted([r for r in rows if r.get("status") == "completed" and not _model.is_moved_stub(r) and (now - r["_updated"]).days <= 14], key=lambda r: r["_updated"], reverse=True)
        n_open  = len(needs) + len(agent)              # active open items only; the totals drawn (brief(), the stat tiles, board.md) add the held ones
        open_rows = needs + agent + held               # on hold is a kind of on agent: parked work on the agent side keeps its project row
        by_proj = {}                                   # project page → open items (the index is by project, sessions are a column)
        # the board row an item sits on is decided by the page tree, not by the page it names: the nearest
        # page in its chain that declares `board_row: true`, else the top-level page; the item keeps naming the specific page,
        # which stays the accountable one (page debt, keeper, anchors). A row's anchors are the union of its pages'.
        self.proj = _PROJ
        self.live_flags = _anc.roles_live()            # roles.json's per-session `live` flag (sala's session list; absent when sala could not be read): a name that is not live is not drawn in a session list
        for r in open_rows: by_proj.setdefault(self.row_of(proj_key(r)), []).append(r)
        self.group = {}
        for k in _PROJ: self.group.setdefault(self.row_of(k), []).append(k)
        SCOPES = list(_cfg.get("scopes", "order") or ["personal"])   # the board's project groups, derived from the page's org, tags and key (never a new field)
        _SC_DEFAULT = str(_cfg.get("scopes", "default") or SCOPES[0]); _SC_ORG = _cfg.get("scopes", "by_org") or {}; _SC_TAG = _cfg.get("scopes", "by_tag") or {}; _SC_PRE = _cfg.get("scopes", "by_prefix") or {}
        _ANCH_STATUS, _ANCH_SINCE, _st = {}, None, {}
        try:
            _st = json.load(open(ANCH_STATUS_FILE))
            _ANCH_STATUS = _st.get("anchors", {})
            _ANCH_SINCE = datetime.datetime.strptime(_st.get("history_since") or _st["started"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=now.tzinfo)
        except Exception: pass
        try: _ANCHORS = json.load(open(os.path.join(data_dir, "anchors.json"), encoding="utf-8"))
        except Exception: _ANCHORS = {}
        try: _vdoc = json.load(open(VERSIONS_FILE, encoding="utf-8"))       # written by versions.py; absent = no versions shown
        except Exception: _vdoc = {}
        versions = _vdoc.get("packages", []) if isinstance(_vdoc, dict) else []
        self.data_dir = data_dir
        self.now, self.title, self.pub, self.fleet, self.pkg_order, self.owner, self.scopes = now, TITLE, PUB, FLEET, PKG_ORDER, OWNER, SCOPES
        self.rows, self.sess, self.proj, self.anchors, self.versions = rows, SESS, _PROJ, _ANCHORS, versions
        self.hub_status, self.anchor_status, self.anchor_since = _st, _ANCH_STATUS, _ANCH_SINCE        # anchor-hub's status.json, its per-anchor part, the start of its change record
        self.needs, self.n_call, self.n_relay, self.agent, self.done, self.n_open, self.by_proj = needs, n_call, n_relay, agent, done, n_open, by_proj
        self.held = held                               # on-hold items, by wake: drawn as on agent (muted, a pause mark) but never in the queue,
                                                       # and never under your call / on others even when they keep a needs field
        self.recycle = sorted([r for r in rows if recycle_due(r, after_open(r))], key=lambda r: (r["_updated"], sort_key(r)))   # the open items
                                                       # a pane recycle would serve (not held, or held for the recycle alone: recycle_due, the test the
                                                       # server's recycle-wanted uses), oldest update first (as the queue orders); the status line lists them
        open_w = [r for r in rows if r.get("status") != "completed"]
        self.undelivered = [r for r in open_w if isinstance(r["metadata"].get("undelivered"), list) and r["metadata"]["undelivered"]]   # a notice that could not be delivered, on the item
        self.basis_waits = sorted([r for r in open_w if _wt.basis_of(r["metadata"])], key=lambda r: (wake_key(r), sort_key(r)))   # waits that stand on a real-world date (wait_basis): listed once a week in the head
        self.provision = provision_lag(now)            # [(hostname, online)] of the boxes whose stackshot puller is behind
        self.mfacts = {L: _fleet.read(L, "machine") for L in _fleet.drawn_letters()}   # each drawn machine's view (a retired box gives no alert card): its last setup run and update attempts (machine_alerts)
        self._sc = (_SC_DEFAULT, _SC_ORG, _SC_TAG, _SC_PRE)

    # ---------------- the model ----------------

    def sess_of(self, owner, owner_name=""):
        """Resolve an item's owner (session id, or a legacy name) to {id, kind, name, url, machine}."""
        o = str(owner or "")
        if not o: return None
        if o.startswith("cse_"):     # cloud session: its claude.ai title and link from the CLI's own lookup (cloud.py);
            from stackshot.core import cloud as _cloud   # a chat's workspace opens as the chat and keeps the name the session gave
            ci = _cloud.info(o)
            return {"id": o, "kind": "cloud", "name": ci["title"] or owner_name or o, "url": ci["url"], "machine": "c"}
        sid = _sr.resolve(o)
        if sid:                      # the fleet tool's registry knows the session (step B): its name now, on the object of its present transcript
            nm = _sr.display_name(sid) or o
            best = None
            for t in _sr.transcripts(sid):
                x = self.sess.get(t)
                if x is not None and (best is None or (_fleet.running(x), str(x.get("seen", ""))) >= (_fleet.running(best), str(best.get("seen", "")))): best = x
            base = best or self.sess.get("name:" + nm) or {"id": sid, "kind": "pane", "name": nm, "url": "", "machine": ""}
            return {**base, "name": nm}
        if o in self.sess: return self.sess[o]
        if "name:" + o in self.sess: return self.sess["name:" + o]
        return {"id": o if len(o) >= 32 else "", "kind": "pane", "name": owner_name or o, "url": "", "machine": ""}
    # A session name on the web pages links to that session's view in the fleet tool's web UI (link
    # the board and the fleet tool both ways, so on a phone one tap takes the owner from an item to its session; Remote
    # Control is not relied on, so the name no longer opens the url the fleet tool's store gives, which board.md and the brief keep). The link is
    # by permanent id, [client] session_view with {id} (the name, url-quoted, in {name}; a session the registry does not resolve is linked by its name), read at use (a reload is live), and only while the session holding that name
    # has a live pane by fleet's one rule (present: running, or relaunching within the grace; the name's row is the running
    # one first, else the latest gone, __init__). A name with no live pane, a cloud session's included, stays plain text.
    # Every place that shows a session name draws it here, inline mentions too; the view is another site, so it opens in a new
    # tab, which the installed app's click handler (_APP_HEAD) leaves outside the app window.
    def sess_href(self, name) -> str:
        """The fleet tool's view of the session named `name` ([client] session_view) when it has a live pane, else ""."""
        tpl, n = str(_cfg.get("client", "session_view") or ""), str(name or "")
        x = self.sess.get("name:" + n) if n else None
        if not tpl or not x or x.get("kind") != "pane" or not _fleet.present(x): return ""
        return _sr.session_link(n, tpl)[0]
    def sess_html(self, name, label=None, cls="", title=None, arrow=False, inner=None) -> str:
        """A session name as HTML: a link to its view (sess_href) when it has a live pane, else the text. label = the words shown
        (default the name; "a/name" or a "-main" suffix on the index), escaped here; inner = HTML already escaped, in its place.
        cls goes on the link or on a <span> around the text; title on the link (default "open this session in <[fleet] tool_name>",
        "open this session's view" when that is unset), and on the span only when given."""
        body = inner if inner is not None else esc(name if label is None else label)
        u = self.sess_href(name); c = f' class="{esc(cls)}"' if cls else ""
        tool = _cfg.fleet_tool(); lt = title or (f"open this session in {tool}" if tool else "open this session's view")
        if u: return (f'<a{c} href="{esc(u)}" target="_blank" rel="noopener" title="{esc(lt)}">'
                      f'{body}{" ↗" if arrow else ""}</a>')
        t = f' title="{esc(title)}"' if title else ""
        return f'<span{c}{t}>{body}</span>' if cls or title else body
    def _mention_rx(self):
        """The one regex Board.mentions runs, built on first use and kept for the Board's life (a Board is one load): _MSKIP,
        else a word-bounded mention, a hyphen counting as part of the word (alpha is not found inside alpha-main).
        A mention is a known session name with a link (longest first) or an id-shaped token, board#N and
        board-tmp-<machine>#3 among them (matched first); whether that token is an item is a lookup in the id map, so nothing
        is linked for looking like an id. Machine names stay plain: not sessions."""
        if getattr(self, "_mrx", None) is None:
            mach = set(self.fleet.values())
            self._mids = {r["gid"]: r for r in self.rows}                                      # open, on hold and completed
            self._mnames = {k[5:] for k in self.sess if k.startswith("name:") and k[5:] not in mach
                            and self.sess_href(k[5:])}   # the names with a live pane (sess_href): each links to its view
            alt = "".join(re.escape(n) + "|" for n in sorted(self._mnames, key=len, reverse=True))
            self._mrx = re.compile(_MSKIP + r"|(?<![\w-])(?P<m>" + _BOARD_MENTION.replace("<B>", _gh.text_word()) + "|" + alt + r"[a-z]\d+)(?![\w-]|\.\d)", re.S)
        return self._mrx
    def mentions(self, h, own=""):
        """Escaped HTML → the same, with every inline mention of a board item or a session linked:
        an item id to its page,
        a session name to its view (sess_html), both in a new tab as the board's own id and session links open. Never inside
        a link, code, a tag or an entity; `own` (an item page's own id) stays plain. A session with no live pane stays text."""
        def _m(m):
            t = m.group("m")
            if not t: return m.group(0)
            if t in self._mnames: return self.sess_html(t, inner=t)
            g = _gh.norm(t) if "#" in t else t   # → g7, board-tmp-<machine>#3 → l3 (another machine's: no item)
            r = self._mids.get(g)
            if r is None or g == own: return t
            return f'<a href="{item_href(r)}" target="_blank" rel="noopener" title="{esc(self.titled(r))}">{esc(shown(g))}</a>'
        return self._mention_rx().sub(_m, h)
    def md_line(self, text, own=""):
        """One line (a Next step) → inline HTML (md_inline), mentions linked."""
        return self.mentions(md_inline(text), own)
    NO_AGENT = NO_AGENT
    def lab(self, r):
        """The agent label an item is drawn under ("machine/name"); the no-agent group's name for an open item that sits under none; "" for a closed item with no session
        (a closed item has no mover, so there is nothing to name: the store letter "g" it used to return drew as a stray letter on the Completed rows)."""
        x = self.sess_of(*self.mover_ref(r))
        if not x: return NO_AGENT if r.get("status") != "completed" else ""
        return f"{x.get('machine') or r['L']}/{x.get('name') or x.get('id')}"
    def _lines(self, k, rs):
        """A project's lines on the index, each a session with the open items it owns (an agent is its own
        row with its items on it, instead of a hover): the keeper first, then the other owners by label.
        → [(label, url, short, is_agent, rows, flag, tip)]; short as in keeper_split(); with no keeper the owners are plain lines.
        When the hub page lists its agents (`agents:`), every listed agent has a line, with or without an open item, and the
        line says what does not match: flag "unlisted" = it owns an item here but the page does not list it; "no session" =
        the page lists it but no such session is known to the fleet. tip = the agent's one line of mandate from the page.
        Every session is listed, background agents too (board.md and brief read this); the index thins it in index_lines().
        On a hub row the page's keeper gets a line only while it owns an open item here or is a listed agent
        (retired name-line sessions were back on the index); with no pane it is flagged "no session"
        (a cloud keeper counts as live). Otherwise its line goes and the others keep their full labels.
        _lines → (has a name line first, the lines)."""
        st, others = self.keeper_split(k, rs)
        theirs = {id(r) for _u, g, _s in others.values() for r in g}
        front, back = self.agent_roles(k)
        decl = {**front, **back}; sname = st[0].split("/", 1)[-1] if st else ""; smach = st[0].split("/", 1)[0] if st else ""
        srows = [r for r in rs if id(r) not in theirs] if st else []      # the keeper's own items (keeper_split() left them out of others)
        sflag = ""
        if st and decl:                                                    # a hub row (agents listed): the keeper is no line of its own for nothing
            if not srows and sname not in decl:
                st, sname = None, ""                                       # dropped: no label is shortened against a line that is not shown (smach still names the machine of an unknown listed agent)
                others = {l: (u, g, "") for l, (u, g, _s) in others.items()}
            else:
                sx = self.sess.get("name:" + sname)
                sflag = "" if smach == "c" or (sx and _fleet.present(sx)) else "no session"
        out = [(st[0], st[1], "", False, srows, sflag, decl.get(sname, ""))] if st else []   # a keeper the page lists keeps its mandate
        rest, seen = [], set()
        pair = _bf.pair()      # the board's own agents are its members on every project: never "unlisted"
        for l, (u, g, short) in others.items():
            name = l.split("/", 1)[-1]; seen.add(name)
            rest.append((l, u, short, bool(st), g, "unlisted" if decl and name not in decl and name not in pair and l != NO_AGENT else "", decl.get(name, "")))
        for name, what in decl.items():                 # a listed agent with no open item still has its line
            if name in seen or name == sname: continue
            x = self.sess.get("name:" + name)
            l = f"{(x or {}).get('machine') or smach or '?'}/{name}"
            short = name[len(sname):] if sname and name.startswith(sname + "-") and (not x or str(x.get("machine") or "") == smach) else ""
            rest.append((l, (x or {}).get("url") or "", short, bool(st), [], "" if x and _fleet.present(x) else "no session", what))   # gone past the grace: not running
        return bool(st), out + sorted(rest, key=lambda t: t[0])
    def proj_state(self, r):
        """→ (key, registry info or None). The "page older than item" badge is gone: the server's page-debt
        ledger is the one freshness signal, and the badge cost a git log per project per render."""
        k = proj_key(r)
        return k, (self.proj.get(k) if k else None)
    def row_of(self, k):
        """The board row a page key rolls up to: itself or the nearest ancestor with `board_row: true`, else its hub page (anchors.board_row_of)."""
        return _anc.board_row_of(k, self.proj)
    def proj_name(self, k):
        """The project's name without its scope: the page's `name:`, else the slug — never the long title."""
        info = self.proj.get(k) or {}
        return info.get("name") or (k.split("/", 1)[1] if "/" in k else k) or "no project"
    def label_scope(self, k):
        """The scope word in front of a project's name (projects.label_scope), read once per key for the draw; "" for no key, a key that is no page, or a single-scope instance."""
        if not k or k not in self.proj: return ""
        c = self.__dict__.setdefault("_lscope", {})
        if k not in c:
            ids, mk = self.scope_ids()
            c[k] = _prj.label_scope(k, self.proj.get(k) or {}, self.proj, ids, mk)
        return c[k]
    def scope_ids(self):
        """(key → id, the marks by id) of the id file, read once for the draw."""
        if "_scope_ids" not in self.__dict__:
            try: ids = _prj.ids_by_key()
            except ValueError: ids = {}                    # a damaged id file: the registry's own copy of the id answers
            self.__dict__["_scope_ids"] = (ids, _prj.marks())
        return self.__dict__["_scope_ids"]
    def item_scope(self, r):
        """The group a row's data carries: anchors.item_scope, the reading the client reads and the home page share (the home page in ui/render_home.py Board.item_group keeps its own copy of the rule, which the
        your-move scenario compares with this one), never suppressed — a data field for a client to read and strip itself, not a text line a person reads (text_group, below, is that one).
        board.md's own grouping by subsection (proj_scope, [scopes]) is another setting, not this one."""
        return _anc.item_scope(r.get("metadata") or {}, self.proj, *self.scope_ids())
    def text_group(self, r):
        """The group a text line shows an item under, through titled() below: item_scope's reading, but "" on a single-scope instance (there is nothing to tell one group from another, the
        rule anchors.item_group adds over anchors.item_scope)."""
        return _anc.item_group(r, (self.proj, *self.scope_ids()))
    def titled(self, r):
        """The title a text line shows: `<group> · <title>`, the group once from the item's project (text_group), the stored subject with any leading tag an older title carries hidden (title_label.bare)."""
        sc = self.text_group(r)
        return f"{sc} · {_tl.bare(r['subject'])}" if sc else _tl.bare(r['subject'])
    def stamp(self, t, cls="", quiet=False):
        """HTML: a time shown as its age (">21h ago" when it only marks the start of a silence), the full time in an instant CSS
        tooltip (a native title waits ~1 s); the page script keeps the age current. title="" stops a card's own title popping up."""
        s_ = (self.now - t).total_seconds()
        return (f'<span class="tip{" " + cls if cls else ""}" data-ts="{int(t.timestamp())}"{" data-q" if quiet else ""} '
                f'data-tip="{"no change since " if quiet else ""}{t:%Y-%m-%d %H:%M} {_cfg.tz_abbr(t)}" title="">'
                f'{">" + dur(s_) + " ago" if quiet else ago(s_)}</span>')
    def anchor_entries(self, page):
        """One page's anchors from the anchors file, as clean dicts (clean_anchor_entries)."""
        return clean_anchor_entries(self.anchors.get(page))
    def _when(self, st, added=None):
        """HTML (already escaped): the anchor's last activity as a stamp (anchor-hub reads it from the source at first sight);
        none known (a source it cannot read) → ">age ago", counted from the later of the anchor's addition and
        the start of anchor-hub's unbroken change record."""
        u = st.get("unreadable")
        if u:       # the hub asked the source and was refused: no notice can come from it
            return f'<span class="aflag" title="{H.escape("the anchors service cannot read it since " + str(u.get("since")) + " " + _cfg.tz_abbr() + ": " + str(u.get("why")), quote=True)}">unreadable</span>'
        when = "quiet"
        if st.get("last"):
            try: when = self.stamp(datetime.datetime.strptime(st["last"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.now.tzinfo))
            except Exception: when = H.escape(str(st["last"]))
        else:
            try: ad = datetime.datetime.fromtimestamp(float(added), self.now.tzinfo) if added else None
            except (TypeError, ValueError, OverflowError, OSError): ad = None      # an `added` that is no time shows nothing
            since = [x for x in (self.anchor_since, ad) if x]
            if since: when = self.stamp(max(since), quiet=True)
        if st.get("mode") == "poll": when += " · poll"
        return when
    def proj_anchor_groups(self, k):
        """A project's anchors grouped by type, in a fixed order (one row per type, one chip per type that
        opens the list). → [(kind, [(name, url, when, scope, hot)], any_hot)]."""
        from stackshot.anchors import anchors as _anc
        groups = {}
        seen = set()
        for e in [e for page in (self.group.get(k) or [k]) for e in self.anchor_entries(page)]:   # the row and every page under it
            if (str(e.get("url")), tuple(e.get("items") or ())) in seen: continue
            seen.add((str(e.get("url")), tuple(e.get("items") or ())))
            u = str(e.get("url") or ""); base, _frag = _anc.split_fragment(u)
            key = anchor_key(base); st = self.anchor_status.get(key, {}) if key else {}
            kind = _KIND.get((key or "").split(":", 1)[0], "Link")
            name = st.get("title") or st.get("label") or (key or base); url = st.get("url") or (base if base.startswith("http") else "")
            scope = "project-wide" if not e.get("items") else ", ".join(e["items"])
            hot = False
            try:
                hot = bool(st.get("last")) and (self.now - datetime.datetime.strptime(st["last"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.now.tzinfo)).total_seconds() < 86400
            except Exception:
                hot = False
            groups.setdefault(kind, []).append((name, url, self._when(st, e.get("added")), scope, hot))
        return [(kind, groups[kind], any(x[4] for x in groups[kind])) for kind in _KIND_ORDER if kind in groups]

    WATCH = WATCH
    def watch(self, k):
        """The row's watch state (a green / yellow / red icon showing status health;
        mapping by my-main), or None for the no-project row. → (state, the detail lines). Precedence bad > wait > ok > none:
        bad = an anchor anchor-hub cannot read;
        wait = a notice unruled past [pilot] waiting_minutes; ok = something watched and all of it heard and ruled;
        none = no anchors and nothing in the log. The counts go in the overlay, one per line, not in the cell. anchor-hub itself being down is the
        Machines panel's, not this column's: it blinds every row at once."""
        from stackshot.anchors import anchors as _anc
        if not k: return None
        c = self.routing_counts(k); keys = self.group.get(k) or [k]
        n_anch = sum(len(self.anchor_entries(p)) for p in keys)
        bad = sum(1 for p in keys for e in self.anchor_entries(p)
                  if (self.anchor_status.get(anchor_key(_anc.split_fragment(str(e.get("url") or ""))[0]) or "") or {}).get("unreadable"))
        mins = lambda key, d: int(float(_cfg.get("pilot", key) or d))
        span = lambda m: "an hour" if m == 60 else f"{m // 60} hours" if m % 60 == 0 else f"{m} minutes"
        pl = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
        state = ("bad" if bad else "wait" if c["waiting"] else "ok" if (n_anch or c["in"] or c["pending"]) else "none")
        parts = [pl(n_anch, "anchor") + " watched" + (f", {bad} unreadable by the anchors service" if bad else ""),
                 pl(c["in"], "notice") + " in the last 24 hours"]
        if c["waiting"] > 0: parts.append(f"{c['waiting']} unruled past {span(mins('waiting_minutes', 60))}")
        return state, parts
    def when(self, ts, clock=True):
        """"Mon Mar 2nd 20:00" (clock=False: "Mon Mar 2nd"): the rulebook's form for a date a person reads, in the board's zone.
        ts = epoch seconds, a datetime, or a date (a date has no clock)."""
        if isinstance(ts, datetime.datetime): t = ts.astimezone(self.now.tzinfo)
        elif isinstance(ts, datetime.date): t, clock = ts, False
        else: t = datetime.datetime.fromtimestamp(float(ts), self.now.tzinfo)
        return when_words(t, clock, self.now)
    def new_hold_words(self, r):
        """A new hold's words for the briefings: "set by my-x Sat Mar 21st 09:00 · wake Mon Mar 23rd · parked for after board#N",
        or "… · nothing holds it now" when no open after, recycle, needs external or item-scoped anchor holds it."""
        h, w = hold_set_of(r), wake_of(r)
        why = hold_whys(r, self.scoped_urls(r["gid"]), self.after_words(r))
        return " · ".join([f"set by {hold_by(r) or 'unknown'} {self.when(hold_at(r))}", f"wake {self.when(w)}{server_mark(r)}" if w else "no wake date", "parked for " + ", ".join(why) if why else "nothing holds it now"])
    def after_words(self, r):
        """"after board#N" (several: "after board#N, board#M"): the open items an item waits on, "" when none."""
        a = after_open(r)
        return ("after " + ", ".join(shown(g) for g in a)) if a else ""
    def md_hold(self, r):
        """board.md's mark on a parked item: "parked, wake Thu Mar 12th 09:30", "parked, no wake date", or "after board#N"."""
        w = wake_of(r); parts = []
        if is_held(r): parts.append("parked, " + (f"wake {self.when(w)}{server_mark(r)}" if w else "no wake date"))
        if after_open(r): parts.append(self.after_words(r))
        return "; ".join(parts)
    _SENT = _SENT


    # ---------------- the emitters ----------------
    def render(self, modes) -> dict:
        """{mode: text} for the modes asked: brief · full (markdown)."""
        out = {}
        if "brief" in modes: out["brief"] = self.brief()
        if "full" in modes: out["full"] = self.markdown()
        return out

    def base_mod(self, r):
        """The item as the model reads it before the queue rule (model.derive, then model.view: a doing item whose wake is far out with every step dated reads as waiting), once per row."""
        m = r.get("_base")
        if m is None:
            m = r["_base"] = _saidwait.overlay(r, _model.view(r, _model.derive(r, self.now.timestamp(), after_open=after_open, anchored=lambda it: str(it["gid"]) in self.scoped_urls()), self.now.timestamp(), after_open))
        return m

    def queue_map(self):
        """{item: the item it is queued behind} over the board's open rows (queued.board_queue: a mover busy on another item, `[model] queued_behind`), {} while the rule is off; read once per Board."""
        if getattr(self, "_queue", None) is None:
            self._queue = _queued.board_queue(self.rows, self.base_mod, self.now.timestamp(), _home.front_test(), name_of=_home.session_name)
        return self._queue

    def mod_of(self, r):
        """The item as the board shows it (base_mod, then the queue rule: an item behind its mover's other item reads waiting, queued behind it), once per row: the reading the home page's lists, the item page and board.md share."""
        m = r.get("_mod")
        if m is None:
            m = r["_mod"] = _queued.overlay(self.base_mod(r), self.queue_map().get(str(r.get("gid") or ""), ""))
        return m

    def scoped_urls(self, gid=None):
        """The anchors scoped to items, from every project's page in the anchors file (anchor_scope.scoped_map, the same rule the server reads): {item id: [url, ...]} in the order they were added;
        with a gid, that item's list. An `outside` item with one is an anchor wait, else a relay (the model's `anchored`)."""
        if getattr(self, "_scoped", None) is None:
            self._scoped = _ascope.scoped_map(self.anchors)
        return self._scoped if gid is None else self._scoped.get(str(gid), [])

    def queued_release_ids(self):
        """The ids of the items linked to a pull request whose release is in the release script's queue (ui/releasing.py), as the home page's Board reads them: this Board draws no Queued for release list, and reads them so such an item is not listed under Nobody on it."""
        from stackshot.web.ui import releasing as _rel  # noqa: PLC0415  (read only when some row is unattended)
        return _rel.queued_items(self.scoped_urls(), self.rows)

    def home_pairs(self, rows=None):
        """The open rows in the home page's three lists, sorted as the home page sorts them: {your-move, agents, idle, waiting} -> [(row, model)] (home.classify, home.sort_*). The one classification: the home page, board.md and the brief count and list from it."""
        rows = [r for r in (self.rows if rows is None else rows) if r.get("status") != "completed"]
        lists = _home.classify(rows, self.mod_of)
        return _home.split_idle({_home.YOUR_MOVE: _home.sort_your_move(lists[_home.YOUR_MOVE], sort_key, same_ref),
                                 _home.AGENTS: _home.sort_agents(lists[_home.AGENTS], sort_key, same_ref),
                                 _home.WAITING: _home.sort_waiting(lists[_home.WAITING], sort_key)}, self.now.timestamp(), self.queued_release_ids)

    def your_move(self) -> list:
        """The whole Your move group as the client read `your-move` serves it: one dict per item, in the group's own order (`home_pairs`, the call the home page's group, board.md and the brief draw from; the brief
        shows its first five, this shows all), {shown: the id as a person reads it, subject, url: the item's page (the path alone when the instance has no board address), ask: the open ask line or "", updated: epoch seconds of the
        item's last write (the file's time for an item that stores none), scope: the group the home page lists it under (item_scope)}. No cap: the group is as long as the owner's queue."""
        out = []
        base = _inst.BOARD_URL.rstrip("/")
        for r, _m in self.home_pairs()[_home.YOUR_MOVE]:
            if isinstance((r.get("metadata") or {}).get("owner_ok"), dict):      # sala rings for every new ask this read carries; a held change is a card on the board alone
                continue
            try: upd = float(r.get("updated") or 0) or r["_updated"].timestamp()
            except (TypeError, ValueError): upd = r["_updated"].timestamp()
            out.append({"shown": rid_full(r), "subject": _tl.bare(r.get("subject")), "url": _gh.item_link(base, r["gid"]) or id_href(r["gid"]), "ask": open_ask(r), "updated": upd, "scope": self.item_scope(r)})
        return out

if __name__ == "__main__":
    a = sys.argv[1:]
    sys.stdout.write(render(a[0], a[1] if len(a) > 1 else "full"))
