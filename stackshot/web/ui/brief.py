"""brief.py — the item brief: a short view of one item for deciding, beside the item's own page (the detail view).

article() is the one drawing, from the item's own fields, and it reads in time order, four blocks at most: Goal (the `Goal:` bullet of the description, else the stored goal); Timeline (the sentences its writers recorded and the owner's decisions, ui/panel_timeline.py,
the earlier ones folded); the now box, the last row of that timeline (the viewer's step, the decision asked of them, who or what the item is with, or, once completed, how it ended); and Next (the brief's Next, else the first open step that is not a member's).
The head is the home row's own top with the state tag beside the project, and a "?" at the panel's top right corner says what the panel is. The item's own brief is sorted into those blocks (Answer, Question, Recommendation and Risk into the box, Next under
it) and the rest of it sits in a closed Background fold; a completed item asks nothing, so all of its brief is there, and an open one that asks the viewer nothing keeps only the Answer in its box. The step form and the option cards are inside the box, with the item's canvas (service/canvas.py for_item, in a sandboxed frame) and draft; an
open item that asks the viewer nothing has a canvas with a decision block in the Background fold, where its question does not read as one still pending. A
comment box, which answers nothing, stays at the foot of the panel. When the item's newest canvas carries the decision (ui/canvas.py carries: a block with the item's own options, service/decision_block.py) the canvas is the one place the question, options, memo
and send are drawn, and the answer form stays in the article only to send what the canvas asks. No "?" holds item text. The history, the dropped steps and the whole description are on the detail view alone. page() is that article as a page of its own
(GET /items/<key>/brief); the home page's panel reads the same route and is given the article alone (routes/brief.py; ui/brief_assets.py). Nothing here writes, and nothing here decides who may
answer: the answer box is the item page's own (Board.item_html hands it over), posting to the one answer route.
"""
from __future__ import annotations

import datetime
import html as _html
import re
from typing import Any

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model import canvas_field as _cfield
from stackshot.model import brief_text as _bt, bullet_text as _bullets
from stackshot.web import home as _home
from stackshot.web.i18n import t as _t
from stackshot.web.ui import answer_frame as _frame, brief_assets as _assets, explain as _xp, render as _r
from stackshot.web.ui import canvas as _ui_canvas, fragment as _fragment, item_words as _words, kit as _ui, panel_timeline as _tl
from stackshot.web.ui.render_chrome import _back_to_panel

esc = _r.esc


def _facts(board: Any, gid: str, pa: dict[str, str] | None) -> str:
    """The ask's stakes and the date it is wanted by as one plain line, drawn where the reader sees it (`pa`: the ask in its set form, None when the item asks this viewer nothing in that form). A date that says
    there is none is left out; "" when there is nothing to say. The item's description is not drawn here: it is on the item's page."""
    bits = []
    for field, label in (("stakes", "item.ask.stakes"), ("by", "item.ask.by")):
        value = (pa or {}).get(field, "").strip()
        if value and not (field == "by" and value.rstrip(".").lower() == "no date"):
            bits.append(f"{esc(_t(label))}: {board.linkify(value, gid)}")
    return f'<p class="bfacts">{" · ".join(bits)}</p>' if bits else ""


def _decision_block(gid: str) -> tuple[str, str]:
    """(the item's canvases drawn in the brief, the earlier question's apart): ui/canvas.py item_block, the drawing the item page has too (the panel's frames also ask for the page's height, `fit`), so a canvas stays with its item whatever the item's state."""
    return _ui_canvas.item_block(gid, fit=True)


_PART_LABEL = {      # the label of each part, in the page's language (a literal key each, so the catalog check finds it asked for)
    "question": lambda: _t("brief.part.question"), "recommendation": lambda: _t("brief.part.recommendation"), "next": lambda: _t("brief.part.next"),
    "risk": lambda: _t("brief.part.risk"), "searched": lambda: _t("brief.part.searched"), "now": lambda: _t("brief.part.now"), "check": lambda: _t("brief.part.check"), "said": lambda: _t("brief.part.said"),
    "answer": lambda: _t("brief.part.answer"),
}

_RESULT_LABEL = {"done": lambda: _t("brief.result.done"), "dropped": lambda: _t("brief.result.dropped"), "superseded": lambda: _t("brief.result.superseded")}

_IN_BOX = ("answer", "question", "recommendation", "risk")      # the parts of a brief the now box draws; Next goes under it, the rest is background


def _lines(board: Any, gid: str, body: str) -> str:
    return "<br>".join(board.md_line(line, gid) for line in body.split("\n"))      # the card's own text-to-HTML (ui/render_home.py question_html, md_line), so a link reads the same on both


def _part(board: Any, gid: str, key: str, body: str) -> str:
    """One part of the item's own brief (the text its mover wrote for deciding, model/brief_text.py; not the `brief` tool) under the label the page's language gives it, any other text as it is."""
    label = f'<b class="bpl">{esc(_PART_LABEL[key]())}</b>' if key in _PART_LABEL else ""
    return f'<div class="bpart{" bpart-" + key if key else ""}">{label}<div class="bpt">{_lines(board, gid, body)}</div></div>'


def _sorted_brief(text: str, closed: bool, asks: bool) -> tuple[dict[str, str], str, list[tuple[str, str]]]:
    """(the parts the now box draws, what comes next, the parts for the Background fold) of one brief. A closed item asks nothing any more, so all of its brief is background. An open one that asks the
    viewer nothing (`asks`: no step and no decision of theirs) draws only the Answer in its box: the question there was answered, so the box says what the item holds now and Next is the item's own
    next step, not the Next that was written for that question."""
    box: dict[str, str] = {}
    coming: list[str] = []
    rest = []
    for key, body in _bt.parts(text):
        if not closed and key in (_IN_BOX if asks else ("answer",)):
            box[key] = f"{box[key]}\n{body}" if key in box else body
        elif not closed and asks and key == "next":
            coming.append(body)
        else:
            rest.append((key, body))
    return box, "\n".join(coming), rest


def _background(board: Any, gid: str, parts: list[tuple[str, str]], canvas: str = "") -> str:
    """The closed Background fold: the brief's parts the panel does not otherwise draw, and a canvas article() keeps out of the now box; "" when there is neither."""
    if not parts and not canvas:
        return ""
    brief = f'<section class="bbrief">{"".join(_part(board, gid, k, body) for k, body in parts)}</section>' if parts else ""
    return f'<details class="bmore bback-old"><summary>{esc(_t("brief.background"))}</summary>{brief}{canvas}</details>'


def _para(cls: str, inner: str, label: str = "") -> str:
    return f'<p class="{cls}">{"<b>" + esc(label) + "</b> " if label else ""}{inner}</p>' if inner else ""


def _question(board: Any, r: dict[str, Any], p: dict[str, Any], mine: dict[str, str], mockup: bool) -> tuple[str, str]:
    """(the question, the recommendation) of an item that asks this viewer something: the ask's Decide part, the same text the card draws (one stored field, never a second copy in the brief), else the brief's own for an item with no ask and the recommendation with its reason."""
    gid = r["gid"]
    pa, raw = p["pa"], _r.open_ask(r)
    if raw:      # the ask's Decide part is the one stored question: the card draws it, so the panel draws that and never a second text (the brief's Question line is the brief's own, drawn only where the item has no ask)
        plain = pa["decide"] if pa else re.sub(r"^Decide:\s*", "", raw)      # an ask in no set form is its whole line, without the label
        if not pa and p["ol"]:      # …cut as the home row cuts it where its options are drawn below, so they are not said twice
            plain = _r.decide_words(raw)
        words = board.question_html(plain, gid)      # the card's function, so a link and the wait words read the same on both
    else:
        words = _lines(board, gid, mine["question"]) if "question" in mine else ""
    beside = _r.ref_links(r) + (_r.mockup_link(r, raw) if mockup else "") if raw else ""      # the reference links always sit beside the question; the mockup chip is for an item that has no canvas to show
    why = mine.get("recommendation") or (pa["recommend"].strip() if pa else "")
    return (f'<p class="bq nq"><span>{words}{beside}</span>{_r.canvas_line(r)}</p>' if words else ""), _para("breco nr", _lines(board, gid, why) if why else "", _t("item.ask.recommend"))


def _result(board: Any, r: dict[str, Any], p: dict[str, Any], canvas: str) -> str:
    """How a completed item ended: the reason as the headline (else the first outcome bullet), and the outcome bullets folded under their count."""
    gid = r["gid"]
    bullets = _bullets.clean_lines(p["outcome"])
    headline = p["reason"] or (board.md_line(bullets[0], gid) if bullets else p["said"])
    label = _RESULT_LABEL.get(p["oc"], lambda: _t("brief.result"))()
    by = f'<p class="nr">{_t("item.by", who=p["by"])}</p>' if p["by"] else ""
    evidence = ""
    if bullets and (p["reason"] or len(bullets) > 1):
        evidence = f'<details class="bev"><summary>{esc(_t("brief.evidence", n=len(bullets)))}</summary><div class="desc md">{board.md_html(p["outcome"], gid)}</div></details>'
    return f'<div class="nbox ok"><b class="nl">{esc(label)}</b>{_para("nq", headline)}{by}{canvas}{p["draft"]}{evidence}</div>'


def _repeats(block: str, question: str) -> bool:
    """Whether the step's drawn block says nothing the question does not: no link, command, draft or fold in it, and its words are a run of the question's."""
    if any(mark in block for mark in ("<a ", "<pre", "<details", 'class="b copy', 'class="draft')):
        return False
    words = lambda s: " ".join(re.findall(r"\w+", s.lower()))
    said = words(_plain(block))
    return not said or f" {said} " in f" {words(question)} "


def _unsaid(board: Any, p: dict[str, Any]) -> str:
    """What the item page's state line says that the panel's head, with its state tag and age, does not: a since that reads as another age than the head's, and a hand-off nobody took yet."""
    def age(ts: float) -> str:
        return board.stamp(datetime.datetime.fromtimestamp(ts, board.now.tzinfo)) if ts else ""
    own, head = age(p["own_since"]), age(p["head_since"])
    bits = [_t("item.since", when=own)] if own and _plain(own) != _plain(head) else []
    if p["not_taken"]:
        bits.append(f'<span class="iwarn">{_t("item.not_taken")}</span>')
    return " · ".join(bits)


def _now_box(board: Any, r: dict[str, Any], p: dict[str, Any], mine: dict[str, str], form: str, canvas: str, has_canvas: bool) -> str:
    """The one box that says what the item holds now: the viewer's step, the decision asked of them, or who or what it is with. `form` is the answer form that belongs in it ("" for a comment box, which stays at the foot of the panel)."""
    gid = r["gid"]
    answer = _part(board, gid, "answer", mine["answer"]) if "answer" in mine else ""
    risk = _para("nr warnline", _lines(board, gid, mine["risk"]), _PART_LABEL["risk"]()) if "risk" in mine else ""
    question = f'<p class="bq nq"><span>{_lines(board, gid, mine["question"])}</span></p>' if "question" in mine else ""
    reco = _para("breco nr", _lines(board, gid, mine["recommendation"]), _t("item.ask.recommend")) if "recommendation" in mine else ""
    if p["step"]:
        label, cls = _t("brief.box.todo"), " you"
        block, mark, tail = p["step"].partition('<form class="ianswer" data-step')
        block = block.replace(f'<b>{_t("item.your_step")}</b>', "", 1)      # the box's label says it
        form = mark + tail
        if question:      # the step's own block is how to do it, and Done is never offered without it: it goes only when it says nothing but the question again
            body = question + reco + risk + (p["stepdraft"] if _repeats(p["step_written"], mine["question"]) else block)
        else:
            body = block + reco + risk
        body += canvas + p["draft"]
    elif p["ask"] or " data-cards " in p["box"]:
        label, cls = _t("brief.box.decide"), " you"
        if "ianswer cvcarried" in p["box"]:      # the item's canvas carries the decision (ui/canvas.py carries): its block holds the question, the options, the memo and the send, so nothing of them is drawn again
            links = _r.ref_links(r).strip()
            body = (f'<p class="breflinks">{links}</p>' if links else "") + (f'<p class="bq nq">{_r.canvas_line(r)}</p>' if _r.canvas_line(r) else "") + canvas + p["draft"]
        else:
            question, reco = _question(board, r, p, mine, mockup=not has_canvas)
            listed = "" if " data-cards " in p["box"] else p["ol"]      # where no cards are drawn the options are listed, as on the item's page
            asked = question + reco + risk + _facts(board, gid, p["pa"]) + listed
            body = (f'<div class="iask">{asked}</div>' if asked else "") + canvas + p["draft"]
    else:
        label, cls = _t("brief.box.now"), ""
        body = (_para("nq", p["holder"], _t("item.mover")) + _para("nq", p["waiting_on"]) + _para("nr", p["until"])
                + _para("bstate", _unsaid(board, p)) + canvas + p["draft"])
    return f'<div class="nbox{cls}"><b class="nl">{esc(label)}</b>{answer}{body}{form}</div>'


def _timeline(board: Any, r: dict[str, Any], p: dict[str, Any], box: str, after: str) -> str:
    """The item's rows in time order, the box that says what it holds now (or how it ended) as the last of them, and what comes next under it. A completed item has no Next."""
    gid = r["gid"]

    def tt(ts: float | None) -> str:
        return f'<span class="tt">{_tl.when(ts, board.now)}</span>'

    def line(words: str) -> str:
        return words if isinstance(words, _tl.Raw) else board.md_line(words, gid)

    def row(x: tuple[str, float | None]) -> str:
        return f'<li class="past">{tt(x[1])}<div class="tx">{line(x[0])}</div></li>'
    first, middle, last = _tl.folded(p["rows"], p["closed"])
    fold = ""
    if middle:
        summary = _t("brief.between", n=len(middle)) if p["closed"] else _t("brief.earlier", n=len(middle))
        inner = "".join(f'<p>{tt(at)} {line(words)}</p>' for words, at in middle)
        fold = f'<li class="past more"><span class="tt"></span><div class="tx"><details><summary>{esc(summary)}</summary>{inner}</details></div></li>'
    items = "".join(map(row, first)) + fold + "".join(map(row, last))
    label = f'<b class="nl">{esc(_t("brief.history") if p["closed"] else _t("brief.timeline"))}</b>' if p["rows"] else ""
    if p["closed"]:
        items += f'<li class="end">{tt(p["ended"])}<div class="tx">{box}</div></li>'
    else:
        items += f'<li class="now"><div class="tx">{box}</div></li>'
        coming = _lines(board, gid, after) if after else p["nline"] or p["then"]
        if coming:
            items += f'<li class="nx"><span class="tt">{esc(_t("brief.next_label"))}</span><div class="tx">{coming}</div></li>'
    return f'{label}<ol class="tl">{items}</ol>'


def _box(form: str, key: str) -> str:
    """The page's answer box laid out for the brief: no heading, no placeholder or helper text, and under option cards a foot (the note, Send) that stays in view, with the click-open "?" of what Send needs after the box."""
    if not form:
        return ""
    form = re.sub(r"\A(<form\b[^>]*>)<b>[^<]*</b>", r"\1", form)
    cards = " data-cards " in form
    if not cards:
        return form
    why = _xp.explain(f"brief-pick-{key}", _t("home.pick_hint"), _t("home.pick_hint_name"))
    form = form.replace('<p class="isent warn aerr"', why + '<p class="isent warn aerr"', 1)
    head, mark, tail = form.partition('<label class="anote avh"')
    if not mark or not tail.endswith("</form>"):
        return form
    return f'{head}<div class="bfoot">{mark}{tail[:-len("</form>")]}</div></form>'


def _plain(markup: str) -> str:
    """Drawn item text as plain lines: the words a reader sees, a bullet kept as a bullet, no button's label."""
    text = re.sub(r"<button\b.*?</button>", "", markup, flags=re.S)
    text = re.sub(r"<li\b[^>]*>", "\n• ", text)
    text = re.sub(r"</(?:p|li|h[1-6]|pre|tr|div|ul|ol|blockquote)>|<br\s*/?>", "\n", text)
    text = _html.unescape(re.sub(r"<[^>]+>", "", text))
    return "\n".join(line.strip() for line in text.split("\n") if line.strip() not in ("", "•"))


def _after(board: Any, r: dict[str, Any], p: dict[str, Any]) -> str:
    """What happens after an answer was recorded, under the notice that says so: the item's first next line (its state is the head's to say). The panel stays open on the item with this under the
    notice, until it is closed or another item is opened."""
    _name, step = _home.first_next((r.get("metadata") or {}).get("next"))
    return f'<p class="bnow">{esc(_t("brief.sent_next", what=_plain(board.md_line(step, r["gid"]))))}</p>' if step else ""


def article(board: Any, gid: str, answer: dict[str, Any] | None, heading: str = "h2") -> tuple[str, str]:
    """(the brief of one item, its subject as plain text). `answer` is what the item's page takes ({"action", "token", "sent", "member"}; None for a viewer who is not signed in).
    KeyError for an unknown id."""
    with _words.drawing(board.item(gid)):      # the item's words in Korean on a Korean page (ui/item_words.py)
        return _article(board, gid, answer, heading)


def _article(board: Any, gid: str, answer: dict[str, Any] | None, heading: str) -> tuple[str, str]:
    p: dict[str, Any] = {}
    board.item_html(gid, answer=answer, parts=p)
    r = p["r"]
    title = board.bare(_words.tr(r["subject"]))
    key = _gh.href_id(r["gid"])
    ts = _r._home.since(r, p["mod"], _r.same_ref)
    since = datetime.datetime.fromtimestamp(ts, board.now.tzinfo) if ts else None
    p["head_since"] = ts

    def drawn_head(age: str) -> str:      # the home row's own top (ui/kit.py top): project and state tag, then `#id title` as the item's link, wrapping, and the age at the right; the link is the one way to the detail view
        line = " ".join(x for x in (board.project_line(r), _ui.tag(p["kind"])) if x)
        return ('<header class="bhead">' + _ui.top(href=_r.item_href(r), rid=_r.rid(r), title=title, age_html=age, new_tab=False, project_html=line, heading=heading, title_id="brief-title") + '</header>')
    age = board.stamp(since, "ir-age") if since else ""
    asks = bool(p["step"] or p["ask"] or " data-cards " in p["box"])
    mine, after, background = _sorted_brief(_bt.kept(r), p["closed"], asks)
    canvas, earlier = _decision_block(r["gid"])
    has = bool(canvas)
    form = _box(p["box"], key)
    foot = form if "data-comment-only" in form else ""      # a comment box answers nothing: it stays at the foot of the panel, outside the box
    folded = canvas if has and not asks and not p["closed"] and _ui_canvas.asks_decision(r["gid"]) else ""
    box = _result(board, r, p, canvas + earlier) if p["closed"] else _now_box(board, r, p, mine, "" if foot else form, "" if folded else canvas, has)
    if not p["closed"]: folded += earlier      # an open item's earlier canvas is background, never inside the box that asks
    cline = _r.canvas_line(r, record=True)      # the item keeps its canvas after the answer and the close: a box that draws no link to it gets one
    if cline and "askcanvas-link" not in box:
        line = f'<p class="bq nq">{cline}</p>'
        if _cfield.past(r.get("metadata")) and (p["ask"] or " data-cards " in p["box"]):
            folded = line + folded      # a new question stands: the earlier one's canvas is not drawn under it
        else:
            box = box.removesuffix("</div>") + line + "</div>"
    goal = f'<div class="nwhat"><p class="ng"><b class="nl">{esc(_t("brief.goal"))}</b>{p["goal"]}</p></div>' if p["goal"] else ""
    drawn = goal + _timeline(board, r, p, box, after) + _background(board, r["gid"], background, folded) + foot
    code = str((answer or {}).get("sent") or "")
    codes = board.sent_keys()
    known = codes.get(code)
    recorded = " ".join(c for c, v in codes.items() if v[0] == "ok")
    sent = f'<div class="bsent" data-ok="{1 if known[0] == "ok" else 0}">{p["sent"]}{_after(board, r, p) if known[0] == "ok" else ""}</div>' if known else ""
    unaged = re.sub(r'<span class="tt">[^<]*</span>', "", drawn)
    attrs = (f' data-key="{esc(key)}" data-fp="{_r._blk_fp(drawn_head("") + unaged)}"'      # without the head's age and the rows' times (a date takes a time's place at midnight): a time passing is no change to the item
             f' data-keep="{" ".join(_frame._QUIET)}"'      # the notices that mean nothing was written, so the box stays as it is
             f' data-recorded="{recorded}"')      # the notices that mean something was written, so the draft ends
    help_ = f'<span class="bhelp">{_xp.explain(f"brief-help-{key}", _t("brief.help"), _t("brief.help_name"))}</span>'      # the "?" at the panel's top right corner: what the panel reads like, and where the rest is
    # the corner is inside the head, so it stays with a head that sticks; it is no part of the data-fp's head
    head = drawn_head(age).removesuffix("</header>") + f'<span class="bcorner">{_words.control(r)}{help_}</span></header>'
    return f'<article class="bitem"{attrs}>{head}<div class="bbody">{sent}{drawn}</div></article>', title


# Where the brief page's card head sticks: under the header where the header sticks, else at the top. Measured here because a shell that draws this page as a fragment drops the header-height
# script (ui/fragment.py), so `--hdr` is not set there. The elements are found from the script's own place, never by an id looked up in a shell's document.
_STICK_JS = ("<script>(function(){var m=document.currentScript&&document.currentScript.parentNode,h=m&&m.querySelector('header.top'),p=m&&m.querySelector('#brief-page');if(!h||!p||!window.ResizeObserver)return;"
             "new ResizeObserver(function(){p.style.setProperty('--bhd',(getComputedStyle(h).position==='sticky'?h.offsetHeight:0)+'px')}).observe(h)})();</script>")


# The chip the person had (`ssScope`, written by `/` and `/closed`, web/routes/my_boards.py) put on this page's links home and marked in its chip row. Read only: an item's page never sets the filter.
_KEPT_SCOPE_JS = r"""(function(){var k=null;try{k=sessionStorage.getItem('ssScope');if(k===null)k=localStorage.getItem('ssScope')}catch(e){}if(!k)return;
var C=[].slice.call(document.querySelectorAll('nav.bchips a.bchip'));function at(n){return '/?board='+encodeURIComponent(n)}
var N=k.split(',').filter(function(n){return C.some(function(a){return a.getAttribute('href')===at(n)})});if(!N.length)return;
var q='?board='+N.map(encodeURIComponent).join(',');
[].forEach.call(document.querySelectorAll('header.top a,.bback a'),function(a){if(a.closest('nav.bchips'))return;var h=a.getAttribute('href')||'';if(h==='/')a.setAttribute('href','/'+q);else if(h==='/closed')a.setAttribute('href','/closed'+q);else if(h.indexOf('/#')===0)a.setAttribute('href','/'+q+h.slice(1))});
C.forEach(function(a){if(N.some(function(n){return a.getAttribute('href')===at(n)}))a.setAttribute('aria-current',N.length===1?'page':'true');else a.removeAttribute('aria-current')})})();"""


# The five cards of an item's page sent without their numbers (`counts_later`): asks `/` for the cards of the boards whose chips are marked (none marked but `all`: every board; routes/my_boards.py `root`), so the
# numbers are the ones `/` shows for the same chips, and writes each into the card drawn, whose link stays (_KEPT_SCOPE_JS may have set it).
_COUNTS_JS = r"""(function(){var o=document.querySelectorAll('header.top #counts .hcard');if(!o.length)return;
var b=[].map.call(document.querySelectorAll('nav.bchips a.bchip[aria-current]'),function(a){return (a.getAttribute('href')||'').split('?board=')[1]}).filter(Boolean).join(',');
fetch('/?part=counts'+(b?'&board='+b:''),{cache:'no-store',credentials:'same-origin'}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(t){
var n=new DOMParser().parseFromString(t,'text/html').querySelectorAll('#counts .hcard');if(n.length!==o.length)return;
[].forEach.call(o,function(c,i){c.className=n[i].className;if(n[i].title)c.title=n[i].title;c.innerHTML=n[i].innerHTML})}).catch(function(){})})();"""
_LISTS = ("your-move", "agents", "release", "waiting", "closed")


def _unread_counts(board: Any) -> str:
    """The count cards as an item's page is sent with them: every number not yet read, never 0 (`_COUNTS_JS` writes them)."""
    return board.home_counts(totals={**{k: "\u2026" for k in _LISTS}, "new": 0}, closed_href="/closed", home_href="/")


def page(board: Any, gid: str, answer: dict[str, Any] | None, chips: str = "", counts_later: bool = False, framed: bool = False) -> str:
    """The brief as a page of its own, under the board's header (whose title is the way home) and beside the summary panel. `framed` (drawn inside a shell's frame) with `chips` takes the header's site title out; without chips the title is all that names the board, and stays. KeyError for an unknown id."""
    drawn, title = article(board, gid, answer, heading="h1")
    r = board.item(gid)
    font = str(_cfg.get("instance", "font_css") or "")
    # `counts_later` (the `/` shell's full view): the numbers need every item classified, so the item is sent first and the page asks for them
    header, keep = board.page_header(chips=chips, counts=_unread_counts(board) if counts_later else None), ""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    if _mb.enabled():      # an item's page is no board's filter: its header goes to `/`, and the script puts the chip the person had on those links
        header = header.replace(f'href="{esc(_mb.own_home())}#', 'href="/#').replace(f'href="{esc(_mb.own_closed())}"', 'href="/closed"')
        keep = f"<script>{_KEPT_SCOPE_JS}</script>"
    if framed and chips:
        header = _fragment.bare_top(header)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">'
            f'<title>{esc(_r.rid(r))} · {esc(title)}</title><link rel="icon" href="{_r.icon_href("favicon.svg")}" type="image/svg+xml">'
            + (f'<link rel="stylesheet" href="{esc(font)}">' if font else "")
            + _r._THEME_HEAD + _r._FOLD_HEAD + _r._APP_HEAD + f'<style>{board._css()}</style></head>'
            + _r._PANEL_BODY + '<div id="layout"><main class="briefpage" id="top">' + header
            + f'<div id="brief-page">{_back_to_panel(_gh.href_id(r["gid"]))}{drawn}</div>{_STICK_JS}</main>' + board.panel_tail() + _r._FAB_PAIR + _r._THEME_JS + _r._RELOAD_JS + _r._TOTOP_JS + _r._COPY_JS + _r._BFCACHE_JS
            + _r._CARDS_JS + f'<script>{_r._ABOX_JS}</script>' + _r._SENDKEY_JS + f'<script>{_assets.JS}</script>{keep}'
            + (f'<script>{_COUNTS_JS}</script>' if counts_later else "") + '</body></html>')
