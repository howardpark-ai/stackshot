"""Scenario test for what reading a canvas page costs (service/canvas_static.py and every reader of a page after it) — made-up pages, no store, no network.

A VM-held key writes pages the server reads while it holds the item lock, and Python's `re` holds the whole process while it matches. So each reader takes time in proportion to the page:

  1  cost      each hostile page is read by every reader under a time limit that a pattern starting again at each character of a long run would pass many times over
  2  as before what the one-pass readings take out of a page, and which item a `data-for` names
  3  refused   what the strict form refuses so that the readers after it see the page a browser sees
  4  limits    how much markup a page holds and how deep it nests, which is what splitting it for translation costs

    tests/run-suite canvas_scan_cost     → exit 0 / 1"""
import os, signal, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="canvascost-")
_env.write(tmp, _instance.apply(_instance.base_toml()))

from stackshot.core import canvas_words
from stackshot.model import bare_board_id
from stackshot.service import canvas_page, canvas_static, decision_block, page_nodes

fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))


BOARD = "https://board.example.test/main"
SIZE = 500_000          # characters of the hostile part: a pattern that starts over at each one takes minutes on it
LIMIT = 20              # seconds for one reader on one page: many times what one pass takes on a loaded machine


class TooSlow(BaseException):      # no `except Exception` of a reader takes it
    pass


def _alarm(_signum, _frame):
    raise TooSlow()


signal.signal(signal.SIGALRM, _alarm)


def timed(name, fn):
    """`fn()` within LIMIT seconds; `re` looks for signals while it matches, so a slow pattern is stopped and named."""
    signal.setitimer(signal.ITIMER_REAL, LIMIT)
    try:
        return fn()
    except TooSlow:
        check(f"{name}: within {LIMIT} s", False)
        return None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def many(piece):
    return piece * (SIZE // len(piece))


HEAD = f'<!doctype html><body><p><a href="{BOARD}/items/1">item 1</a></p>'


def styled(css):
    return f'{HEAD}<style>{css}</style><p data-tip="t">words</p>'


PAGES = {
    "a long word in a style": styled(many("a")),
    "css comments never closed": styled(many("/* ")),
    "at-rules with no block": styled(many("@media ")),
    "an at-rule and a long word": styled("@media " + many("a")),
    "braces only opened": styled(many("a{")),
    "rgb( never closed": styled("body{background:" + many("rgb(") + "}"),
    "a data-for of digits": f'{HEAD}<div data-for="{many("1")}x">words</div>',
    "heads never closed": HEAD + many("<head>"),
    "body tags": HEAD + many('<body style="a:b">'),
    "open elements and ends that close none": HEAD + many("<div>") + many("</span>"),
    "elements nested deep": HEAD + many("<b>x") + many("</b>"),
    "a long text deep inside elements": HEAD + "<p>" + "<i>x" * 1000 + many("&a ") + "</i>" * 1000 + "</p>",
    "white space before the doctype": " " * SIZE + HEAD,
    "comments before the doctype": many("<!--a-->") + HEAD,
    "an option label of angle brackets": f'{HEAD}<div data-decision="1"><b data-option="{many("&lt;")}">words</b></div>',
}
READERS = (
    ("the item links", lambda p: canvas_page.item_links(p, BOARD)),
    ("the option marks", canvas_page.option_marks),
    ("the decision notices", lambda p: canvas_page.notices(p, BOARD, True)),
    ("the dark notices", canvas_page.dark_notices),
    ("the served page", lambda p: canvas_page.served(p, "dark", static=True)),
    ("the decision block", lambda p: decision_block.notices(p, "1", ["Send"])),
    ("the page's words", canvas_words.plain),
    ("the translation's units", page_nodes.units),
    ("the old id form", bare_board_id.found),
)

# these hold more markup, or nest deeper, than a page may: the rules refuse them, and the readers read them all the same, as on another writer's page
OVER = {"body tags", "heads never closed", "open elements and ends that close none", "elements nested deep", "a long text deep inside elements", "comments before the doctype"}

# ---- 1: cost
for label, page in PAGES.items():
    got = timed(f"{label}: the rules", lambda page=page: canvas_static.scan(page, BOARD))
    check(f"{label}: the page {'is refused' if label in OVER else 'fits the rules'}", got is not None and (got[0] != "") == (label in OVER), got and got[0])
    for reader, fn in READERS:
        timed(f"{label}: {reader}", lambda fn=fn, page=page: fn(page))

# pages the rules refuse are refused in the same time, and the words of a label or an item reach the plain reading with any characters in them
for label, page in (("a link to a number too long", f'{HEAD}<a href="{BOARD}/items/{many("1")}">x</a>'), ("an unclosed tag of white space", HEAD + "<p" + " " * SIZE),
                    ("a long style never closed", HEAD + "<style>" + many("a"))):
    got = timed(f"{label}: the rules", lambda page=page: canvas_static.scan(page, BOARD))
    check(f"{label}: refused", got is not None and got[0] != "", got)
timed("heads never ended: the item links", lambda: canvas_page.item_links(HEAD + many("<head"), BOARD))
for label, text in (("angle brackets never closed", many("<")), ("comments never closed", many("<!--")), ("styles never closed", many("<style ")), ("scripts never closed", many("<script>"))):
    timed(f"{label}: the plain words", lambda text=text: canvas_words.plain(text))

# ---- 2: as before
got = canvas_page._unhidden("a<!-- x -->b<SCRIPT>s</script >c<head><title>t</title></head>d<head>e<style>f")
check("unhidden: comments, scripts, styles and a closed head go; a head never closed stays", got == "abcd<head>e", got)
got = canvas_words.plain("<p>One</p><style>p{}</style><b>tw</b>o<!-- c --> three<script>four")
check("plain: a closed style and a comment go, a script never closed stays as words", got == "one two threefour", got)
for value, want in (("61", 61), (" s48 ", "s48"), ("widgets#61", 61), ("61x", None), ("", None), ("1" * 19, None)):
    check(f"a data-for of {value!r} names {want!r}", canvas_page.mark_key(value) == want, canvas_page.mark_key(value))
marked = '<div data-for="61"><i data-option="A">a</i></div></p><p data-for="62"><i data-option="B">b</i></p>'
check("option marks: each under its own item, an end tag that closes nothing passed over", canvas_page.option_marks(marked) == {61: ["A"], 62: ["B"]}, canvas_page.option_marks(marked))
said = decision_block.notices(HEAD + '<div data-decision="1">' + "".join(f'<b data-option="{"x" * 500}{n}">w</b>' for n in range(200)) + "</div>", "1", ["Send"])
check("a reply says a few of a page's own labels, each cut short", sum(map(len, said)) < 2000, sum(map(len, said)))
got = canvas_page._background("body{background:rgb(calc(10 + 20 + 30))}")
check("background: a color is read up to its first closing bracket", got == (10, 20, 30), got)
check("background: an rgb( that never closes is no color, a color word after it is one", canvas_page._background("body{background:rgb(1, 2, 3 navy}") == (0, 0, 128))
got = canvas_page.link_style("<style>@import url(x)\n@media print{p{color:red}}body{background:#111}</style>")
check("link color: an at-rule block goes from the first `@` of its words, so the body rule after it is read", canvas_page.LINK_LIGHT in got, got)
got = canvas_page.link_style("<style>body{background:#fff}@media print{@media (prefers-color-scheme:dark){color:#000}}</style>")
check("link color: a dark query inside another at-rule is found", "@media (prefers-color-scheme:dark)" in got, got)
timed("a long run of `@` before a block that never closes: the link color", lambda: canvas_page.link_style(styled(many("@a ") + "{" + many("b{}"))))

# ---- 3: refused
for body in ('<p data-for="61\x1c">a</p>', '<p data-decision="61\x0b">a</p>', f'<p data-for="{"1" * 30}">a</p>', f'<p data-for="&#{"1" * 5000};">a</p>', '<p title="a<b">a</p>',
             '<p data-x="<head>">a</p>', "<!-- <p> -->", "<!-- </head> -->"):
    check(f"the rules refuse {body[:40]!r}", canvas_static.scan(HEAD + body, BOARD)[0] != "", body[:80])
check("the rules collect a data-for as the option marks read it", canvas_static.scan(HEAD + '<p data-for="widgets#61 ">a</p>', BOARD) == ("", [1, 61]), canvas_static.scan(HEAD + '<p data-for="widgets#61 ">a</p>', BOARD))

# ---- 4: limits
MARKUP, DEPTH = canvas_static.MAX_MARKUP, canvas_static.MAX_DEPTH


def nest(depth, inner):
    return "<i>я" * depth + inner + "</i>" * depth


def refused(label, body):
    got = timed(f"{label}: the rules", lambda: canvas_static.scan(HEAD + body, BOARD))
    check(f"{label}: refused", got is not None and got[0] != "", got)


room = MARKUP - page_nodes.markup_count(HEAD, MARKUP) - 2      # what is left inside one <p>
for label, inner in (("a bracket", "⟦"), ("a bracket as a reference", "&#10214;"), ("no bracket", "")):
    page = HEAD + "<p>" + nest(DEPTH, inner) * (room // (2 * DEPTH)) + "<!---->" * (room % (2 * DEPTH)) + "</p>"
    got = timed(f"at the limits, {label}: the rules", lambda page=page: canvas_static.scan(page, BOARD))
    check(f"at the limits, {label}: fits", got is not None and got[0] == "" and page_nodes.markup_count(page, MARKUP) == MARKUP and page_nodes.nesting(page) == DEPTH, got)
    timed(f"at the limits, {label}: the translation", lambda page=page: page_nodes.localize(page, lambda s: s))
    check(f"one tag over the count, {label}: refused", canvas_static.scan(page + "<br>", BOARD)[0] != "")
    refused(f"one level over the depth, {label}", "<p>" + nest(DEPTH + 1, inner) + "</p>")
    refused(f"deep nests repeated, {label}", "<p>" + nest(440, inner) * 20 + "</p>")
refused("flat tags", "<p>" + many("<i>x</i>") + "</p>")
# an element kept as written hides its tags from the splitter, so an end tag or a block inside it takes no level away
for hidden in ("<code></i></code>", "<code><p></code>"):
    refused(f"nesting around {hidden}", "<p>" + f"<i>x{hidden}" * (DEPTH + 1) + "</i>" * (DEPTH + 1) + "</p>")
got = canvas_static.scan(HEAD + "<ul>" + "<li><p><i>words" * (DEPTH * 2) + "</ul>", BOARD)
check("tags left open join no sentence, so they are no depth", got[0] == "", got)
refused("a numeric character reference of thousands of digits in the text", "<p>&#" + "1" * 5000 + ";</p>")
refused("a tag name run into quotes, to the page's size", "<a" + "'" * (5 * 1024 * 1024 - 2))

print(("FAILED" if fails else "ok") + ": canvas scan cost scenario")
sys.exit(1 if fails else 0)
