"""ui/render.py — the board's page renderer: the home, an item page, a project page, Projects, Closed (HTML). A Board loads the store, the fleet state and the hub status ONCE and
carries the model (sessions, projects, anchors) and draws the pages from it. Every address a page writes (a link, a form action, a redirect target, a script's fetch) goes through
under() (ui/__init__.py: the board is at the root address). The markdown and the brief are render.py's; the icon, font and manifest files stay at their shared addresses.
Board is built here from its loader (__init__), the page entry points (render, html, _page) and five mixins, one module each: render_lookup (names and lookups), render_item (the item page),
render_brief (brief, board.md, stylesheet), render_home (the home lists and rows, Closed, Landed) and render_panel (the project page, Projects, audits, the summary panel). The tables and small helpers
they share are render_parts; every name those modules took out of this one is imported back here."""
import contextlib
import io
import json, os, sys, glob, datetime, re, subprocess, hashlib, textwrap, html as H
from pathlib import Path
from urllib.parse import quote, urlsplit
from stackshot.web.ui import PREFIX, under   # the (empty) root prefix: every address this page writes goes through under()
from stackshot.web.ui import kit as _ui   # the one item system: the state words and tags, the one row every list draws, the type scale
from stackshot.web.ui import groups as _grp   # rows in one foldable subsection per scope: home's four lists and the Closed page (groups.py)
from stackshot.web.ui import explain as _xp   # the "?" control that holds a page's explainer text (explain.py)
from stackshot.web.ui import canvas as _ui_canvas   # the item's canvases, drawn on its page and in its brief (canvas.py)
from stackshot.web.ui.render_css import (_ISTRIP_CSS, _ABOX_MAX_VH, _BTN_CSS, _PORDER_CSS, _ABOX_CSS, _MFILES_CSS, _CARDS_CSS,
    _MACH_CSS, _AUDITS_CSS, _RUN_CSS)   # the page CSS constants (render_css.py), under the names this module always had
from stackshot.web.ui.render_js import (_THEME_KEY, _THEME_HEAD, _SST_HEAD, _AGE_FN, _TICK_JS, _LACT_JS, _APP_HEAD, _RELOAD_JS, _TOTOP_JS, _FOLD_GO, _FOLD_JS, _FOLD_HEAD, _HDR_JS, _STAMP_JS, _COPY_JS,
    _SAID_JS, _THEME_JS, _PANEL_JS, _PORDER_JS, _ANSWER_JS, _CARDS_JS, _ABOX_JS, _SENDKEY_JS, _HOME_JS, _FORYOU_JS, _LANDED_JS, _BFCACHE_JS, _BUSY_JS, _LIVE_JS, _AUDIT_JS,
    _PANEL_DOCK_PX, _AUDIT_GROUPS, _AUDIT_NOTES)   # the page scripts and head blocks (render_js.py), under the names this module always had
from stackshot.web.ui.render_text import (split_outside, next_steps, sentences, nested_html, _sent, when_words, age_words, link_label, m_link, anchor_key, dur, ago,
    landed_ago, cli_behind, esc, esc_dq, _update_word, _cmd_block, _cmd_blocks, _CODE, _LINK_OR_CODE, _code, BARE_TLDS, BARE_TLD_NEEDS_PATH, CODE_RECEIVERS, _ADDR_RX,
    _addresses, _board_host, _url_own, _a_html, _bare_link, linkify, _linkify_run, _linkify_plain, _md_drop_bad_links, _md_bare_urls, _md_text, _md_own_links,
    _md_link_open, _md_link_close, _md_image, _md_make, _md, _MD_LIST, _MD_FENCE, _md_prep, md_block, md_inline, badge)   # the text and link helpers (the render_text.py module), under the names this module always had
from stackshot.web.ui.render_state import (RELEASE_LIST, receiver_type, _NET_ERR, receiver_state, load_dir, num, due_of, sort_key, needs_of, NEEDS_KINDS, needs_sessions,
    needs_kind, shown_ref, same_ref, after_of, state_words, observers_of, answers_of, after_open, is_parked, is_verifying, n_apart, waits_on_end, anchor, is_held,
    _when_of, wake_of, wait_date_of, wake_key, HOLD_WHY, clean_anchor_entries, hold_whys, HOLD_AT_MAX, hold_set_of, hold_at, hold_by, new_holds, provision_lag,
    _fact_time, CHECKOUT_WHAT, server_commit, machine_alerts, waits_recycle, held_only_for_recycle, recycle_due, _LANE_KINDS, _STATE_KINDS, list_word, ASK_MAX, ASK_RE,
    ASK_FORM, parse_ask, OPTIONS_MIN, OPTIONS_MAX, OPTION_LABEL_MAX, OPTION_LINE_MAX, _watcher_ask, options_of, open_options, YESNO_OPTIONS, yesno_options, option_lines,
    confirmed_at, _FRESH_KEY, freshness, ask_of, open_ask, mockup_url, ref_links, draft_head_html, mockup_link, canvas_line, stale_tip, _vtime, id_href, item_href, shown_full, shown,
    rid, issue_url, rid_full, _page_key, proj_key, proj_top, NO_OUTCOME, outcome_word, _OUTCOME_KEYS, outcome_ui, outcome_of, one_read)   # the item and row state helpers (the render_state.py module), under the names this module always had
from stackshot.web.ui.render_chrome import (_panel_btn, _PANEL_BTN, _PANEL_BTN_CLOSED, _RELOAD_FAB, _TOTOP_LINK, _FAB_PAIR, _top_fold, new_head,
    completed_head, state_fold, _account_title, _viewer_is_admin, _landing, _view, _at, _audit_js, _site_title, _AGE_AT, _rendered_line, _panel_frame,
    _audit_word, _AUDIT_PACES, _AUDIT_MODES, _PANEL_LABELS, _PANEL_MOVES, panel_label, _PGRIP_SVG, _pgrip, _PSEC_RX,
    apply_panel_order, _scoped, _PANEL_BODY, _PANEL_BODY_CLOSED, apply_panel_open, _CHROME, apply_lang, _abox, _SEND_ICON, _step_done_chip,
    _decision_send_chip, _send_btn, decide_words, _every_m, _stale_s)   # the panel, header and chrome helpers (the render_chrome.py module), under the names this module always had
from stackshot.core.theme import CSS as _THEME_CSS   # the page colors: every :root color variable, in core/theme.css
from stackshot.web.ui import attach as _attach   # the files of a note: the attachment module in the note box (attach.py)
from stackshot.service import memo_files as _memo_files   # the files of a note: the size words and the id check the History uses
from stackshot.web.ui import releasing as _rel   # which pull requests are in the release script's queue (an item anchored to one is Queued for release)
from stackshot.model import title_label as _tl   # the leading tag an older title still carries, hidden wherever a title is shown (title_label.py)
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.model import draft_head as _dhead   # the header facts of a drafted email, drawn above the draft's box (draft_head.py)
from stackshot.model import ref_links as _reflinks   # the reference links of a decision, drawn as chips beside its ask (ref_links.py)
from stackshot.model import ask_ref as _askref  # the reference of an open question, a hidden field of the forms that answer it (ask_ref.py)
from stackshot.core import store as _cstore   # is_test: a test item is read by no list
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.core import datewords as _datewords   # a date in words, and when it says its year
from stackshot.core import members as _members
from stackshot.core import behind_door_members as _bdm   # the name this board is shown under: the header's and the tab's title
from stackshot.core import legacy_owner as _lo   # an old version of an item (from the store's history) read as the current code reads it: History only, never written back
from stackshot.fleet import fleet as _fleet   # the session and machine view, and the one rule for a session's presence (running / present)
from stackshot.router import routing as _routing   # the routing log: what came in per project and how it was ruled (the pilot)
from stackshot.github import ghsync as _gh   # how an id is written for a person (board-tmp-<machine>#3) and its page address (/items/<n>)
from stackshot.model import said_wait as _saidwait   # an alive item whose next line says it waits reads waiting, named by that line (said_wait.py)
from stackshot.model import queued as _queued   # a mover busy on another item: its other items on an agent read waiting, queued behind it (queued.py)
from stackshot.model import work as _work   # a step's status line, what is in motion on an item (a row's "engineer: migrating", the item page's Next and History)
from stackshot.model import said as _said   # the trailers: his words on an item, a tag on the History line of the write that recorded them, the quote behind it
from stackshot.model import states as _states   # an open item's stored state, or the one derived from its fields (states.py)
from stackshot.waits import event_waits as _ew   # a fleet event line of a wait on a list, in words
from stackshot.waits import waiting as _wt   # what an item waits on and whose move it is (waiting.py)
from stackshot.waits import watchers as _watchers   # a relay or "stop waiting?" question may mark no option recommended (options_of)
from stackshot.anchors import receiver_health as _rh   # when a receiver's last check is too old to call it healthy (receiver_health.py)
from stackshot.anchors import anchor_scope as _ascope   # which anchors count for an item, from every project's page (anchor_scope.py)
from stackshot.model import draft as _draft   # an item's draft: the verbatim text the owner pastes elsewhere, drawn in a block with a Copy button (draft.py)
from stackshot.web import all_boards_view as _abv   # the shell header's CSS (HEADER_CSS)
from stackshot.web import itempage as _ip   # the item page's words on the item model: since, next lines
from stackshot.web import item_history as _ihist   # the commits of an item's file in the store's git, kept per item (item_history.py)
from stackshot.model import step_commands as _sc   # the step of a your-step item: numbered list, commands to copy (step_commands.py)
from stackshot.model import step_howto as _howto   # the description's how-to bullets, drawn under his open step (step_howto.py)
from stackshot.model import steps as _steps   # the checklist behind next: done, dropped and open steps (steps.py)
from stackshot.model import owner_steps as _os   # the step the server makes on the checklist for his your-step or decision (owner_steps.py)
from stackshot.model import member_gates as _mgates   # on a board of several members, whom an item asks: only they get its answer form (member_gates.py)
from stackshot.waits import dated_wait as _dw   # a stored doing item whose open steps are all dated for a later day reads as waiting (dated_wait.py)
from stackshot.model import model as _model   # the item model: dead, alive or waiting, the mover and the wait (model.py)
from stackshot.waits import watchers as _wat   # the waits' watchers: the chases logged on a wait
from stackshot.audit import hourly_log as _hlog   # the hourly audit lines written on an item (History lines)
from stackshot.waits import stall as _stall   # the steps of the stall pass written on an item (History lines)
from stackshot.waits import handover as _hov   # a finished step handed the item on: the record behind a History line (handover.py)
from stackshot.waits import quiet as _quiet   # what a front agent was or was not told of an item, one History line each
from stackshot.waits import handoff as _hand   # a hand-off not yet taken
from stackshot.web import whatschanged as _wc  # what changed in the tools in the last 7 days: a line in the brief
from stackshot.web import uiprefs as _up   # the signed-in person's panel order (uiprefs.py): the default order, normalize
from stackshot.web import wait_words as _ww   # the server's own wait question and its buttons, drawn in the reader's language
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.web.i18n import t as _t
from stackshot.service import foryou as _fy  # the For you list's file: rows for what the owner should see, newest first (service/foryou.py)
from stackshot.service import machines_panel as _mpanel  # the Machines panel's rows from the machine list a fleet manager posts, only while one is paired (service/machines_panel.py)
from stackshot.service import landed as _ldsvc  # the Landed list's file: the closes of agents that the owner did not make, and which he has cleared (service/landed.py)
from stackshot.notify import landed as _ld  # the Landed list's rules: its outcomes, its keys and how long a record is kept (notify/landed.py)
from stackshot.model import item_project as _iproj   # an item's project by its permanent id: the page key read through the id (item_project.py)
from stackshot.web import plan_steps as _plan   # the plan steps a project page's text names (plan_steps.py)
from stackshot.projects import pages as _pgs   # the page's text in the pages checkout (the plan section is read from it)
from stackshot.projects import projects as _prj   # the project record: an agent registered there whose page line is still owed (with_pending)
from stackshot.model import model as _model   # the item model: dead, alive or waiting, the mover and the wait (model.py)
from stackshot.model import last_activity as _lastact   # the item's last-activity record: the On agent rows and the item page show it (act_parts)
from stackshot.web import home as _home   # the home page's three lists on that model: Your move, On agent, Waiting (home.py)
from stackshot.waits import handoff as _ho   # "handed to X, not yet taken" on an On agent row (handoff.py)
from stackshot.waits import watchers as _watch   # a relay's subject and the chases logged on a wait (watchers.py)
from stackshot.fleet import sessions_registry as _sr   # the permanent session id: a stored id is shown as the session's name now, and two forms of one session read as one
from stackshot.core import ghbudget as _gb   # the hour's GitHub calls, drawn as a card in the side panel's Audit section
from stackshot.web.ui import search as _search   # the search box every page's header draws, and its style (search.py)
from stackshot.web.ui import brief_assets as _brief   # the item brief's style, and the panel and script the home page opens it in (brief_assets.py)
from stackshot.web.ui import colortool as _ct   # the shared color tool's settings and script blocks (ui/colortool.py, shared/colortool.js)
from stackshot.web import runners as _runners   # the side panel's Runners section: the last snapshot, never a build (runners.peek)
from stackshot.web.ui.render_parts import (_AGE_LABEL, LIST_ORDER, fleet_names, _MSKIP, _BOARD_MENTION, _AFLAG, _KIND_ORDER, _ROLE_TIP, _D2_FACE, _ACT_WORD,
    _ITEM_MAIN_MIN_PX, _ITEM_SIDE_PX, _GRID_GAP_PX, _BODY_PAD_PX, _PANEL_PX, _PANEL_TOP_PX, _PANEL_RESERVE_PX, _ITEM_PIN_STRIP_PX, _card_order, _named_only,
    question_ref, _ref_field, _cards_html, row_scripts, _VOLATILE, _fp, _blk_fp, _num_ok, _run_stale_s, NO_AGENT, WATCH, HISTORY_CAP, HIST_NEXT_CLIP, _SENT_KEYS, _SENT,
    _SENT_SHARED)   # the shared tables and helpers (render_parts.py), under the names this module always had
from stackshot.web.ui.render_lookup import LookupMixin   # the board's names and small lookups: the movers and sessions, the mentions and the Markdown lines, a project's labels and anchors, the History's tags
from stackshot.web.ui.render_item import ItemMixin   # the item page: its History and log, the answer, files, For you and Sent blocks, the owner and mover rows, the page itself and its wait and more blocks
from stackshot.web.ui.render_brief import BriefMixin   # the brief and board.md text, the page's stylesheet, the audit line and the machine notes
from stackshot.web.ui.render_home import HomeMixin   # the home page's lists and rows: the decision, step, ask, wait and draft rows, the counts, the Closed and Landed pages
from stackshot.web.ui.render_panel import PanelMixin   # the project page's parts, Projects, the audits, the page header and the summary panel's blocks
_OWNER = _members.first().name   # whom a Next line addresses with "<owner>:"
# The board page does not show the For you section: it is hidden until its redesign, because as it stands it is nearly unusable.
# Display only: the rows are still recorded
# (notify/foryou.py, for-you.json), the server's routes and `client.py get for-you` are unchanged, and for_you_html() / _FORYOU_JS stay below. True brings
# the section back, in the page, the in-place block set and the seen script. Read only where the board page is assembled (Board.html / _page).
_SHOW_FOR_YOU = False




def render(data_dir: str, mode: str = "full") -> str:
    """The board as text: mode = full (markdown) · html · brief."""
    return Board(data_dir).render({mode})[mode]


def render_all(data_dir: str) -> dict:
    """brief, full and html from ONE load of the store."""
    return Board(data_dir).render({"brief", "full", "html"})


# ---------------- text helpers (pure: no board state) ----------------


# A design decision's mockup (a claude.ai artifact page, or a fleet tool's /mockup/<n> page) is linked on the question itself: the home row and the item page's Ask block draw
# "Mockup ↗" beside the Decide part, so the owner opens the design from the ask he answers and not only from the item's background.
from stackshot.web.render import mockup_hit   # the one rule for what counts as a mockup link (render.py): server.py's write gate uses it too


from stackshot.anchors.anchors import KINDS as _KIND     # an anchor id's prefix → its type; the one table, shared with anchor-hub
from stackshot.anchors import anchors as _anc   # roles.json's live flag per session (roles_live)
from stackshot.anchors.anchors import hub_of as _hub_of   # the page a key belongs to on the board (a `hub:` line, else its top-level page)
# The board as an installed app (Chrome "Install page as app", display standalone). The manifest (/manifest.webmanifest,
# served by routes/board_pages.py) is fetched with credentials: Chrome fetches a manifest without cookies unless the link says
# use-credentials, and the hostname sits behind Cloudflare Access, which turns a cookieless request away. In an app window a
# target="_blank" link opens another app window whose Back closes it, so there a click on a same-origin _blank link
# navigates the window itself; links to other origins keep opening outside the app, and an ordinary browser tab is
# unchanged (items still open in a new tab). The listener is delegated on the document, so links the board's in-place
# update swaps in (_LIVE_JS) are covered without a re-bind, and the display mode is read at click time, so a page that
# moves between a tab and an app window follows the move. A click with a modifier or another button keeps its default. The same goes for a submit of the header's search box
# (a GET form with target=_blank, whose results open in a new tab): in an app window the results load in the window itself.
# The icons' URLs carry a version, ?v=<the first 12 hex digits of the SHA-256 of the file's bytes>, so a new icon is a new URL:
# an installed app (Chrome, Android) takes its icons through the browser's HTTP cache and Cloudflare's edge, and an icon
# under an unchanged URL never reached it (the maskable icon kept its old look). The
# versions are read once, when this module is imported (the server's start; deploy.sh restarts it when icons/ changes),
# from the committed icons/ (auth/signin.py _APP_ICONS, and favicon.svg beside them). The version is a query string and the
# file names stay: the Cloudflare Access bypass names the icons' exact paths, which a query string keeps and a new name would
# not. routes/board_pages.py serves a request whose ?v= is the version of the bytes it sends as immutable; any other, as before.
# The icon and font files, their versions and addresses are the shared ones (render.py): static files at their root addresses, served once for both UIs.
from stackshot.web.render import ICON_DIR, asset_version, ICON_V, icon_href, FONT_DIR, FONT_FAMILY, FONT_SLICES, font_href











class Board(LookupMixin, ItemMixin, BriefMixin, HomeMixin, PanelMixin):
    """The board's data, read once: items, sessions, projects, anchors, versions, the hub's status — and what is drawn from it."""
    PANEL_READS_LOG = False      # True reads the History for the brief panel as the page once did (tests/panel_history_check.py compares the two)

    @one_read()
    def __init__(self, data_dir: str, now=None, viewer: str = "", open_only: bool = False):
        """`viewer`: the member the home page is drawn for (the signed-in one). On a board of several members Your move holds only what names that member, another member's move is listed under
        Waiting and a session that acts as a member says so; anything else (one member, a name that is no member, none) draws the page every member shares.
        `open_only`: the completed items are not loaded (`done` is empty), for an answer that reads the open ones alone (open_counts). Nothing else is to be drawn from such a Board."""
        self.viewer = _model.board_viewer(viewer)
        self.no_board = False      # set for a page that names no board (an account page, the all-boards view): its header draws no search box over one board and its panel no Projects of one board
        ZONE = _cfg.tz(); now = now or datetime.datetime.now(ZONE)
        PUB = _fleet.publisher()                                                 # the box that runs the server: first column, always live
        FLEET = fleet_names()                                                    # letter → fleet name
        TITLE = _bdm.site_title() or str(_cfg.get("instance", "title") or _cfg.get("instance", "name") or "stackshot")      # the board's record first (core/behind_door_members.py), the config for a board with none
        _PKGS = list(_cfg.get("machines_panel", "packages") or [])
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
            merged = load_dir(d, skip_status="completed" if open_only else "")
            for t in merged.values():
                if t.get("status") == "deleted": continue
                t["metadata"] = t.get("metadata") or {}
                if t.get("status") == "on_hold": t["status"] = "open"; t["metadata"]["hold"] = True   # the retired status, until the server's start-time migration rewrites the file
                t["L"] = L; t["gid"] = f"{L}{t['id']}"
                t["owner"] = t["metadata"].get("owner") or t.get("owner") or ""   # metadata.owner is what the server writes; a top-level key is CLI-era legacy (it masked an owner change)
                t["_updated"] = datetime.datetime.fromtimestamp(float(t.get("updated") or os.path.getmtime(t["_path"])), ZONE)   # item clock first, file mtime for legacy items
                rows.append(t)
        open_ids = {r["gid"] for r in rows if r.get("status") != "completed"}
        for t in rows:
            t["_after"] = [g for g in after_of(t) if g in open_ids and g != t["gid"]] if t.get("status") != "completed" else []   # the open items it waits on
        for t in rows:      # "fresh" | "stale" | "held", seconds since last confirmed; for the queue's ⚠ (drawn by the board side). A completed item is never stale and nothing shows its age, so neither is worked out
            t["_fresh"], t["_age"] = freshness(t, now) if t.get("status") != "completed" else ("fresh", 0.0)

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
        self.renamed = _anc.roles_renamed()            # roles.json's `renamed_to`: a name sala keeps only as the old name of a renamed session reads live (an alias) but names nobody, so it is not drawn either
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
        self.mfacts = {L: _fleet.read(L, "machine") for L in _fleet.drawn_letters()}   # each drawn machine's view (a retired box gives no alert card): its last setup run, update attempts and checkout commit (machine_alerts)
        self.server_commit = server_commit()           # the commit the boxes follow: a box's checkout is judged against it (machine_alerts)
        self._sc = (_SC_DEFAULT, _SC_ORG, _SC_TAG, _SC_PRE)

    def _owner_name(self): return _OWNER      # the module name, read on each call: the mixins' methods reach it here (a test sets render._OWNER)
    def _issue_url(self, gid, store): return issue_url(gid, store)      # the same, for the item page's GitHub link (a test sets render.issue_url)
    NO_AGENT = NO_AGENT
    WATCH = WATCH
    HISTORY_CAP = HISTORY_CAP
    HIST_NEXT_CLIP = HIST_NEXT_CLIP
    _SENT_KEYS = _SENT_KEYS
    _SENT = _SENT
    _SENT_SHARED = _SENT_SHARED

    # ---------------- the emitters ----------------
    def render(self, modes) -> dict:
        """{mode: text} for the modes asked: brief · full (markdown) · html."""
        out = {}
        if "brief" in modes: out["brief"] = self.brief()
        if "full" in modes: out["full"] = self.markdown()
        if "html" in modes: out["html"] = self.html()
        return out
    COMPLETED_PAGE = 25          # rows to a page of the Completed section on the Landed page

    @one_read()
    def html(self) -> str:
        """The board's home as one HTML page."""
        now, TITLE, PUB, FLEET, PKG_ORDER, OWNER, SCOPES = self.now, self.title, self.pub, self.fleet, self.pkg_order, self.owner, self.scopes
        n_open, n_call, n_relay, agent, done, by_proj = self.n_open, self.n_call, self.n_relay, self.agent, self.done, self.by_proj
        url, lab, due_badge, proj_state, proj_title, proj_scope, proj_mirror, proj_label = self.url, self.lab, self.due_badge, self.proj_state, self.proj_title, self.proj_scope, self.proj_mirror, self.proj_label
        lines, sess_of, stamp = self.lines, self.sess_of, self.stamp
        held = self.held
        css = self._css()
        _font_css = str(_cfg.get("instance", "font_css") or "")
        _font_link = f'<link rel="stylesheet" href="{esc(_font_css)}">' if _font_css else ""
        # The home page on the item model: every open item is in exactly one of four lists, Your move, On agent, Queued for release and Waiting, under their counts
        # where the state tiles were; the Task board (project index) moved to the Projects page and Completed to the Landed page. The tiles, "Need your call (agents)" (its audit and
        # provision lines stay, as a status block), the Needs your call, On others and On agent sections and the "Parked on an outside event" block are gone: the rows they
        # held are in the lists (a wait that stands on a real-world date is a Waiting row with its basis). For you was already hidden (_SHOW_FOR_YOU).
        lists = self.home_lists()
        status = self.provision_html()      # the "Provision needed" note; the daily audit's line moved into the side panel's Audit section, kept current by _AUDIT_JS
        # the page's top-level blocks, in order (the in-place update swaps these one by one; see _LIVE_JS)
        BL = {"counts": self.home_counts(lists), "status": f'<div id="status">{status}</div>', "for-you": self.for_you_html() if _SHOW_FOR_YOU else "",
              "your-move": self.home_section("your-move", _ui.title(_ui.YOUR_MOVE), lists[_home.YOUR_MOVE], _home.YOUR_MOVE, _t("home.empty.your_move")),
              "agents-at-work": self.home_section("agents-at-work", _ui.title(_ui.AGENT), lists[_home.AGENTS], _home.AGENTS, _t("home.empty.agents")),
              "queued-release": self.home_section("queued-release", _ui.title(_ui.RELEASE), lists[RELEASE_LIST], RELEASE_LIST, _t("home.empty.release")),
              "waiting-list": self.home_section("waiting-list", _ui.title(_ui.WAITING), lists[_home.WAITING], _home.WAITING, _t("home.empty.waiting")),
              **self.panel_blocks()}
        # The shell: the page with every block and every per-render value (the render time, the "as of" in the banner, the
        # rendered stamp) taken out, fingerprinted into the stackshot-shell meta. It changes only when the page's frame does
        # (its script, its style, its markup outside the blocks: a deploy) or a block appears or goes; _LIVE_JS then reloads
        # the whole page instead of swapping blocks into a frame that no longer matches them.
        shell = _fp(self._page({k: f"<!--{k}-->" if v else "" for k, v in BL.items()}, 0, "", "", "", "", css, _font_link))
        blocks = " ".join(f"{k}={_blk_fp(v)}" for k, v in BL.items() if v)
        return self._page(BL, int(now.timestamp()), esc(self.when(now)), stamp(now), shell, blocks, css, _font_link)

    def _page(self, BL, ts, as_of, rstamp, shell, blocks, css, _font_link):
        """The board page around its blocks BL (Board.html); ts / as_of / rstamp are the per-render values, shell and blocks
        the fingerprints _LIVE_JS reads."""
        TITLE = self.title
        conn = f'''<div id="conn" class="conn" role="status" aria-live="polite" hidden><span class="c-down">{_t("home.conn.down", as_of=as_of)}</span><span class="c-new">{_t("home.conn.new", btn=esc(_t("home.conn.reload")))}</span><span class="c-out">{_t("home.conn.out", link=f'<a href="{under("/")}" id="conn-signin">' + esc(_t("home.conn.signin")) + '</a>')}</span></div>\n'''
        _h = io.StringIO()
        with contextlib.redirect_stdout(_h):
            print(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><meta name="stackshot-rendered" content="{ts}"><meta name="stackshot-shell" content="{shell}"><meta name="stackshot-blocks" content="{blocks}"><title>{esc(TITLE)}</title><link rel="icon" href="{icon_href('favicon.svg')}" type="image/svg+xml">{_font_link}{_THEME_HEAD}{_FOLD_HEAD}{_APP_HEAD}{_brief.HEAD}<style>{css}</style><noscript><style>form.hanswer{{display:none}}</style></noscript></head>{_PANEL_BODY}<div id="layout"><main id="top">
{self.page_header(counts=BL["counts"], h1=True, conn=conn, rstamp=rstamp)}
{BL["status"]}
{BL["for-you"]}
{BL["your-move"]}
{BL["agents-at-work"]}
{BL["queued-release"]}
{BL["waiting-list"]}
</main>
{_panel_frame(BL)}
</div>
{_brief.panel_html()}
<script>{_PANEL_JS}</script>
<script>{_PORDER_JS}</script>
<script>{_FOLD_JS}</script>
{self.sent_notes_html()}
{_CARDS_JS}
<script>{_brief.JS}</script>
{_attach.bundle()}
<script>{_HOME_JS}</script>
{_ANSWER_JS}
<script>{_ABOX_JS}</script>
{_SENDKEY_JS}
{_COPY_JS}
{_FAB_PAIR}
{_TOTOP_JS}
<script>
{_HDR_JS}
(function(){{{_TICK_JS}
{_LACT_JS}
var NET=new RegExp({json.dumps(_NET_ERR)},'i');
var gone=false;document.addEventListener('stackshot:signedout',function(){{gone=true}});
function rcv(){{if(gone{'' if _viewer_is_admin() else '||true'})return;fetch('{PREFIX}/receivers.json',{{cache:'no-store'}}).then(function(r){{if(r.status===401)gone=true;return r.ok?r.json():null}}).then(rap).catch(function(){{}})}}
function rap(d){{if(!d)return;
document.querySelectorAll('[data-rcv]').forEach(function(c){{var v=d[c.getAttribute('data-rcv')];if(!v)return;
var raw=String(v.error||(v.ok?'healthy':'down')).slice(0,500),k=v.ok?'ok':NET.test(raw)?'warn':'bad';
['ok','warn','bad'].forEach(function(x){{c.classList.toggle(x,x===k)}});c.title=SST('js.rcv.title',{{raw:raw,checked:v.checked,tz:'{_cfg.tz_abbr()}'}});
var h=c.querySelector('.st');if(h){{h.className='lbl st '+k;h.title=raw;h.textContent=SST(k==='ok'?'js.rcv.ok':k==='warn'?'js.rcv.warn':'js.rcv.bad')}}
if(v.ok&&+v.stale>0){{var sw=SST('js.rcv.stale',{{age:dur(+v.stale)}}),sn=String(v.stale_note||sw);c.classList.remove('ok','bad');c.classList.add('warn');c.title=SST('js.rcv.title',{{raw:sn,checked:v.checked,tz:'{_cfg.tz_abbr()}'}});if(h){{h.className='lbl st warn';h.title=sn;h.textContent=sw}}}}
var t=c.querySelector('[data-ts]');if(t&&v.ts){{t.setAttribute('data-ts',v.ts);t.setAttribute('data-tip',v.checked+' {_cfg.tz_abbr()}')}}
var y=c.querySelector('.rtype');if(y&&v.type)y.textContent=v.type}});tick()}}
rcv();document.addEventListener('stackshot:live',function(e){{rap(e.detail.rcv)}});document.addEventListener('stackshot:swapped',function(){{tick();rcv()}});}})();
{_AUDIT_JS}
{_FORYOU_JS if _SHOW_FOR_YOU else ''}
{_LIVE_JS}
</script>
{_THEME_JS}
{_RELOAD_JS}
</body></html>""")
        return _h.getvalue()
