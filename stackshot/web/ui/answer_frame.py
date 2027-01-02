"""answer_frame.py: the page of GET /items/<key>/answer-frame (docs/answer-frame.md is the contract): one item's answer block as the home page's Your move draws it (the question, the option cards,
the note box, Send), with each option a one-press button where one_press says so, for another site of the instance to show in a frame, and the script that tells that parent page the frame's height and state. The question, the form, the cards, the notices and
the stylesheet are the board's own (ui/render_brief.py Board._css, ui/render_css.py); this module adds the page around them and the states a framed block goes through:

    open         he can answer (also after a send that failed, which the frame says in words)
    sending      (the script's own, never drawn by the server) a send is under way
    answered     the recorded answer, nothing to press
    changed      the question is no longer the one this frame drew: a board link
    closed       asked of another member, nothing to pick and no answer to show: a line and a board link (on his move, never an answer from before the frame was drawn, and none on a first load; a frame first drawn closed
                 reads no older answer later either)
    signed_out   the sign-in ran out while the frame was open (the frame's script draws it from its own words when a read comes back as a sign-in redirect or a page that is no frame): a board link and no text of the item

The route (web/routes/answer_frame.py) decides who is asking and sends the headers; nothing here writes."""
from __future__ import annotations

import json
import re
from typing import Any

from stackshot.web import page_title as _pt
from stackshot.core import config as _cfg, members as _members
from stackshot.core.keep_span import unkeep
from stackshot.model import ask_rows as _askrows
from stackshot.model import ask_leaves as _askl, consent_step as _consent_step, draft as _draft, draft_head as _dhead, draft_links as _dlinks, member_gates as _mgates, model as _model, option_labels as _ol, ref_links as _reflinks
from stackshot.web import home as _home
from stackshot.web import wait_words as _ww
from stackshot.web.i18n import t as _t
from stackshot.web.ui import asset, item_words as _words, render as _r
from stackshot.web.ui.render_state import rows_html
from stackshot.model.item import meta_of
from stackshot.model.answer_code import AnswerKind

esc = _r.esc
_QUIET = ("empty", "emptynote", "toolong", "nomover")      # the answer path's codes that record nothing and leave the question standing: the frame stays open with the notice


def _when_ts(rec: dict[str, Any]) -> float:
    try:
        return float(rec.get("ts") or 0)
    except (TypeError, ValueError):
        return 0.0


def last_answer(r: dict[str, Any]) -> dict[str, Any] | None:
    """The latest recorded answer to a question on the item: a decision, never a comment, a Done or a note on a step, or a step the server ticked on a mail; None when there is none."""
    return next((a for a in reversed(_r.answers_of(r)) if a.get("kind") == AnswerKind.DECISION and not a.get("step") and a.get("via") != "mail"), None)


_MD_URL = re.compile(r"\[([^\]\n]*)\]\((https?://[^)\s]+)\)", re.I)
_URL = re.compile(r"https?://[^\s<>\"'`)\]]+", re.I)
_DRAFT_WORD = re.compile(r"draft", re.I)
_DRAFT_VIEW = re.compile(r"#drafts\b|[?&]compose=", re.I)
# The words by which a question speaks of sending or posting something to someone. They decide only whether the frame offers a press, so they over-match on purpose (a wrong hit costs one tap on the
# board). What the board refuses a write for is draft.names_text's set, which this one includes.
_SENDS = re.compile(
    r"(?<![a-z])(?:re-?)?(?:send(?:s|ing)?|sent|post(?:s|ed|ing)?|publish(?:es|ed|ing)?|(?:re)?tweet(?:s|ed|ing)?|dm(?:s|ed|ing|'d)?|messag(?:e|es|ed|ing)|msg|e-?mail(?:s|ed|ing)?|mail(?:s|ed|ing)?|"
    r"repl(?:y|ies|ied|ying)|respon(?:d|ds|ded|ding|se|ses)|answer(?:s|ed|ing)?(?! (?:yes|no)\b)|forward(?:s|ed|ing)?|shar(?:e|es|ed|ing)|submit(?:s|ted|ting)?|deliver(?:s|ed|ing|y)?|"
    r"announc(?:e|es|ed|ing|ement)|notif(?:y|ies|ied|ying)|invit(?:e|es|ed|ing|ation)|rsvp|ping(?:s|ed|ing)?|tell(?:s|ing)?|told|inform(?:s|ed|ing)?|let (?:\w+ ){1,2}know|write (?:to|back)|"
    r"get(?:s|ting)? back to|reach(?:es|ed|ing)? out|contact(?:s|ed|ing)?|comment(?:s|ed|ing)?|upload(?:s|ed|ing)?|fax(?:es|ed|ing)?|broadcast(?:s|ing)?|circulat(?:e|es|ed|ing)|cc|bcc)(?![a-z])", re.I)
# Words of that set where nothing goes out, cut before it is read: the member's answer on the board (the server's own step says "answer the ask on the item"), an answer named by what it settles, and nouns
# that send nothing. Anything else in the same question still counts.
_NO_SEND = re.compile(
    r"(?<![a-z])(?:answer(?:s|ed|ing)? (?:the (?:ask|question|decision) )?on the (?:item|board)"
    r"|(?:your|the|this) answer(?= (?:unblocks|decides|determines|settles|gates|frees|unfreezes)(?![a-z]))"
    r"|response times?|post-(?:merge|release|deploy|launch|mortem)s?|(?:a|the|one|this|its) shared (?:library|helper|module|component|lock|store|code|config|board)"
    r"|(?:error|commit|log|warning) messages?)(?![a-z])", re.I)
# the same in Korean (stems, found anywhere), as code points: the repo holds no Hangul
_SENDS_KO = tuple("".join(chr(int(w[i:i + 4], 16)) for i in range(0, len(w), 4)) for w in (
    "BCF4B0B4 BCF4B0BC BCF4B0B8 BCF4B0C4 BCF4B0C8 BCF4B0C5 BC1CC1A1 C804C1A1 "
    "C1A1BD80 C1A1C2E0 C1A1B2EC D68CC2E0 D68CB2F5 B2F5C7A5 B2F5C2E0 B2F5BCC0 "
    "C804B2EC ACF5C720 AC8CC2DC AC8CC7AC C62CB9AC C62CB824 C62CB9B4 C62CB9B0 "
    "C62CB9BC C62CB838 C62CB9BD C81CCD9C ACF5C9C0 BC1CD45C BC1CD589 ACF5AC1C "
    "BA54C77C BB38C790 BA54C2DCC9C0 BA54C138C9C0 CE74D1A1 C54CB824 C54CB9B4 C54CB9AC "
    "C54CB9BC C54CB838 C54CB9BD D1B5BCF4 D1B5C9C0 C5F0B77D D3ECC2A4D305 D2B8C717 "
    "CD08B300 CD08C548 BD80CCD0 BD80CE60 "
    ).split())


def gmail_drafts(r: dict[str, Any]) -> list[str]:
    """The Gmail draft addresses on the decision, in its reference links, its ask and its options: a Gmail address that opens a draft (#drafts, compose=) or whose link is labelled a draft. A Gmail
    address of a thread or a search under another label is reading matter and is not one."""
    meta = meta_of(r)
    pairs = [(x["label"], x["url"]) for x in _reflinks.of(meta)]
    for text in [meta.get("ask"), *(o.get(k) for o in meta.get("options") or [] if isinstance(o, dict) for k in ("label", "line"))]:
        pairs += _MD_URL.findall(str(text or "")) + [("", u) for u in _URL.findall(str(text or ""))]
    return list(dict.fromkeys(u for label, u in pairs if _dlinks.is_gmail_address(u) and (_DRAFT_VIEW.search(u) or _DRAFT_WORD.search(label))))


def speaks_of_sending(meta: dict[str, Any]) -> bool:
    """Does the question speak of sending or posting something: its ask (every part), an option's label or line, the step, or an open step of the item (next holds the open ones)."""
    said = [meta.get("ask"), meta.get("step"), *(o.get(k) for o in meta.get("options") or [] if isinstance(o, dict) for k in ("label", "line")),
            re.sub(r"(?m)^\S+(?: \([^)\n]*\))?:", "", str(meta.get("next") or ""))]      # a step's opener names who takes it
    text = _URL.sub(" ", "\n".join(str(t or "") for t in said))
    out = _NO_SEND.sub(" ", text)      # both English sets read what is left
    return bool(_SENDS.search(out) or _draft.names_text(out) or any(w in text for w in _SENDS_KO))


def one_press(r: dict[str, Any], member: str = "") -> bool:
    """True when a press on an option sends it: every answer but one that may send a text, which is one the item holds a draft for (a pick and then Confirm on the text shown), or one with no draft
    whose Gmail draft is linked, whose draft head says the text is in Gmail, or that speaks of sending or posting at all (not answered here). What an option is called decides nothing. The consent
    step's answer sends no draft, so it is one press while its question is the one drawn: an open decision is drawn in its place."""
    meta = meta_of(r)
    if _r.needs_kind(r) != "call" and _consent_step.asks(meta, member):
        return True
    return not (_draft.of(r) or gmail_drafts(r) or _dhead.of(meta).get("in_gmail_draft") or speaks_of_sending(meta))


def _draft_parts(board: Any, r: dict[str, Any], form: str, press: bool) -> tuple[str, str]:
    """(what stands under the question, the form) of an open question. An answer that sends a draft shows its text above the form, also where the home page leaves the box out for the Gmail draft,
    and says that the Gmail draft is what goes out; with no text on the item there is nothing to read here, so there is no form: links to read it and to answer on the item."""
    if press:
        return board.home_draft_html(r), form
    drafts = gmail_drafts(r)
    if _draft.of(r):
        label = board.draft_label(meta_of(r).get("step"), _r.open_ask(r))
        in_gmail = drafts or _dhead.of(meta_of(r)).get("in_gmail_draft")
        return board.draft_html(r, label, home=True, full=True) + (f'<p class="afline">{esc(_t("frame.gmail_goes"))}</p>' if in_gmail else ""), form
    chipped = {x["url"] for x in _reflinks.of(meta_of(r))}      # a reference link already stands beside the question
    links = "".join(f'<p class="aflink"><a href="{esc(u)}" target="_blank" rel="noopener">{esc(_t("frame.gmail_link"))}</a></p>' for u in drafts if u not in chipped)
    return f'<p class="afline">{esc(_t("frame.no_text"))}</p>' + links + _board_link(_r.id_href(r["gid"]), "frame.open_board"), ""


def state_of(board: Any, r: dict[str, Any], token: str, was: str, since: float | None, member: str = "") -> tuple[str, Any]:
    """The frame's state of the item for a signed-in member, with what it draws: ("open", (question html, form html)), ("answered", the answer record), ("changed", None) or ("closed", None).
    `was` is the reference (model/ask_ref.py) of the question this frame first drew ("" when it has drawn none) and `since` when it first drew that question, or, before it has drawn one, when
    a frame first drawn closed was drawn (epoch seconds): a refresh reads the state against them. `since` is None on a first load or a reload, and on the refresh of a frame first drawn
    answered that has drawn no question. `member` is the signed-in member of a board of several members: a question asked of another is not open to them."""
    meta = meta_of(r)
    mod = board.mod_of(r)
    lst = _home.list_of(mod, member, meta) if mod.state == _model.WAITING else _home.list_of(mod)      # a waiting item is on a member's move only by the consent step, which asks one member (model/consent_step.py)
    mine = lst == _home.YOUR_MOVE and (not member or _mgates.may_answer(meta, member) or _consent_step.asks(meta, member))      # on his move, by the same rule as the home page's list (a closed item is in none)
    if mine:
        ask = board.home_ask(r, token, member, one_press(r, member))
        if ask and (_r.open_options(r, member) or _r.yesno_options(r)):      # with cards to pick from
            return ("changed", None) if was and _r.question_ref(r) != was else ("open", ask)
    a = last_answer(r)
    if a and any(x.get("question") and x.get("ask") and _when_ts(x) > _when_ts(a) for x in _r.answers_of(r)):
        a = None      # a later question was met with a question: nothing is decided on it, and the older answer is not its answer
    newer = a is not None and since is not None and _when_ts(a) > since
    if was:      # an answer recorded since the frame drew the question is its result, also while the item stays on his move (a step beside the question)
        return ("answered", a) if newer else ("closed", None)
    # on his move, or with an ask stored or taken off it since, the item asks something newer: the last answer is not shown; nor is an older one to a frame first drawn closed
    if a and (since is None or newer) and not mine and not meta.get("ask") and not meta.get(_askl.LEFT):
        return "answered", a
    return "closed", None


def _board_link(href: str, key: str) -> str:
    return f'<p class="aflink"><a href="{esc(href)}" target="_blank" rel="noopener">{esc(_t(key))}</a></p>'


def _answered_html(board: Any, r: dict[str, Any], a: dict[str, Any]) -> str:
    """The recorded answer: the question he answered, who answered and when, the card he picked and his note. Nothing in it can be pressed."""
    word = lambda k: str(a.get(k) or "").strip()
    said = lambda s: unkeep(_words.tr(s))      # the item's words in the frame's language (ui/item_words.py), else as stored
    out = []
    # the item no longer holds the ask he answered: it is drawn as the item that asked it, so that the question's stored Korean is found
    with _words.drawing({**r, "metadata": {**meta_of(r), "ask": word("ask")}}):
        if word("ask"):
            out.append(f'<div class="ir-det"><span class="hnext hq">{board.question_html(_r.decide_words(word("ask")), r["gid"])}{rows_html(_askrows.valid(a.get("ask_rows")))}</span></div>')
        ts = _when_ts(a)
        out.append(f'<p class="afwho">{esc(_t("frame.answered_by", who=_members.recorded_by(a), when=board.when(ts) if ts > 0 else ""))}</p>')
        if word("choice"):
            line = said(_ww.line(word("ask"), word("choice_line")))
            out.append('<div class="acards"><div class="acard afpick"><span class="adot" aria-hidden="true"></span><span class="abody">'
                       f'<span class="alab">{esc(_ol.pick_words(said(_ww.label(word("ask"), word("choice"))), word("letter")))}</span>' + (f'<span class="adesc">{esc(line)}</span>' if line else "") + '</span></div></div>')
        if word("text"):
            out.append(f'<p class="aftext">{esc(said(word("text")))}</p>')
    return "".join(out)


def item_body(board: Any, r: dict[str, Any], state: str, what: Any, member: str = "") -> str:
    """The inside of the frame for a signed-in member's state."""
    if state == "open":
        q, form = what
        under, form = _draft_parts(board, r, form, one_press(r, member))
        return f'<div class="ir-det"><span class="hnext hq">{q}</span>{under}</div>' + (f'<div class="ir-act">{form}</div>' if form else "")
    if state == "answered":
        return _answered_html(board, r, what)
    return f'<p class="afline">{esc(_t("frame." + state))}</p>' + _board_link(_r.id_href(r["gid"]), "frame.open_board")


def closed_body(href: str) -> str:
    return f'<p class="afline">{esc(_t("frame.closed"))}</p>' + _board_link(href, "frame.open_board")


def _notices() -> dict[str, list[str]]:
    """The notice of each code the answer path can say (the home page's wording where a code has one: the frame has no "below" either): {code: [class, text]}.
    A recorded answer says only that: the board's own line also says the item left his queue, which is not so while a step of his stays on it."""
    codes = {**_r.Board._SENT_KEYS, **(_r.Board._SENT_SHARED if _mgates.many() else {})}
    return {code: [v[0], _t("frame.sent" if code == "decision" else v[-1])] for code, v in codes.items()}


def page(body: str, *, key: str, state: str, href: str, origins: list[str], lang: str, theme: str, drawn: float, ref: str = "", channel: str = "") -> str:
    """The whole frame page, drawn in the request's language (the caller sets it, i18n.use(lang)). `key` is the item as the address names it (what the messages carry), `href` the board link the
    script falls back to, `channel` what two frames of one item share their pick and note over ("" = nothing to share), `theme` "dark", "light" or "" for the device's own."""
    data = {"item": key, "state": state, "ref": ref, "chan": channel, "drawn": f"{drawn:.6f}", "href": href, "origins": json.dumps(origins), "msgs": json.dumps(_notices()),
            "quiet": " ".join(_QUIET), "lines": json.dumps({"changed": _t("frame.changed"), "closed": _t("frame.closed"), "answered": _t("frame.sent"), "link": _t("frame.open_board"), "signed_out": _t("frame.signed_out"), "signed_out_link": _t("frame.signed_out_link"), "covered": _t("frame.covered")})}
    attrs = " ".join(f'data-{k}="{esc(v)}"' for k, v in data.items())      # everything the script reads is an escaped attribute: no value is written into script text
    font_css = str(_cfg.get("instance", "font_css") or "")
    # _css(None): the board's stylesheet reads nothing of a board, and a signed-out page is drawn without opening the store
    out = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">'
           f'<base target="_blank">{_pt.head(_t("frame.title"), "" if state == "signed_out" else _pt.board_name())}' + (f'<link rel="stylesheet" href="{esc(font_css)}">' if font_css else "") + _r._SST_HEAD
           + f'<style>{_r.Board._css(None)}{_CSS}</style><noscript><style>form.hanswer{{display:none}}</style></noscript></head><body class="aframe"><main id="aframe" {attrs}><div id="afbody">{body}</div><div id="afmsg" role="status" aria-live="polite"></div></main>'
           + f'<noscript><p class="afline">{esc(_t("frame.noscript"))}</p>{_board_link(href, "frame.open_board")}</noscript>'
           + _r._CARDS_JS + _r._SENDKEY_JS + _r._COPY_JS + _SCRIPT + '</body></html>')
    out = _r.apply_lang(out, lang)
    return out.replace("<html lang=", f'<html data-theme="{theme}" lang=', 1) if theme in ("dark", "light") else out      # with none, the board's stylesheet follows the device


# Over the board's own stylesheet: the page is the block alone, as tall as its content (the parent sizes the frame to it, so nothing here is measured against the viewport's height and nothing
# scrolls inside), and none of the board's fixed page furniture is drawn.
_CSS = "\n" + asset("answer-frame.css")

# The frame's script. What it holds: the state and what the parent is told of it (post: height, state, typing; only ever to a configured origin by name), the parent's two requests (refresh,
# theme; accepted only from window.parent at a configured origin), the send (the board's own answer path, asked for its code as JSON), the refresh (this page again, read against the question
# first drawn; a frame first drawn answered that has drawn none sends no time and so reads as a first load does), and what two frames of one item share (BroadcastChannel on the board's origin:
# the pick, the note, a send under way and how it ended; only a person's own press or typing shares, never a field's `change`, which a box left for the other frame fires with what it held before
# that press). A frame that was signed out from its first drawing loads itself again once signed in,
# so its language and its script's words are the member's; one whose session ran out keeps its pick and note. Nothing it posts to the parent or reads from it holds a word of the item, the answer or the token.
_SCRIPT = "<script>" + asset("answer-frame.js").removesuffix("\n") + "</script>"
