"""The text helpers the two renderers share: splitting and bulleting of step text, the escapes, the web-address rule and the parts of the markdown subset that write no words of their own.
web/render.py (board.md and the brief) and ui/render_text.py (the pages) both import these names back. A helper that words a link stays in each of them, since the pages word it in the reader's language."""
import re, html as H
from stackshot.core import keep_span as _keep   # unkeep: the `{keep}` markers of a span the author keeps as written are not drawn
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding


def split_outside(text, pattern):
    """Split on `pattern` matches that sit outside ( ) [ ] { } 「 」 — sessions write run-on prose; see next_steps/sentences."""
    text = str(text); out, cur, depth, i = [], "", 0, 0
    opens, closes = "([「{", ")]」}"; tick = False
    while i < len(text):
        c = text[i]
        if c == "`" and (tick or _CODE.match(text, i)): tick = not tick   # a `backticked` span (a command) is never split; a stray backtick opens none
        elif tick: pass
        elif c in opens: depth += 1
        elif c in closes and depth: depth -= 1
        if depth == 0 and not tick:
            m = re.match(pattern, text[i:])
            if m: out.append(cur); cur = ""; i += m.end(); continue
        cur += c; i += 1
    out.append(cur)
    return [x.strip(" ;") for x in out if x.strip(" ;")]
def next_steps(text):
    """→ [(level, text)]: each line is a step (further split on "; " / " → " / " -> " outside brackets);
a line starting with "- " / "• " is a sub-step of the previous step."""
    out = []
    for line in str(text).split("\n"):
        if not line.strip(): continue
        if re.match(r"^\s*[-•]\s+", line): out.append((1, re.sub(r"^\s*[-•]\s+", "", line).strip()))
        else: out += [(0, x) for x in split_outside(line, r";\s+|\s+(?:→|->)\s+")]
    return out
def sentences(text):
    """→ [(level, text)]: newlines split paragraphs; a paragraph starting with "- " / "• " is a sub-bullet
(level 1, kept whole) under the previous bullet; other paragraphs split into one sentence per bullet."""
    parts = []
    text = _keep.unkeep(str(text or ""))      # before the split: a span of two sentences would leave a marker in each bullet
    for para in split_outside(text, r"\n+"):
        if re.match(r"^\s*[-•]\s+", para): parts.append((1, re.sub(r"^\s*[-•]\s+", "", para).strip()))
        else: parts += [(0, x) for x in _sent(para)]
    return parts
def _sent(para):
    out, cur, depth = [], "", 0
    i = 0
    while i < len(para):
        c = para[i]; cur += c
        if c in "([「{": depth += 1
        elif c in ")]」}" and depth: depth -= 1
        if depth == 0 and c in ".!?。":
            m = re.match(r"\s+(?=[A-Z0-9\"'(\[]|[^\x00-\x7f\W])", para[i+1:])
            if m: out.append(cur); cur = ""; i += 1 + m.end(); continue
        i += 1
    out.append(cur)
    return [x.strip() for x in out if x.strip()]
def anchor_key(u):
    try:
        from stackshot.anchors import anchors as _anc
        return _anc.anchor_id(str(u))
    except Exception:
        return None
def dur(s):
    """A span of time, 9m / 1h / 2d — the page's one format; the page script's dur() says the same, keep them in step."""
    m_ = max(int(s), 0) // 60
    return f"{m_}m" if m_ < 60 else f"{m_ // 60}h" if m_ < 48 * 60 else f"{m_ // 1440}d"
def cli_behind(v, latest):
    """True when a machine's CLI version is older than the npm latest (numeric compare; unknown → False)."""
    try: return bool(latest) and tuple(int(x) for x in v.split(".")) < tuple(int(x) for x in str(latest).split("."))
    except Exception: return False
def esc(x): return H.escape(str(x), quote=True)
_CODE = re.compile(r"`([^`\n]+)`")
_LINK_OR_CODE = re.compile(r"\[([^\]]{1,300})\]\((https?://[^\s<>\)]{1,2000})\)|`([^`\n]+)`")   # left to right: a [label](url) whose label holds code stays one link
def _code(text): return "".join(f"<code>{esc(x)}</code>" if i % 2 else esc(x) for i, x in enumerate(_CODE.split(str(text))))
# ---- a bare address: a host with or without a path, written without https://, is a link too ----
# It counts only when the host's last label is one of BARE_TLDS: an explicit, small list of real top-level domains, so a file name
# (render.py, config.toml, a.b.c), a version (1.2.3), an IP address or a sha never reads as an address. Left out on purpose: every
# ending that is also a common file type (py, md, rs, pl, ts, zip, mov, cc). "sh", "so", "info" and "app" are in, because bun.sh/install,
# notion.so/page, example.info and example.app are real addresses, but only with a path after the host (BARE_TLD_NEEDS_PATH): a lone
# install.sh, libfoo.so, logger.info or Claude.app is a file or code. Code stays text in two more ways: a host whose first label is a
# common code receiver (CODE_RECEIVERS: self.io, os.me, logger.dev) is not an address, and a host followed by "(" is a call
# (logger.info("x")). A name in a file's ending that is also a TLD and has no path (logo.ai) is still taken for an address.
# The address is not preceded by an ASCII letter, digit, "_", "@", "/", "." or "-" (an e-mail address, the host of an https://
# address, a longer name) and not followed by "@", "(", an ASCII letter, digit, "_" or "-", or ".<word>" (a name with more labels,
# such as config.toml.example). Only ASCII counts in those look-arounds and in the address itself, so a non-ASCII particle or word
# glued to it (an address with a particle written right after or before it) does not hide an address or become part of it: the path stops at the first
# non-ASCII character. A path or query runs to white space, a quote, a bracket, a backtick or a non-ASCII character; a trailing
# . , ; : ! ? * is prose. Never inside an https:// address, a [label](target) of up to 300 label and 2000 target characters or a `code span`.
# The href is "https://" + the address as written.
BARE_TLDS = frozenset("com org net io ai dev app co kr gov edu me so sh info biz xyz cloud tech page site online uk de jp fr eu ca au".split())
BARE_TLD_NEEDS_PATH = frozenset({"so", "sh", "info", "app"})
CODE_RECEIVERS = frozenset("self cls this os sys logger logging".split())
_ADDR_RX = re.compile(
    r"(?P<skip>https?://[^\s<>\"\)]+|\[[^\]\n]{0,300}\]\([^)\s]{0,2000}\)|`[^`\n]+`)"
    r"|(?ai:(?<![A-Za-z0-9_@/.\-])(?P<host>(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?P<tld>" + "|".join(sorted(BARE_TLDS, key=len, reverse=True)) + r"))"
    r"(?![A-Za-z0-9_@(\-]|\.[A-Za-z0-9_])(?P<rest>(?::\d{1,5})?(?:[/?#][^\s<>\"'`()\[\]\x80-\U0010ffff]*)?))")
def _addresses(text):
    """[(start, end, bare)] of the web addresses in a plain-text run, in order: an https:// address (bare False, its trailing . , ; : ! ?
    left out, as the board always did) and a bare address (bare True; see above). A markdown link and a code span are skipped."""
    out = []
    for m in _ADDR_RX.finditer(text):
        s = m.group("skip")
        if s is not None:
            if s.startswith(("http://", "https://")):
                u = s
                while u and u[-1] in ".,;:!?": u = u[:-1]
                out.append((m.start(), m.start() + len(u), False))
            continue
        u = m.group(0)
        while u and u[-1] in ".,;:!?*": u = u[:-1]
        if m.group("tld").lower() in BARE_TLD_NEEDS_PATH and not u[len(m.group("host")):].startswith("/"): continue
        if m.group("host").split(".")[0].lower() in CODE_RECEIVERS: continue
        out.append((m.start(), m.start() + len(u), True))
    return out
def _board_host():
    """The board's own host, from [instance] board_url ("" when unset)."""
    from urllib.parse import urlsplit
    try: return (urlsplit(str(_cfg.get("instance", "board_url") or "")).hostname or "").lower()
    except ValueError: return ""
def _url_own(u):
    """True when an absolute http(s) address is on the board's own host ([instance] board_url)."""
    from urllib.parse import urlsplit
    own = _board_host()
    if "\\" in str(u): return False                       # a browser reads "\" as "/": https://other.example\@board.example/x goes to the first host, urlsplit says the second
    try: return bool(own) and (urlsplit(str(u).strip()).hostname or "").lower() == own
    except ValueError: return False
def _own_target(u):
    """The target of a link on the board's own host: the Drive opener (web/routes/drive.py, at the root or under a board's prefix) refuses to be framed, so it takes the whole window; any other stays where it is."""
    from urllib.parse import urlsplit
    return ' target="_top"' if re.fullmatch(r"(?:/[^/]+)?/drive", urlsplit(str(u).strip()).path) else ""
def _a_html(href, inner, own, rel="noopener"):
    """One link, `href` and `inner` already escaped: on the board's own host the same tab and no arrow, on any other host a new tab with `rel` and the arrow."""
    return f'<a href="{href}"{_own_target(H.unescape(href))}>{inner}</a>' if own else f'<a href="{href}" target="_blank" rel="{rel}">{inner} ↗</a>'
_PLAIN_LINK = re.compile(r'\[([^\]]{1,300})\]\((https?://[^\s<>\)]{1,2000})\)|(https?://[^\s<>"\)]+)')      # a [label](url), or an https:// address, in escaped text
# ---- the item page's text as markdown (GitHub's mirrored issues already show it as markdown) ----
# A safe subset through markdown-it-py: paragraphs, nested lists, **bold** / *italic*, `code` and fenced code, > quotes, and
# [text](url) links; a single newline is a line break (as on GitHub's comments), so old text written a line at a time reads as before.
# An image ![alt](url) is shown as its plain link (alt text, then the arrow), never an <img>. Left off, so the text stays plain: raw HTML (html=False: <script> is shown as text), tables, headings (a "# Title" line is
# an ordinary paragraph line), horizontal rules, indented code, reference links, entities, autolinks. A link opens only for http or
# https (validateLink below, on top of markdown-it's own refusal of javascript: and data:); anything else stays as typed. A bare
# url becomes a labelled link as everywhere on the board (link_label), by a core rule on the text nodes outside links and code.
# Board.mentions then links item ids and live session names on the finished HTML, which skips links, code, pre and tags.
def _md_drop_bad_links(state):
    """A link or an image whose address is not http(s) (an empty one, `[x]()`, `![a]()`: markdown-it keeps the token with href "") leaves only
    its label as plain text: no <a href="">. validateLink already empties a javascript: or data: address, which lands here the same way."""
    ok = lambda u: bool(re.match(r"https?://", str(u or "").strip(), re.I))
    for blk in state.tokens:
        if blk.type != "inline" or not blk.children: continue
        out, skip = [], False
        for t in blk.children:
            if t.type == "link_open" and not ok(t.attrGet("href")): skip = True; continue
            if t.type == "link_close" and skip: skip = False; continue
            if t.type == "image" and not ok(t.attrGet("src")):
                if t.content: out.append(_md_text(state, t.content))
                continue
            out.append(t)
        blk.children = out
def _md_text(state, s):
    from markdown_it.token import Token
    t = Token("text", "", 0); t.content = s; return t
def _md_own_links(state):
    """Marks each link, and its closing token, that points at the board's own host (meta "own"): it opens in the same tab, with no arrow."""
    for blk in state.tokens:
        if blk.type != "inline" or not blk.children: continue
        own = False
        for t in blk.children:
            if t.type == "link_open": own = _url_own(t.attrGet("href") or "")
            if own and t.type in ("link_open", "link_close"): t.meta = {**(t.meta or {}), "own": True}
            if t.type == "link_close": own = False
def _md_link_open(self, tokens, idx, options, env):
    t = tokens[idx]; m = t.meta or {}; href = esc(t.attrGet("href") or "")
    if m.get("own"): return f'<a href="{href}"{_own_target(t.attrGet("href"))}>'                                    # the board's own host: the same tab
    return f'<a href="{href}" target="_blank" rel="noopener{" noreferrer" if m.get("bare") else ""}">'
def _md_link_close(self, tokens, idx, options, env): return "</a>" if (tokens[idx].meta or {}).get("own") else " ↗</a>"
_MD_LIST = re.compile(r"[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+\S"); _MD_FENCE = re.compile(r"[ \t]{0,3}(`{3,}|~{3,})")
def _md_prep(text):
    """What the item text was written for, made explicit before markdown reads it, outside fenced blocks only: a "•" bullet line is a "-"
    one, and a plain line right after a list line starts a new paragraph (a blank line goes before it), where CommonMark would fold it into
    the last list item. Old items are a label, "- " lines, then a plain line ("Done when ..."). A line of a quote ("> "), a list marker or two
    or more spaces of indent (a continuation of the item) is left where it is."""
    out, fence, in_list = [], "", False
    for ln in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = _MD_FENCE.match(ln)
        if fence:
            out.append(ln)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not ln.strip().strip(fence[0]): fence = ""
            continue
        ln = re.sub(r"^([ \t]*)•[ \t]+", r"\1- ", ln)
        if m: fence = m.group(1)
        if not ln.strip(): in_list = False
        elif _MD_LIST.match(ln): in_list = True
        elif in_list and not ln.startswith(("  ", "\t", ">")):
            out.append(""); in_list = False
        out.append(ln)
    return "\n".join(out)
def badge(txt, cls=""): return f'<span class="badge {cls}">{esc(txt)}</span>'
