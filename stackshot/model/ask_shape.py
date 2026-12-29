"""ask_shape.py: what an ask line, its options and a mockup link are, for the server's write gates (model/) and both renderers (web/).

The names: parse_ask and the ASK_ limits (the one-line ask), options_of and the OPTION limits (the stored choices), mockup_hit (the link that counts as a
mockup). They read an item and the instance config and write nothing. Stdlib plus model/, waits/ and core/: nothing of web/."""
from __future__ import annotations

import functools
import re

from stackshot.core import config as _cfg  # [client] mockup_hosts: the hosts whose /mockup/<n> page counts as a mockup
from stackshot.core import instance as _inst   # the board's address: its /canvas/<n> pages count as mockups
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.waits import watchers as _watchers   # a relay or "stop waiting?" question may mark no option recommended (options_of)
from stackshot.model.item import meta_of

# The ask line: what a needs=decision item asks of him, in one line of four
# labelled parts in this order, separated by " · " (space, U+00B7, space). The shape lives here, importable; the server validates
# through parse_ask. The By part is free text by design: the rulebook's date form ("Thu Mar 12th") or "no date".
ASK_MAX = 240
ASK_RE = re.compile(r"Decide: (?P<decide>\S.*?) · Recommend: (?P<recommend>\S.*?) · Stakes: (?P<stakes>\S.*?) · By: (?P<by>\S.*)")
ASK_FORM = "Decide: … · Recommend: … · Stakes: … · By: …"
_ASK_NONE = ("none", "clear", "-")      # the words that clear an ask
def parse_ask(text):
    """An ask line → {"decide", "recommend", "stakes", "by"}; None when it is misshaped (a part missing or out of order, a
    separator other than " · "), longer than ASK_MAX characters, or holds a line break. Surrounding spaces are not counted."""
    t = str(text or "")
    if any(c in t for c in "\r\n\v\f\x85\u2028\u2029"): return None   # one line: a break anywhere, even a trailing one, is refused
    t = t.strip()
    if not t or len(t) > ASK_MAX: return None
    m = ASK_RE.fullmatch(t)
    return {k: v.strip() for k, v in m.groupdict().items()} if m else None
# The options (the board shows them in a well-readable form for every item with choices):
# metadata.options on an item that asks him to
# pick, a list of OPTIONS_MIN to OPTIONS_MAX entries {label, line, recommended}, exactly one recommended (a relay or "stop waiting?" question the server writes itself marks none: only the owner knows whether the news came). The server validates
# (service/wait_gates.py `_gate_options`); the renderer draws what options_of returns, so a hand-edited list that broke the shape draws nothing.
OPTIONS_MIN, OPTIONS_MAX, OPTION_LABEL_MAX, OPTION_LINE_MAX = 2, 6, 40, 160
def _watcher_ask(r):
    """Is this item's question one the waits' watchers wrote (a relay or "stop waiting?" ask)? Those alone may carry no recommended option."""
    m = meta_of(r)
    return _watchers.asked_of(m) != ""
def options_of(r, raw=False):
    """An item's options → [{"label", "line", "recommended"}], [] when it has none or they are misshaped. The labels are as the card shows them: with three or more options whose labels all open
    with their own place's letter, that letter is dropped (option_labels.strip_letters; the badge draws it). `raw=True` gives the labels as stored. Nothing is written."""
    v = (meta_of(r)).get("options")
    if not isinstance(v, list) or not OPTIONS_MIN <= len(v) <= OPTIONS_MAX: return []
    out = []
    for o in v:
        if not isinstance(o, dict) or not str(o.get("label") or "").strip() or not str(o.get("line") or "").strip(): return []
        out.append({"label": str(o["label"]).strip(), "line": str(o["line"]).strip(), "recommended": o.get("recommended") is True})
    n = sum(o["recommended"] for o in out)
    if n != 1 and not (n == 0 and (_watcher_ask(r) or isinstance(meta_of(r).get("owner_ok"), dict))): return []      # nor does a held change's OK/Reject (service/owner_ok.py)
    if not raw:
        for o, label in zip(out, _ol.strip_letters([o["label"] for o in out])): o["label"] = label
    return out
# A design decision's mockup (a claude.ai artifact page, or a /mockup/<n> page of the fleet tool's web UI) is linked on the question itself: the home row and the item page's Ask block draw
# "Mockup ↗" beside the Decide part, so the owner opens the design from the ask he answers and not only from the item's background.
_HOST_RX = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*"   # dot-separated labels of letters, digits and inner hyphens: never ".", ".." or "-" alone
def mockup_hosts():
    """The hosts whose https://<host>/mockup/<n> page counts as a mockup, from the instance config only ([client] mockup_hosts, a list or one name; read at use, so a reload is live). A missing
    or misshaped key, an empty list and a list with no usable host give no host: then only a claude.ai artifact page is a mockup."""
    v = _cfg.get("client", "mockup_hosts")
    if isinstance(v, str): v = [v]
    if not isinstance(v, (list, tuple)): return ()
    return tuple(h.strip().lower() for h in v if isinstance(h, str) and re.fullmatch(_HOST_RX, h.strip()))
def board_canvas_base():
    """The board's own address without its scheme ([instance] board_url, a path prefix kept), lower case; "" when it is no https address. The board's https://<it>/canvas/<n> pages count as mockups."""
    u = _inst.BOARD_URL.strip().rstrip("/")
    return u[len("https://"):].lower() if u.lower().startswith("https://") and re.fullmatch(_HOST_RX + r"(?:/[\w.~-]+)*", u[len("https://"):]) else ""
@functools.lru_cache(maxsize=8)
def _mockup_rx(hosts, board=""):
    tail = r"[^\s<>()\[\]\"'`]+"
    alts = ["https://claude\\.ai/(?:code/)?artifact/" + tail]
    # the host ends at the slash (a lookalike such as <host>.evil.example never matches), the id is digits only and ends at a non-word character or a sentence dot; the scheme starts the token,
    # so a link that follows any other character (a word character or / . = ? & % - # @ : , ...) is quoted inside something else and is no mockup; only white space, a bracket, a quote or markdown emphasis may precede it
    pre = [re.escape(h) + "/mockup/" for h in hosts] + ([re.escape(board) + "/canvas/"] if board else [])   # a configured host's /mockup/<n>, and the board's own /canvas/<n>
    if pre: alts.append(r"(?<![^\s<>()\[\]\"'`*])https://(?P<sala>(?i:" + "|".join(pre) + r")[0-9]+(?![\w-]|\.\w)(?:[/\\?#]" + tail + ")?)")
    return re.compile("|".join(alts))
def _dot_segment(link):
    """True when the path of a link holds a . or .. segment, spelled plainly or percent-encoded, with a backslash read as a slash as a browser does: it would walk out of /mockup/<n> to another page of the host."""
    from urllib.parse import unquote
    path = re.split(r"[?#]", link, maxsplit=1)[0].split("//", 1)[-1]
    return any(seg in (".", "..") for seg in unquote(path).replace("\\", "/").split("/"))
def mockup_hit(text):
    """The first mockup link in `text` (a claude.ai artifact page, a configured host's /mockup/<n> page or the board's own /canvas/<n> page), its trailing sentence punctuation dropped; "" when it has none."""
    for m in _mockup_rx(mockup_hosts(), board_canvas_base()).finditer(str(text or "")):
        if m.groupdict().get("sala") is not None and _dot_segment(m.group(0)): continue   # the whole match: a trailing /.. is a dot segment, not sentence punctuation
        return m.group(0).rstrip(".,;:!?")
    return ""
