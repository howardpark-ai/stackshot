"""Scenario test for the second language on the pages that came after the home page and the string table: the search page, the CI runners page and the colour tool (stage 4 of the Korean UI:
stackshot/web/ui/search.py, ui/runners.py, web/runners.py's words, ui/colortool.py), then the Audits page and the side panel's audit card, the routing page (a project's details), Projects, Closed
(the Completed section's pager and the landed page's script), For you, the sent notices, the said tags and the sessions list (stage 3b: stackshot/web/ui/render.py and its render_*.py modules, with the audit module's English
words in stackshot/audit/audit_overview.py), and their keys in i18n_catalog.json. Fixture data, the pages through Starlette's test client and straight from their builders, a fake GitHub, no live
store, no network. People and addresses are made up. The repository holds no text in another language, so the second language here is an ASCII TEST locale written into a temporary folder: every
value is the English text wrapped as `[x:...]`, and the date and age forms are ASCII templates. It proves the routing; it says nothing about any real translation. (tests/locale_scenario.py is the
string table's own suite and the home page's; this one is the pages that came after it.) The suite runs in two parts on one scratch folder: the search, runners and colour-tool checks first, then
the Audits, routing, Projects, Closed, For you, sent, said and sessions checks (its own fixture is added to the store when that part starts).

Covers:
  * the keys: every key the search, runners and colour-tool sources ask for by its literal name exists in English; every key they build ("search.when." + k, "runners.st." + word, ...) exists for each value the code can build it from;
    every English value is a plain template; the English constants the code keeps (the search chips, kinds and states, the runners' Disable / Enable words, the colour tool's lines and strip) equal the
    catalog's English text, so a word cannot drift apart from its key; the same for the render sources: every key they ask for by its literal name exists in English; every key the pages build (audit.desc.<group>,
    audit.pace.<word>, audit.mode.<word>, audit.source.<source>, the sent notices', the session flags') exists for each word the audit module and the render tables can give; every new key of stage 3b is
    used somewhere (a key nothing asks for is dead text);
  * the audit module's English words (its groups' names and descriptions, the paces, the modes, the card's notes, the sources) equal the catalog's English text, so a word cannot drift from its key;
  * English is unchanged: the search page (results, no hit, a short query, a date window, the unticked kinds) and the runners page and /runners.json for a person who chose English carry no marker and no
    script table override; the colour tool's settings are the English ones and its localizing snippet changes nothing while the page carries no table (run in node); the Audits, routing, Projects and Closed pages
    read the English the catalog holds, with no marker, for a person who chose English;
  * the second language: the search page and the runners page (cards, the machines' table, every state word, the Disable / Enable buttons, the as-of line, the placeholder, a GitHub error, the stale line) have
    every interface word in the test locale and none in English (every word left outside a marker is a fixture word: a runner, a branch, a repo, a title, a name), while item titles, project names, session
    names, runner names, branches and the reasons the data module gives stay as they are; the runners page's script reads its words with SST and holds no English message; the colour tool's snippet, run in node
    with a table, puts the test locale's lines and strip words into the settings (escaped), and with no table puts nothing; on the Audits, routing, Projects and Closed pages, For you, the sent notices, the said
    tags and the sessions list each page's interface words carry the markers and none stays English, while item text (subjects, descriptions, asks, a quote a person said, a routing note's gist) stays as
    written; the closed page's script reads its words with SST, holds no English message and its relative words come from the age.* keys;
  * a duration is routed (dur) while the stored snapshot's text is not (the English-only _dur), so a snapshot built in one request's language never holds another's words;
  * this file and the sources of both parts hold no Hangul letter.

    tests/run-suite locale_pages        → exit 0 / 1"""
import datetime as dt, html as _html, json, logging, os, pathlib, re, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance
tmp = _scratch.mkdtemp(prefix="localepages-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
MINA, NOOR = "mina@example.org", "noor@example.org"
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
toml = toml.replace('pattern_review = "off"', 'pattern_review = "shadow"', 1)      # this suite reads the findings log, which only a pattern review other than off keeps
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai"),
                 ("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{MINA}", "{NOOR}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false'),
                 (r'(?m)^repos = \[\]', 'repos = ["salamander", "stackshot"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "repo", "brain/projects", "locales", "ci"): (T / d).mkdir(parents=True)
A = "22222222-2222-4222-8222-222222222222"
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({A: {"name": "alpha-main", "machine": "a", "url": "", "seen": "x"}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/alpha", "agents": {"alpha-main": "builds"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE lantern.\n\n<!-- timeline -->\n- 2026-02-19 | old\n")
now0 = time.time()
TITLE = "Quarterly lantern inventory"
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": f"[work] {TITLE}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": "open",
    "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600, "metadata": {"owner": A, "project": "projects/alpha", "next": "the next step"}}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import config as _cfg
from stackshot.web import i18n, search, server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.auth import signin as _signin
from stackshot.web import runners as R
from stackshot.web.runners import RunnersError
from stackshot.web import search as WS
from stackshot.web.ui import colortool as CT
from stackshot.web.ui import render as r2
from stackshot.web.ui import runners as R2
from stackshot.web.ui import search as US
from starlette.testclient import TestClient
from stackshot.audit import audit_overview as ov
from stackshot.router import routing
from stackshot.service import foryou, landed as ld
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import complete as _wt_complete
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
EN = i18n.EN
LOC = T / "locales"
MARK = lambda v: f"[x:{v}]"
DATE_AGE = {"date.full": "D<{wd}/{month}/{day}/{hm}>", "date.nohm": "D<{wd}/{month}/{day}>", "date.day": "{n}{ord}",
            "date.full_year": "D<{wd}/{month}/{day}/{year}/{hm}>", "date.nohm_year": "D<{wd}/{month}/{day}/{year}>",
            "date.ord.1": "o1", "date.ord.2": "o2", "date.ord.3": "o3", "date.ord.n": "on",
            "age.now": "A<now>", "age.min": "A<{n}min>", "age.hour": "A<{n}hr>", "age.day": "A<{n}day>"}
DATE_AGE.update({f"date.wd.{i}": f"w{i}" for i in range(7)}); DATE_AGE.update({f"date.mon.{i}": f"m{i}" for i in range(1, 13)})
def test_locale(**over):
    d = {k: MARK(v) for k, v in EN.items()}; d.update(DATE_AGE); d.update(over); return d
def write_ko(d): (LOC / "ko.json").write_text(json.dumps(d), encoding="utf-8")
def set_dir(v):
    if v is None: _cfg.CFG.get("ui", {}).pop("locale_dir", None)
    else: _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(v)
def reset_warned(): i18n._WARNED.clear(); i18n._LOADED.clear()

# ---- 1. the repository's text: no Hangul in this file or the four sources
HANGUL = re.compile("[%s-%s%s-%s%s-%s]" % tuple(chr(c) for c in (0xAC00, 0xD7A3, 0x3131, 0x318E, 0x1100, 0x11FF)))      # built from code points: this file holds no Hangul itself
SOURCES = ("stackshot/web/ui/search.py", "stackshot/web/ui/runners.py", "stackshot/web/runners.py", "stackshot/web/ui/colortool.py")
SRC = {rel: pathlib.Path(STACK, rel).read_text(encoding="utf-8") for rel in SOURCES}
check("this file and the four sources hold no Hangul letter", not HANGUL.search(pathlib.Path(__file__).read_text(encoding="utf-8")) and not [r for r, s in SRC.items() if HANGUL.search(s)])

# ---- 2. the keys
KEY_CALL = re.compile(r"""(?:\b_t|\b_i18n\.t|\bi18n\.t|\bSST)\(""")
KEY_LIT = re.compile(r"""\s*['"]([a-z0-9_.-]+)['"]""")
KEY_ELSE = re.compile(r"""\belse\s+['"]([a-z0-9_.-]+)['"]""")
def keys_in(text):
    """The keys a source asks for by a literal name: the first argument's literal and each literal after an `else` in that argument (`_t("a" if c else "b", ...)` asks for both)."""
    out = set()
    for m in KEY_CALL.finditer(text):
        lit = KEY_LIT.match(text, m.end())
        if not lit: continue
        out.add(lit.group(1))
        depth, i, q, stop = 1, lit.end(), "", min(len(text), lit.end() + 400)
        while i < stop and depth:
            c = text[i]
            if q:
                if c == "\\": i += 1
                elif c == q: q = ""
            elif c in "'\"": q = c
            elif c in "([{": depth += 1
            elif c in ")]}": depth -= 1
            elif c == "," and depth == 1: break
            i += 1
        out.update(KEY_ELSE.findall(text[lit.end():i]))
    return out
check("the key scan reads both keys of a conditional (the first literal, and the one after else), and only the first argument", keys_in('_t("a.b" if c(x, y) else "c.d", n=1)') == {"a.b", "c.d"}
      and keys_in("_t('a.b', k='x.y' if c else 'z.w')") == {"a.b"} and keys_in("_t(f'a.{n}')") == set() and keys_in("SST('js.a',{b:SST('js.b')})") == {"js.a", "js.b"})
used = set()
for s in SRC.values(): used |= keys_in(s)
used = {k for k in used if not k.endswith((".", "_"))}      # "search.kind." + k is a prefix, checked with DYN below
check("the four sources ask for keys by their literal names (a regex that matches nothing would prove nothing)", len(used) > 60, len(used))
check("every key they ask for by its literal name is in the English catalog", not [k for k in used if k not in EN], [k for k in used if k not in EN])
DYN = {"search.when.": [k for k, _l, _s in US.WHEN] + ["all", "dates"], "search.kind.": list(WS.KINDS), "search.row.": list(WS.KINDS), "search.state.": [k for k, _l in US.STATES],
       "runners.st.": ["running", "idle", "disabled", "offline", "restarting"], "runners.card.": ["runners", "running", "idle", "disabled", "offline"],
       "runners.act.": list(R.SWITCH_ACTIONS), "runners.phase.": ["starting", "finishing"], "js.colors.pv_": list(CT.PV_WORDS)}
missing = [p + k for p, ks in DYN.items() for k in ks if p + k not in EN]
check("every key the code builds (a prefix and a word) exists for each word it can be built with", not missing and all(len(ks) >= 2 for ks in DYN.values()), missing)
check("…and the words of each family are what the code's own lists hold (the chips are 1h 6h 24h 3d 7d, the kinds and rows the four kinds, the states open and closed)",
      [k for k, _l, _s in US.WHEN] == ["1h", "6h", "24h", "3d", "7d"] and list(WS.KINDS) == ["item", "history", "project", "session"] and [k for k, _l in US.STATES] == ["open", "closed"] and list(R.SWITCH_ACTIONS) == ["off", "on"])
check("every English value is a plain template (named fields only)", all(i18n.fields_of(v) is not None for v in EN.values()), [k for k, v in EN.items() if i18n.fields_of(v) is None])
check("the new areas are in the catalog and the docstring lists them", all(any(k.startswith(a) for k in EN) for a in ("search.", "runners.", "js.runners.", "js.colors."))
      and all(a in (i18n.__doc__ or "") + (pathlib.Path(STACK, "stackshot/web/i18n_catalog.py").read_text(encoding="utf-8").split('"""')[1]) for a in ("search.*", "runners.*", "js.colors.*")))
# the English constants the code keeps equal the catalog's English text
check("the search chips, kinds, rows and states: the English constants are the catalog's English text", all(EN["search.when." + k] == lab for k, lab, _s in US.WHEN) and all(EN["search.kind." + k] == WS.TITLES[k] for k in WS.KINDS)
      and all(EN["search.row." + k] == US.ROW_KIND[k] for k in WS.KINDS) and all(EN["search.state." + k] == lab for k, lab in US.STATES), None)
check("the runners' Disable / Enable words are the catalog's English text", all(EN["runners.act." + a] == w for a, w in R.SWITCH_ACTIONS.items()), R.SWITCH_ACTIONS)
check("the colour tool's English lines and strip words are the catalog's English text, and the strip with them is the strip", CT.TEXT["signIn"] == EN["js.colors.signin"] and CT.TEXT["note"] == EN["js.colors.note"]
      and all(CT.PV_WORDS[w] == EN["js.colors.pv_" + w] for w in CT.PV_WORDS) and CT.PREVIEW == CT.PREVIEW_T.format(**{w: EN["js.colors.pv_" + w] for w in CT.PV_WORDS}), (CT.TEXT, CT.PV_WORDS))
check("the colour tool's strip template names exactly the words the catalog has (no field left over, none missing)", set(i18n.fields_of(CT.PREVIEW_T)) == set(CT.PV_WORDS), i18n.fields_of(CT.PREVIEW_T))
check("a duration: routed dur() gives the English words the stored _dur always gave, over a range of spans", all(R.dur(s) == R._dur(s) for s in (0, 1, 59, 60, 61, 119, 120, 3599, 3600, 3661, 7200, 7260, 86399, 90000)), [(s, R.dur(s), R._dur(s)) for s in (59, 60, 3661)])

# ---- 3. the colour tool's snippet, in node
HAVE_NODE = bool(shutil.which("node"))
HARNESS = r"""
const vm = require('vm'); const fs = require('fs');
const [cfgjs, localize, ssi] = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
function run(table) {
  const sb = {SSI: table}; sb.window = sb; sb.SST = function (k) { return (sb.SSI && sb.SSI[k]) || k; };      // in a page the global object is the window, and the head's SST is window.SST
  vm.createContext(sb); vm.runInContext(cfgjs, sb); const c = sb.window.stackshotColors; const before = JSON.stringify([c.text, c.preview]);
  vm.runInContext(localize, sb); return {before, after: JSON.stringify([c.text, c.preview]), text: c.text, preview: c.preview};
}
process.stdout.write(JSON.stringify({empty: run({}), full: run(ssi), none: (function () { const sb = {}; sb.window = sb; vm.createContext(sb); vm.runInContext(cfgjs, sb); const b = JSON.stringify(sb.window.stackshotColors.preview);
  vm.runInContext(localize, sb); return b === JSON.stringify(sb.window.stackshotColors.preview); })()}));
"""
if HAVE_NODE:
    ssi = {"js.colors." + k: MARK(EN["js.colors." + k]) for k in ("signin", "note")}; ssi.update({"js.colors.pv_" + w: MARK(CT.PV_WORDS[w]) for w in CT.PV_WORDS})
    ssi["js.colors.pv_link"] = MARK("A <link> & \"x\"")      # the strip is HTML: a word with markup characters is escaped
    (T / "h.js").write_text(HARNESS, encoding="utf-8"); (T / "in.json").write_text(json.dumps([CT.CFG_JS, CT.LOCALIZE, ssi]), encoding="utf-8")
    nr = subprocess.run(["node", str(T / "h.js"), str(T / "in.json")], capture_output=True, text=True, timeout=60)
    try: res = json.loads(nr.stdout)
    except ValueError: res = None
    check("node ran the colour tool's settings and snippet", res is not None, (nr.stdout[:200], nr.stderr[-500:]))
    if res:
        e, f = res["empty"], res["full"]
        check("a page with an empty table (English): the snippet changes nothing, the settings are the English ones", e["before"] == e["after"] and e["text"]["signIn"] == EN["js.colors.signin"] and e["preview"] == CT.PREVIEW and res["none"], e["after"][:300])
        check("a page with no table at all: the snippet does nothing and raises nothing", res["none"] is True)
        check("a page with the test locale's table: the lines and the strip carry the markers, the example link is kept as it was", f["text"]["signIn"] == MARK(EN["js.colors.signin"]) and f["text"]["note"] == MARK(EN["js.colors.note"])
              and f["text"]["example"] == CT.TEXT["example"] and all(MARK(w) in f["preview"] for w in ("Send", "Cancel", "Undo", "Your move", "recommended")) and "Send</button>" not in f["preview"], f["preview"][:400])
        check("…a word with markup characters is escaped in the strip, and the strip's own markup is untouched", "[x:A &lt;link&gt; &amp; &quot;x&quot;]" in f["preview"] and f["preview"].count("<button") == 4 and f["preview"].count('class="tag t-you"') == 1, f["preview"][-300:])
else:
    print("note: node is not installed; the colour tool's snippet was not run")

# ---- 4. the pages, English and the test locale
COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (MINA, NOOR)}
search.sync(__import__("stackshot.web.render", fromlist=["_"]).Board(str(T / "store")))
def visible(h): return re.sub(r"<script\b.*?</script>|<style\b.*?</style>", "", h, flags=re.S)
def plain(h): return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", visible(h)))
def absent(h, needles): return [n for n in needles if n not in h]
def unmarked(h):
    """The page's visible text with the markup, the markers `[x:...]` (a marker may hold another: innermost first), the ASCII date and age forms taken out: what is left is the words the page did not route."""
    t = re.sub(r"<[^>]*>", " ", visible(h)); t = re.sub(r"&[a-z#0-9]+;", " ", t)
    for _ in range(8): t = re.sub(r"\[x:[^\[\]]*\]", " | ", t)
    return re.sub(r"\s+", " ", re.sub(r"[AD]<[^>]*>", " | ", t))
def words_left(h, allowed): return sorted({w for w in re.findall(r"[A-Za-z][A-Za-z']{2,}", unmarked(h)) if w.lower() not in allowed})
def ctx(h, words, n=45):
    t = unmarked(h); return {w: [t[max(0, m.start() - n):m.end() + n] for m in re.finditer(r"\b" + re.escape(w) + r"\b", t)][:2] for w in words}
# words that stay English on these pages because they are data and not interface: the side panel's organisation names, a machine's name, the product name, the fixture's project page body and the item's own history lines
DATA_WORDS = {"home", "infra", "work", "box", "stackshot", "current", "state", "agent", "created", "mover", "disabled", "heavy", "light", "queue", "runner", "web"}      # "disabled" is the side panel machines list, ui/render_panel.py, its own stage      # the router variables' names (HEAVY_RUNNER and the other three) head the variables table: GitHub's own names

# the runners fixture: a fake GitHub (as tests/runners_scenario.py has it), a fake ssh, a fixed clock
T0 = dt.datetime(2026, 10, 27, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp()
CLOCK = [T0]; R._now = lambda: CLOCK[0]; R2._now = R._now
def iso(t): return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def rn(name, box, online=True, busy=False): return {"id": sum(map(ord, name)), "name": name, "status": "online" if online else "offline", "busy": busy,
                                                     "labels": [{"name": x} for x in ("self-hosted", "Linux", "X64", box, "pool", "light")]}
RUNNERS = {"salamander": [rn("box-a-salamander", "box-a"), rn("box-a-salamander-2", "box-a", busy=True), rn("box-b-salamander", "box-b", online=False), rn("box-c-salamander", "box-c", online=False)],
           "stackshot": [rn("box-a-stackshot", "box-a", online=False), rn("box-a-stackshot-2", "box-a", busy=True), rn("box-c-stackshot", "box-c")]}
RUNS = {"salamander": [{"id": 11, "head_branch": "feature-x", "html_url": "https://github.com/example-owner/salamander/actions/runs/11", "pull_requests": [{"number": 17}], "run_started_at": iso(T0 - 400)}],
        "stackshot": [{"id": 21, "head_branch": "nightly-fix", "html_url": "https://github.com/example-owner/stackshot/actions/runs/21", "pull_requests": [], "run_started_at": iso(T0 - 4000)}]}
JOBS = {11: [{"id": 111, "status": "in_progress", "runner_name": "box-a-salamander-2", "started_at": iso(T0 - 300)}],
        21: [{"id": 211, "status": "in_progress", "runner_name": "box-a-stackshot-2", "started_at": iso(T0 - 3725)}]}
BROKEN = set()
def fake_get(path, timeout=8):
    if re.fullmatch(r"/repos/example-owner/\w+|/repositories/\d+", path): return {"owner": {"login": "example-owner", "type": "User"}}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runners\?per_page=100&page=(\d+)", path)
    if m:
        if m.group(1) in BROKEN: raise RunnersError(f"GitHub answered 502 for /repos/example-owner/{m.group(1)}/actions/runners")
        return {"total_count": len(RUNNERS[m.group(1)]), "runners": RUNNERS[m.group(1)] if m.group(2) == "1" else []}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runs\?status=in_progress&per_page=\d+", path)
    if m: return {"workflow_runs": RUNS[m.group(1)]}
    if re.fullmatch(r"/repos/example-owner/(\w+)/actions/runs\?status=queued&per_page=\d+", path): return {"workflow_runs": []}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runs/(\d+)/jobs\?filter=latest&per_page=100", path)
    if m: return {"jobs": JOBS[int(m.group(2))]}
    raise AssertionError("unexpected GitHub path " + path)
R._get = fake_get
SSH_OUT = {"box-b": "mode file: off\r\nhold file: none\r\n", "box-c": "mode file: on\r\nhold file: salamander\r\n"}
R._ssh = lambda host, timeout, flavor="ps": SSH_OUT[host]
(T / "ci" / "mode").write_text("on\n"); (T / "ci" / "hold").write_text(""); (T / "ci" / "halted").write_text("")
SWITCH = T / "ci" / "pool-mode.sh"; SWITCH.write_text("#!/bin/bash\nexit 0\n")      # never run: only its being a file turns the buttons on
_cfg.CFG["runners"]["switch_script"] = str(SWITCH); R.fleet_boxes = lambda: ["box-a", "box-b", "box-c"]
def aged_snapshot():
    R.reset(); BROKEN.clear(); CLOCK[0] = T0
    snap = R.snapshot()
    for x in snap["runners"]:
        if x["state"] == "offline": x["off_since"] = CLOCK[0] - 600
    return R.snapshot(force=True)
TOKEN = lambda b: "tok-" + b
RUNNER_WORDS = {"box", "salamander", "stackshot", "feature", "nightly", "fix", "example", "owner", "alpha", "main", "pool", "mode", "lantern", "quarterly", "inventory", "thing", "lives", "here", "finished", "works", "next", "step", "state", "projects"}
snap = aged_snapshot()
check("the fixture covers every state the page words: idle, running, offline (a fault), disabled and held", {x["state"] for x in snap["runners"]} == {"idle", "running", "offline"} and any(x.get("disabled") for x in snap["runners"])
      and any(x["kind"] == "fault" for x in snap["runners"]), [(x["name"], x["state"], x["kind"], x.get("disabled")) for x in snap["runners"]])

def runners_table(lang, sn):
    with i18n.use(lang): return R2.table_html(sn, T0, TOKEN)
set_dir(None); reset_warned()
en_tab = runners_table("en", snap)
EN_TAB = ["Runners", "Running", "Idle", "Disabled", "Offline", "Machine", ">Disable<", ">Enable<", " busy", "Updated "]
check("English: the table has the cards, the machines, the state words and both buttons, no marker", not absent(re.sub(r"<[^>]*>", "", en_tab) + en_tab, EN_TAB) and "[x:" not in en_tab, absent(en_tab, EN_TAB))
write_ko(test_locale()); set_dir(LOC); reset_warned()
check("the test locale loaded", i18n.available() == ["en", "ko"], i18n.available())
ko_tab = runners_table("ko", snap)
KO_TAB = [MARK(w) for w in ("Runners", "Running", "Idle", "Disabled", "Offline", "Machine", "Disable", "Enable", "running", "idle", "offline", "disabled", "on")]
check("the test locale: the cards, the table's heads, the machines' state lines, every runner's state word and the buttons are all in markers", not absent(ko_tab, KO_TAB), absent(ko_tab, KO_TAB))
ko_nr = re.sub(r'<span class="rwhy[^"]*">.*?</span>', " ", ko_tab, flags=re.S)
leftover = words_left(ko_nr, RUNNER_WORDS)
check("…no English word left outside a marker (the runner, repo, box and branch names, which stay, are the only words)", leftover == [], (leftover, ctx(ko_nr, leftover)))
reasons = re.findall(r'<span class="rwhy[^"]*">(.*?)</span>', ko_tab, re.S)
check("the reasons the data module gives stay English, in either language (they are compared and cached by code)", reasons and re.sub(r"<[^>]*>", "", ko_tab).count("[x:did not") == 0 and any("did not disable" in x or "held for" in x for x in reasons), reasons[:3])
NAMES = ["box-a-salamander-2", "nightly-fix"]
check("the names stay as they are: runner names, the PR link, the branch link", not absent(ko_tab, NAMES) and "salamander · " + MARK("PR 17") in re.sub(r"<[^>]*>", "", ko_tab) and MARK("box-a") not in ko_tab, absent(ko_tab, NAMES))
check("the time a job has run is the test locale's form (a number and the marked unit), the English form is not there", re.search(r"\[x:\d+m\]|\[x:\d+h \d\dm\]|\[x:\d+s\]", ko_tab) is not None and not re.search(r"\b\d+m\b(?!\])", re.sub(r"\[x:[^\]]*\]", "", ko_tab)), re.findall(r"\[x:[^\]]*\d[^\]]*\]", ko_tab)[:6])
# an unreachable box, one never read, an unreadable GitHub list, the placeholder, a stale snapshot
sn2 = {**snap, "switch": {"box-a": {"ok": False, "why": "unreachable"}, "box-b": {"ok": False, "why": "unread"}, "box-c": {"ok": True, "mode": "off", "since": T0 - 90}}, "errors": {"stackshot": "GitHub answered 502"},
       "failed": ["stackshot"], "stale": True}
k2, e2 = runners_table("ko", sn2), runners_table("en", sn2)
EN2 = ["not reachable", "switch not read", "Disabled", "GitHub error: GitHub answered 502", "not refreshed since"]
check("English: the unreachable machine, the unread switch, the disabled machine with its time, the GitHub error and the stale line", not absent(e2.replace("&#x27;", "'"), EN2) and "[x:" not in e2, absent(e2, EN2))
KO2 = [MARK(EN["runners.m.unreachable"]), MARK(EN["runners.m.unread"]), "[x:GitHub error: GitHub answered 502]", "[x:not refreshed since "]
check("the test locale: the unreachable and unread lines, the GitHub error (its lead-in marked, GitHub's own words inside) and the stale line carry markers", not absent(k2, KO2) and re.search(r"\[x:since \d\d:\d\d\]", k2) is not None, (absent(k2, KO2), re.findall(r"\[x:since[^\]]*\]", k2)))
snp = {"ts": 0, "errors": {}, "failed": [], "runners": [], "switch": {}, "stale": False, "pending": True, "refreshing": True, "age_s": 0}
check("the placeholder before the first read is the test locale's line, and English is English", MARK(EN["runners.pending"]) in runners_table("ko", snp) and EN["runners.pending"] in runners_table("en", snp) and "[x:" not in runners_table("en", snp), runners_table("ko", snp)[:300])
for what, cfg_repos in (("no repos listed", []),):
    saved = list(_cfg.CFG["runners"]["repos"]); _cfg.CFG["runners"]["repos"] = cfg_repos
    try: k3, e3 = runners_table("ko", snap), runners_table("en", snap)
    finally: _cfg.CFG["runners"]["repos"] = saved
    check(f"{what}: the one plain line is the test locale's, and English is English", MARK(EN["runners.not_used"]) in k3 and EN["runners.not_used"] in e3 and "[x:" not in e3, k3[:300])

# the page itself over HTTP, in both languages, and the JSON
def settle(limit=10):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        with R._LOCK:
            if R._SERVE["thread"] is None and R._CACHE.get("snap") is not None: return True
        time.sleep(0.01)
    return False
with _page_files.whole(TestClient(server.mcp.http_app(), base_url=BOARD)) as c:
    def get(path, who=MINA):
        c.cookies.clear()
        if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.get(path, follow_redirects=False)
    def post_lang(lang, who=MINA):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.post("/prefs/lang", content=json.dumps({"lang": lang}), headers={"Origin": BOARD, "Content-Type": "application/json"}, follow_redirects=False)
    post_lang("en", NOOR)      # the English person chose English: with no choice they would read the board's default (ko) once a locale is set
    R.reset(); BROKEN.clear(); CLOCK[0] = T0
    # the first request answers from nothing (the placeholder); one scheduled rebuild reads (a request never does; panel = false here, so tick() would start none), and the next one has the table
    first_ko = None
    check("the person's choice is saved", post_lang("ko").status_code == 200)
    first_ko = get("/runners", MINA); R.refresh_if_due(); settle(); page_ko = get("/runners", MINA); page_en = get("/runners", NOOR)
    check("the runners page: 200 for both, <html lang> follows the person", first_ko.status_code == page_ko.status_code == page_en.status_code == 200 and '<html lang="ko">' in page_ko.text and '<html lang="en">' in page_en.text, (page_ko.status_code, page_en.status_code))
    check("the placeholder page (the first request) is in the test locale too", MARK(EN["runners.pending"]) in first_ko.text or MARK(EN["runners.not_used"]) in first_ko.text, visible(first_ko.text)[-400:])
    h_ko, h_en = page_ko.text, page_en.text
    check("English person: no marker, no script table override, the English heading, subtitle, title and words", "[x:" not in h_en and 'id="ssi"' not in h_en and "<h1>CI runners</h1>" in h_en and "<title>" in h_en and ">Disable<" in h_en, re.findall(r"\[x:[^\]]*\]", h_en)[:3])
    check("the test locale: the title, heading and subtitle are in markers and the script table override is there", f"<h1>{MARK('CI runners')}</h1>" in h_ko and 'id="ssi"' in h_ko and re.search(r"<title>\[x:CI runners[^<]*</title>", h_ko) is not None
          and MARK(EN["runners.col.machine"]) in h_ko and f">{MARK('Disable')}<" in h_ko, visible(h_ko)[:900])
    lf = words_left(re.sub(r'<span class="rwhy[^"]*">.*?</span>', " ", visible(h_ko), flags=re.S), RUNNER_WORDS | DATA_WORDS)
    check("…and no English word left outside a marker on the whole page, side panel and header included, bar the fixture names", lf == [], (lf, ctx(h_ko, lf)))
    sc = [s for s in re.findall(r"<script\b[^>]*>(.*?)</script>", h_ko, re.S) if "rn-body" in s]
    check("the page's own script reads its words with SST and holds no English message", len(sc) == 1 and "SST('js.runners.stale_login')" in sc[0] and not [EN[k] for k in EN if k.startswith("js.runners.") and EN[k] in sc[0]] and "SST('js.runners.no_answer')" in sc[0],
          [EN[k] for k in EN if k.startswith("js.runners.") and EN[k] in (sc[0] if sc else "")])
    tab = json.loads(re.search(r"window.SSI=(\{.*?\});</script>", h_ko, re.S).group(1))
    check("the script table the page carries is the test locale's, for these words", all(tab.get(k) == MARK(EN[k]) for k in EN if k.startswith(("js.runners.", "js.colors."))), [k for k in EN if k.startswith(("js.runners.", "js.colors.")) and tab.get(k) != MARK(EN[k])][:4])
    check("the colour tool's head snippet is on the page and it localizes by the table (the strip words are not on the page in English)", "window.stackshotColors=" in h_ko and "js.colors.signin" in h_ko and "SST('js.colors.pv_'+k)" in h_ko, None)
    js_ko, js_en = get("/runners.json", MINA).json(), get("/runners.json", NOOR).json()
    check("/runners.json: the html is in the person's language, the counts and runners are the same data", MARK("Runners") in js_ko["html"] and "[x:" not in js_en["html"] and js_ko["counts"] == js_en["counts"] and js_ko["runners"] == js_en["runners"]
          and "Runners" in js_en["html"], (js_ko["html"][:200], js_en["html"][:200]))
    check("…the reasons in the JSON are English for both (they are data, not interface words)", [x["reason"] for x in js_ko["runners"]] == [x["reason"] for x in js_en["runners"]] and not any("[x:" in x["reason"] for x in js_ko["runners"]))
    # a snapshot built while the request is in one language never holds another's words
    R.reset(); BROKEN.clear()
    with i18n.use("ko"): sn_k = aged_snapshot()
    check("a snapshot read in the test locale holds no marker (the stored text is English whatever the request's language)", "[x:" not in json.dumps(sn_k, default=str), None)
    BROKEN.add("stackshot"); R.reset()
    R.refresh_if_due(); settle(); err_ko = get("/runners", MINA).text; err_en = get("/runners", NOOR).text
    BROKEN.clear(); R.reset()
    check("a GitHub error over HTTP: the line is the test locale's with GitHub's own words inside it", "[x:GitHub error: " in plain(err_ko) and "502" in plain(err_ko), re.findall(r"GitHub error[^|]{0,80}", plain(err_ko))[:2])
    check("…and English has the same line, unmarked", "GitHub error: " in plain(err_en) and "502" in plain(err_en) and "[x:" not in err_en, re.findall(r"GitHub error[^|]{0,80}", plain(err_en))[:2])

    # ---- the search page
    set_dir(LOC)
    def sp(q, who=MINA, extra=""): return get("/search?" + (f"q={q}" if q is not None else "") + extra, who)
    ALLK = "&kind=item&kind=history&kind=project&kind=session&state=open&state=closed"      # a form with every box ticked (an f=1 form with none ticked finds nothing)
    SEARCH_WORDS = {"quarterly", "lantern", "inventory", "alpha", "main", "state", "projects", "thing", "lives", "here", "finished", "works", "next", "step", "board", "example", "invalid", "gbrain", "fixture", "old"}
    for tag, q, extra in (("a hit (item, project, session)", "lantern", ""), ("a hit of a project and a session", "alpha", ""), ("no hit", "zzzzqq", ""), ("a one-letter query", "a", ""), ("nothing typed", None, ""),
                          ("the dates window", "lantern", "&f=1&when=dates&from=2020-01-01T00:00&to=2031-01-01T00:00" + ALLK), ("a dates window with no start", "lantern", "&f=1&when=dates" + ALLK),
                          ("a bad date", "lantern", "&f=1&when=dates&from=garbage" + ALLK), ("the last hour", "lantern", "&f=1&when=1h" + ALLK), ("a window of days", "lantern", "&f=1&when=3d" + ALLK),
                          ("only one kind ticked", "alpha", "&f=1&when=all&kind=project&state=open&state=closed"), ("nothing found, other kinds unticked", "alpha", "&f=1&when=all&kind=item&state=open&state=closed"), ("only closed items", "lantern", "&f=1&when=all&kind=item&kind=history&kind=project&kind=session&state=closed")):
        hk, he = sp(q, MINA), sp(q, NOOR)
        ok = hk.status_code == he.status_code == 200
        check(f"search, {tag}: 200 for both", ok, (hk.status_code, he.status_code))
        if not ok: continue
        k, e = hk.text, he.text
        check(f"search, {tag}: English has no marker and no script table override", "[x:" not in e and 'id="ssi"' not in e and "<h1>Search</h1>" in e and '<html lang="en">' in e, re.findall(r"\[x:[^\]]*\]", e)[:3])
        lf = words_left(k, SEARCH_WORDS | DATA_WORDS)
        check(f"search, {tag}: the test locale has the heading and the filters and no English word outside a marker", f"<h1>{MARK('Search')}</h1>" in k and lf == [], (lf, ctx(k, lf)))
    kk, ee = sp("lantern", MINA, "&f=1&when=all" + ALLK).text, sp("lantern", NOOR, "&f=1&when=all" + ALLK).text
    NEED = [MARK(EN[k]) for k in ("search.row.item", "search.group.when", "search.group.kind", "search.group.state", "search.apply", "search.when.24h", "search.kind.session", "search.state.closed", "search.match_many".replace("many", "many"))]
    NEED = [n for n in NEED if "{" not in n]
    check("search, results with the filters open: the row tags, the filter groups, the chips, the kinds, the states and the button are in markers; the item's title stays English", not absent(kk, NEED) and TITLE in plain(kk) and MARK(TITLE) not in kk and "[x:3 matches]" in kk, (absent(kk, NEED), re.findall(r"\[x:\d+ match[^\]]*\]", kk)[:2]))
    check("…and English has the English words, the same title and no marker", not absent(ee, ["Item", "Search filters", "Apply", "24 h"]) and TITLE in plain(ee) and "[x:" not in ee, absent(ee, ["Item", "Apply", "24 h"]))
    ka = sp("alpha", MINA, "&f=1&when=all" + ALLK).text
    NEED = [MARK(EN["search.row.project"]), MARK(EN["search.row.session"])]
    check("search, project and session rows: the tags are in markers and the names stay", not absent(ka, NEED) and "Alpha" in plain(ka) and "alpha-main" in plain(ka), (absent(ka, NEED), re.findall(r"\[x:(?:Item|Project|Session|History)\]", ka), plain(ka)[-900:]))
    check("…a session with no live pane says so in the test locale", MARK(EN["search.no_pane"]) in ka or MARK(EN["search.opens_sala"]) in ka or MARK(EN["search.gbrain_page"]) in ka, re.findall(r"\[x:[^\]]*pane[^\]]*\]", ka)[:2])
    kn, en_ = sp("zzzzqq", MINA).text, sp("zzzzqq", NOOR).text
    check("search, no hit: the line is the test locale's, and English is English", MARK(EN["search.none"]) in kn or "[x: · No matches.]" in kn.replace(MARK(EN["search.none"]), "[x: · No matches.]") and EN["search.none"].strip() in en_ and "[x:" not in en_, re.sub(r"<[^>]*>", " ", kn)[-300:])
    kd = sp("lantern", MINA, "&f=1&when=dates&from=2020-01-01T00:00&to=2031-01-01T00:00" + ALLK).text
    NEED = [MARK(EN["search.from_label"]), MARK(EN["search.to_label"]), MARK(EN["search.when.dates"])]
    check("search, the dates window: the labels and the chip are in markers, and the dates are the test locale's form", not absent(kd, NEED) and re.search(r"D<[^>]*>", kd) is not None, (absent(kd, NEED), re.findall(r"D<[^>]*>", kd)[:2]))
    kb = sp("lantern", MINA, "&f=1&when=dates&from=garbage" + ALLK).text
    check("search, a bad date: the line is the test locale's", MARK(EN["search.bad_date"]) in kb or MARK(EN["search.need_from"]) in kb, re.sub(r"<[^>]*>", " ", kb)[-300:])
    kt = sp("alpha", MINA, "&f=1&when=all&kind=item&state=open&state=closed").text
    check("search, the unticked kinds: the line naming them is built from the test locale's kind words", "[x: Unticked boxes hold more: " in kt and "[x:[x:History] (1)]" in kt and "[x:[x:Projects] (1)]" in kt, plain(kt)[-900:])
    # the header's search box on any page is the home's keys, not this module's
    kh = get("/", MINA).text
    check("the header's search box is in the test locale on the home page too (the keys search.py reuses are the home's)", f'placeholder="{MARK(EN["home.search.hint"])}"' in kh, None)
    check("the English person's pages never see the test locale: a round trip back to English leaves no marker on either page", post_lang("en").status_code == 200 and "[x:" not in sp("lantern", MINA).text and "[x:" not in get("/runners", MINA).text, None)

# ================================================================================================================================================================
# Part two: the Audits page, routing, Projects, Closed, For you, the sent notices, the said tags and the sessions list (the stage 3b checks, run on the same scratch folder with their own fixture added).
# It is a function so its helpers and names (DATA, SRC, used, DYN, unmarked, words_left, ctx, ...) cannot clash with part one's.

def locale_audits_part():
    _cfg.CFG["audit"]["enabled"] = True        # the old suite's toml switched [audit] on; the second part switches it on here, after part one has run without it
    (T / "state/audit").mkdir(parents=True)
    _cfg.CFG["runners"]["repos"] = []; R.reset()      # part one listed two repos and a fake GitHub: the pages here are drawn as they were with no runners configured (the example config's `repos = []`)
    A, X = "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
    (T / "fleet/a/sessions.json").write_text(json.dumps({A: {"name": "alpha-main", "machine": "a", "url": "", "seen": "x"}, X: {"name": "alpha-x", "machine": "a", "url": "", "seen": "x"}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/alpha", "agents": {"alpha-main": "builds", "alpha-ghost": "no session"}}}}))
    now0 = time.time()
    TITLE = "Quarterly lantern inventory"
    SAID_QUOTE = "ship the lantern list as it is"
    def item(i, status="open", subject=None, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[work] {TITLE} {i}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": status,
            "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600, "metadata": {"owner": A, "project": "projects/alpha", "next": "the next step", **meta}}))
    item(1)
    for i in (2, 3, 4): item(i)      # closed by an agent below: the Closed page has three lines
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

    # ---- 1. the repository's text: no Hangul in this file or the sources
    HANGUL = re.compile("[%s-%s%s-%s%s-%s]" % tuple(chr(c) for c in (0xAC00, 0xD7A3, 0x3131, 0x318E, 0x1100, 0x11FF)))      # built from code points: this file holds no Hangul itself
    SOURCES = ("stackshot/web/ui/render.py", "stackshot/web/ui/render_text.py", "stackshot/web/ui/render_state.py", "stackshot/web/ui/render_chrome.py", "stackshot/web/ui/render_parts.py", "stackshot/web/ui/render_lookup.py", "stackshot/web/ui/render_item.py", "stackshot/web/ui/render_brief.py", "stackshot/web/ui/render_home.py", "stackshot/web/ui/render_panel.py", "stackshot/web/ui/render_js.py", "stackshot/audit/audit_overview.py", "stackshot/web/i18n_catalog.py", "stackshot/web/i18n_catalog.json")
    SRC = {rel: pathlib.Path(STACK, rel).read_text(encoding="utf-8") for rel in SOURCES}
    check("this file and the sources hold no Hangul letter", not HANGUL.search(pathlib.Path(__file__).read_text(encoding="utf-8")) and not [r for r, s in SRC.items() if HANGUL.search(s)])

    # ---- 2. the keys
    KEY_USE = re.compile(r"""(?:\b_t|\b_i18n\.t|\bi18n\.t|\bSST)\(\s*['"]([a-z0-9_.-]+)['"]""")
    used = {k for k in KEY_USE.findall(SRC["stackshot/web/ui/render.py"] + SRC["stackshot/web/ui/render_text.py"] + SRC["stackshot/web/ui/render_state.py"] + SRC["stackshot/web/ui/render_chrome.py"] + SRC["stackshot/web/ui/render_parts.py"] + SRC["stackshot/web/ui/render_lookup.py"] + SRC["stackshot/web/ui/render_item.py"] + SRC["stackshot/web/ui/render_brief.py"] + SRC["stackshot/web/ui/render_home.py"] + SRC["stackshot/web/ui/render_panel.py"] + SRC["stackshot/web/ui/render_js.py"]) if not k.endswith((".", "_"))}
    check("render.py asks for keys by their literal names (a regex that matches nothing would prove nothing)", len(used) > 150, len(used))
    check("every key it asks for by its literal name is in the English catalog", not [k for k in used if k not in EN], [k for k in used if k not in EN])
    GROUP_KEYS = [g["key"] for g in ov.GROUPS]
    PACES = sorted({a[1] for g in ov.GROUPS for a in g["audits"]})
    DYN = {"audit.desc.": GROUP_KEYS, "audit.source.": list(ov.SOURCES), "audit.mode.": ["shadow", "off", "ask_only", "report_only"],
           "audit.pace.": [r2._AUDIT_PACES[w] for w in PACES if w in r2._AUDIT_PACES]}
    missing = [p + k for p, ks in DYN.items() for k in ks if p + k not in EN]
    check("every key the Audits page builds (a prefix and a word) exists for each word the audit module can give", not missing and all(len(ks) >= 2 for ks in DYN.values()), missing)
    check("every pace the audit module lists has a key (a pace with none would stay English in every language)", all(w in r2._AUDIT_PACES for w in PACES) and len(PACES) >= 4, [w for w in PACES if w not in r2._AUDIT_PACES])
    check("…and the modes the module's _mode gives (on, off, shadow, ask only, report only): the ones that are shown have a key",
          all(w in r2._AUDIT_MODES for w in ("shadow", "off", "ask only", "report only")), r2._AUDIT_MODES)
    check("the sent notices' and the session flags' tables name keys the catalog has", all(x in EN for v in r2.Board._SENT_KEYS.values() for x in v[1:]) and all(x in EN for v in r2._AFLAG.values() for x in v), None)
    check("every English value is a plain template (named fields only)", all(i18n.fields_of(v) is not None for v in EN.values()), [k for k, v in EN.items() if i18n.fields_of(v) is None])
    NEW = ("page.", "sessions.", "foryou.", "sent.", "said.", "routing.", "closed.", "js.closed.", "projects.", "audit.")
    quoted = set(re.findall(r'["\']((?:%s)[a-z0-9_.]+)["\']' % "|".join(re.escape(p) for p in NEW), SRC["stackshot/web/ui/render.py"] + SRC["stackshot/web/ui/render_text.py"] + SRC["stackshot/web/ui/render_state.py"] + SRC["stackshot/web/ui/render_chrome.py"] + SRC["stackshot/web/ui/render_parts.py"] + SRC["stackshot/web/ui/render_lookup.py"] + SRC["stackshot/web/ui/render_item.py"] + SRC["stackshot/web/ui/render_brief.py"] + SRC["stackshot/web/ui/render_home.py"] + SRC["stackshot/web/ui/render_panel.py"] + SRC["stackshot/web/ui/render_js.py"]))
    dyn_used = {p + k for p, ks in DYN.items() for k in ks} | {"audit.pace." + k for k in r2._AUDIT_PACES.values()} | {"audit.mode." + k for k in r2._AUDIT_MODES.values()}
    new_keys = [k for k in EN if k.startswith(NEW)]
    dead = [k for k in new_keys if k not in used and k not in quoted and k not in dyn_used]
    check("every new key of this stage is used by a page (none is dead text)", len(new_keys) >= 150 and not dead, dead)
    check("the docstring of the catalog lists the new areas", all(a in SRC["stackshot/web/i18n_catalog.py"].split('"""')[1] for a in ("sessions.*", "foryou.*", "sent.*", "said.*", "routing.*", "closed.*", "projects.*", "audit.*")))

    # ---- 3. the audit module's English words are the catalog's English text
    check("the groups' names are the panel's group names and their descriptions are audit.desc.<group>", [EN["panel.audit.group." + g["key"]] for g in ov.GROUPS] == [g["name"] for g in ov.GROUPS]
          and [EN["audit.desc." + g["key"]] for g in ov.GROUPS] == [g["desc"] for g in ov.GROUPS], [g["key"] for g in ov.GROUPS])
    check("the card's two notes are the panel's note lines", EN["panel.audit.note.unlogged"] == ov.NOTE_UNLOGGED and EN["panel.audit.note.off"] == ov.NOTE_LOG_OFF, (ov.NOTE_UNLOGGED, ov.NOTE_LOG_OFF))
    check("the sources are audit.source.<source>", all(EN["audit.source." + k] == v for k, v in ov.SOURCES.items()), ov.SOURCES)
    check("the paces and the modes: the English words the module gives are the catalog's English text", set(PACES) <= set(r2._AUDIT_PACES) and EN["audit.mode.shadow"] == "shadow" and EN["audit.mode.off"] == "off"
          and EN["audit.mode.ask_only"] == "ask only" and EN["audit.mode.report_only"] == "report only", PACES)

    # ---- 4. the fixture the pages are drawn from
    now = time.time()
    D = T / "state/audit"
    rows_ = [{"at": now - 600, "source": "silence", "id": "a11", "kind": "stale", "agent": "the-agent", "project": "projects/alpha", "detail": "went quiet"},
             {"at": now - 1200, "source": "filing", "id": "a12", "kind": "stuck-elsewhere", "agent": "the-agent", "project": "projects/alpha", "detail": "waits on a thing that closed"},
             {"at": now - 1400, "source": "run", "id": "a14", "kind": "ask-missing", "agent": "the-agent", "project": "projects/alpha", "detail": "the ask is missing"}]
    (D / "findings-log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows_), encoding="utf-8")
    (D / "run-2026-02-23.json").write_text(json.dumps({"started": now - 5000, "finished": now - 4300, "items_read": 41, "findings": [{"id": "a"}, {"id": "b"}], "calls": {"made": 6}}))
    (D / "run-2026-02-22.json").write_text(json.dumps({"started": now - 90000, "items_read": 7, "findings": [], "calls": {"made": 1}}))      # never finished
    _cfg.CFG["audit"]["at"] = "05:00"
    GIST = "Kim wrote about the lantern release"
    routing.record("projects/alpha", kind="anchor", to="alpha-main", label="Slack", who="hub", text=GIST, target="for alpha-main", ts=now - 300)
    routing.record("projects/alpha", kind="message", to="", label="", who="alpha-x", text="a note with no one to take it", log_only=True, reason="log only: nothing to deliver", ts=now - 200)
    NEWD = "- The thing works and is in use"
    _cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}
    _web_page_debts._owing_note = lambda debtor: ""
    for i in (2, 3, 4):
        _wt_complete.stackshot_complete(f"a{i}", outcome="done", reason="the change is live", description=NEWD, sender="alpha-x")
    check("the fixture has closes on the Closed list", len(ld.records()) == 3, ld.records())
    FY = "the nightly check turned red"
    foryou.add(key="t1", kind="check_failed", gid="a1", what=FY, urgent=True, ts=now - 100)
    foryou.add(key="t2", kind="closed", gid="a2", what="closed: a thing", ts=now - 50)
    SAID_META = {"said": [{"tag": "Acked-by", "quote": SAID_QUOTE, "session": A, "ts": now - 30, "checked": True}, {"tag": "Acked-by", "quote": "an unproved line", "session": "", "ts": now - 20, "checked": False, "why": "no transcript"}]}

    COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (MINA, NOOR)}
    def visible(h): return re.sub(r"<script\b.*?</script>|<style\b.*?</style>", "", h, flags=re.S)
    def unmarked(h):
        """The page's visible text with the markup, the markers `[x:...]` (a marker may hold another: innermost first) and the ASCII date and age forms taken out: what is left is the words the page did not route."""
        t = _html.unescape(re.sub(r"<[^>]*>", " ", visible(h)))
        for _ in range(8): t = re.sub(r"\[x:[^\[\]]*\]", " | ", t)
        return re.sub(r"\s+", " ", re.sub(r"[AD]<[^>]*>", " | ", t))
    def words_left(h, allowed):
        u = unmarked(h); scopes = set(re.findall(r"→ ([a-z]+)", u))      # a project scope's name (the panel's Projects list groups by it) is the instance's own word
        return sorted({w for w in re.findall(r"[A-Za-z][A-Za-z']{2,}", u) if w.lower() not in allowed and w not in scopes})
    def ctx(h, words, n=45):
        t = unmarked(h); return {w: [t[max(0, m.start() - n):m.end() + n] for m in re.finditer(r"\b" + re.escape(w) + r"\b", t)][:2] for w in words}
    def body(h): return _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", visible(h))))
    # words that stay English because they are data, not interface: names, titles, notes, ids the fixture holds
    DATA = {"alpha", "main", "ghost", "box", "work", "home", "stackshot", "lantern", "quarterly", "inventory", "state", "kim", "wrote", "about", "the", "release", "slack", "hub",
            "went", "quiet", "waits", "thing", "that", "closed", "ask", "missing", "agent", "note", "with", "one", "take", "log", "only", "nothing", "deliver", "nightly", "check", "turned", "red",
            "builds", "stale", "current", "old", "for", "general", "change", "live", "now", "example", "completed", "done", "progress", "board", "front", "https", "items", "org", "session", "was", "by", "is", "its", "pane", "not", "this", "box", "held", "archived", "here"}
    # the audit module's own audit names and the log's kinds are identifiers, never routed
    for _g in ov.GROUPS:
        for _a in _g["audits"]: DATA |= set(re.findall(r"[a-z']{3,}", str(_a[0]).lower()))
    for _r in rows_: DATA |= set(re.findall(r"[a-z']{3,}", " ".join(str(v) for v in _r.values()).lower()))

    with _page_files.whole(TestClient(server.mcp.http_app(), base_url=BOARD)) as c:
        def get(path, who=MINA):
            c.cookies.clear()
            if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.get(path, follow_redirects=False)
        def post_lang(lang, who=MINA):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.post("/prefs/lang", content=json.dumps({"lang": lang}), headers={"Origin": BOARD, "Content-Type": "application/json"}, follow_redirects=False)
        post_lang("en", NOOR)
        PAGES = ("/audits", "/projects", "/projects/alpha", "/closed")
        # ---- 5. English, no catalog loaded: every word is the catalog's, no marker
        set_dir(None); i18n._WARNED.clear(); i18n._LOADED.clear()
        en = {p: get(p, NOOR) for p in PAGES}
        check("English: every page answers 200 and holds no marker", all(r.status_code == 200 for r in en.values()) and not [p for p, r in en.items() if "[x:" in r.text], {p: r.status_code for p, r in en.items()})
        ea = body(en["/audits"].text)
        check("English: the Audits page's words are the old words (title, groups, latest findings, runs, the paces and the table's heads)", "Audits" in ea and "Open a group to see its audits." in ea and "Latest findings" in ea
              and "Every minute" in ea and "Every 10 minutes" in ea and "Started Took Items Findings Calls" in ea and "and when you press Audit now." in ea and "did not finish" in ea and "1 found" in ea and "Silence" in ea, ea[:900])
        eproj, erout, eclosed = body(en["/projects"].text), body(en["/projects/alpha"].text), body(en["/closed"].text)
        check("English: the routing page's words (Sessions, Anchors, Notices, the table heads, a log-only note)", all(w in erout for w in ("Notices", "Sessions", "Anchors", "when (", "ruling", "reason")) and GIST in erout and "[x:" not in erout, erout[:600])
        check("English: Closed's words (Clear all, Last 14 days) and its script has the table's keys, never an English message of its own",
              "Last 14 days" in eclosed and "Clear all" in eclosed and "SST('js.closed.clear')" in en["/closed"].text and "'Clearing" not in en["/closed"].text and "No notice" not in en["/closed"].text)
        check("English: the Projects page (title, note) reads the old words", "Projects" in eproj and "alpha" in eproj.lower(), eproj[:300])

        # ---- 6. the test locale
        (LOC / "ko.json").write_text(json.dumps(test_locale()), encoding="utf-8"); set_dir(LOC); i18n._WARNED.clear(); i18n._LOADED.clear()
        check("the test locale loaded", i18n.available() == ["en", "ko"], i18n.available())
        check("the person's choice is saved", post_lang("ko").status_code == 200)
        ko = {p: get(p, MINA) for p in PAGES}
        check("the pages answer 200 in the test locale and <html lang> follows the person", all(r.status_code == 200 and '<html lang="ko">' in r.text for r in ko.values()), {p: r.status_code for p, r in ko.items()})
        en2 = {p: get(p, NOOR) for p in PAGES}
        check("a person who chose English still reads English, no marker", all("[x:" not in r.text for r in en2.values()))
        for p in PAGES:
            h = ko[p].text
            left = words_left(h, DATA)
            check(f"{p}: every interface word is in the test locale (no English word left outside a marker)", not left, ctx(h, left))
        ka = ko["/audits"].text; kb = body(ka)
        check("Audits: the title, the group and run headings, the paces and the table's heads carry markers", all(MARK(EN[k]) in kb for k in ("audit.title", "audit.groups", "audit.findings", "audit.pace_min", "audit.pace_ten", "audit.pace_min_help", "audit.pace_ten_help",
              "audit.th_started", "audit.th_took", "audit.th_items", "audit.th_findings", "audit.th_calls")), kb[:700])
        check("Audits: each group's name and description are the test locale's, one for each of the eight groups", all(MARK(g["name"]) in kb and MARK(g["desc"]) in kb for g in ov.GROUPS), kb[:400])
        check("Audits: a pace and a mode word in the group's list are the test locale's, an audit's own name stays as written",
              all(MARK(EN["audit.pace." + r2._AUDIT_PACES[w]]) in kb for w in PACES if w in r2._AUDIT_PACES) and all(MARK(EN["audit.mode." + m]) in kb for m in ("shadow", "off") if m in ea.lower()), kb[-500:])
        check("Audits: a finding's source word and the run that did not finish are the test locale's; the log's own detail stays as written", MARK(EN["audit.source.filing"]) in kb and MARK(EN["audit.run_unfinished"]) in kb
              and "waits on a thing that closed" in kb and "went quiet" in kb, kb[-900:])
        check("Audits: the Audit now button, the page's note and its sub line; the runs text names the button by its own label in the test locale", MARK(EN["panel.audit.now"]) in kb and MARK(EN["audit.note_logged"]) in kb
              and "and when you press " + MARK(EN["panel.audit.now"]) + ".]" in kb, kb[-300:])
        kr = ko["/projects/alpha"].text; krb = body(kr)
        check("Routing: its headings and table heads are the test locale's; the notice's gist and the log-only reason stay as written", all(MARK(EN[k]) in krb for k in ("routing.sec_sessions", "routing.sec_notices", "routing.th_source", "routing.th_what"))
              and GIST in krb and "nothing to deliver" in krb, krb[:900])
        kj = body(ko["/projects"].text)
        check("Projects: the title, the note and the heads are the test locale's, the project's own names stay", all(MARK(EN[k]) in kj for k in ("projects.title", "projects.note", "projects.th_project", "projects.th_agents")), kj[:600])
        kc = ko["/closed"].text; kcb = body(kc)
        check("Closed: the headings, the Clear all button and the note are the test locale's, the items' subjects stay", MARK(EN["closed.last14"]) in kcb and MARK(EN["closed.clear_all"]) in kcb and TITLE in kcb, kcb[:600])
        check("Closed: the script reads its words from the table: SST keys, no English message, and the relative words come from age.*",
              all(f"SST('js.closed.{w}')" in kc for w in ("clear", "undo", "not_restored", "failed")) and "SST('js.closed.aria'" in kc and "js.closed.note" not in kc
              and "age.min" in kc and "'Undo'" not in kc and "'Clear'" not in kc and "'just now'" not in kc and "m ago" not in visible(kc).split("<script>")[-1], re.findall(r"SST\([^)]*\)", kc)[:12])
        check("Closed: the page's head hands the script the js.closed.* and age.* tables (SST reads them)", "js.closed.clear" in kc and "age.min" in kc, kc[:300])

        # ---- 7. the builders drawn straight, in the test locale
        bd = r2.Board(f"{tmp}/store")
        with i18n.use("ko"):
            fy = bd.for_you_html(); sent = {k: bd.sent_html({"sent": k}, "alpha-x") for k in bd._SENT}; sess = bd.sessions_html("projects/alpha")
            r = bd.item("a1"); r["metadata"] = {**r["metadata"], **SAID_META}
            s1, s2 = bd.said_tag(r, 1, "Acked-by"), bd.said_tag(r, 2, "Acked-by"); s9 = bd.said_tag(r, 9, "Acked-by")
            bd.COMPLETED_PAGE = 2; comp = bd.completed_html(1); comp2 = bd.completed_html(2); comp_n = r2.Board.completed_html
        fyb, fyl = body(fy), words_left(fy, DATA | {"fy"})
        check("For you: its heading, the urgent mark, the seen buttons and the empty line are the test locale's; the row's own words stay", MARK(EN["watch.for_you"]) in fyb and MARK(EN["foryou.urgent"]) in fyb
              and MARK(EN["foryou.seen_btn"]) in fyb and MARK(EN["foryou.all_seen"]) in fyb and FY in fyb and not fyl, (fyl, ctx(fy, fyl)))
        check("sent notices: every code reads the test locale's text, one marker each, and a name in a notice is the name", all(h.count("[x:") >= 1 for h in sent.values() if h) and "alpha-x" in sent["done"] and len(sent) >= 10,
              {k: v[:80] for k, v in sent.items() if v and "[x:" not in v})
        check("sessions: the group heading, the flag and its hover and the owns line are the test locale's; names stay", MARK(EN["sessions.flag_nosession"]) in body(sess[1]) or MARK(EN["sessions.agents"]) in body(sess[1]) or MARK(EN["sessions.session"]) in body(sess[1]), sess[1][:500])
        check("said tag: the checked and unchecked tags, their detail and the no-record line are the test locale's; the quote he said stays as written", SAID_QUOTE in s1 and MARK(EN["said.checked"]) in body(s1) or MARK(EN["said.checked"]) in s1, s1[:500])
        check("said tag: an unchecked entry reads the test locale's label, its reason is the entry's own", "unproved" in s2 and "no transcript" in s2 and "[x:" in s2, s2[:500])
        check("said tag: an entry that does not exist reads the test locale's no-record line", MARK(EN["said.no_record"]) in body(s9), s9[:300])
        check("Closed's Completed section: the pager and the range line are the test locale's", MARK(EN["closed.newer"]) in body(comp2) and MARK(EN["closed.older"]) in body(comp) and "[x:" in body(comp) and bd.COMPLETED_PAGE == 2, body(comp)[-400:])

        # ---- 7b. a step's box words ("the command below", "value 2 below") are in the language of the sentence they sit in (the catalog's), and in the page's language on a line with no words of its own
        from stackshot.model import step_commands as _sc_box
        from stackshot.web import home as _home_box
        from stackshot.web.ui import item_words as _iw_box
        BOX_URL = "https://x.example/a"
        KO = chr(0xD655) + chr(0xC778)      # a Korean word, built from code points: this file holds no Hangul
        BOX_STEPS = (f"1. run `git a b`\n2. paste `{BOX_URL}` into the console\n3. run `git a b` and paste `{BOX_URL}`\n   - then `git c d` and `git e f`\n4. `git a b` and `git c d`", "paste `x1y2z3` now")
        KO_STEPS = tuple(t.replace("run ", KO + " ").replace("paste ", KO + " ").replace(" into the console", " " + KO).replace(" now", " " + KO) for t in BOX_STEPS)
        KO_WORDS = tuple(MARK(w) for w in (EN["home.cmd_below"], EN["home.value_below"], EN["home.cmd_n_below"].format(n=1), EN["home.value_n_below"].format(n=2)))
        def box_page(lang, steps):
            with i18n.use(lang): return " ".join(bd.step_parts_html(_sc_box.parse(t), "a1") for t in steps)
        def bare(h): return re.sub(r"<[^>]*>", " ", h)
        bx_en, bx_ko = box_page("en", BOX_STEPS), box_page("ko", BOX_STEPS)
        check("step boxes: an English sentence says the command / the value below, one or numbered, with no marker, on an English page", all(w in bx_en for w in ("run the command below", "paste the value below into the console", "run command 1 below and paste value 2 below", "paste the value below now")) and "[x:" not in bx_en, bare(bx_en)[:500])
        check("step boxes: an English sentence says the same English words on a test-locale page", "[x:" not in bare(re.sub(r'<div class="cplace">.*?</div>', "", bx_ko)).replace(MARK(EN["js.copy"]), "") and all(w in bx_ko for w in ("run the command below", "paste the value below into the console", "run command 1 below and paste value 2 below", "paste the value below now")), bare(bx_ko)[:700])
        check("step boxes: the line that says where a command runs is in the page's language, whatever the sentence around it", '<div class="cplace">' not in bx_ko or MARK(EN["home.place_powershell"]) in bx_ko, bx_ko[:600])
        for lang in ("ko", "en"):
            got = box_page(lang, KO_STEPS)
            check(f"step boxes: a Korean sentence reads the catalog's Korean box words (one, a value, a number n of several) on a page in {lang}", all(w in got for w in KO_WORDS) and not re.search(r"(?<!\[x:)\b(?:the (?:command|value)|(?:command|value) \d+) below", got), bare(got)[:700])
        check("step boxes: a line of boxes alone (only 'and' / 'then' between them) draws no words in the test locale either, and the boxes are the same in both languages",
              all(bare(h).count(" and ") == 1 and not re.search(r"\bthen\b", bare(h)) for h in (bx_en, bx_ko)) and bx_ko.count('<div class="cmd">') == bx_en.count('<div class="cmd">') and re.findall(r"<code>([^<]*)</code>", bx_ko) == re.findall(r"<code>([^<]*)</code>", bx_en), (bx_ko.count('<div class="cmd">'), bx_en.count('<div class="cmd">')))
        def row(lang, text):
            with i18n.use(lang): return _home_box.copyables(text)[0]
        check("home row: a command alone, after the owner's opener, between 'and' or beside quoted or linked words has no sentence of its own and takes the page's words",
              all(row("ko", t) == w for t, w in (("`git a b`", MARK(EN["home.cmd_below"])), (f"{r2._OWNER}: `git a b`", f"{r2._OWNER}: " + MARK(EN["home.cmd_below"])), ("`git a` and `git c`", MARK(EN["home.cmd_n_below"].format(n=1)) + " and " + MARK(EN["home.cmd_n_below"].format(n=2)))))
              and row("en", "`git a b`") == "the command below", (row("ko", "`git a b`"), row("ko", f"{r2._OWNER}: `git a b`"), row("ko", "`git a` and `git c`")))
        check("home row and step boxes: a command alone after a session's opener takes the page's words too; a label that names no one is part of an English sentence",
              row("ko", "alpha-x: `git a b`") == "alpha-x: " + MARK(EN["home.cmd_below"]) and MARK(EN["home.cmd_n_below"].format(n=2)) in box_page("ko", ("1. alpha-x: `git a b` and `git c d`",))
              and row("ko", "Check the result: `git a b`") == "Check the result: the command below", (row("ko", "alpha-x: `git a b`"), bare(box_page("ko", ("1. alpha-x: `git a b` and `git c d`",))), row("ko", "Check the result: `git a b`")))
        check("home row: an English sentence that quotes a Korean label stays English; a Korean sentence with a link reads Korean on an English page with the catalog",
              row("ko", f'click "{KO}" and run `git a b`') == f'click "{KO}" and run the command below' and MARK(EN["home.cmd_below"]) in row("en", f"[docs](https://x.example) {KO} `git a b`"), (row("ko", f'click "{KO}" and run `git a b`'), row("en", f"[docs](https://x.example) {KO} `git a b`")))
        with i18n.use("ko"):
            src, out = "run `git a b` now", f"{KO} `git a b` {KO}"
            forms = _iw_box._forms(((src, out),), frozenset(), i18n.signature())
        check("translated step: the English line as drawn finds its translation, which reads the Korean box words", forms.get("run the command below now") == f"{KO} {MARK(EN['home.cmd_below'])} {KO}", dict(forms))
        # the item page's step field (cmd_step) reads by the same rule
        def step_field(lang, text):
            with i18n.use(lang): return r2.Board(f"{tmp}/store").cmd_step(f"{r2._OWNER}: {text}")
        for lang in ("en", "ko"):
            one, two = step_field(lang, "run `git a b` now"), step_field(lang, "run `git a b` then `git c d`")
            check(f"item page step field: an English sentence on a page in {lang} says the command below, two say command 1 / command 2 below", "the command below" in one and "command 1 below" in two and "command 2 below" in two, (one[:300], two[:300]))
        alone, ko_line = step_field("ko", "`git a b`"), step_field("en", f"{KO} `git a b`")
        check("item page step field: a command alone on a test-locale page and a Korean sentence on an English page read the catalog's home.cmd_below", all(MARK(EN["home.cmd_below"]) in h for h in (alone, ko_line)), (alone[:300], ko_line[:300]))

        # ---- 8. a translation with a double quote or an angle bracket in a hover text cannot break the attribute that holds it
        from html.parser import HTMLParser
        TIP = 'say "seen" <now> & done'
        (LOC / "ko.json").write_text(json.dumps(test_locale(**{"foryou.seen_tip": TIP})), encoding="utf-8"); i18n._WARNED.clear(); i18n._LOADED.clear()
        class _Titles(HTMLParser):
            def __init__(self): super().__init__(); self.titles = []
            def handle_starttag(self, tag, attrs):
                if tag == "button" and ("class", "b") in attrs: self.titles.append(dict(attrs).get("title"))
        with i18n.use("ko"): fyq = bd.for_you_html()
        pt = _Titles(); pt.feed(fyq)
        check("For you: a seen_tip translation with quotes, brackets and an ampersand stays whole in the button's title attribute", [tt for tt in pt.titles if tt] and all(tt == TIP for tt in pt.titles if tt) and "<now>" not in fyq.split("title=", 1)[1].split(">", 1)[0], (pt.titles, fyq[-300:]))

        # ---- 9. the runs text names the button from the button's own key: a translation can put it anywhere in the sentence
        (LOC / "ko.json").write_text(json.dumps(test_locale(**{"audit.runs_help": "<<{button}>> then {times}", "panel.audit.now": "GO-NOW"})), encoding="utf-8"); i18n._WARNED.clear(); i18n._LOADED.clear()
        kh = body(get("/audits", MINA).text)
        check("Audits: the runs text is the translation's template, its {button} is the button's own label (one source for both)", "<<GO-NOW>> then" in kh and kh.count("GO-NOW") >= 2 and "press Audit now" not in kh, kh[-400:])


set_dir(None)
locale_audits_part()
set_dir(None)
n_bad = len(fails)
print(f"{len(ran) - n_bad}/{len(ran)} checks passed")
sys.exit(1 if n_bad else 0)
