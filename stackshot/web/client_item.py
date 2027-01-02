"""client_item.py: `GET /client/items/{key}`, one item for a signed-in client caller (a chat strip that shows what an item asks and says), read only.

`payload(key, locale)` -> (status, JSON body): 200 `{key, title, state, mover, needs, ask, ask_ref, step, brief, description, options, work, answers, timeline, canvases, updated}`, 404 for a key that names no item (a key that is no id too, as the watch route
answers it). `locale` (the `locale` query of the route) is `ko` to get `title`, `ask`, `step`, `brief`, `description`, the options' `label` and `line`, the `text` of each `work`, `answers` and `timeline` row and the canvases' `title` in the Korean the translator stores (service/client_words.py, service/translate.py), each as written where none is stored yet; `en` is the same fields in the English stored for text written in Korean; absent, the text as stored.

  key          the id as a person reads it (`<board name>#N`)
  title        the subject, without its filing prefix (what `your-move` calls `subject`)
  state        `closed` for a finished item, else the home page's list the item is in: `your-move`, `agents` or `waiting` (the `list` of `items?key=`)
  mover        who moves it now as a person reads it (the owner's name, a session's name), "" for a closed item
  needs        the item's needs as `get` shows them (`decision`, `external`, a session by its name), [] for none
  ask          the open ask line (`your-move`'s `ask`): "" unless the item waits on a decision
  ask_ref      the reference of the question the item asks now (model/ask_ref.py, the one the page's answer form carries): a string that changes when the ask, the options, the draft or a link beside them change; `POST /client/answer` takes it back unchanged as `ref`
  step         the owner's step as stored, one line, "" for a closed item or one with no step
  brief, description   the texts as stored, markdown links and ids left in them, never rendered
  options      [{label, line}] the options the item asks to pick from, `label` as a screen shows it (a letter the label repeats is dropped) and `line` its one line of words, [] for none
  work, answers, timeline   the rows the item stores under those names, oldest first, each with its plain fields (`text`, who and when) and no nested one: `work` the lines of work in progress, `answers` what was answered on the item and by whom, `timeline` the sentences of what happened
  canvases     [{number, title, url}], every canvas shown with the item, lowest number first; `url` is the canvas page under the board's address (the path alone when the instance has none)
  updated      the item's last write in epoch seconds (the file's time for an old item that stores none)

Who may read: whoever the other `/client` reads let in, and a pass of an approved key besides (web/routes/client_api.py `client_item`). The board shows an item page to anyone signed in and keeps no
rule that hides one item from another reader, so there is no per-item refusal here; `your-move` lists only the owner's open items because that is its question, not because of who asks."""
from __future__ import annotations

import os
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import instance as _inst
from stackshot.github import ghsync as _gh
from stackshot.model import ask_rows as _ask_rows
from stackshot.model import brief_text as _brief_text
from stackshot.model import option_labels as _ol
from stackshot.model import states as _states
from stackshot.model.ids import _norm_id
from stackshot.model.needs import _needs_of
from stackshot.service import canvas as _canvas
from stackshot.service import client_reads as _cr
from stackshot.service import client_words as _words
from stackshot.service import request_item as _request_item
from stackshot.service import translate as _translate
from stackshot.service.store import _load, _path
from stackshot.web import answers as _web_answers
from stackshot.web import render as _rmod
from stackshot.web.page_debts import _shown_needs
from stackshot.model.item import is_completed, meta_of


def _updated(item: dict[str, Any], gid: str) -> float:
    try:
        v = float(item.get("updated") or 0)
    except (TypeError, ValueError):
        v = 0.0
    if v:
        return v
    try:
        return os.stat(_path(gid)).st_mtime
    except OSError:
        return 0.0


def _canvases(gid: str, w: _words.Words) -> list[dict[str, Any]]:
    # the board's address with its name, so the path joins it bare: ui.under() would add the name a second time.
    base = _gh.board_base(_inst.BOARD_URL)
    return [{"number": r["number"], "title": _translate.canvas_title(r["number"], r["title"], w.locale) if w.on else r["title"], "url": f"{base}{_canvas.PATH}/{r['number']}"} for r in _canvas.all_for_item(gid)]


def _rows(w: _words.Words, gid: str, rows: Any) -> list[dict[str, Any]]:
    """The stored rows with their scalar fields only, `text` in the locale asked."""
    return [{k: (w(gid, v) if k == "text" else v) for k, v in r.items() if v is None or isinstance(v, (str, int, float, bool))} for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _options(w: _words.Words, gid: str, rows: Any) -> list[dict[str, Any]]:
    opts = [o for o in rows if isinstance(o, dict)] if isinstance(rows, list) else []
    shown = _ol.strip_letters([str(o.get("label") or "") for o in opts])
    return [{"label": w(gid, label), "line": w(gid, str(o.get("line") or ""))} for o, label in zip(opts, shown)]


def payload(key: str, locale: str = "", viewer: str = "") -> tuple[int, dict[str, Any]]:
    """With a `viewer` (a member's name) an item that is another member's alone is answered as one that is not there (request_item.shown_to)."""
    k = str(key or "").strip()
    try:
        gid = _norm_id("board#" + k if k.isdigit() else k)
        item = _load(gid)
        if viewer and not _request_item.shown_to(item, viewer):
            raise ToolError("another member's")
    except ToolError:
        return 404, {"error": f"no item {k[:80]!r}: an id as shown, <board name>#<n>, or its store id"}
    item = dict(item, gid=gid)
    m = meta_of(item)
    closed = is_completed(item)
    w = _words.Words(locale)
    return 200, {
        "key": _gh.shown(gid), "title": w.title(gid, item.get("subject")),
        "state": "closed" if closed else _cr._item_list(item),
        "mover": "" if closed else _cr._item_mover_label(item, _anc.names()),
        "needs": [] if closed else _shown_needs(_needs_of(m)),
        "ask": w(gid, _rmod.open_ask(item)), "ask_ref": _web_answers._question_ref(item),
        "ask_rows": [] if closed else [{k: w(gid, v) for k, v in r.items()} for r in _ask_rows.of(m)],
        "step": "" if closed else _states.clean(w(gid, m.get("step"))),
        "brief": w(gid, _brief_text.kept(item)), "description": w(gid, str(item.get("description") or "")),
        "options": [] if closed else _options(w, gid, m.get("options")),
        "work": _rows(w, gid, m.get("work")), "answers": _rows(w, gid, m.get("answers")), "timeline": _rows(w, gid, m.get("timeline")),
        "canvases": _canvases(gid, w), "updated": _updated(item, gid),
    }

