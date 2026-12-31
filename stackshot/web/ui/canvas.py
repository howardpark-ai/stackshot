"""canvas.py (web/ui): the shell a canvas is read in (docs/canvas.md): one bar (the way back to the board, the canvas's number and title, its item, its versions), a second bar that offers a newer revision
of the current page, and the page in a sandboxed frame.

The shell is the board's own page. Its one script is fixed text its policy (web/canvas_guard.py) allows by hash (web/canvas_bar.py): it gives the shell the board's theme and, on the current page's shell, shows the
newer-revision bar. The versions are a <details> list of links, so switching version loads a new shell and the frame never has to ask for anything itself. Nothing of the canvas is written into the shell but its title, escaped; the page is only ever the frame's address, so the bar is never part of what is stored and a
later reader of the bare page (…/raw) gets none of it. The frame's `sandbox` is `allow-scripts` and nothing else: no same origin, no forms, no popups, no moving the window.
The frame of a page a VM-held key wrote allows nothing, scripts included, and the board writes the agent's name beside it (service/canvas.py `vm_written`).
"""
from __future__ import annotations

import html
from typing import Any

from stackshot.web import page_title as _pt
from stackshot.model import canvas_field as _cfield
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import canvas as _canvas
from stackshot.service import decision_block as _decision
from stackshot.service import translate as _translate
from stackshot.web import canvas_bar as _bar
from stackshot.web import i18n as _i18n
from stackshot.web.ui import item_words as _iw
from stackshot.web.ui import asset, under
from stackshot.model.answer_code import AnswerKind

_CSS = asset("canvas.css")
_CLOCK = ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/></svg>')


def _esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def address(number: int, version: str | None = None) -> str:
    """The path of a canvas, or of one of its versions."""
    return under(f"{_canvas.PATH}/{number}" + (f"/versions/{version}" if version else ""))


def link(number: int, version: str | None = None) -> str:
    """Where a canvas is opened from a page of the board: its view in the `/` shell (`/?board=<board>&canvas=<n>`, `&v=<id>`) on a server that offers the shell, else its own page `address`."""
    from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
    return _mbl.canvas_at(number, version) if _mbl.enabled() else address(number, version)


def shell(rec: dict[str, Any], version: str | None, in_shell: bool = False) -> str:
    """The shell of canvas `rec`, on its current page or on `version`, in the request's language. `in_shell` (the canvas drawn at `/?board=<board>&canvas=<n>`, routes/my_boards.py `canvas_view`) is the same bar and the
    same frame, with the bar's own links the `/` shell's addresses; the frame's address and the revision address stay the board's own, the canvas's raw path. The frame asks for the page as written while
    the canvas's item is switched to its original (ui/item_words.py), as the item's own page does."""
    t, lang = _i18n.t, _i18n.current()
    number = rec["number"]
    name = t("canvas.name", n=number)
    original = "" if not rec["item"] or _iw.translated(rec["item"]) or lang not in _translate.LANGS else "?lang=en" if lang == _translate.LANG else "?lang=original"
    title = name + (f" · {rec['title']}" if rec["title"] else "")
    if in_shell:
        from stackshot.web.routes import my_boards_links as _mbl      # at the call, as `link` does
        where, home, item = _mbl.canvas_at, _mbl.own_home(), _mbl.item_at(_gh.href_id(rec["item"])) if rec["item"] else ""
    else:
        where, home, item = address, under("/"), under(_gh.item_path(rec["item"])) if rec["item"] else ""
    bar = [f'<a href="{_esc(home)}">&#8249; {_esc(t("canvas.board"))}</a><span class="cv-name">{_esc(title)}</span>']
    if rec["item"]:
        bar.append(f'<a href="{_esc(item)}">{_esc(_gh.shown(rec["item"]))}</a>')
    if _canvas.vm_written(rec):
        bar.append(f'<span class="cv-by">{_esc(_by(rec))}</span>')
    if version:
        bar.append(f'<a href="{_esc(where(number))}">{_esc(t("canvas.current"))}</a>')
    rows = []
    for v in sorted(rec["versions"], key=lambda x: x["id"], reverse=True):
        when = _i18n.fmt_date(_canvas.version_time(v["id"]).astimezone(_cfg.tz()))
        here = ' aria-current="page"' if v["id"] == version else ""
        rows.append(f'<li><a href="{_esc(where(number, v["id"]))}"{here}>{_esc(t("canvas.until", when=when))}</a></li>')
    if rows:
        label = _esc(t("canvas.versions"))
        bar.append(f'<details><summary aria-label="{label}" title="{label}">{_CLOCK}</summary><ul>{"".join(rows)}</ul></details>')
    fresh = "" if version or not rec.get("current") else (f'<div class="cv-new" id="cv-new" role="status" hidden data-rev="{_esc(rec["current"]["sha256"])}" data-url="{_esc(address(number) + "/revision")}">'
                                f'<span>{_esc(t("canvas.newer"))}</span><button type="button">{_esc(t("canvas.reload"))}</button></div>')
    return (f'<!doctype html><html lang="{_esc(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">'
            f'{_pt.head(title, _pt.board_name())}<style>{_CSS}</style></head><body><header>{"".join(bar)}</header>{fresh}'
            f'<iframe sandbox="{_sandbox(rec)}" src="{_esc(address(number, version) + "/raw" + original)}" data-items="{_esc(under(_gh.item_page("")))}" data-canvases="{_esc(under(_canvas.PATH + "/"))}" title="{_esc(name)}"></iframe><script>{_bar.SCRIPT}</script></body></html>')


FIT_JS = asset("canvas-fit.js")      # the script that sizes a canvas frame to its page, tells it the theme and takes a decision block's pick, shared by the board's panel (brief_assets.py) and the item page
LINKS_JS = _bar.LINK_FN + "window.addEventListener('message',function(e){canvasLink(e,ssToItem)});"      # a link clicked in a canvas frame is opened here, never in the frame (canvas_bar.py LINK_FN); the page defines ssToItem(key, prefix)
ITEM_FIT = "<script>(function(){" + FIT_JS + LINKS_JS + "function ssToItem(k,p){location.href=p+k}function t(){fitIn(document)}t();if(window.MutationObserver)new MutationObserver(t).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']})})()</script>"


def _sandbox(rec: dict[str, Any]) -> str:
    """The frame's sandbox of canvas `rec`: scripts only, and nothing at all for a page a VM-held key wrote (service/canvas.py `vm_written`)."""
    return "" if _canvas.vm_written(rec) else "allow-scripts"


def _by(rec: dict[str, Any]) -> str:
    """The name of the agent whose VM-held key made the canvas, drawn by the board beside the page, where the page itself cannot write it."""
    who = rec.get("creator")
    return str(who.get("agent") or "") if isinstance(who, dict) else ""


def _read(gid: str) -> tuple[dict[str, Any], str]:
    """(the item's metadata, the text the item itself writes: its ask, brief, description and next); empty when it cannot be read. The canvases the text links are drawn, the first link leading (service/canvas.py for_item)."""
    try:
        from stackshot.service.store import _load
        it = _load(gid)
        meta = it.get("metadata") or {}
        return meta, "\n".join(str(x) for x in (meta.get("ask"), meta.get("brief"), it.get("description"), meta.get("next")) if x)
    except Exception:      # noqa: BLE001  (an item that cannot be read: the newest canvas leads)
        return {}, ""


def item_block(gid: str, fit: bool = False) -> tuple[str, str]:
    """(the canvases of the item `gid` drawn for the brief and the item page, the earlier question's canvas in a fold of its own under its own label; each "" when there is none). The earlier question's canvas (model/canvas_field.py PAST) is set apart, and never decides, only while a newer decision is asked; with none it is drawn as any canvas of the item. Every canvas that names the item is drawn, whatever the item's state (service/canvas.py for_item):
    the one its ask links (else the newest) in a frame of its own raw address, in the same sandboxed frame the shell uses (`_sandbox`), with a link under it to its page (its versions, the way back); the
    older ones in one fold under it, each the same way (the frames in the fold load only when it is opened). The frame's address carries the page's hash, so a revised canvas is a different block. `fit` (the board's panel) adds `&fit=1` to each address, so the page reports its height and the panel sizes the frame to it (service/canvas_page.py)."""
    meta, text = _read(gid)
    old = _cfield.superseded(meta)
    try:
        every = _canvas.for_item(gid, _canvas.field_lead(meta, text), linked=True)
    except Exception:      # noqa: BLE001  (a store that cannot be read: the item is drawn without a canvas)
        every = []
    if not every:
        return "", ""
    recs = [r for r in every if r["number"] != old]
    _t = _i18n.t
    original = "" if _iw.translated(gid) or _i18n.current() not in _translate.LANGS else "&lang=en" if _i18n.current() == _translate.LANG else "&lang=original"      # the item's switch to its original covers its canvases

    def one(rec: dict[str, Any], older: bool) -> str:
        n = rec["number"]
        src = f'{address(n)}/raw?v={rec["current"]["sha256"][:12]}' + ("&fit=1" if fit else "") + ("&decide=1" if fit and not older else "") + original      # only the newest canvas may decide: an older one is read
        title = _t("brief.canvas") + (f" {n}" if older else "")
        by = f'<span class="bcanvas-by">{_esc(_by(rec))}</span>' if _canvas.vm_written(rec) else ""
        return (f'<section class="bcanvas"><iframe sandbox="{_sandbox(rec)}" src="{_esc(src)}" data-items="{_esc(under(_gh.item_page("")))}" data-canvases="{_esc(under(_canvas.PATH + "/"))}" title="{_esc(title)}" loading="{"lazy" if older else "eager"}"></iframe>'
                f'<a class="bcanvas-open" href="{_esc(link(n))}">{_esc(_t("brief.canvas_open"))}</a>{by}</section>')
    before = ""
    if len(recs) < len(every):
        rec = next(r for r in every if r["number"] == old)
        before = (f'<details class="bcanvas-older bcanvas-past"><summary>{_esc(_t("item.canvas_past_untitled", n=old))}</summary>' + one(rec, True) + "</details>")
    if not recs:
        return "", before
    out = one(recs[0], False)
    if len(recs) > 1:
        head = _t("brief.canvas_older_one") if len(recs) == 2 else _t("brief.canvas_older", n=len(recs) - 1)
        out += f'<details class="bcanvas-older"><summary>{_esc(head)}</summary>' + "".join(one(r, True) for r in recs[1:]) + "</details>"
    return out, before


def _newest_page(gid: str) -> str | None:
    """The current page's text of the newest canvas that names the item `gid`; None when there is none or it cannot be read."""
    meta, text = _read(gid)
    try:
        recs = _canvas.standing_for_item(gid, meta, text, linked=True)
        raw = _canvas.page(int(recs[0]["number"]), recs[0]["current"]) if recs and not _canvas.vm_written(recs[0]) else None      # a page that runs no script takes no pick: the item's own form stays
    except Exception:      # noqa: BLE001  (a store that cannot be read: the item has no canvas to carry its decision)
        return None
    return None if raw is None else raw.decode("utf-8", "replace")


def asks_decision(gid: str) -> bool:
    """True when the newest canvas of the item `gid` holds a decision block for it, whatever the item asks now."""
    text = _newest_page(gid)
    return text is not None and _decision.live(text, _gh.href_id(gid)) is not None


def carries(gid: str, labels: list[str]) -> bool:
    """True when the newest canvas of the item `gid` carries its decision: its current page holds a decision block for this item whose options are exactly the item's option `labels` (compared as
    words, service/decision_block.py flat). Then the canvas is the one place the question and the options are read, and the item's panel and page do not draw them again; with any option the block lacks,
    or one the item does not store, the item's own box stays, so a reader is never left without a way to pick."""
    if not labels:
        return False
    text = _newest_page(gid)
    block = None if text is None else _decision.live(text, _gh.href_id(gid))
    return block is not None and {_decision.flat(x) for x in block["options"]} == {_decision.flat(x) for x in labels}


def _answered(item: dict[str, Any]) -> str:
    """The label of the item's newest recorded decision, "" when it has none."""
    for a in reversed((item.get("metadata") or {}).get("answers") or []):
        if isinstance(a, dict) and a.get("kind") == AnswerKind.DECISION and a.get("choice"):
            return _decision.chosen_label(str(a["choice"]))
    return ""


def decision_for(rec: dict[str, Any], text: str) -> dict[str, Any] | None:
    """What the raw page of canvas `rec` (its current page, drawn in the board's panel or item page) is given for its decision block: the config of service/decision_block.py injection, or None when the
    page has no live block for the canvas's own item. An item still asking for a decision is open; any other is read-only, with the option recorded marked."""
    gid = rec.get("item")
    block = _decision.live(text, _gh.href_id(gid)) if gid and not _canvas.vm_written(rec) else None
    if block is None:
        return None
    try:
        from stackshot.service.store import _load
        item = _load(gid)
    except Exception:      # noqa: BLE001  (an item that cannot be read: the block is drawn read-only)
        item = {}
    if _cfield.superseded(item.get("metadata")) == rec.get("number") is not None:
        return None      # an earlier question's canvas while a new one is asked: a pick here would answer the new question
    needs = (item.get("metadata") or {}).get("needs")
    needs = needs if isinstance(needs, list) else [needs]
    is_open = item.get("status") not in (None, "completed") and "decision" in [str(x).strip().lower() for x in needs]
    t = _i18n.t
    words = {"closed": t("canvas.decide.closed")}
    from stackshot.model.ask_shape import options_of
    from stackshot.web.ui.state_shared import yesno_options
    stored = [o["label"] for o in (options_of(item) or yesno_options(item))]      # the labels the item's own form posts (carries compares the page with the same ones)
    answered = "" if is_open else _decision.flat(_answered(item))
    chosen = next((i for i, x in enumerate(block["options"]) if answered and _decision.flat(x) == answered), -1)
    return {"words": words, "items": {_gh.href_id(gid): {"open": is_open, "chosen": chosen, "labels": _decision.stored_labels(block, stored)}}}
