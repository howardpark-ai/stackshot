"""The text and link helpers of ui/render.py: splitting and bulleting of step text, linkify and the bare-address rule, the markdown subset, the escapes, the command boxes, the short ages and labels.
Pure string helpers: no board state. render.py imports every name below back, so `render.esc` and the rest keep working. This module never imports render.py."""
import re, functools, html as H
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.web.i18n import t as _t
from stackshot.model.ask_shape import board_canvas_base, mockup_hit, mockup_hosts   # the one rule for what counts as a mockup link and the two addresses it reads
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.model import step_commands as _sc   # the step of a your-step item: numbered list, commands to copy (step_commands.py)
from stackshot.web.ui.text_shared import (split_outside, next_steps, sentences, _sent, anchor_key, dur, cli_behind, esc, _CODE, _LINK_OR_CODE, _code, BARE_TLDS, BARE_TLD_NEEDS_PATH, CODE_RECEIVERS,      # noqa: F401  the moved names, still importable from here
    _ADDR_RX, _addresses, _board_host, _url_own, _own_target, _a_html, _PLAIN_LINK, _md_drop_bad_links, _md_text, _md_own_links, _md_link_open, _md_link_close,
    _MD_LIST, _MD_FENCE, _md_prep, badge, LinkedText)   # the text helpers both renderers share (text_shared.py), under the names this module always had


# ---------------- text helpers (pure: no board state) ----------------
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
_draw = LinkedText(link_label)
nested_html, linkify, md_block, m_link, _md = _draw.nested_html, _draw.linkify, _draw.md_block, _draw.m_link, _draw.md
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
def md_inline(text):
    """LinkedText.md_inline in the reader's language, its parse kept (_inline)."""
    return _draw.md_inline(text, lambda t: _inline(t, _i18n.current(), _i18n.signature(), _board_host(), board_canvas_base(), mockup_hosts()))
@functools.lru_cache(maxsize=8192)
def _inline(text, _lang, _catalogs, _own_host, _canvas, _mockups):
    """md_inline's parse, kept: a list draws the same lines on every draw and parsing is most of what a line costs. The HTML depends on the text and on what the key holds: the request's language and the stamps of the catalog files (link_label words a link in them), the board's own host, its canvas address and the hosts that serve mockups. A change of any of them parses again."""
    return _md().renderInline(text)
