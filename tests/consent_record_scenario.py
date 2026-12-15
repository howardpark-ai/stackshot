"""Scenario test for the consent record of a shared item that waits on a member's personal source (model/consent.py, service/consent_ask.py) — fixture data, no network, no server socket.

A shared board never reads a person's own account, so an item on it that waits on one is told by the member's own personal board. `metadata.consent` is where the item says what the member agreed to:
{source, condition, item, member, state, may_cross}. This suite covers the honest-display half (the step that asks and the answer to it come later):

  * the record: a whole one passes; an unknown state, a missing or extra field, a multi-line or long text and a summary before the member's B are refused; check_fields (model/model.py) says the same;
  * `get`: an anchor the shared board does not read says so, and with no consent that a member's personal board would have to tell the item; with a consent it says where it stands, and a `consent:` line
    names the source, the condition, the item and what may cross, with no content;
  * the item page: the same, as a Notices-seen row and a Consent row;
  * the catalog keys and the text of `get` agree;
  * `[consent] enforce_from`: `would_ask` lists none while unset or not a date; with it, the open items of a shared board made on or after that day that wait on a personal-source anchor with no consent,
    and not a closed item, an older one, one with a consent, one on a GitHub anchor, or any item of a personal board; a new item carries its `created` stamp; the config notes say a bad value;
  * the reference of an open question (model/ask_ref.py): an item with no consent keeps the exact reference it had; one with a consent has another, and a changed state changes it again.

    tests/run-suite consent_record        -> exit 0 / 1"""
import html, json, os, re, sys, pathlib, time, logging, datetime as dt
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="consent-record-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
now = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("90"); (T / "store/anchors.json").write_text("{}")
day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
GM, GH = "gmail:0123456789abcdef", "github:acme/widgets#7"
C = {"source": "the mail thread with a supplier", "condition": "a reply", "item": "a12", "member": "member-a", "state": "B", "may_cross": "none"}
def item(i, anchor=GM, status="open", created=None, **meta):
    su = now - 3 * DAY
    d = {"id": str(i), "subject": f"[home] item {i}", "description": "A thing. It lives here.", "status": status, "updated": su, "state_updated": su, "confirmed": su,
         "metadata": {"owner": "home-here", "project": "projects/alpha", "next": "home-other: wait", "wait_kind": "anchor", "wait_anchor": anchor, "wait_event": "a reply", "ask_by": day(5),
                      "mover": "home-other", "needs": [], "watch": {"set_at": now - 2 * DAY}, **meta}}
    if created is not None: d["created"] = created
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
item(1); item(2, consent=C); item(3, consent={**C, "state": "declined"}); item(4, consent={**C, "state": "asked"}); item(5, consent={**C, "state": "stopped"}); item(6, anchor=GH)

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    if callable(cond):
        try: cond = cond()
        except Exception as e: cond, got = False, f"{e.__class__.__name__}: {e}"
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

try:
    from stackshot.model import consent as K
except ImportError as e:
    K = None; check("the consent module exists (stackshot/model/consent.py)", False, e)
from stackshot.model import model as _mdl, ask_ref
from stackshot.web.ui import render as ui_render
from stackshot.web import server      # installs the item readers hooks (web/wiring.py)
from stackshot.web.tools import get as _wt_get
from stackshot.core import config_notes

# ---- 1. the record
check("a whole record passes, and every state of the list", lambda: not K.faults(C) and all(not K.faults({**C, "state": s}) for s in K.STATES) and K.STATES == ("none", "asked", "A", "B", "declined", "stopped"))
check("an unknown state is refused, the word named", lambda: any("state" in w and "'Z'" in w for w in K.faults({**C, "state": "Z"})), None)
check("an unknown may_cross is refused", lambda: bool(K.faults({**C, "may_cross": "all"})))
check("a missing field and an extra key are refused (a key outside the six could hold the text)", lambda: bool(K.faults({k: v for k, v in C.items() if k != "member"})) and bool(K.faults({**C, "body": "the mail text"})))
check("a text over one line or over the length is refused: the record never holds content", lambda: bool(K.faults({**C, "source": "a\nb"})) and bool(K.faults({**C, "source": "x" * 201})) and not K.faults({**C, "source": "x" * 200}))
check("a summary is refused until the member's B", lambda: bool(K.faults({**C, "state": "asked", "may_cross": "summary"})) and not K.faults({**C, "may_cross": "summary"}))
check("a value that is no object is refused; none passed is no record", lambda: bool(K.faults("B")) and K.parse(None) == (None, []) and K.of({}) is None and K.of({"consent": {"state": "A"}}) is None)
check("check_fields accepts a whole consent and refuses an unknown state", lambda: _mdl.check_fields({"consent": C}) == [] and any("state" in w for w in _mdl.check_fields({"consent": {**C, "state": "Z"}})) and _mdl.check_fields({"goal": "x"}) == [])

# ---- 2. get
def lines(g, prefix): return [l for l in _wt_get.stackshot_get(g).splitlines() if l.startswith(prefix)]
mline = lambda g: next(iter(lines(g, "matches:")), "")
BASE = "matches: not watched: this board is shared and does not read a person's own account"
check("get: a personal-source anchor with no consent says the shared board does not read it and a member's personal board would have to tell the item",
      lambda: mline("a1") == BASE + "; a member's personal board would have to tell the item" and not lines("a1", "consent:"), mline("a1"))
check("get: with consent B the matches line and the consent line say the member checks by hand and what may cross",
      lambda: mline("a2") == BASE + "; consent: member-a checks the mail thread with a supplier and tells the item by hand"
      and lines("a2", "consent:") == ["consent: member-a checks the mail thread with a supplier and tells the item by hand; for the mail thread with a supplier (a reply) on a12; may cross: a verdict only, no text and no summary crosses"],
      (mline("a2"), lines("a2", "consent:")))
check("get: declined, asked and stopped each say so", lambda: all(s in mline(g) for g, s in (("a3", "member-a declined"), ("a4", "asked of member-a, no answer yet"), ("a5", "stopped by member-a"))))
check("get: a GitHub anchor keeps the watcher line and has no consent line", lambda: mline("a6").startswith("matches: 0 since ") and not lines("a6", "consent:"), mline("a6"))
check("get: the text of get names the consent line and the new matches words", lambda: all(w in (pathlib.Path(STACK) / "stackshot/web/tools/text/get.md").read_text(encoding="utf-8") for w in ("consent: <state>", "does not read a person's own account")))

# ---- 3. the item page
bd = ui_render.Board(f"{tmp}/store")
wt = lambda g: html.unescape(re.sub(r"<[^>]+>", " ", (re.search(r'<section class="iwait">.*?</section>', bd.item_html(g), re.S) or [""])[0]))
squash = lambda s: " ".join(s.split())
check("page: no consent says the shared board does not read the account and a member's personal board would have to tell the item, and no count",
      lambda: "Notices seen not watched: this board is shared and does not read a person's own account; a member's personal board would have to tell the item" in squash(wt("a1")) and "none since" not in wt("a1") and "Consent" not in wt("a1"), squash(wt("a1")))
check("page: a consent shows its state, source, condition and what may cross, with no content", lambda: all(s in squash(wt("a2")) for s in ("Consent member-a checks the mail thread with a supplier and tells the item by hand", "(the mail thread with a supplier: a reply; a verdict only, no text and no summary crosses)", "not watched: this board is shared and does not read a person's own account")), squash(wt("a2")))
check("page: declined, asked and stopped", lambda: all(s in squash(wt(g)) for g, s in (("a3", "member-a declined"), ("a4", "asked of member-a, no answer yet"), ("a5", "stopped by member-a"))))
check("page: a GitHub anchor shows a count and no consent row", lambda: "Notices seen" in wt("a6") and "Consent" not in wt("a6") and "not watched" not in wt("a6"), squash(wt("a6")))

# ---- 4. the catalog and get say the same
from stackshot.web import i18n
check("the catalog holds each consent text, the same as get says it", lambda: i18n.EN["wait.not_watched"] == K.NOT_WATCHED_NONE and i18n.EN["wait.not_watched_consent"] == K.NOT_WATCHED and i18n.EN["consent.label"] == "Consent"
      and all(i18n.EN[f"consent.state.{k.lower()}"] == v for k, v in K.STATE_TEXT.items()) and all(i18n.EN[f"consent.scope.{k}"] == v for k, v in K.SCOPE_TEXT.items()))

# ---- 5. [consent] enforce_from, would_ask
try:
    from stackshot.service import consent_ask as CA
except ImportError as e:
    CA = None; check("the would_ask module exists (stackshot/service/consent_ask.py)", False, e)
at = lambda y, m, d, h=12: dt.datetime(y, m, d, h, tzinfo=dt.timezone.utc).timestamp()
def cfgx(since=None, kind="shared"): return {"board": {"kind": kind}, "consent": {"enforce_from": since} if since else {}}
def work(i, created, anchor=GM, **kw):
    item(i, anchor=anchor, created=created, **kw)
    return json.loads((T / f"store/a/{i}.json").read_text()) | {"gid": f"a{i}"}
new, old = at(2026, 12, 20), at(2026, 12, 1)
its = [work(11, new), work(12, old), work(13, new, consent=C), work(14, new, anchor=GH), work(15, new, status="completed"), work(16, None), work(17, at(2026, 12, 10, 0))]
ids = lambda c: [x["gid"] for x in CA.would_ask(its, c)]
check("would_ask: unset lists none", lambda: ids(cfgx()) == [])
check("would_ask: a value that is no date lists none", lambda: ids(cfgx("soon")) == [] and ids(cfgx("2026-13-40")) == [])
check("would_ask: from a day it lists the open, shared, newer items that wait on a personal source with no consent, in order", lambda: ids(cfgx("2026-12-10")) == ["a11", "a17"])
check("would_ask: the day itself counts, a later day drops the earlier item", lambda: ids(cfgx("2026-12-20")) == ["a11"] and ids(cfgx("2026-12-21")) == [])
check("would_ask: a personal board lists none", lambda: ids(cfgx("2026-12-10", "personal")) == [])
check("would_ask: an existing item with no created stamp is never listed, however old the date", lambda: "created" not in its[5] and "a16" not in ids(cfgx("2000-01-01")) and ids(cfgx("2000-01-01")) == ["a11", "a12", "a17"])
item(18, created=new); item(19, anchor=GH, created=new)
check("an item that carries a created stamp reads on get and on the page as one without", lambda: _wt_get.stackshot_get("a18").splitlines()[0].startswith("a18") and "Notices seen" in html.unescape(re.sub(r"<[^>]+>", " ", ui_render.Board(f"{tmp}/store").item_html("a19"))) and mline("a18") == BASE + "; a member's personal board would have to tell the item", mline("a18"))
check("config notes: a bad enforce_from is said, a good one and none are not", lambda: any("enforce_from" in w and "YYYY-MM-DD" in w for w in config_notes._consent_notes({"consent": {"enforce_from": "soon"}})) and not config_notes._consent_notes({"consent": {"enforce_from": "2026-12-20"}}) and not config_notes._consent_notes({}))
check("a created item carries its created stamp (service/create.py)", lambda: 'item["created"] = item["updated"]' in (pathlib.Path(STACK) / "stackshot/service/create.py").read_text(encoding="utf-8"))

# ---- 6. the reference of an open question
META = {"needs": ["decision"], "ask": "Decide: whether to ship", "options": [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}], "draft": "hello\n"}
OLD = "03919825523043f8922c7a32600dce5d"      # what main gave this question before the field existed
check("ref_of: an item with no consent keeps its exact old reference", lambda: ask_ref.ref_of(META, "") == OLD)
check("ref_of: an item with a consent has the fixed reference of that consent", lambda: ask_ref.ref_of({**META, "consent": C}, "") == "df1765eecd4916f86adf0ae00bc99d41")
check("ref_of: a changed consent state changes it again, and a damaged consent counts as none", lambda: ask_ref.ref_of({**META, "consent": {**C, "state": "asked"}}, "") == "4027a1316741c8992c2b2788d69b5b28" and ask_ref.ref_of({**META, "consent": {"state": "A"}}, "") == OLD)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
