"""The item and row state helpers of ui/render.py: the fields an item stores (needs, after, holds, wakes, recycle, asks, options, outcome, freshness), the ids and links a row writes, the receiver and machine alerts.
Reads rows and their metadata; draws no page. render.py imports every name below back, so `render.needs_kind` and the rest keep working. The helpers it shares with web/render.py are in state_shared.py. This module imports render_text and never render.py."""
import contextlib, datetime, re
from stackshot.web import i18n as _i18n
from stackshot.web.i18n import t as _t
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.fleet import fleet as _fleet   # whether a machine has a name (machine_columns)
from stackshot.model import consent_step as _cstep
from stackshot.web import consent_words as _cwords   # the consent step's question and options, drawn for a waiting item (consent_step.py)
from stackshot.model import canvas_field as _cfield   # the canvas of a decision, drawn on one line under its question (canvas_field.py)
from stackshot.model import ref_links as _reflinks   # the reference links of a decision, drawn as chips beside its ask (ref_links.py)
from stackshot.model import ask_rows as _askrows
from stackshot.model import draft_head as _dhead   # the header facts of a drafted email, drawn above the draft's box (draft_head.py)
from stackshot.web.ui import kit as _ui   # the one item system: the state words and tags, the one row every list draws, the type scale
from stackshot.web.ui import under
from stackshot.model.ask_shape import (ASK_MAX, ASK_RE, OPTION_LABEL_MAX, OPTION_LINE_MAX,   # the ask line, its options
                                        mockup_hit, options_of, parse_ask)   # and the mockup rule (model/ask_shape.py): server.py's write gate uses them too
from stackshot.github import ghsync as _gh   # how an id is written for a person (board-tmp-<machine>#3) and its page address (/items/<n>)
from pathlib import Path
from stackshot.web.ui.render_text import age_words, esc
from stackshot.service import translate as _translate
from stackshot.web.ui import item_words as _iw
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.core.text import one_line
from stackshot.web.ui.state_shared import (receiver_type as receiver_type, num as num, due_of as due_of, sort_key as sort_key, needs_of as needs_of, needs_sessions as needs_sessions, needs_kind, shown_ref as shown_ref, same_ref as same_ref, after_of as after_of, state_words as state_words, observers_of as observers_of, after_open as after_open, is_parked as is_parked, is_verifying, anchor as anchor, is_held,
    wake_of as wake_of, wait_date_of as wait_date_of, wake_key as wake_key, HOLD_WHY as HOLD_WHY, clean_anchor_entries as clean_anchor_entries, hold_whys as hold_whys, hold_set_of as hold_set_of, hold_at as hold_at, hold_by as hold_by, new_holds as new_holds, provision_lag as provision_lag, waits_recycle,
    held_only_for_recycle, answers_of as answers_of, yesno_options as yesno_options, option_lines as option_lines, confirmed_at as confirmed_at, freshness as freshness, ask_of, _vtime as _vtime, shown_full as shown_full, shown, rid_full as rid_full, proj_key as proj_key, proj_top as proj_top,
    NO_OUTCOME as NO_OUTCOME, outcome_word as outcome_word, outcome_of as outcome_of)   # the item state helpers both renderers share (ui/state_shared.py)


RELEASE_LIST = "release"   # the home page's fourth list, beside home.py's three: the agents' items whose pull request is in the release queue (Board.home_lists)


@contextlib.contextmanager
def one_read():
    """What a draw asks for row by row and that no row changes (the members, the board roster, the session names) is read once for the whole of it. Every Board method that draws is wrapped in it
    (`@one_read()`); it ends with the draw, so a write by any process is seen by the next one."""
    with _passmemo.scope(), _passmemo.drawing(), _members.held():
        yield


# A receiver card never prints anchor-hub's raw error inline (a "drive …: [Errno …" string ran
# out of the google card across its neighbours): it shows a short state word, and the raw message sits in the tooltip.
# A network-shaped error reads "unreachable" (warn: usually a passing outage), anything else "error" (bad). The page script's
# rcv() takes the same pattern (injected from here), so the live update and the render agree.
_NET_ERR = (r"errno|timed? ?out|timeout|connect|resolv|name or service|temporary failure|unreachable|network|getaddrinfo"
            r"|ssl|eof occurred|refused|reset by peer|broken pipe|max retries|dns")
def receiver_state(v):
    """A receiver's status as (word, class): ("healthy ✓", "ok"), ("unreachable ✗", "warn") or ("error ✗", "bad")."""
    if v.get("ok"): return _t("js.rcv.ok"), "ok"
    return (_t("js.rcv.warn"), "warn") if re.search(_NET_ERR, str(v.get("error") or ""), re.I) else (_t("js.rcv.bad"), "bad")
def n_apart(rs):
    """(the rows that are not verifying, how many are): a project's or the board's open count, and its verifying count beside it."""
    rest = [r for r in rs if not is_verifying(r)]
    return rest, len(rs) - len(rest)


def _fact_time(v):
    """A reported time (an ISO string, Z or offset, or an epoch) as an aware datetime in the board's zone; None when unreadable."""
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool): t = datetime.datetime.fromtimestamp(float(v), datetime.timezone.utc)
        else: t = datetime.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).astimezone(_cfg.tz())
    except Exception: return None


CHECKOUT_WHAT = "stackshot checkout"      # the puller's `what` for the box's own stackshot checkout (puller.py): the one update judged by where the box is
def server_commit():
    """The commit the boxes follow (clients.checkout_commit), "" when it cannot be told (a fixture, git away): machine_alerts then
    judges a checkout by its last attempt alone, as before."""
    try:
        from stackshot.fleet import clients as _cl
        return _cl.checkout_commit() or ""
    except Exception:
        return ""
def machine_alerts(m, server=""):
    """What a machine's view (machine.json) says went wrong, for its column in the Machines panel: the last setup run when it
    failed, and every package whose latest update attempt failed (facts.updates, ok false; the last one listed for a `what` wins, and
    an absent or malformed list is none). The box's own stackshot checkout is judged by where it is, not by its last attempt: when
    the box reports its checkout commit (`stackshot`) and the server's commit `server` is known, the failed attempt shows only while
    the two differ, and the card is clear again the moment they match (the box got there another way, a later attempt, a hand fix),
    except a failed reload of that very commit (reason "reload failed…", `to` the box's commit: the code there does not load);
    with either unknown the last attempt decides. → (setup or None, [failed updates]), each a dict as reported."""
    s = m.get("setup") if isinstance(m.get("setup"), dict) else None
    latest = {}
    for u in m.get("updates") if isinstance(m.get("updates"), list) else []:
        if isinstance(u, dict) and str(u.get("what") or "").strip(): latest[str(u["what"]).strip()] = u
    here, want = str(m.get("stackshot") or "").strip().lower(), str(server or "").strip().lower()
    ck = latest.get(CHECKOUT_WHAT)
    if here and want and here == want and ck is not None:
        reload_of_here = str(ck.get("reason") or "").startswith("reload failed") and str(ck.get("to") or "") == here[:12]
        if not reload_of_here: latest.pop(CHECKOUT_WHAT)    # a reload that failed on the code at the box's own commit is true there: the box is at the commit and not running it
    return (s if s and s.get("ok") is False else None), [u for u in latest.values() if u.get("ok") is False]


def machine_columns(pub, fleet, versions, packages, facts):
    """The machines this board has, in column order: the publisher, then the other fleet machines by letter. The publisher is left out when it has
    no name (fleet.has_name) and nothing to show: no row of `packages` in `versions`, and no failure in its view `facts` (machine_alerts). The one
    list the Machines panel and board.md's head line and table are drawn from."""
    others = sorted(x for x in fleet if x != pub)
    if not _fleet.has_name(pub, fleet):
        by_name = {v.get("name"): v for v in versions}
        row = any(v and (not isinstance(v.get("machines"), dict) or v["machines"].get(pub)) for v in (by_name.get(n) for n in packages))
        if not row and not any(machine_alerts(facts, server_commit())): return others
    return [pub] + others


def recycle_due(r, open_after):
    """The item is one a pane recycle would serve now, as far as the item itself says: open, flagged
    (waits_recycle), and either not on hold or on hold for the recycle alone (held_only_for_recycle). Both the server's
    recycle-wanted (the fleet tool's watchdog, which adds its per-machine filters) and the board's "Pane recycle pending" line use it,
    so the two never disagree about which items wait."""
    if not is_open(r) or not waits_recycle(r): return False
    return not is_held(r) or held_only_for_recycle(r, open_after)
_LANE_KINDS = {"call": _ui.YOUR_MOVE, "relay": _ui.WAITING, "": _ui.AGENT}      # needs_kind → the lists' state kind, for an item with no stored state
_STATE_KINDS = {"doing": _ui.AGENT, "your-call": _ui.YOUR_MOVE, "your-step": _ui.YOUR_MOVE,
                "outside": _ui.WAITING, "blocked": _ui.WAITING, "parked": _ui.WAITING, "verifying": _ui.WAITING}   # a stored state → the state kind whose word the lists use


def list_word(state, kind=None):
    """The word the lists use for a stored `state` (_STATE_KINDS), in the request's language; "" for a state this board does not know, a missing one or a value that is no string. With `kind` (needs_kind)
    given and no word for the state, the lane's word (_LANE_KINDS). The History says every move in these words ("moved to Your move")."""
    k = _STATE_KINDS.get(state) if isinstance(state, str) else None
    k = k or _LANE_KINDS.get(kind)
    return _ui.word(k) if k else ""
def open_options(r, viewer=None):
    """The options while they are an open choice: an open item that still needs his decision (an
    item whose decision had left its needs still drew its options and read as waiting on him). [] otherwise; the item page
    keeps them in its History, on the line where the decision left the needs. The consent step's answers (model/consent_step.py) are the asked member's own, not an open decision: they come only for the
    `viewer` it asks (the signed-in member the page or frame is drawn for; "" on a board of one member), never for none (`get`, the client payload, the brief)."""
    if is_completed(r): return []
    if needs_kind(r) == "call": return options_of(r)
    return _cwords.options(_cstep.asking(r.get("metadata"))) if viewer is not None and _cstep.asks(r.get("metadata"), viewer) else []
def open_ask(r, viewer=None):
    """The ask line while it is an open question, as open_options for the options: an open item that still needs his
    decision (an item whose decision had left its needs still showed its ask on its page and in
    get, and read as waiting on him). "" otherwise; the stored line stays (a decision put back brings it back), and the item
    page's History names it on the line where the decision left the needs. The consent step's question (model/consent_step.py) is no open decision but the asked member's own, drawn from its record in their language:
    it comes only for the `viewer` it asks (open_options), never for none."""
    if is_completed(r): return ""
    if needs_kind(r) == "call": return ask_of(r)
    c = _cstep.asking(r.get("metadata")) if viewer is not None and _cstep.asks(r.get("metadata"), viewer) else None      # a waiting item cannot hold a decision
    return _cwords.ask_line(c) if c else ""
def mockup_url(r):
    """The first mockup link (a claude.ai artifact page or a /mockup/<n> page) of an open decision item, looked for in the ask, then the options, then the description, then next; "" when it names
    none or is no open decision."""
    if is_completed(r) or needs_kind(r) != "call": return ""
    m = meta_of(r)
    opts = " ".join(f'{o.get("label") or ""} {o.get("line") or ""}' for o in (m.get("options") or []) if isinstance(o, dict))
    for text in (ask_of(r), opts, str(r.get("description") or ""), str(m.get("next") or "")):
        hit = mockup_hit(text)
        if hit: return hit
    return ""
def ref_links(r):
    """The reference links of an open decision (metadata.links, model/ref_links.py) as the one row of chips drawn beside its question, "" when it has none or is no open decision. Every place the ask is
    drawn (the home row, the item page, the brief) calls this and nothing else, so the links sit in one place in one style and never inside the draft. Each chip is an outside link (a new tab); label and url are escaped."""
    if is_completed(r) or needs_kind(r) != "call": return ""
    ls = _reflinks.of(r.get("metadata"))
    own = _cfield.current(r.get("metadata"))
    if own: ls = [x for x in ls if (_cfield.first_link(x["url"]) or ("", 0))[1] != own]      # a link to the item's own canvas is the canvas line (canvas_line) already: drawn once
    if not ls: return ""
    return ' <span class="reflinks">' + "".join(f'<a class="reflink" href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(_iw.tr(x["label"]))} ↗</a>' for x in ls) + "</span>"
def rows_html(rows):
    """The rows under a question as one list of spans (valid inside the <p>, <dd> and <span> a question is drawn in), each row its plain name, its exact value and its note. Escaped; nothing is cut. "" with none."""
    if not rows: return ""
    cell = lambda tag, cls, v: f'<{tag} class="{cls}">{esc(_iw.unkeep(_iw.tr(v)))}</{tag}>' if v else ""
    return ('<span class="askrows" role="list">' + "".join('<span class="askrow" role="listitem">' + cell("b", "arname", x["name"]) + cell("span", "arvalue", x["value"]) + cell("small", "arnote", x.get("note"))
                                                         + "</span>" for x in rows) + "</span>")
def ask_rows_html(r):
    """The rows of an open decision (metadata.ask_rows, model/ask_rows.py). Every place the question is drawn calls this."""
    if is_completed(r) or needs_kind(r) != "call": return ""
    return rows_html(_askrows.of(r.get("metadata")))
def canvas_line(r, record=False):
    """The item's canvas (metadata.canvas, model/canvas_field.py) as one line, under its question while it asks and on its page and brief afterwards: "Canvas <n> · <title>" in the reader's language, a link to the canvas. The words come from the catalog and
    the title from the canvas record (in Korean where the translator has it and the page is read so), never from the ask, so the line is the same on every page that draws the ask (the home row, the panel, the item page, the brief). "" when the item holds no canvas
    or the board has no record of that canvas (nothing to open). An earlier question's canvas (model/canvas_field.py PAST) is drawn only where `record` asks for the item's own record, and says which it is: never beside a question. Escaped."""
    n = _cfield.of(r.get("metadata"))
    old = bool(_cfield.past(r.get("metadata")))
    if not n or (old and not record): return ""
    from stackshot.service import canvas as _canvas_store
    from stackshot.web.ui import canvas as _ui_canvas      # at the call: that module reads the store and the sign-in
    try: rec = _canvas_store.read(n)
    except Exception: rec = None      # noqa: BLE001  (a record that cannot be read: nothing to open, the page is drawn without the line)
    if rec is None: return ""
    title = str(rec.get("title") or "")
    if _iw.translated(r.get("gid")): title = _translate.canvas_title(n, title, _i18n.current())
    title = one_line(title)
    if old: label = _t("item.canvas_past", n=n, title=title) if title else _t("item.canvas_past_untitled", n=n)
    else: label = _t("item.canvas", n=n, title=title) if title else _t("canvas.name", n=n)
    return f'<span class="askcanvas"><a class="askcanvas-link" href="{esc(_ui_canvas.link(n))}">{esc(label)}</a></span>'
def draft_head_html(r):
    """The header facts of an item's draft (metadata.draft_head, model/draft_head.py) as one small list above the draft's box: From, To, Cc, Subject, Attachments, in that order, each only when set; "" with none. It holds no <code> and
    sits outside the box, so the page's copy script (which reads the first <code> of the .draft block) takes the body alone. Escaped."""
    h = _dhead.of(r.get("metadata"))
    if not h: return ""
    rows = [(k, ", ".join(h[k]) if k == "attachments" else h[k]) for k in (*_dhead.LINES, "attachments") if h.get(k)]
    out = "".join(f'<div class="dmrow"><dt>{esc(_t("home.draft." + k))}</dt><dd>{esc(v)}</dd></div>' for k, v in rows)
    if _dhead.box_hidden(r.get("metadata"), _reflinks.of(r.get("metadata"))): out += f'<p class="dmnote">{esc(_t("home.draft.in_gmail"))}</p>'
    return f'<dl class="dmeta">{out}</dl>'
def mockup_link(r, shown=""):
    """The "Mockup ↗" link drawn beside an open decision's question (an outside link: a new tab), "" when the item names no mockup, or when `shown`, the question text
    the page draws, already carries that link (the refusal tells a session to put [mockup](url) in the ask, so the chip would sit beside the same link), or when a typed reference link
    (ref_links) already is that mockup: one chip for one link."""
    if _cfield.current(r.get("metadata")): return ""      # the canvas has its own line under the question (canvas_line): no second chip for it
    u = mockup_url(r)
    if u and u in shown: return ""
    if u and any(x["url"] == u for x in _reflinks.of(r.get("metadata"))): return ""
    return f' <a class="mockup" href="{esc(u)}" target="_blank" rel="noopener" title="{esc(_t("link.mockup_tip"))}">{esc(_t("link.mockup_chip"))}</a>' if u else ""
def stale_tip(r, label=str):
    """The tooltip of a stale item's ⚠: a your-call item's ask may be out of date; any other lane has gone unconfirmed (a parked item is never stale)."""
    a = age_words(r.get("_age") or 0)
    return _t("more.stale_tip_call", age=a) if needs_kind(r) == "call" else _t("more.stale_tip", age=a)
def id_href(g): return under(_gh.item_path(g))                 # an item's own page: /items/s5,
def item_href(r): return id_href(r["gid"])                         # an issue-numbered item's at /items/<n>, a temporary one's at /items/board-tmp-<machine>-3
def rid(r): return shown(r["gid"])
def issue_url(gid, store) -> str:
    """The item's GitHub issue, https://github.com/<[github] issues_repo>/issues/<n> (each item page links to its issue);
    "" with [github] sync off or no issues_repo, and for an item with no
    issue yet (a temporary id until it takes its number). The number is ghsync.issue_of's, a migrated item's old id resolved."""
    repo = _gh.repo()
    if not (_gh.enabled() and repo) or _gh.is_local(gid): return ""
    n = _gh.issue_of(str(gid), Path(store))
    return f"https://github.com/{repo}/issues/{n}" if n > 0 else ""


_OUTCOME_KEYS = {"done": "item.outcome_word.done", "dropped": "item.outcome_word.dropped", "superseded": "item.outcome_word.superseded", "unrecorded": "item.outcome_word.unrecorded"}
def outcome_ui(oc):
    """An outcome as the item page says it in the viewer's language (the History's completed line); outcome_word stays the English every other reader (tool text, the markdown) gets."""
    return _t(_OUTCOME_KEYS[oc]) if oc in _OUTCOME_KEYS else oc


