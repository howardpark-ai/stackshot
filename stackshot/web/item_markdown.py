"""The board's link and markdown drawing of item text: linkify for one line, md_block and md_inline for markdown, and nested_html, the list md_block falls back to.
web/render.py imports these names back. The pure helpers both renderers share are in ui/text_shared.py. Stdlib only at import time (markdown-it-py is imported on first use):
publish.py imports this through render.py on the system python."""
import re, sys, html as H
from stackshot.core import keep_span as _keep   # unkeep: the `{keep}` markers of a span the author keeps as written are not drawn
from stackshot.web.board_text import link_label
from stackshot.web.ui.text_shared import (sentences, esc, _code, _LINK_OR_CODE, _addresses, _url_own, _a_html, _PLAIN_LINK,
    _md_drop_bad_links, _md_text, _md_own_links, _md_link_open, _md_link_close, _md_prep)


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
    text = _keep.unkeep(str(text or ""))
    md = _md()
    return linkify(text) if md is None else md.renderInline(str(text or ""))
