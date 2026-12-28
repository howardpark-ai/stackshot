"""The text and link helpers of ui/render.py: splitting and bulleting of step text, linkify and the bare-address rule, the markdown subset, the escapes, the command boxes, the short ages and labels.
Pure string helpers: no board state. render.py imports every name below back, so `render.esc` and the rest keep working. This module never imports render.py."""
import sys, re, functools, html as H
from stackshot.core import keep_span as _keep   # unkeep: the `{keep}` markers of a span the author keeps as written are not drawn
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.web.i18n import t as _t
from stackshot.web.render import mockup_hit   # the one rule for what counts as a mockup link (render.py): server.py's write gate uses it too
from stackshot.model.ask_shape import board_canvas_base, mockup_hosts   # the two addresses that rule reads
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.model import step_commands as _sc   # the step of a your-step item: numbered list, commands to copy (step_commands.py)


# ---------------- text helpers (pure: no board state) ----------------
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
def nested_html(items, link=None):
    link = link or linkify          # an item page passes the Board's linker, which adds item and session mentions (Board.linkify)
    out, open_sub = [], False
    for lvl, x in items:
        if lvl == 0:
            if open_sub: out.append("</ul></li>"); open_sub = False
            elif out: out.append("</li>")
            out.append(f"<li>{link(x)}")
        else:
            if not out: out.append("<li>")
            if not open_sub: out.append("<ul>"); open_sub = True
            out.append(f"<li>{link(x)}</li>")
    if out: out.append("</ul></li>" if open_sub else "</li>")
    return "".join(out)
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
def when_words(t, clock=True, today=None):
    """"Thu Mar 5th 18:30" (clock=False: "Thu Mar 5th"), with the year when it is not the current one ("Fri Mar 5th 2027 18:30"): the rulebook's form for a date a person reads. t = an aware datetime
    (drawn in its own zone) or a date (no clock); today = the caller's own now (core/datewords). Board.when and the server's replies use it."""
    return _i18n.fmt_date(t, clock=clock, today=today)      # the string table's date forms (i18n.fmt_date): English unless the request is in another language
def age_words(seconds):
    """An age in words: "12 min", "5 h", "2 d" (minutes below 90 min, hours below 36 h, days from then on)."""
    m = int(max(0.0, float(seconds)) // 60)
    return _t("more.age_min", n=m) if m < 90 else (_t("more.age_hour", n=m // 60) if m < 60 * 36 else _t("more.age_day", n=m // 1440))
def link_label(u):
    """Short label for a bare URL (never show a raw URL on the board)."""
    from urllib.parse import urlparse
    try: p = urlparse(u)
    except ValueError: return u      # "http://[x" (an invalid IPv6 host): anyone can write one in a comment; the raw text, never a 500 for the page
    h = p.netloc.lower().replace("www.", ""); path = p.path
    m = re.search(r"github\.com/([^/]+/[^/]+)/(issues|pull)/(\d+)", u)
    if m: return f"{m.group(1).split('/')[1]}#{m.group(3)}" if m.group(2) == "issues" else f"{m.group(1).split('/')[1]} PR #{m.group(3)}"
    m = re.search(r"github\.com/[^/]+/([^/]+)/releases(?:/latest)?/?$", u)
    if m: return _t("link.releases", repo=m.group(1))
    m = re.search(r"github\.com/[^/]+/([^/]+)/blob/[^/]+/(.+)", u)
    if m: return m.group(2).split("/")[-1]
    if "github.com" in h: return "GitHub"
    if "notion" in h: return "Notion"
    if "docs.google.com" in h: return {"/document": _t("link.google_doc"), "/spreadsheets": _t("link.google_sheet"), "/presentation": _t("link.google_slides")}.get(next((k for k in ("/document", "/spreadsheets", "/presentation") if path.startswith(k)), ""), _t("link.google_docs"))
    if "drive.google.com" in h: return "Drive"
    if "claude.ai" not in h and mockup_hit(u) == u: return _t("link.mockup")   # a fleet tool's mockup page: a plain link, never embedded (its pages share the terminal's address)
    if h == "claude.ai" and path.startswith(("/code/session_", "/chat/")): return _t("link.session")   # the two addresses core/cloud.py gives a session
    if "slack.com" in h: return "Slack"
    return h
def m_link(text):
    text = str(text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s<>\)]+)\)", r"[\1](\2)", text)
    def _l(m):
        u = m.group(1); tail = ""
        while u and u[-1] in ".,;:!?": tail = u[-1] + tail; u = u[:-1]
        return f"[{link_label(u)}]({u}){tail}"
    return re.sub(r"(?<!\()(https?://[^\s<>\)]+)", _l, text)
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
def ago(s): return _i18n.fmt_age(s)      # "just now", "12m ago" (i18n.fmt_age: the catalog's age forms)
def landed_ago(s):
    """A close's age on the Landed page, in the page's one format (ago): "just now", "12m ago", "3h ago" (to 48 h), "5d ago". _LANDED_JS's ago() says the same, keep them in step."""
    return ago(max(int(s), 0))
def cli_behind(v, latest):
    """True when a machine's CLI version is older than the npm latest (numeric compare; unknown → False)."""
    try: return bool(latest) and tuple(int(x) for x in v.split(".")) < tuple(int(x) for x in str(latest).split("."))
    except Exception: return False
def esc(x): return H.escape(str(x), quote=True)
def esc_dq(x):      # for the value of a double-quoted attribute that is written in plain English with an apostrophe ("open this item's GitHub issue"): & < > and " are escaped, ' is not (esc turns it into &#x27;)
    return H.escape(str(x), quote=False).replace('"', "&quot;")
def _update_word(latest):
    """A machine row's update notice: `→ <latest version>`, and nothing at all while the latest version is not known (no arrow pointing nowhere)."""
    v = str(latest or "").strip()
    return "" if v in ("", "?") else "→ " + esc(v)
def _place_words(place):
    """The line that says where a command runs, in the reader's language: `runs_on` words it in English (step_commands.py). A `host-a → host-b` line has no words."""
    if place == "In PowerShell":
        return _t("home.place_powershell")
    for head, key in (("Type at ", "home.place_type_at"), ("Runs on ", "home.place_runs_on")):
        if place.startswith(head):
            return _t(key, host=place[len(head):])
    return place
_ADDRESS = re.compile(r"https?://[^\s<>\"]+", re.I)      # a box that is one web address; `<id>` marks a placeholder, which opens nothing
def _cmd_block(text, link=True, label=None, context=""):
    """A command to copy (a step's command or fenced block): its text escaped in a code block, with a Copy button beside it. The one place a command box is drawn. With [steps] owner_shell set, a line
    above the box names where the command runs ("Runs on <machine>", "In PowerShell"); in sala's Shell (owner_shell = "sala-shell") with a valid [steps] shell_url, an "Open shell" link to that page in a new tab
    sits on the line too, when `link` is true (a step with several commands passes it for its first box only). `context` is the text around the command: with sala-shell, `Type at <host>:` in it makes the line "Type at <host>" and draws
    no link (the command is typed at that machine's own console, not in the Shell). A box that holds one http(s) address and nothing else has a link on that line that opens it in a new tab; the address stays in the box to copy.
    A box with no place to name and no link is the plain box."""
    label = _t("home.copy_clipboard") if label is None else label
    place, in_shell = _sc.runs_on(text, context)
    url = _cfg.shell_url() if in_shell and link else ""
    head = ""
    if place or url:
        head = ('<div class="cplace">' + (f'<span>{esc(_place_words(place))}</span>' if place else "")
                + (f'<a class="cshell" href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(_t("home.open_shell"))}</a>' if url else "") + '</div>')
    if _ADDRESS.fullmatch(text.strip()):      # its own line, not .cplace: that one says where a command runs
        head += f'<div class="copen"><a href="{esc(text.strip())}" target="_blank" rel="noopener noreferrer">{esc(_t("home.open_address"))}</a></div>'
    return head + f'<div class="cmd"><pre><code>{esc(text)}</code></pre><button type="button" class="b copy" aria-label="{esc(label)}">{esc(_t("js.copy"))}</button></div>'
def _cmd_blocks(cmds, seen=None, context="", **kw):
    """The boxes of several commands, with the Open shell link on the first box that can carry one: `seen` is a one-item list that says a link is already drawn in the same step (or in the same block of steps), and is
    kept across calls. A box that cannot carry a link (a bare link, a `! ` line) leaves it for the next."""
    seen = [False] if seen is None else seen
    out = []
    for c in cmds:
        blk = _cmd_block(c, link=not seen[0], context=context, **kw)
        if 'class="cshell"' in blk: seen[0] = True
        out.append(blk)
    return "".join(out)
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
def _bare_link(addr):
    """A bare address → its link: href https://<address>, the short label of link_label, a new tab with rel="noopener noreferrer" (the board's own host: the same tab, see _a_html)."""
    u = "https://" + addr
    return _a_html(esc(u), esc(link_label(u)), _url_own(u), "noopener noreferrer")
def linkify(text):
    """[label](url) → labelled link; a bare url → link with a domain-derived label. Never a raw URL. A `backticked` span →
    <code>, its text verbatim and never linked."""
    text, out, i = _keep.unkeep(str(text)), [], 0      # the `{keep}` markers of a span kept as written are never drawn, whichever path reaches the text
    for m in _LINK_OR_CODE.finditer(text):
        out.append(_linkify_run(text[i:m.start()])); i = m.end()
        out.append(f"<code>{esc(m.group(3))}</code>" if m.group(3) is not None
                   else _a_html(esc(m.group(2)), _code(m.group(1)), _url_own(m.group(2))))
    return "".join(out) + _linkify_run(text[i:])
def _linkify_run(text):
    """A run of plain text → HTML: each bare address (see _addresses) a link, the rest through _linkify_plain (markdown links and https:// addresses)."""
    out, i = [], 0
    for a, b, bare in _addresses(text):
        if not bare: continue
        out.append(_linkify_plain(text[i:a])); out.append(_bare_link(text[a:b])); i = b
    return "".join(out) + _linkify_plain(text[i:])
_PLAIN_LINK = re.compile(r'\[([^\]]{1,300})\]\((https?://[^\s<>\)]{1,2000})\)|(https?://[^\s<>"\)]+)')      # a [label](url), or an https:// address, in escaped text
def _linkify_plain(text):
    def _a(m):
        if m.group(1) is not None: return _a_html(m.group(2), m.group(1), _url_own(H.unescape(m.group(2))))
        u = m.group(3); tail = ""
        while u and u[-1] in ".,;:!?": tail = u[-1] + tail; u = u[:-1]     # trailing punctuation is prose, not URL
        return _a_html(u, esc(link_label(u)), _url_own(H.unescape(u))) + tail
    return _PLAIN_LINK.sub(_a, esc(text))      # one pass: a link already written is never read again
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
def _md_bare_urls(state):
    from markdown_it.token import Token
    md = state.md
    for blk in state.tokens:
        if blk.type != "inline" or not blk.children: continue
        out, depth = [], 0
        for t in blk.children:
            if t.type == "link_open": depth += 1
            elif t.type == "link_close": depth = max(depth - 1, 0)
            if t.type != "text" or depth or ("://" not in t.content and "." not in t.content): out.append(t); continue
            s, i = t.content, 0
            for a, b, bare in _addresses(s):                                      # https:// and bare addresses, trailing punctuation left out
                u = ("https://" + s[a:b]) if bare else s[a:b]
                if not u or not md.validateLink(u): continue
                if a > i: out.append(_md_text(state, s[i:a]))
                lo = Token("link_open", "a", 1); lo.attrs = {"href": md.normalizeLink(u)}; lc = Token("link_close", "a", -1)
                if bare: lo.meta = {"bare": True}
                out += [lo, _md_text(state, link_label(u)), lc]
                i = b
            if i < len(s): out.append(_md_text(state, s[i:]))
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
def _md_image(self, tokens, idx, options, env):   # no <img>: an image is its plain link, alt text (else the short label) as the words, no leading "!"
    t = tokens[idx]; src = t.attrGet("src") or ""
    return _a_html(esc(src), esc(t.content or link_label(src)), _url_own(src))
def _md_make():
    from markdown_it import MarkdownIt      # here and not at the top: publish.py (the brief, flush and bump, on the system python) imports this module and never renders item text
    md = MarkdownIt("zero", {"html": False, "linkify": False, "breaks": True, "typographer": False})
    md.enable(["paragraph", "text", "newline", "escape", "backticks", "emphasis", "link", "image", "blockquote", "list", "fence"])
    ok = md.validateLink
    md.validateLink = lambda url: bool(re.match(r"https?://", str(url).strip(), re.I)) and ok(url)
    md.add_render_rule("link_open", _md_link_open); md.add_render_rule("link_close", _md_link_close); md.add_render_rule("image", _md_image)
    md.core.ruler.push("drop_bad_links", _md_drop_bad_links)
    md.core.ruler.push("bare_urls", _md_bare_urls)
    md.core.ruler.push("own_links", _md_own_links)
    return md
_MD = None
def _md():
    """The parser, built on first use. None when markdown-it-py cannot be imported (md_block and md_inline then fall back to the plain escaped text)."""
    global _MD
    if _MD is None:
        try: _MD = _md_make()
        except ImportError as e:
            _MD = False; print(f"render: markdown-it-py is not importable ({e}); item text is shown as plain text", file=sys.stderr, flush=True)
    return _MD or None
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
def md_block(text):
    """Item text (a description, a comment) → HTML, block level: the safe markdown subset above, after _md_prep."""
    text = _keep.unkeep(str(text or ""))
    md = _md()
    if md is None: return "<ul>" + nested_html(sentences(text)) + "</ul>"     # no parser: the text as it was shown before, escaped, one bullet per sentence
    return md.render(_md_prep(text))
def md_inline(text):
    """One line (a Next step) → HTML, inline level: bold, italic, code and links only, no block."""
    text, md = _keep.unkeep(str(text or "")), _md()
    return linkify(text) if md is None else _inline(text, _i18n.current(), _i18n.signature(), _board_host(), board_canvas_base(), mockup_hosts())
@functools.lru_cache(maxsize=8192)
def _inline(text, _lang, _catalogs, _own_host, _canvas, _mockups):
    """md_inline's parse, kept: a list draws the same lines on every draw and parsing is most of what a line costs. The HTML depends on the text and on what the key holds: the request's language and the stamps of the catalog files (link_label words a link in them), the board's own host, its canvas address and the hosts that serve mockups. A change of any of them parses again."""
    return _md().renderInline(text)
def badge(txt, cls=""): return f'<span class="badge {cls}">{esc(txt)}</span>'
