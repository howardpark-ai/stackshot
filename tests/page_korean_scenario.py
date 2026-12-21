"""Scenario test for Korean canvases and the fuller client item (service/page_nodes.py, service/translate.py `Translator.canvas`, web/routes/canvas.py, web/client_item.py): a scratch store, a fake model, no network.

  1  page_nodes: only text nodes are listed and replaced; tags, attributes, comments, script, style, pre, code and textarea come back byte for byte; a translation cannot open a tag
  2  the translator: one call for the text nodes of a page, none of them from pre, code or script; a second pass sends nothing; a revision sends only the words it changed; the title is translated
  3  the raw address: a Korean reader gets the Korean copy with the same tags, `?lang=en` and an English reader get the stored page, a page with no finished copy is English
  4  `GET /client/canvases/<n>`: locale=ko gives the Korean title and page, en and absent the English ones, another locale is refused
  5  `GET /client/items/<key>`: options, work, answers and timeline come in the locale asked, English where none is stored
  6  translation off: nothing is sent or written, and every read answers English with no error

    tests/run-suite page_korean  -> exit 0 / 1"""
import hashlib, json, os, pathlib, random, re, shutil, sys, time
from decimal import Decimal

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="canvasko-"); T = pathlib.Path(tmp)

toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "state/canvas", "secrets", "fleet/a", "brain/projects"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

from stackshot.core import config as cfg  # noqa: E402
from stackshot.fleet import client  # noqa: E402
from stackshot.service import page_nodes as ct  # noqa: E402
from stackshot.service import translate as tr  # noqa: E402
from stackshot.service import translate_spend as spend  # noqa: E402
from stackshot.web import client_item as ci  # noqa: E402
from stackshot.web import server  # noqa: E402

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:900]}"))
    if not ok:
        FAILS.append(name)


KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line it "translates"
HANGUL = re.compile("[\uac00-\ud7a3]")
LINE = re.compile(r"^(\d+)\| (.*)$")


class Fake:
    def __init__(self):
        self.calls = []

    def __call__(self, system, user, max_tokens):
        self.calls.append(user)
        rows = [(int(m.group(1)), m.group(2)) for m in (LINE.match(x) for x in user.splitlines()) if m]
        return tr.Reply("\n".join(f"{n}| {KO} {t}" for n, t in rows), 100, 100, "end_turn")


def translator(fake):
    return tr.Translator(fake, kind=spend.DAILY, cap=lambda: Decimal("5"), model_id="global.anthropic.claude-haiku-5-5")


def turn(on):
    cfg.CFG = {k: v for k, v in cfg.CFG.items() if k != "translate"}
    if on:
        cfg.CFG["translate"] = {"enabled": True, "daily_cap_usd": 5}


def canvas(n, title, pages, current=True):
    d = T / "state/canvas" / str(n); d.mkdir(parents=True, exist_ok=True)
    entries = []
    for i, data in enumerate(pages):
        sha = hashlib.sha256(data).hexdigest(); (d / f"{sha}.html").write_bytes(data)
        entries.append({"id": f"20261203T0{i}0000.000000Z", "sha256": sha, "bytes": len(data), "modified": time.time() - 100 + i, "session": "alpha-main"})
    cur = {k: entries[-1][k] for k in ("sha256", "bytes", "modified", "session")} if entries and current else None
    (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": title, "item": "a1", "current": cur, "versions": entries}))
    return entries[-1]["sha256"] if entries else ""


def cache_of(gid):
    p = T / "state/translations/ko" / f"{gid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


# ---------------------------------------------------------------- 1  page_nodes
SRC = ('<!doctype html><html><head><title>Release plan overview</title><style>.a::after{content:"Never touched"}</style>'
       '<script>var s = "Never touched either"; if (a<b && c>d) { go("Please keep this"); }</script></head>'
       '<body><!-- a comment that says hello there --><h1 title="A tooltip with words" data-x=\'single quoted words\'>The plan for the quarter</h1>'
       '<p>Fish &amp; chips are <b>cheap enough</b> today.</p><pre>Keep this preformatted block</pre>'
       '<p>Run <code>make check --full</code> before you merge</p><textarea>Type some notes here</textarea>'
       '<a href="https://example.com/some/long/path">Read the full document</a><p>   </p><p>\u00a0</p></body></html>')
got = ct.nodes(SRC)
check("page_nodes: the text nodes, each once, in order", got == ["Release plan overview", "The plan for the quarter", "Fish & chips are", "cheap enough", "today.", "Run", "before you merge", "Read the full document"], got)
kept = ("Never touched", "Never touched either", "Please keep this", "a comment that says hello there", "A tooltip with words", "single quoted words", "Keep this preformatted block", "make check --full", "Type some notes here", "https://example.com/some/long/path")
check("page_nodes: no style, script, comment, attribute, pre, code or textarea text is a node", not any(k in n for n in got for k in kept), got)
out = ct.localize(SRC, lambda s: s.upper())
check("page_nodes: the tags and what they hold are the same list", re.findall(r"<[^>]*>", out) == re.findall(r"<[^>]*>", SRC), out)
check("page_nodes: every kept text is still there, byte for byte", all(k in out for k in kept) and "<style>.a::after{content:\"Never touched\"}</style>" in out, out)
check("page_nodes: the nodes are replaced, their white space kept", "<h1 title=\"A tooltip with words\" data-x='single quoted words'>THE PLAN FOR THE QUARTER</h1>" in out and "FISH &amp; CHIPS ARE <b>CHEAP ENOUGH</b> TODAY." in out, out)
check("page_nodes: a page with nothing to replace comes back identical", ct.localize(SRC, lambda s: None) == SRC)
bad = ct.localize("<p>Some words</p>", lambda s: "<script>alert(1)</script> & more")
check("page_nodes: a translation is escaped, so it opens no tag", bad == "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; more</p>", bad)
check("page_nodes: an unclosed tag or script costs nothing and breaks nothing", ct.localize("<p>Some words <script>var a = 1;", lambda s: s.upper()) == "<p>SOME WORDS <script>var a = 1;" and ct.nodes("<p>x <b") == ["x <b"], ct.nodes("<p>x <b"))

# the scan costs time in step with the page, not with its square (a page is user written, and a request thread or the translator thread reads it)
OLD_TAG = re.compile(r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<[!?][^>]*>|</?[A-Za-z][^\s/>]*(?:\"[^\"]*\"|'[^']*'|[^>\"'])*>", re.S)   # the tag pattern as it was before the scan was made linear


def old_nodes(text):
    """The text nodes as the first scan found them (tags by OLD_TAG, then the same raw and skipped elements), for the pages below."""
    raw, skip = {"script", "style", "textarea"}, {"pre", "code", "kbd", "samp", "svg", "math", "noscript", "template"}
    out, depth, at, pos = [], 0, 0, 0
    while True:
        m = OLD_TAG.search(text, pos)
        end = m.start() if m else len(text)
        if end > at and not depth and text[at:end].strip():
            out.append(text[at:end])
        if not m:
            return list(dict.fromkeys(c for c in (ct.collapse(x) for x in out) if c))
        tag = m.group(0); named = re.match(r"</?([A-Za-z][^\s/>]*)", tag); pos = at = m.end()
        if not named:
            continue
        name = named.group(1).lower(); closing = tag.startswith("</")
        if name in raw and not closing and not tag.endswith("/>"):
            close = re.compile(rf"</{re.escape(name)}(?![A-Za-z0-9])", re.I).search(text, pos); pos = at = close.start() if close else len(text)
        elif name in skip:
            depth = max(0, depth - 1) if closing else depth + (0 if tag.endswith("/>") else 1)


NORMAL = [
    SRC,
    '<p title="a > b and c">Quoted greater than</p><a href=\'x>y\'>Single quoted</a><img alt="no > text" src="a.png"><p>After the image</p>',
    '<!-- <p>hidden words</p> --><p>Shown words</p><!--> odd comment <p>Next words</p><![CDATA[ not text ]]><?php echo "x" ?><!DOCTYPE html><p>Last words</p>',
    '<div><ul><li>One <b>bold <i>and italic</i></b> end</li><li>Two</li></ul><svg><text>Never listed</text></svg><p>Three</p></div><br/><p>Four<br>five</p>',
    '<script src="a.js"></script><p>Between scripts</p><style>p > a { color: red }</style><SCRIPT>if (a<b) x()</SCRIPT><p>Upper case tags</p><template><p>Skipped</p></template><p>Back again</p>',
    '<p>Unclosed words <b',
    '<p>Fish &amp; chips &lt;tag&gt;</p><p>  spaced \n out  </p><textarea>kept <b>as is</b></textarea><p>Tail words',
    '<a\nhref="x"\n  class=\'y\'>Multi line tag</a><input value="1 > 0" disabled><p>Done</p>',
]
for i, page in enumerate(NORMAL):
    check(f"page_nodes: normal page {i + 1} gives the nodes it gave before the scan was linear", ct.nodes(page) == old_nodes(page), (ct.nodes(page), old_nodes(page)))
check("page_nodes: the quoted greater-than page gives its words", ct.nodes(NORMAL[1]) == ["Quoted greater than", "Single quoted", "After the image"], ct.nodes(NORMAL[1]))
check("page_nodes: comments, cdata and script bodies give no words", ct.nodes(NORMAL[2]) == ["Shown words", "odd comment", "Next words", "Last words"] and ct.nodes(NORMAL[4]) == ["Between scripts", "Upper case tags", "Back again"], (ct.nodes(NORMAL[2]), ct.nodes(NORMAL[4])))
check("page_nodes: nested tags give each run of words", ct.nodes(NORMAL[3]) == ["One", "bold", "and italic", "end", "Two", "Three", "Four", "five"], ct.nodes(NORMAL[3]))
check("page_nodes: a Korean copy is stitched back into a normal page the same way", ct.localize(NORMAL[3], lambda s: s.upper()) == "<div><ul><li>ONE <b>BOLD <i>AND ITALIC</i></b> END</li><li>TWO</li></ul><svg><text>Never listed</text></svg><p>THREE</p></div><br/><p>FOUR<br>FIVE</p>", ct.localize(NORMAL[3], lambda s: s.upper()))
for label, unit, count, tail in (("unclosed div tags", "<div ", 20000, ""), ("unclosed tags with a quote", "<a '", 8000, '"'), ("unclosed tags, a word between", "<p x", 8000, " word "), ("unclosed comments", "<!--x>", 8000, ""), ("tag names that run on with no white space", "<a<a", 20000, ""), ("tag openers with nothing between", "<a", 100000, "")):
    page = "<p>Start words</p>" + unit * count + tail
    t0 = time.monotonic(); got = ct.nodes(page); seen = time.monotonic() - t0
    check(f"page_nodes: {count} {label} are scanned in under 2 seconds (took {seen:.2f}s)", seen < 2.0 and got[0] == "Start words", (seen, len(got)))

# a quote, `=` or `<` inside a tag name: the first scan read the name back to the quote that closes the tag, and a page written so keeps its tags
ODD = ['=<b=" word /">-->', '<a"=/<![CDATA[<![CDATA["&amp;<br/>></script><i word', ' word <br/><b\'\n\'</a> <a<</pre>', "<p--><p<!<?'<i \"</pre> '</style>", "><<p'\"<! word <!--'</p>", '<img"src="a b.png">Shown after', '<a"b c">Shown<b\'d>e\'>after']
for i, page in enumerate(ODD):
    check(f"page_nodes: odd tag page {i + 1} gives the nodes it gave before the scan was linear", ct.nodes(page) == old_nodes(page), (ct.nodes(page), old_nodes(page)))
check("page_nodes: a quote inside a tag name keeps the tag whole", ct.nodes(ODD[5]) == ["Shown after"] and ct.localize(ODD[5], lambda s: s.upper()) == '<img"src="a b.png">SHOWN AFTER', ct.localize(ODD[5], lambda s: s.upper()))
rnd = random.Random(7); soup = ["<", "<a", "<p ", ">", '"', "'", "x", " ", "<!--", "-->", "<![CDATA[", "]]>", "<!", "<?", "/", "word ", "=", "</b>", "\n"]
bad = [t for t in ("".join(rnd.choice(soup) for _ in range(rnd.randint(1, 14))) for _ in range(30000)) if ct.nodes(t) != old_nodes(t)]
check(f"page_nodes: 30000 random pages of tag pieces give the nodes they gave before ({len(bad)} differ)", not bad, bad[:3])

# ---------------------------------------------------------------- 2  the translator
turn(True)
P1 = ('<!doctype html><html><head><title>Quarterly report</title><style>body{color:red}</style><script>var note = "Do not translate this";</script></head>'
      '<body><h1>Quarterly report</h1><p>The team shipped the new board this week.</p><pre>Do not translate this block</pre>'
      '<p>Run <code>make check --full</code> before you merge.</p></body></html>').encode()
sha1 = canvas(7, "Quarterly report for the team", [P1])
fake = Fake(); t = translator(fake)
done = t.canvas(7)
sent = "\n".join(fake.calls)
check("translator: a page is one call for its text nodes and one for its title", done is True and len(fake.calls) == 2, len(fake.calls))
check("translator: no pre, code, script or style text is sent", not any(x in sent for x in ("Do not translate", "make check", "color:red")), sent)
c = cache_of("canvas-7")
check("translator: every node and the title are stored under their own hash, the page is marked done", all(tr.key(s) in c["strings"] for s in ("Quarterly report", "The team shipped the new board this week.", "before you merge.", "Quarterly report for the team")) and f"page:{sha1}" in c["strings"], c)
check("translator: a second pass sends nothing", translator(fake).canvas(7) is True and len(fake.calls) == 2, len(fake.calls))
P2 = P1.replace(b"this week", b"on Monday morning")
sha2 = canvas(7, "Quarterly report for the team", [P1, P2])
fake2 = Fake(); translator(fake2).canvas(7)
check("translator: a revision sends only the words it changed", len(fake2.calls) == 1 and "Monday morning" in fake2.calls[0] and "Quarterly report" not in fake2.calls[0], fake2.calls)
check("translator: the revision is marked done under its own hash, the first stays", f"page:{sha2}" in cache_of("canvas-7")["strings"] and f"page:{sha1}" in cache_of("canvas-7")["strings"])
sha8 = canvas(8, "Draft with no translation", [b"<html><body><p>Nothing translated for this page yet</p></body></html>"])
canvas(9, chr(0xD55C) * 12, ["<html><body><p>".encode() + (chr(0xD55C) * 20).encode() + b"</p></body></html>"])
fake3 = Fake(); translator(fake3).canvas(9)
check("translator: a page that is Korean already sends nothing", not fake3.calls, fake3.calls)

# a deliverable keeps its own language: a Korean draft and an English draft on one page
KDRAFT = chr(0xC624) + chr(0xB298) + " " + chr(0xCD9C) + chr(0xC2DC) + chr(0xD588) + chr(0xC2B5) + chr(0xB2C8) + chr(0xB2E4)
EDRAFT = "Draft post: we shipped the board today &amp; it is <b>live</b>."
P3 = ('<html><body><p>Review the two drafts below.</p>'
      f'<section data-deliverable-lang="en"><h2>English draft</h2><div><p>{EDRAFT}</p></div><p>Thanks for reading</p></section>'
      f'<section data-deliverable-lang="ko"><p>{KDRAFT}</p></section>'
      '<p translate="no">Ship note kept as written</p><p TRANSLATE=No>Upper case kept too</p><span translate=no>Unquoted kept</span>'
      '<div translate="no"><div>Inner box</div><script>var s = "</div>";</script>Tail after inner</div>'
      '<p translate="yes">Plain words after</p><pre>Fenced block text</pre><p>Run <code>make check</code> now</p>'
      '<img translate="no" alt="x"><p>Words after a void tag</p></body></html>').encode()
sha40 = canvas(40, "Drafts to send", [P3])
fake4 = Fake(); translator(fake4).canvas(40)
sent4 = "\n".join(fake4.calls)
kept4 = ("English draft", "Draft post", "Thanks for reading", "Ship note", "Upper case kept", "Unquoted kept", "Inner box", "Tail after inner", KDRAFT, "Fenced block", "make check")
check("deliverable: no text of a deliverable, translate=no element, pre or code is sent", not any(k in sent4 for k in kept4), sent4)
check("deliverable: the text around them is sent", all(k in sent4 for k in ("Review the two drafts below.", "Plain words after", "Words after a void tag")), sent4)
ko_page = tr.canvas_page(40, sha40, P3.decode())
check("deliverable: the Korean view keeps each deliverable block byte for byte", all(b in ko_page for b in (
    f'<section data-deliverable-lang="en"><h2>English draft</h2><div><p>{EDRAFT}</p></div><p>Thanks for reading</p></section>',
    f'<section data-deliverable-lang="ko"><p>{KDRAFT}</p></section>',
    '<p translate="no">Ship note kept as written</p><p TRANSLATE=No>Upper case kept too</p><span translate=no>Unquoted kept</span>',
    '<div translate="no"><div>Inner box</div><script>var s = "</div>";</script>Tail after inner</div>',
    "<pre>Fenced block text</pre>")), ko_page)
check("deliverable: the other text is translated", KO in ko_page and ko_page.count(KO) == 3, ko_page)
check("deliverable: a page with no mark gives the same nodes", ct.nodes("<div><p>Plain</p></div>") == ["Plain"] and ct.nodes('<p translate="yes">Yes</p><p data-deliverable-lang="">Empty</p>') == ["Yes", "Empty"], ct.nodes('<p translate="yes">Yes</p><p data-deliverable-lang="">Empty</p>'))
check("deliverable: an element that never closes keeps the rest of the page", ct.nodes('<p>Before</p><div translate="no"><p>Open to the end') == ["Before"], ct.nodes('<p>Before</p><div translate="no"><p>Open to the end'))

# a literal `{keep}` in a canvas text is the page's own words: the item-text marker does not apply there, so the span is sent like any text
KEEPNOTE = "{keep}Words in a marked span here{/keep}"
shaK = canvas(48, "A page that shows a marker", [f"<html><body><p>{KEEPNOTE}</p></body></html>".encode()])
fakeK = Fake(); translator(fakeK).canvas(48)
check("canvas text: a literal keep marker is page text, sent and translated like any other", any("Words in a marked span here" in c for c in fakeK.calls), fakeK.calls)

# a page that declares its language (`<html lang>`) is served in it as written, never translated: English or Korean, whatever the reader's language
PAGE_EN = "<!doctype html><html lang=\"en\"><head><title>Plan</title></head><body><h1>The release plan</h1><p>The team ships the new board on Monday morning.</p></body></html>"
BARE_EN = PAGE_EN.replace(' lang="en"', "")
shaB = canvas(42, "A plan written in English", [BARE_EN.encode()])
translator(Fake()).canvas(42)                  # before the page declared its language, it was translated: the copy and its title are in the store
check("declared language: a page with no lang is translated, as before", tr.canvas_page(42, shaB, BARE_EN) is not None and tr.canvas_title(42, "A plan written in English") != "A plan written in English", "")
shaD = canvas(42, "A plan written in English", [PAGE_EN.encode()])      # the same canvas, now its current page declares `en`
check("declared language: the page and its title are served as written, even where an older copy of the words is stored", tr.canvas_page(42, shaD, PAGE_EN) is None and tr.canvas_title(42, "A plan written in English") == "A plan written in English", "")
shaN = canvas(43, "A plan written in English", [PAGE_EN.encode()])
fake5 = Fake(); done5 = translator(fake5).canvas(43)
check("declared language: nothing of the page or its title is sent, and the page is never marked translated", done5 is True and not fake5.calls and not any(k.startswith("page:") for k in cache_of("canvas-43").get("strings", {})) and tr.canvas_page(43, shaN, PAGE_EN) is None and tr.canvas_title(43, "A plan written in English") == "A plan written in English", (fake5.calls, cache_of("canvas-43")))
check("declared language: the Korean-declared page is as written too", tr.canvas_page(44, canvas(44, "Plan", [PAGE_EN.replace('"en"', '"ko"').encode()]), PAGE_EN.replace('"en"', '"ko"')) is None , "")
check("declared language: what counts as a declaration", [ct.declared_lang(x) for x in ('<html lang="en">', "<HTML LANG='ko-KR' class=x>", "<html lang=en>", "<html>", '<html lang="">', "<p lang=\"en\">x</p>", "<htmlx lang=en>", "", '<html data-lang="en">')] == ["en", "ko-kr", "en", "", "", "", "", "", ""], [ct.declared_lang(x) for x in ('<html lang="en">', "<html>")])


class Failing(Fake):
    def __call__(self, system, user, max_tokens):
        self.calls.append(user)
        return tr.Reply("garbage", 1, 1, "end_turn")


canvas(10, "A page the model cannot do", [b"<html><body><p>The model fails on this one</p></body></html>"])
bad_model = Failing()
t10 = translator(bad_model)
for _ in range(4):
    t10.canvas(10)
check("translator: a rejected answer is tried three times at most per call and the page is never marked done", len(bad_model.calls) == 6 and not any(k.startswith("page:") for k in cache_of("canvas-10").get("strings", {})), (len(bad_model.calls), cache_of("canvas-10")))

class Lossy(Fake):
    """a model that, like the real one on a long batch, loses a line of any answer that holds more than one; a single line it does well"""
    def __call__(self, system, user, max_tokens):
        reply = super().__call__(system, user, max_tokens)
        lines = reply.text.split("\n")
        return tr.Reply("\n".join(lines[:-1]) if len(lines) > 1 else reply.text, reply.input_tokens, reply.output_tokens, reply.stop_reason)


NODES = [f"Paragraph number {chr(97 + i) * 3} of the long page" for i in range(tr.MAX_SPLIT + 3)]          # more lines than a batch is asked again one line a call
shaL = canvas(31, "A long page whose batch loses a line", ["<html><body>".encode() + "".join(f"<p>{x}</p>" for x in NODES).encode() + b"</body></html>"])
lossy = Lossy()
check("translator: a batch that comes back with a line missing is asked again a line to a call, and the page is whole in the first round", translator(lossy).canvas(31) is True and f"page:{shaL}" in cache_of("canvas-31")["strings"] and all(tr.key(x) in cache_of("canvas-31")["strings"] for x in NODES), (len(lossy.calls), cache_of("canvas-31")))
check("translator: ... and the Korean page is served", tr.canvas_page(31, shaL, "<html><body>" + "".join(f"<p>{x}</p>" for x in NODES) + "</body></html>") is not None)
shaE = canvas(32, "Short", [b"<html><body><p>Left menu follows the " + "\uBAA9\uC5C5".encode() + b"</p><p>Plain English paragraph here</p></body></html>"])
MIX = "\uC67C\uCABD \uBA54\uB274\uB97C mockup\uB300\uB85C \uB9CC\uB4E4\uAE4C\uC694"
shaM = canvas(33, "Mixed", ["<html><body><p>{}</p></body></html>".format(MIX).encode()])
fakeM = Fake(); translator(fakeM).canvas(33)
check("translator: a text node that is Korean with an English word in it is sent, so that page is marked done only when the word is rewritten", any("mockup" in c for c in fakeM.calls) and f"page:{shaM}" in cache_of("canvas-33")["strings"], (fakeM.calls, cache_of("canvas-33")))

# ---------------------------------------------------------------- 3  the raw address
from starlette.testclient import TestClient  # noqa: E402
from stackshot.web import app as _app  # noqa: E402
from stackshot.web.auth import signin as _signin  # noqa: E402
_signin._auth_mode = lambda: "off"
LANG = {"v": "ko"}
_real_lang = _app._request_lang
_app._request_lang = lambda request: LANG["v"]
tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
try:
    with TestClient(server.mcp.http_app(), base_url="https://board.example.org", raise_server_exceptions=False) as web:
        LANG["v"] = "ko"
        r_ko = web.get("/canvas/7/raw")
        r_orig = web.get("/canvas/7/raw", params={"lang": "en"})
        r_nocopy = web.get(f"/canvas/8/raw")
        r_old = web.get("/canvas/7/versions/20261203T000000.000000Z/raw")
        LANG["v"] = "en"
        r_en = web.get("/canvas/7/raw")
        # ---------------------------------------------------------------- 4  the client API
        c_ko = web.get("/client/canvases/7", params={"locale": "ko"}, headers=H)
        c_en = web.get("/client/canvases/7", params={"locale": "en"}, headers=H)
        c_abs = web.get("/client/canvases/7", headers=H)
        c_bad = web.get("/client/canvases/7", params={"locale": "fr"}, headers=H)
        c_8 = web.get("/client/canvases/8", params={"locale": "ko"}, headers=H)
        c_gone = web.get("/client/canvases/99", params={"locale": "ko"}, headers=H)
finally:
    _app._request_lang = _real_lang

check("raw: a Korean reader gets the Korean copy", r_ko.status_code == 200 and KO + " The team shipped the new board on Monday morning." in r_ko.text and HANGUL.search(r_ko.text), r_ko.text[:600])
tags = lambda s: re.findall(r"<[^>]*>", re.sub(r"<(?:style|script)[^>]*>.*?</(?:style|script)>", "", s, flags=re.S))
check("raw: its tags, style, script, pre and code are the stored page's", tags(r_ko.text) == tags(r_orig.text) and "Do not translate this block" in r_ko.text and "<code>make check --full</code>" in r_ko.text and 'var note = "Do not translate this";' in r_ko.text and "body{color:red}" in r_ko.text, r_ko.text)
check("raw: ?lang=en gives the page as stored", r_orig.status_code == 200 and not HANGUL.search(r_orig.text) and "on Monday morning." in r_orig.text, r_orig.text[:300])
check("raw: the page varies by the reader's sign-in (its language) and is never kept", all("Cookie" in r.headers.get("vary", "") and r.headers.get("cache-control") == "no-store" for r in (r_ko, r_orig, r_en, r_nocopy)), [(r.headers.get("vary"), r.headers.get("cache-control")) for r in (r_ko, r_en)])
check("raw: an English reader gets the page as stored, the same bytes", r_en.text == r_orig.text, r_en.text[:200])
check("raw: a page with no finished copy is English", r_nocopy.status_code == 200 and not HANGUL.search(r_nocopy.text) and "Nothing translated for this page yet" in r_nocopy.text, r_nocopy.text[:300])
check("raw: an older version with a finished copy of its own is served in Korean, with its own words", r_old.status_code == 200 and KO + " The team shipped the new board this week." in r_old.text and "Monday" not in r_old.text, r_old.text[:300])
j = c_ko.json()
check("client canvas: locale=ko gives the Korean title and page, the same keys", c_ko.status_code == 200 and sorted(j) == ["html", "number", "title"] and j["title"] == KO + " Quarterly report for the team" and KO + " The team shipped" in j["html"], j)
check("client canvas: the Korean page is the raw address's page", j["html"] == r_ko.text, (j["html"][:200], r_ko.text[:200]))
check("client canvas: en and absent are the English title and page", c_en.status_code == 200 and c_en.json() == c_abs.json() and c_en.json()["title"] == "Quarterly report for the team" and not HANGUL.search(c_en.json()["html"]) and c_en.json()["html"] == r_orig.text, c_en.text[:300])
check("client canvas: another locale is refused", c_bad.status_code == 400 and "locale" in c_bad.text, c_bad.text)
check("client canvas: a canvas with no copy is English whole, a missing one is 404", c_8.status_code == 200 and not HANGUL.search(c_8.json()["html"]) and c_8.json()["title"] == "Draft with no translation" and c_gone.status_code == 404, (c_8.text[:200], c_gone.status_code))

# ---------------------------------------------------------------- 5  the client item
NOW = time.time()
E = {"title": "Pick how the release goes out", "o1": "A: Ship it today", "o2": "B: Wait for the next window", "o3": "C: Ship it in two parts", "l1": "Fastest way, some risk remains",
     "l2": "Slowest way, the safest", "l3": "Middle way, two small changes", "w1": "Reading the release notes now", "a1": "Go with the first option please", "t1": "The question was sent to the owner"}
ASK5 = "Decide: ship today or wait"
rec = {"id": "5", "subject": E["title"], "description": "- A release\n- Ready to go\n- Done when it is out", "status": "open", "updated": NOW - 60, "state_updated": NOW - 60, "confirmed": NOW - 60,
       "metadata": {"project": "projects/alpha", "owner": "alpha-main", "needs": ["decision"], "ask": ASK5, "then": "alpha-main",
                    "options": [{"label": E["o1"], "line": E["l1"]}, {"label": E["o2"], "line": E["l2"]}, {"label": E["o3"], "line": E["l3"]}],
                    "work": [{"text": E["w1"], "at": NOW - 30, "state": "open"}], "answers": [{"ts": NOW - 20, "kind": "comment", "text": E["a1"], "via": "board", "files": [{"name": "x"}]}],
                    "timeline": [{"at": NOW - 10, "by": "alpha-main", "text": E["t1"]}]}}
(T / "store/a/5.json").write_text(json.dumps(rec), encoding="utf-8")
shown = {"Ship it today": "Ship K1", "Wait for the next window": "Wait K2", "Ship it in two parts": "Parts K3"}
ko_strings = {E["title"]: "TT", ASK5: "AK", "ship today or wait": "AP", E["l1"]: "L1", E["l2"]: "L2", E["l3"]: "L3", E["w1"]: "W1", E["a1"]: "A1", E["t1"]: "T1", **shown}
d = T / "state/translations/ko"; d.mkdir(parents=True, exist_ok=True)
(d / "a5.json").write_text(json.dumps({"strings": {tr.key(s): v for s, v in ko_strings.items()}, "tries": {}}), encoding="utf-8")
_s, en = ci.payload("a5")
check("item: English carries the options, work, answers and timeline", [o["label"] for o in en["options"]] == ["Ship it today", "Wait for the next window", "Ship it in two parts"] and en["options"][0]["line"] == E["l1"]
      and en["work"][0]["text"] == E["w1"] and en["answers"][0]["text"] == E["a1"] and en["timeline"][0]["text"] == E["t1"], en)
check("item: a row carries its plain fields and no nested one", en["answers"][0] == {"ts": rec["metadata"]["answers"][0]["ts"], "kind": "comment", "text": E["a1"], "via": "board"} and en["timeline"][0]["by"] == "alpha-main", en["answers"])
st, ko = ci.payload("a5", "ko")
check("item: ko gives the options' label and line, work, answers and timeline in Korean", st == 200 and [o["label"] for o in ko["options"]] == ["Ship K1", "Wait K2", "Parts K3"] and [o["line"] for o in ko["options"]] == ["L1", "L2", "L3"]
      and ko["work"][0]["text"] == "W1" and ko["answers"][0]["text"] == "A1" and ko["timeline"][0]["text"] == "T1" and ko["timeline"][0]["by"] == "alpha-main", ko)
check("item: an open decision with every string it shows stored is in Korean, its title and ask included", ko["title"] == "TT" and ko["ask"] == "AK", (ko["title"], ko["ask"]))
check("item: ko leaves the other fields as English carries them", {k: v for k, v in ko.items() if k not in ("options", "work", "answers", "timeline", "title", "ask")} == {k: v for k, v in en.items() if k not in ("options", "work", "answers", "timeline", "title", "ask")}, ko)
(d / "a5.json").unlink()
check("item: an item with no Korean stored is English whole", ci.payload("a5", "ko") == ci.payload("a5", "en"), ci.payload("a5", "ko"))
(T / "state/canvas/7/canvas.json").write_text((T / "state/canvas/7/canvas.json").read_text().replace('"item": "a1"', '"item": "a5"'))
check("item: the canvases' titles are Korean too", ci.payload("a5", "ko")[1]["canvases"][0]["title"] == KO + " Quarterly report for the team" and ci.payload("a5", "en")[1]["canvases"][0]["title"] == "Quarterly report for the team", ci.payload("a5", "ko")[1]["canvases"])

# ---------------------------------------------------------------- 6  translation off
shutil.rmtree(T / "state/translations")
turn(False)
fake4 = Fake()
w = tr.Watcher(make_model=lambda s: fake4)
pause = w.run_once()
check("off: the watcher sends nothing and writes nothing", not fake4.calls and not (T / "state/translations").exists() and pause > 0, (fake4.calls, pause))
try:
    LANG["v"] = "ko"
    _app._request_lang = lambda request: "ko"
    with TestClient(server.mcp.http_app(), base_url="https://board.example.org", raise_server_exceptions=False) as web:
        off_raw = web.get("/canvas/7/raw")
        off_cl = web.get("/client/canvases/7", params={"locale": "ko"}, headers=H)
finally:
    _app._request_lang = _real_lang
check("off: the raw address and the client read answer the stored English with no error", off_raw.status_code == 200 and off_raw.text == r_orig.text and off_cl.status_code == 200 and off_cl.json()["html"] == r_orig.text and off_cl.json()["title"] == "Quarterly report for the team", (off_raw.status_code, off_cl.status_code))
check("off: the item read answers English", ci.payload("a5", "ko")[1] == ci.payload("a5", "en")[1])
check("off: nothing was written by a read", not (T / "state/translations").exists())

# the watcher meets a canvas that is older than its first run, once after a start
import os as _os
canvas(34, "An old canvas with no Korean yet", [b"<html><body><p>This page was written before the translator was switched on</p></body></html>"])
for c in (T / "state/canvas").glob("*/canvas.json"):
    _os.utime(c, (time.time() - 90_000, time.time() - 90_000))
turn(True)
(T / "state/translations/ko").mkdir(parents=True, exist_ok=True)
(T / "state/translations/ko/watch.since").write_text(str(time.time() - 3600))
fakeW = Fake()
w = tr.Watcher(make_model=lambda s: fakeW)
for _ in range(3):
    w.run_once()
check("watcher: a canvas older than the first run, with no Korean page, is translated after a start", any("before the translator" in c for c in fakeW.calls) and any(k.startswith("page:") for k in cache_of("canvas-34").get("strings", {})), (len(fakeW.calls), cache_of("canvas-34")))
turn(False)

print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
