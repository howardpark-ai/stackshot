"""brief.py — the item brief: a short view of one item for deciding, beside the item's own page (the detail view).

article() is the one drawing, from the item's own fields, and it is lean: the head is the home row's own top (the project and the owner, then `#id title` as the one link to the detail view, and the age at the right), with a "?" at the panel's top right corner that
says what the panel is and that a canvas appears above it when the decision needs a picture; what the item asks in one line, with the recommendation under it, or the step; the item's canvas (the page an agent shared for it, service/canvas.py for_item) in a sandboxed frame, when it has one;
a draft to paste; and the answer box with its choices. No section has a heading. The ask's stakes and the date it is wanted by are one plain line. No "?" holds item text: they explain, and the description is on the detail view. An item that asks this viewer nothing shows its state line instead.
When the item's newest canvas carries the decision (ui/canvas.py carries: a block with the item's own options, service/canvas_decision.py) the canvas is the one place the question, options, memo and send are drawn, and the answer form stays in the article only to send what the canvas asks. Everything else (outcome, wait, past answers, the whole description) is on the detail view alone. page() is that article as a page of its own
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
from stackshot.model import brief_text as _bt
from stackshot.web import home as _home
from stackshot.web.i18n import t as _t
from stackshot.web.ui import answer_frame as _frame, brief_assets as _assets, explain as _xp, render as _r
from stackshot.web.ui import canvas as _ui_canvas, kit as _ui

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


def _canvas_block(gid: str) -> tuple[str, bool]:
    """(the item's canvases drawn in the brief, whether there is one): ui/canvas.py item_block, the drawing the item page has too (the panel's frames also ask for the page's height, `fit`), so a canvas stays with its item whatever the item's state."""
    return _ui_canvas.item_block(gid, fit=True)


_PART_LABEL = {      # the label of each of the seven parts, in the page's language (a literal key each, so the catalog check finds it asked for)
    "question": lambda: _t("brief.part.question"), "recommendation": lambda: _t("brief.part.recommendation"), "now": lambda: _t("brief.part.now"), "after": lambda: _t("brief.part.after"),
    "risk": lambda: _t("brief.part.risk"), "check": lambda: _t("brief.part.check"), "said": lambda: _t("brief.part.said"),
}


def _brief_block(board: Any, gid: str, text: str, facts: str) -> str:
    """The item's own brief (the text its mover wrote for deciding, model/brief_text.py; not the `brief` tool) drawn part by part: each of its seven labeled parts under the label the
    page's language gives it, any other text as it is. The ask's stakes and date (`facts`) end the block, since the question line they stood beside is not drawn. The panel's own "?" (what the panel is, the canvas above it) is
    drawn by article() at the panel's top right corner."""
    out = []
    for key, body in _bt.parts(text):
        label = f'<b class="bpl">{esc(_PART_LABEL[key]())}</b>' if key in _PART_LABEL else ""
        lines = "<br>".join(board.linkify(line, gid) for line in body.split("\n"))
        out.append(f'<div class="bpart{" bpart-" + key if key else ""}">{label}<div class="bpt">{lines}</div></div>')
    return f'<section class="bbrief">{"".join(out)}{facts}</section>'


def _ask(board: Any, r: dict[str, Any], p: dict[str, Any], cards: bool, facts: str, mockup: bool = True) -> str:
    """What the item asks, in one line, and the recommendation with its reason on a line under it, then its stakes and date (`facts`). Where no cards are drawn the options are listed, as on
    the item's page. Called when the item asks this viewer something, which is the page's own rule (p["ask"])."""
    gid = r["gid"]
    pa, raw = p["pa"], _r.open_ask(r)
    words = pa["decide"] if pa else re.sub(r"^Decide:\s*", "", raw)      # an ask in no set form is its whole line, without the label
    if not pa and p["ol"]:      # …cut as the home row cuts it where its options are drawn below, so they are not said twice
        words = _r.decide_words(raw)
    question = board.linkify(words, gid) + (_r.mockup_link(r, raw) if mockup else "") if raw else ""      # the mockup chip is for an item that has no canvas to show
    line = f'<p class="bq"><span>{question}</span></p>' if question else ""
    why = pa["recommend"].strip() if pa else ""
    reco = f'<p class="breco"><b>{esc(_t("item.ask.recommend"))}</b> {board.linkify(why, gid)}</p>' if why else ""
    listed = "" if cards else p["ol"]
    return f'<div class="iask">{line}{reco}{facts}{listed}</div>'


def _step(step: str, key: str) -> str:
    """The page's step block and form without the block's heading, with the line about Send note behind a "?" instead of a hover title."""
    step = step.replace(f'<b>{_t("item.your_step")}</b>', "", 1)
    head, mark, tail = step.partition(" data-needs-text>")
    if not mark:
        return step
    hint = _t("home.step_send_note_hint")
    head = head.replace(f' title="{esc(hint)}" data-hint="{esc(hint)}"', "")
    label, close, rest = tail.partition("</button>")
    return head + mark + label + close + _xp.explain(f"brief-note-{key}", hint, _t("home.step_send_note")) + rest


def _box(form: str, key: str) -> str:
    """The page's answer box laid out for the brief: no heading, the box's words as its placeholder, and under option cards a foot (the note, Send) that stays in view."""
    if not form:
        return ""
    form = re.sub(r"\A(<form\b[^>]*>)<b>[^<]*</b>", r"\1", form)
    cards = " data-cards " in form
    words = "home.note_optional" if cards else "answer.write_answer" if 'value="answer"' in form else "answer.write_comment"
    form = form.replace('<textarea id="atext" name="text" rows="3" maxlength="4000"></textarea>',
                        f'<textarea id="atext" name="text" rows="3" maxlength="4000" placeholder="{esc(_t(words))}"></textarea>', 1)
    if not cards:
        return form
    why = _xp.explain(f"brief-pick-{key}", _t("home.pick_hint"), _t("home.send"))
    form = form.replace('<span class="ahint" hidden>', why + '<span class="ahint" hidden>', 1)
    head, mark, tail = form.partition('<label class="anote"')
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
    """What happens after an answer was recorded, under the notice that says so: the item's state now (left out where the state line is drawn below anyway) and its first next line. The panel stays
    open on the item with this under the notice, until it is closed or another item is opened."""
    lines = []
    if p["ask"] or p["step"]:      # with neither, the state line under the notice says it
        lines.append(_t("brief.sent_state", what=_plain(p["state"])))
    _name, step = _home.first_next((r.get("metadata") or {}).get("next"))
    if step:
        lines.append(_t("brief.sent_next", what=_plain(board.md_line(step, r["gid"]))))
    return "".join(f'<p class="bnow">{esc(x)}</p>' for x in lines)


def article(board: Any, gid: str, answer: dict[str, Any] | None, heading: str = "h2") -> tuple[str, str]:
    """(the brief of one item, its subject as plain text). `answer` is what the item's page takes ({"action", "token", "sent", "member"}; None for a viewer who is not signed in).
    KeyError for an unknown id."""
    p: dict[str, Any] = {}
    board.item_html(gid, answer=answer, parts=p)
    r = p["r"]
    title = board.bare(r["subject"])
    key = _gh.href_id(r["gid"])
    written = _bt.kept(r)      # the item's brief: it says the question and the recommendation, so the home row's line and the recommendation under it are not drawn again
    cards = " data-cards " in p["box"]
    ts = _r._home.since(r, p["mod"], _r.same_ref)
    since = datetime.datetime.fromtimestamp(ts, board.now.tzinfo) if ts else None

    def drawn_head(age: str) -> str:      # the home row's own top (ui/kit.py top): project, then `#id title` as the item's link, wrapping, and the age at the right; the link is the one way to the detail view
        return ('<header class="bhead">' + _ui.top(href=_r.item_href(r), rid=_r.rid(r), title=title, age_html=age, new_tab=False, project_html=board.project_line(r), heading=heading, title_id="brief-title") + '</header>')
    head = drawn_head(board.stamp(since, "ir-age") if since else "")
    facts = _facts(board, r["gid"], p["pa"] if p["ask"] else None)
    shown, has = _canvas_block(r["gid"])
    carried = bool(p["ask"]) and "ianswer cvcarried" in p["box"]      # the item's canvas carries the decision (ui/canvas.py carries): its block holds the question, the options, the memo and the send, so nothing of them is drawn again
    if carried:
        top = ""
    elif p["ask"] and written:
        top = f'<div class="iask">{"" if cards else p["ol"]}</div>'      # no question line: the brief says it; the options are listed where no cards are drawn
        shown += _brief_block(board, r["gid"], written, facts)      # under the canvas
    elif p["ask"]:
        top = _ask(board, r, p, cards, facts, mockup=not has)
    elif p["step"]:
        top = _step(p["step"], key)
    else:
        top = f'<p class="bstate">{p["state"]}</p>'
    if written and not p["ask"]:      # a brief on an item that asks this viewer nothing: the canvas and the brief lead, then the step or state
        shown += _brief_block(board, r["gid"], written, "")
    top = (shown + top if written else top + shown) + p["draft"] if p["ask"] else shown + top + p["draft"]      # canvas, then the brief, then the choices; without a brief, after the question and the recommendation, before the choices; a step's own form comes after it
    middle = _box(p["box"], key)
    code = str((answer or {}).get("sent") or "")
    codes = board.sent_keys()
    known = codes.get(code)
    recorded = " ".join(c for c, v in codes.items() if v[0] == "ok")
    sent = f'<div class="bsent" data-ok="{1 if known[0] == "ok" else 0}">{p["sent"]}{_after(board, r, p) if known[0] == "ok" else ""}</div>' if known else ""
    attrs = (f' data-key="{esc(key)}" data-fp="{_r._blk_fp(drawn_head("") + top + middle)}"'      # the head without its age: a time passing is no change to the item
             f' data-keep="{" ".join(_frame._QUIET)}"'      # the notices that mean nothing was written, so the box stays as it is
             f' data-recorded="{recorded}"')      # the notices that mean something was written, so the draft ends
    help_ = f'<span class="bhelp">{_xp.explain(f"brief-help-{key}", _t("brief.help"), _t("brief.help_name"))}</span>'      # the "?" at the panel's top right corner: who writes the brief, and the canvas above it
    return f'<article class="bitem"{attrs}>{help_}{head}<div class="bbody">{sent}{top}{middle}</div></article>', title


def page(board: Any, gid: str, answer: dict[str, Any] | None) -> str:
    """The brief as a page of its own, under the board's header (whose title is the way home) and beside the summary panel. KeyError for an unknown id."""
    drawn, title = article(board, gid, answer, heading="h1")
    r = board.item(gid)
    font = str(_cfg.get("instance", "font_css") or "")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">'
            f'<title>{esc(_r.rid(r))} · {esc(title)}</title><link rel="icon" href="{_r.icon_href("favicon.svg")}" type="image/svg+xml">'
            + (f'<link rel="stylesheet" href="{esc(font)}">' if font else "")
            + _r._THEME_HEAD + _r._FOLD_HEAD + _r._APP_HEAD + f'<style>{board._css()}</style></head>'
            + _r._PANEL_BODY + '<div id="layout"><main class="briefpage" id="top">' + board.page_header()
            + f'<div id="brief-page">{drawn}</div></main>' + board.panel_tail() + _r._FAB_PAIR + _r._THEME_JS + _r._RELOAD_JS + _r._TOTOP_JS + _r._COPY_JS + _r._BFCACHE_JS
            + _r._CARDS_JS + f'<script>{_r._ABOX_JS}</script>' + _r._SENDKEY_JS + f'<script>{_assets.JS}</script></body></html>')
