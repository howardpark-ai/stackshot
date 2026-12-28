"""draft_links.py — the link lines a draft's copy box may not hold (a pure module, no config and no store).

A draft is the text to paste; the links opened before he decides go in `links` (ref_links.py), drawn as chips beside the ask. A save whose CHANGED draft holds a link line is refused
(service/gates.py `draft_link_faults`), naming `links`. A link line is a line that is, whole, a URL ("https://…"), a markdown link ("[label](https://…)") or a short label and a URL ("Gmail draft: https://…");
a bullet or an angle bracket around it does not hide it. A URL inside a sentence ("The plan is at https://… and ready.") is prose and passes.

THE SIGNATURE. An email's signature block often ends in a bare website line. So a link line in the last TAIL non-blank lines of the text is the signature's, and passes, unless the same URL is in the
item's `links` or is a Gmail address (a reference link, never paste text: the Gmail-draft line left at the end of the box is the mistake this rule was made for). Any link line above the tail is refused.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

TAIL = 6                                                 # the last this many non-blank lines are a signature's
LABEL_MAX = 40                                           # a label before the URL: short, one line, no colon of its own
_URL = r"<?(https?://[^\s<>]+)>?"
_BARE = re.compile(rf"^{_URL}$", re.I)
_LABELED = re.compile(rf"^[^\s:][^:\n]{{0,{LABEL_MAX - 1}}}:\s*{_URL}$", re.I)
_MD = re.compile(r"^\[[^\]\n]+\]\((https?://[^)\s]+)\)$", re.I)
_BULLET = re.compile(r"^(?:(?:[-•>]+|\*+(?=\s)|\d{1,3}[.)])\s*)+")           # a bullet, a quote mark or a list number before the URL
_WRAP = re.compile(r"^(\*\*|__)(.+)\1$")                               # a bold wrap around the whole line

FORM = 'links=[{"label": "Gmail draft", "url": "https://mail.google.com/..."}]'


def _norm(url: str) -> str:
    """A comparison key for a URL (never written back): scheme, `www.`, query, fragment, case and trailing punctuation do not tell two URLs apart."""
    u = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url.strip().lower())
    u = re.split(r"[?#]", u, maxsplit=1)[0]
    u = re.sub(r"^www\.", "", u)
    return u.rstrip("/.,;")


def is_gmail_address(url: str) -> bool:
    """A Gmail address as the draft check sees it: http or https, a trailing dot after the host, and the www.google.com/mail form too (draft_head.is_gmail stays https-only)."""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return False
    host = (p.hostname or "").lower().rstrip(".")
    if p.scheme.lower() not in ("http", "https"):
        return False
    return host == "mail.google.com" or (host == "www.google.com" and (p.path == "/mail" or p.path.startswith("/mail/")))


def link_url(line: str) -> str:
    """The URL a line is made of, whole ("" when the line is prose, or holds no link)."""
    s = line.strip()
    for _ in range(2):                                   # a wrap, then a marker, then a wrap again ("- **https://…**")
        w = _WRAP.match(s)
        s = w.group(2).strip() if w else _BULLET.sub("", s).strip()
    for rx in (_BARE, _MD, _LABELED):
        m = rx.match(s)
        if m:
            return m.group(1).rstrip(">")
    return ""


def link_lines(text: str, links: list[dict[str, str]] | None = None) -> list[str]:
    """The link lines of a draft that are refused: those above the signature's tail, and in the tail those whose URL is in `links` or is a Gmail address."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    known = {_norm(str(x.get("url") or "")) for x in links or []}
    out = []
    for i, ln in enumerate(lines):
        url = link_url(ln)
        if not url:
            continue
        in_tail = i >= len(lines) - TAIL
        if not in_tail or _norm(url) in known or is_gmail_address(url):
            out.append(ln)
    return out


def faults(text: str, links: list[dict[str, str]] | None = None) -> list[str]:
    """The refusal of a changed draft ([] when it passes): what is wrong, why, and what to write instead."""
    bad = link_lines(text, links)
    if not bad:
        return []
    shown = "; ".join(f"\"{ln[:80]}\"" for ln in bad[:3]) + (f" (and {len(bad) - 3} more)" if len(bad) > 3 else "")
    return [f"Refused: the draft holds a link line ({shown}). The draft is the text to paste, so a link on a line of its own does not belong in it: put it in the `links` field "
            f"({FORM}), which the card draws as a clickable chip beside the ask, and leave the draft's text without it. A URL inside a sentence is fine, and so is a website line in the "
            f"signature at the end of the text (the last {TAIL} lines), unless the same URL is in links or is a Gmail address."]
