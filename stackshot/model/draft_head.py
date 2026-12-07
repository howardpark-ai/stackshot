"""draft_head.py — the header facts of a drafted message: from, to, cc, subject and attachments (a pure module, no config and no store).

An item whose draft is an email can carry `metadata.draft_head`: the facts the owner reads before he pastes or sends the text, in a field of their own. The item page, the home row and the brief draw them
above the draft's box (ui/render_state.py `draft_head_html`), never inside it, so the box and its Copy hold the body alone. An absent key means none; an item without it is drawn as it always was.

Keys, all optional but one at least: `from`, `to`, `cc`, `subject` (one line each, at most LINE_MAX characters), `attachments` (1 to ATT_MAX file names, one line each of at most ATT_LINE_MAX characters)
and `in_gmail_draft` (true: the text is already in the Gmail draft that `links` names, so the box would only repeat it and is not drawn; the head still is). `in_gmail_draft` is refused when `links` holds no
Gmail address, so the only copy of a text is never hidden. The head belongs to the draft: it is drawn only while the draft is offered, and a clear of the draft clears it.
`draft_head={}` (or "none", "clear", "-") clears the field on an update.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit

KEY = "draft_head"
LINE_MAX = 200
ATT_MAX = 10
ATT_LINE_MAX = 120
NONE = ("none", "clear", "-")
LINES = ("from", "to", "cc", "subject")        # the order the head is drawn in; attachments follow
GMAIL_HOST = "mail.google.com"

FORM = (f'draft_head={{"from": "me@example.com", "to": "you@example.com", "cc": "...", "subject": "...", "attachments": ["report.pdf"], "in_gmail_draft": false}}, at least one key, '
        f'each of from, to, cc and subject one line of at most {LINE_MAX} characters, 1 to {ATT_MAX} attachments of at most {ATT_LINE_MAX} characters')


def is_clear(v: Any) -> bool:
    """Is the value a clear: an empty mapping, an empty string, or one of none, clear, -?"""
    return (isinstance(v, str) and (not v.strip() or v.strip().lower() in NONE)) or (isinstance(v, dict) and not v)


def _one_line(name: str, v: Any, cap: int) -> str:
    """Why one value is refused ("" when it passes)."""
    if not isinstance(v, str) or not v.strip():
        return f"draft_head {name} is a non-empty line of text"
    if "\n" in v or "\r" in v:
        return f"draft_head {name} is one line, without a line break"
    if len(v.strip()) > cap:
        return f"draft_head {name} is at most {cap} characters (got {len(v.strip())})"
    return ""


def parse(v: Any) -> tuple[dict[str, Any] | None, list[str]]:
    """draft_head as given → (the mapping to store, {} to clear, None when not passed; the faults, each naming the field `draft_head` and the fix). A JSON string of the mapping is read as the mapping."""
    if v is None:
        return None, []
    if is_clear(v):
        return {}, []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None, [f"Refused: draft_head must be a mapping of the message's header facts: {FORM}"]
    if not isinstance(v, dict):
        return None, [f"Refused: draft_head must be a mapping of the message's header facts: {FORM}"]
    known = (*LINES, "attachments", "in_gmail_draft")
    faults = [f"Refused: draft_head has no key {k!r}. {FORM}" for k in v if k not in known]
    out: dict[str, Any] = {}
    for k in LINES:
        if k in v and v[k] is not None:
            why = _one_line(k, v[k], LINE_MAX)
            if why:
                faults.append(f"Refused: {why}. {FORM}")
            else:
                out[k] = v[k].strip()
    att = v.get("attachments")
    if att is not None:
        if isinstance(att, str):
            att = [att]
        if not isinstance(att, list) or not att or len(att) > ATT_MAX:
            faults.append(f"Refused: draft_head attachments takes 1 to {ATT_MAX} file names. {FORM}")
        else:
            bad = [w for w in (_one_line("attachment", a, ATT_LINE_MAX) for a in att) if w]
            if bad:
                faults.append(f"Refused: {bad[0]}. {FORM}")
            else:
                out["attachments"] = [a.strip() for a in att]
    flag = v.get("in_gmail_draft")
    if flag is not None:
        if not isinstance(flag, bool):
            faults.append(f"Refused: draft_head in_gmail_draft is true or false. {FORM}")
        elif flag:
            out["in_gmail_draft"] = True
    if faults:
        return None, faults
    if not any(k in out for k in (*LINES, "attachments")):
        return None, [f"Refused: draft_head names no header fact (from, to, cc, subject or attachments). {FORM}"]
    return out, []


def of(meta: dict[str, Any] | None) -> dict[str, Any]:
    """The head an item's metadata holds, as stored and as valid (a damaged value is left out, so a page never draws half a head); {} for none."""
    raw = (meta or {}).get(KEY)
    if not isinstance(raw, dict):
        return {}
    got, faults = parse(raw)
    return got if got and not faults else {}


def is_gmail(url: Any) -> bool:
    """Is the url a Gmail address (https on mail.google.com)?"""
    try:
        p = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    return p.scheme == "https" and (p.hostname or "").lower() == GMAIL_HOST


def gmail_linked(links: list[dict[str, str]] | None) -> bool:
    """Does the list of reference links (ref_links.of) hold a Gmail address?"""
    return any(is_gmail(x.get("url")) for x in links or [])


def box_hidden(meta: dict[str, Any] | None, links: list[dict[str, str]]) -> bool:
    """Is the draft's box left out because the Gmail draft the links name already holds the text? Only when the head says so and a Gmail link is there to open."""
    return bool(of(meta).get("in_gmail_draft")) and gmail_linked(links)
