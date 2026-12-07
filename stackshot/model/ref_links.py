"""ref_links.py — the reference links of a decision: the Gmail draft, canvas, page or mockup the owner opens before he decides (a pure module, no config and no store).

An item can carry `metadata.links`: 1 to MAX_LINKS pairs {label, url}. The item page, the home row and the brief draw them as chips beside the ask line (ui/render_state.py `ref_links`), in one place and one
style. They never go inside the draft, which holds only the text to paste. An absent key means none; an item without it is drawn as it always was.

A label is 1 to LABEL_MAX characters on one line; a url is https, has no whitespace and is at most URL_MAX characters. A second link with the same url is dropped (the first stands).
`links=[]` (or "none", "clear", "-") clears the field on an update.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

MAX_LINKS = 5
LABEL_MAX = 40
URL_MAX = 500
NONE = ("none", "clear", "-")

FORM = f'links=[{{"label": "Gmail draft", "url": "https://mail.google.com/..."}}], 1 to {MAX_LINKS} pairs, a label of at most {LABEL_MAX} characters on one line and an https url of at most {URL_MAX} characters'


GMAIL_FORMS = ("https://mail.google.com/mail/?authuser=<email address>#drafts/<message id> opens a draft and "
               "https://mail.google.com/mail/?authuser=<email address>#all/<thread id> opens a thread")


def _gmail_fault(u: str) -> str:
    """Why a mail.google.com address is refused ("" when it is not one of the two forms Gmail answers with a 404): the API draft id (`compose=r-...`, in the query or the fragment) and the
    email address as the account in the path (`/mail/u/<email address>/`). A numeric account index (`/mail/u/0/`) and `?authuser=<email address>` work and pass."""
    try:
        p = urlsplit(u)
    except ValueError:
        return ""
    if (p.hostname or "").lower().rstrip(".") != "mail.google.com":
        return ""
    pairs = parse_qsl(p.query, keep_blank_values=True) + parse_qsl(p.fragment.split("?", 1)[-1], keep_blank_values=True)
    if any(k == "compose" and v.startswith("r-") for k, v in pairs):
        return f"the Gmail address holds compose=r-, which is the API draft id and Gmail answers it with a 404 (use {GMAIL_FORMS})"
    seg = p.path.split("/")
    if len(seg) > 3 and seg[1] == "mail" and seg[2] == "u" and "@" in unquote(seg[3]):
        return f"a Gmail address with the email address in the path (/mail/u/<email address>/) answers with a 404 (use {GMAIL_FORMS})"
    return ""


def is_clear(v: Any) -> bool:
    """Is the value a clear: an empty list, an empty string, or one of none, clear, -?"""
    return (isinstance(v, str) and (not v.strip() or v.strip().lower() in NONE)) or (isinstance(v, list) and not v)


def _fault(i: int, entry: Any) -> str:
    """Why one pair is refused ("" when it passes), by what the writer sent."""
    if not isinstance(entry, dict):
        return f"link {i} is not an object with a label and a url"
    label, url = entry.get("label"), entry.get("url")
    if not isinstance(label, str) or not label.strip():
        return f"link {i} has no label"
    if "\n" in label or "\r" in label:
        return f"link {i}: the label is one line, without a line break"
    if len(label.strip()) > LABEL_MAX:
        return f"link {i}: the label is at most {LABEL_MAX} characters (got {len(label.strip())})"
    if not isinstance(url, str) or not url.strip():
        return f"link {i} ({label.strip()}) has no url"
    u = url.strip()
    if any(c.isspace() for c in u):
        return f"link {i} ({label.strip()}): the url has whitespace in it"
    if not u.lower().startswith("https://") or len(u) <= len("https://"):
        return f"link {i} ({label.strip()}): the url must start with https://"
    if len(u) > URL_MAX:
        return f"link {i} ({label.strip()}): the url is at most {URL_MAX} characters (got {len(u)})"
    why = _gmail_fault(u)
    return f"link {i} ({label.strip()}): {why}" if why else ""


def parse(v: Any) -> tuple[list[dict[str, str]] | None, list[str]]:
    """links as given → (the list to store, [] to clear, None when not passed; the faults, each naming the field `links` and the fix). A JSON string of the list is read as the list (a client that sends every argument as a string).
    A second pair with a url already seen is dropped."""
    if v is None:
        return None, []
    if is_clear(v):
        return [], []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None, [f"Refused: links must be a list of pairs: {FORM}"]
    if not isinstance(v, list):
        return None, [f"Refused: links must be a list of pairs: {FORM}"]
    if len(v) > MAX_LINKS:
        return None, [f"Refused: links takes 1 to {MAX_LINKS} pairs, got {len(v)}: keep the ones the decision needs, and link the rest from a page. {FORM}"]
    faults = [f"Refused: {why}. {FORM}" for why in (_fault(i, e) for i, e in enumerate(v, 1)) if why]
    if faults:
        return None, faults
    out: list[dict[str, str]] = []
    for e in v:
        url = e["url"].strip()
        if url not in (x["url"] for x in out):
            out.append({"label": e["label"].strip(), "url": url})
    return out, []


def of(meta: dict[str, Any] | None) -> list[dict[str, str]]:
    """The links an item's metadata holds, as stored, each one with a label and an https url (a damaged entry is left out, so a page never draws a link that is not one); [] for none."""
    raw = (meta or {}).get("links")
    if not isinstance(raw, list):
        return []
    return [{"label": e["label"].strip(), "url": e["url"].strip()} for e in raw if isinstance(e, dict) and not _fault(0, e)]
