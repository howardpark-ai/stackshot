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
from stackshot.web.ui.text_shared import (split_outside, next_steps, sentences, _sent, anchor_key, dur, cli_behind, esc, _CODE, _LINK_OR_CODE, _code, BARE_TLDS, BARE_TLD_NEEDS_PATH, CODE_RECEIVERS,      # noqa: F401  the moved names, still importable from here
    _ADDR_RX, _addresses, _board_host, _url_own, _own_target, _a_html, _PLAIN_LINK, _md_drop_bad_links, _md_text, _md_own_links, _md_link_open, _md_link_close,
    _MD_LIST, _MD_FENCE, _md_prep, badge)   # the text helpers both renderers share (text_shared.py), under the names this module always had


# ---------------- text helpers (pure: no board state) ----------------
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
def ago(s): return _i18n.fmt_age(s)      # "just now", "12m ago" (i18n.fmt_age: the catalog's age forms)
def landed_ago(s):
    """A close's age on the Landed page, in the page's one format (ago): "just now", "12m ago", "3h ago" (to 48 h), "5d ago". _LANDED_JS's ago() says the same, keep them in step."""
    return ago(max(int(s), 0))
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
def _linkify_plain(text):
    def _a(m):
        if m.group(1) is not None: return _a_html(m.group(2), m.group(1), _url_own(H.unescape(m.group(2))))
        u = m.group(3); tail = ""
        while u and u[-1] in ".,;:!?": tail = u[-1] + tail; u = u[:-1]     # trailing punctuation is prose, not URL
        return _a_html(u, esc(link_label(u)), _url_own(H.unescape(u))) + tail
    return _PLAIN_LINK.sub(_a, esc(text))      # one pass: a link already written is never read again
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
