"""Scenario test for the mailbox scope of a Gmail query anchor, and for the terms of its query grammar — fixture data, a fake Google API, no network, no server socket.

`gmail:q:<query>` reads every mailbox the anchors service reads; `gmail:q@<mailbox>[,<mailbox>]:<query>` reads only the mailboxes named. Covered:

  * the reader (anchorhub/gworkspace.py, run on a fake Google with two mailboxes that both receive the same mail): an anchor scoped to one mailbox hears
    the mail of that mailbox and not the same mail in the other; an unscoped anchor (every anchor stored before the scope existed) hears both; a scope of
    two mailboxes hears both; a stored scope that names a mailbox that is gone reads nothing and does not stop the reader, and one that names a gone
    mailbox beside a live one reads the live one; a mailbox outside GMAIL_ACCOUNTS is no mailbox the anchors service reads.
  * the anchors service reports the mailboxes it reads (status.json google.mailboxes: the label [anchor_hub] gmail_names gives, else the address), and names each Gmail
    query anchor with its mailboxes (`<query> · home, work`); a scope with only gone mailboxes is reported unreadable.
  * the anchors tool: the add reply and the list name the mailboxes each Gmail query anchor reads, before the anchors service has named it; a scope typed in another
    case is stored with the label's spelling and is the same anchor as the one stored; an unknown mailbox, or none after `gmail:q@`, is refused with the
    valid names and nothing is stored; a removal in another spelling finds the entry; with no mailbox known (the anchors service has not reported) a scope is stored as typed.
  * the syntax: the parser of the id, and that an unscoped id keeps its meaning (an "@" in a query is query text); a repeated mailbox name counts once; an empty
    scope reads no mailbox; the address of an account is matched in any case; a space in a scope is refused when the anchor is added.
  * a scope stored as typed (the service had named no mailbox yet) is the same anchor as its canonical spelling: one entry, and a removal finds it in either spelling.
  * with no [anchor_hub] gmail_names an unscoped anchor's title is its query alone (a mailbox with no name is not named in a title).
  * config.notes says an entry of gmail_names the reader skips, two names that differ only in case (in either order), and two names for one address; RESTART_ONLY holds gmail_names.
  * the query grammar through the reader and the tool (the grammar itself is the last part of this file): an OR, an AND and a `key:(a OR b)` anchor hears the mail it
    should; an unsupported query is refused when added with one line naming what is wrong and nothing is stored, a stored one can still be removed, and the add reply shows how
    the query is read; the wait gate refuses such a query too.
  * a scope is a set: the same mailboxes in another order are one anchor (add and remove, also against a hand-made stored order); a #mention variant stays its own anchor; a scope with an
    unknown name keeps its spelling; labels that differ only in case are told apart by their exact spelling; a hand-made empty scope is shown and reported as reading nothing.
  * the reader pages Gmail's history: a fake Google answers with nextPageToken, every page's mail is heard, the page size and the cap hold, and a poll that stops at the cap goes on
    from the last record it read; only Google's 404 status (never '404' in an error's text) resyncs an expired history; a mailbox no query anchor reads costs no messages.get; a poll makes at
    most MESSAGE_GETS gets and goes on from the last record it handled whole; a repeated record (an inclusive startHistoryId) delivers nothing twice.
  * the label rules of the reader (gmail_names entries with a bad name or address are skipped, labels are listed in name order); the add reply's wording; a removal on a project whose page is gone.
  * the terms of the query grammar (stackshot/anchors/gmail_query.py), the last part of the file (part_grammar), pure: header fixtures, no Google, no server, no config. `gmail:q:<terms>` matches
    the headers of each new mail. Covered:
      - every operator: a space and AND (both terms), OR, parentheses, `key:(a OR b)` for one key over several values, and a bare word (a subject term);
        AND binds tighter than OR (told apart from the other precedence by a query whose answer changes); nesting; a quoted phrase, also one that holds OR,
        a colon or a parenthesis; a lowercase `or` and `and` are words, not operators; matching ignores case; a missing header matches nothing.
      - the query as the matcher reads it (`describe`), the line the add reply shows.
      - a query that worked before the grammar means what it meant: a corpus of such queries is run against a verbatim copy of the old matcher over a grid of
        headers, and the answers are the same on every header.
      - a query the grammar refuses (and so the add refuses) names what is wrong in one line; the limits (query length, nesting) hold; nothing a Gmail user
        would not think twice about is refused (a Re: in a subject, a URL, a hyphenated word).
      - a stored query the grammar refuses keeps the meaning it always had (`matches` falls back to the old matcher), so an anchor stored before the grammar
        does not change.

    tests/run-suite gmail_anchor_mailbox        → exit 0 / 1"""
import json, logging, os, pathlib, queue, re, sys, time, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="gmail-mbx-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r'(?m)^gmail_names = \{\}', 'gmail_names = { work = "Ada@Example.test", home = "bo@example.test" }', toml); assert n == 1   # a label, an address in another case
toml, n = re.subn(r'(?m)^kind = "shared"', 'kind = "personal"', toml); assert n == 1      # a Gmail anchor is an account read: only a personal board's owner adds one
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("ANCHOR_HUB_ALLOW_SELF", None)
for d in ("store/a", "fleet/a", "brain/projects", "transcripts/-scratch-t"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "", "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

ADA, BO, CY = "ada@example.test", "bo@example.test", "cy@example.test"      # work, home, and an account that is not in GMAIL_ACCOUNTS
from stackshot.anchors.anchorhub import core, gworkspace as gw
from stackshot.anchors import anchors as anc

# ---- the id syntax (pure)
check("syntax: an unscoped id is a query with no scope, and keeps its text whole (colons and all)",
      anc.gmail_query("gmail:q:from:pat subject:re: x") == (None, "from:pat subject:re: x"), anc.gmail_query("gmail:q:from:pat subject:re: x"))
check("syntax: a scoped id names its mailboxes; the query after it keeps its colons",
      anc.gmail_query("gmail:q@work,home:from:pat") == (["work", "home"], "from:pat"), anc.gmail_query("gmail:q@work,home:from:pat"))
check("syntax: a mailbox written inside the query is query text, not a scope (the reason the marker sits before the colon)",
      anc.gmail_query("gmail:q:work:from:pat") == (None, "work:from:pat"), anc.gmail_query("gmail:q:work:from:pat"))
check("syntax: a thread id and an empty scope are told apart", anc.gmail_query("gmail:1111111111111111") is None and anc.gmail_query("gmail:q@:x") == ([], "x"))
check("syntax: anchor_id passes a scoped id through unchanged", anc.anchor_id("gmail:q@work:from:pat") == "gmail:q@work:from:pat")
check("syntax: an '@' in an unscoped query is query text, not a scope",
      anc.gmail_query("gmail:q:from:a@b.com") == (None, "from:a@b.com") and anc.gmail_query("gmail:q:(from:a@b.com OR from:c@d.com)") == (None, "(from:a@b.com OR from:c@d.com)")
      and anc.anchor_id("gmail:q:from:a@b.com") == "gmail:q:from:a@b.com", (anc.gmail_query("gmail:q:from:a@b.com"), anc.gmail_query("gmail:q:(from:a@b.com OR from:c@d.com)")))
check("syntax: a space inside a scope makes it no Gmail query id at all", anc.gmail_query("gmail:q@work, home:from:pat") is None and anc.gmail_query("gmail:q@work home:from:pat") is None)
BX = {"home": "bo@example.test", "work": "ada@example.test"}
check("syntax: a mailbox named twice (by label, in another case, or by address) counts once", anc.gmail_resolve(["work", "work", "WORK", "Ada@Example.test"], BX) == (["work"], [])
      and anc.gmail_resolve(["nope", "nope"], BX) == ([], ["nope"]) and anc.gmail_canonical("gmail:q@work,work:x", BX) == "gmail:q@work:x"
      and anc.gmail_title("gmail:q@work,work:from:pat", BX) == "from:pat · work", (anc.gmail_resolve(["work", "work", "WORK"], BX), anc.gmail_title("gmail:q@work,work:from:pat", BX)))
check("syntax: an empty scope reads no mailbox", anc.gmail_mailboxes("gmail:q@:from:pat", BX) == ([], []) and not anc.gmail_reads("gmail:q@:from:pat", "ada@example.test", BX))
check("syntax: an account address in another case than the mailbox list's still matches (either side)",
      anc.gmail_reads("gmail:q@work:x", "ada@example.test", {"work": "Ada@Example.TEST"}) and anc.gmail_reads("gmail:q@work:x", "ADA@EXAMPLE.TEST", BX)
      and anc.gmail_reads("gmail:q:x", "ADA@EXAMPLE.TEST", BX) and not anc.gmail_reads("gmail:q@home:x", "ada@example.test", BX))
check("labels: a configured label names its address (any case), an unconfigured mailbox is named by its address",
      gw.mailbox_labels([ADA, BO, CY]) == {"home": BO, "work": ADA, CY: CY}, gw.mailbox_labels([ADA, BO, CY]))

# ---- the reader, on a fake Google with two accounts that receive the same mail
pathlib.Path(gw.GDIR).mkdir(parents=True, exist_ok=True)
pathlib.Path(core.ADIR).mkdir(parents=True, exist_ok=True)
pathlib.Path(core.ENVF).write_text(f"GMAIL_ACCOUNTS={ADA},{BO}\n")
for em in (ADA, BO, CY): pathlib.Path(gw.GDIR, f"{em}.json").write_text("{}")
class Api:
    def __init__(self, root, path=(), kw=None): self.root, self.path, self.kw = root, path, kw or {}
    def __getattr__(self, name):
        if name == "execute": return lambda: self.root.handle(".".join(self.path), self.kw)
        return lambda *a, **k: Api(self.root, self.path + (name,), k)
class Account:
    """One mailbox of the fake Google: it receives one mail (from Pat, subject Quarterly numbers) the first time its history is read."""
    def __init__(self, email): self.email, self.reads = email, 0
    def service(self, name): return Api(self, (name,))
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": "h1"}
        if key == "drive.changes.getStartPageToken": return {"startPageToken": "p1"}
        if key == "gmail.users.history.list":
            self.reads += 1
            return {"history": [{"messagesAdded": [{"message": {"id": "m-" + self.email, "threadId": "t-" + self.email}}]}] if self.reads == 1 else [], "historyId": "h2"}
        if key == "gmail.users.messages.get":
            return {"labelIds": ["INBOX"], "snippet": self.email, "internalDate": "1",
                    "payload": {"headers": [{"name": "From", "value": "Pat <pat@example.test>"}, {"name": "Subject", "value": "Quarterly numbers"}]}}
        return {}
accts = {em: Account(em) for em in (ADA, BO, CY)}
def _module(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m
for _n in ("google", "google.oauth2", "google.auth", "google.auth.transport", "googleapiclient"): _module(_n)      # the Google libraries are not in the suites' environment
_module("google.oauth2.credentials", Credentials=types.SimpleNamespace(from_authorized_user_file=lambda f: types.SimpleNamespace(valid=True, email=os.path.basename(f)[:-5])))
_module("google.auth.transport.requests", Request=object)
_module("googleapiclient.discovery", build=lambda name, version, credentials=None, cache_discovery=False: accts[credentials.email].service(name))
_module("googleapiclient.http", HttpRequest=type("HttpRequest", (), {"execute": lambda self, *a, **k: {}}))
caught = []
gw._gmail_poll = lambda: 10 ** 10
gw.threading = types.SimpleNamespace(Thread=lambda target, daemon=True: types.SimpleNamespace(start=lambda: caught.append(target)), RLock=__import__("threading").RLock)
class FastQ(queue.Queue):
    def get(self, block=True, timeout=None): return super().get(block=False)

UN, W, H, WH = "gmail:q:from:pat", "gmail:q@work:from:pat", "gmail:q@home:from:pat", "gmail:q@home,work:from:pat"
GONE, WGONE = "gmail:q@gone:from:pat", "gmail:q@gone,work:from:pat"
OTHER = "gmail:q@work:from:someone-else"
EMPTY = "gmail:q@:from:pat"                                        # a scope that names no mailbox (nothing can add one now; an older or hand-made store could hold it)
AT, AT2 = "gmail:q:from:pat@example.test", "gmail:q:from:pat@example.test subject:quarterly"      # an "@" in an unscoped query
OR1, OR2, OR3 = "gmail:q:from:(zed OR pat)", "gmail:q@home:from:zed OR subject:quarterly", "gmail:q:from:zed OR from:amy"      # the grammar: OR, a key group, no match
AND1, GRP = "gmail:q@work:from:pat AND subject:quarterly", "gmail:q:(from:zed OR from:pat) AND (subject:budget OR subject:numbers)"
STOREDBAD = "gmail:q:subject:quarterly(x"      # stored before the grammar, which refuses it: the old matcher reads it, and it matches nothing here
h = core.Hub(); h.status["receivers"] = {}; h.triggers["google"] = FastQ()
h.bindings = {a: {"sess"} for a in (UN, W, H, WH, GONE, WGONE, OTHER, EMPTY, AT, AT2, OR1, OR2, OR3, AND1, GRP, STOREDBAD)}
events = []
h.event = lambda anchor, summ, kind="slack": events.append((anchor, summ["text"]))
gw.run(h)
loop = next(t for t in caught if t.__name__ == "loop")
_health = h.health
def _stop_after_health(*a, **k):
    try: return _health(*a, **k)
    finally: h.stopping.set()      # the pass that reads the mailboxes ends with the health report: one pass
h.health = _stop_after_health
for em in (ADA, BO, CY): h.trigger("gmail", em)
loop()
heard = lambda anchor: sorted(t for a, t in events if a == anchor)
check("reader: an anchor scoped to work hears the mail in work and not the same mail in home", heard(W) == [ADA], events)
check("reader: an anchor scoped to home hears the mail in home only", heard(H) == [BO], events)
check("reader: an unscoped anchor (as every anchor stored before the scope existed) hears both mailboxes", heard(UN) == [ADA, BO], events)
check("reader: a scope of two mailboxes hears both", heard(WH) == [ADA, BO], events)
check("reader: a stored scope naming a mailbox that is gone reads nothing, and the reader went on to the others", heard(GONE) == [] and heard(W) == [ADA], events)
check("reader: a gone mailbox beside a live one reads the live one", heard(WGONE) == [ADA], events)
check("reader: a scoped anchor still needs its query to match", heard(OTHER) == [], events)
check("reader: an empty scope reads no mailbox (the reader called with it, not only the add refused)", heard(EMPTY) == [], events)
check("reader: an unscoped query holding an '@' is still unscoped and reads every mailbox", heard(AT) == [ADA, BO] and heard(AT2) == [ADA, BO], events)
check("reader: an OR in a key group hears the mail in every mailbox it reads", heard(OR1) == [ADA, BO], events)
check("reader: an OR of a term that does not match and one that does, in a scope", heard(OR2) == [BO], events)
check("reader: an OR with no matching side hears nothing", heard(OR3) == [], events)
check("reader: AND in a scope", heard(AND1) == [ADA], events)
check("reader: groups joined by AND", heard(GRP) == [ADA, BO], events)
check("reader: a stored query the grammar refuses is read as it always was (here: no match) and does not stop the reader", heard(STOREDBAD) == [] and heard(W) == [ADA], events)
HDR = {"from": "Pat <pat@example.test>", "subject": "Quarterly numbers"}
check("reader: query_hits called directly, an empty scope matches nowhere, and the account address is matched in any case",
      gw.query_hits([EMPTY], ADA, HDR, h.status["google"]["mailboxes"]) == [] and gw.query_hits([W], "ADA@Example.Test", HDR, {"work": "Ada@EXAMPLE.test"}) == [W]
      and gw.query_hits([W], BO, HDR, h.status["google"]["mailboxes"]) == [], gw.query_hits([W], "ADA@Example.Test", HDR, {"work": "Ada@EXAMPLE.test"}))
check("reader: a mailbox outside GMAIL_ACCOUNTS is read by nobody (its account was never polled for mail)", accts[CY].reads == 0 and all(t != CY for _a, t in events), (accts[CY].reads, events))

check("status: the anchors service reports the mailboxes it reads, by label", h.status["google"].get("mailboxes") == {"home": BO, "work": ADA}, h.status.get("google"))
res = h.resolvers["gmail"]
check("title: an unscoped anchor is named with every mailbox", res(UN)["title"] == "from:pat · home, work", res(UN))
check("title: a scoped anchor is named with its mailbox", res(W)["title"] == "from:pat · work", res(W))
check("title: a scope of two names both, in the order written", res(WH)["title"] == "from:pat · home, work", res(WH))
gone = res(GONE)
check("title: a scope with only a gone mailbox is unreadable, and says which mailboxes exist", "unreadable" in gone and "home, work" in gone["unreadable"] and "gone (no such mailbox)" in gone["title"], gone)
check("title: a gone mailbox beside a live one is marked, and the anchor stays readable", "unreadable" not in res(WGONE) and res(WGONE)["title"] == "from:pat · work, gone (no such mailbox)", res(WGONE))
h.write_status()
_names = core._cfg.CFG["anchor_hub"]["gmail_names"]
try:
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {}
    r0 = res(UN)
    check("title: with no names configured an unscoped anchor's title is its query alone (no address in it)", r0 == {"title": "from:pat", "url": ""}, r0)
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"work": ADA}
    check("title: with one mailbox named and one not, an unscoped anchor is still named by its query alone", res(UN)["title"] == "from:pat" and res(W)["title"] == "from:pat · work", (res(UN), res(W)))
finally:
    core._cfg.CFG["anchor_hub"]["gmail_names"] = _names
check("title: with every mailbox named an unscoped anchor names them all", res(UN)["title"] == "from:pat · home, work", res(UN))
check("title: no names, a pure call: unscoped is the query, scoped by an address keeps the address it was written with",
      anc.gmail_title(UN, {ADA: ADA, BO: BO}) == "from:pat" and anc.gmail_title(f"gmail:q@{ADA}:from:pat", {ADA: ADA, BO: BO}) == f"from:pat · {ADA}", anc.gmail_title(UN, {ADA: ADA, BO: BO}))

# ---- the anchors tool
from stackshot.web import server
from stackshot.service import wait_gates as wait_gates_svc
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import text as _wt_text
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
def anchors(**kw): return _wt_anchors._anchors("projects/alpha", who="you@example.com", **kw)
def stored(): return [e["url"] for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])]
def refuse(name, f, *want):
    try: out = f(); check(name, False, out)
    except Exception as e: check(name, all(w in str(e) for w in want), str(e))
check("tool: the anchors service's mailboxes reach the server through the status file", _wt_anchors._gmail_boxes() == {"home": BO, "work": ADA}, _wt_anchors._gmail_boxes())
out = anchors(add=["gmail:q:from:pat"])
check("tool: an unscoped add is stored as typed; the reply and the list name every mailbox", stored() == ["gmail:q:from:pat"] and "Gmail from:pat · home, work" in out and "reads the mailboxes: home, work" in out, out)
out = anchors(add=["gmail:q@WORK:from:pat"])
check("tool: a scope typed in another case is stored with the label's spelling; the line names that mailbox", stored() == ["gmail:q:from:pat", "gmail:q@work:from:pat"] and "Gmail from:pat · work\n" in out + "\n", out)
anchors(add=["gmail:q@work:from:pat"])
check("tool: the same scope again is the same anchor", stored() == ["gmail:q:from:pat", "gmail:q@work:from:pat"], stored())
anchors(add=["gmail:q@Bo@Example.test,work:from:amy#mention=sam"])
check("tool: an address names a mailbox as well as its label; a #mention fragment stays", "gmail:q@home,work:from:amy#mention=sam" in stored(), stored())
before = stored()
refuse("tool: an unknown mailbox is refused with the valid names", lambda: anchors(add=["gmail:q@nope:from:pat"]), "'nope'", "home, work")
refuse("tool: a scope naming no mailbox is refused", lambda: anchors(add=["gmail:q@:from:pat"]), "names no mailbox", "home, work")
refuse("tool: one unknown mailbox among known ones refuses the whole add", lambda: anchors(add=["gmail:q@work,nope:from:pat"]), "'nope'")
refuse("tool: a space after a comma in a scope is refused, naming the rule", lambda: anchors(add=["gmail:q@work, home:from:pat"]), "commas with no spaces")
refuse("tool: a space inside a scope is refused", lambda: anchors(add=["gmail:q@work home:from:pat"]), "commas with no spaces")
check("tool: a refused add stores nothing", stored() == before, stored())
anchors(remove=["gmail:q@work, home:from:pat"])
check("tool: a removal of such a spelling is not refused and removes nothing else", stored() == before, stored())
out = anchors()
check("tool: the list names the mailboxes of each Gmail query anchor (the anchors service's own label for it is not needed)",
      "Gmail from:pat · home, work" in out and "Gmail from:pat · work\n" in out + "\n" and "Gmail from:amy · home, work" in out, out)
anchors(remove=["gmail:q@WORK:from:pat"])
check("tool: a removal in another spelling finds the entry", "gmail:q@work:from:pat" not in stored() and "gmail:q:from:pat" in stored(), stored())
# a stored scope whose mailbox is gone is shown, never a crash
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": GONE, "items": None, "added": 1, "by": "t"}]}))
out = anchors()
check("tool: the list shows a stored scope naming a vanished mailbox as such", "gone (no such mailbox)" in out, out)
# the anchors service has not reported a mailbox: a scope cannot be checked, so it is stored as typed
saved_status = pathlib.Path(core.STATUS).read_text()
os.remove(core.STATUS)
(T / "store/anchors.json").write_text("{}")
out = anchors(add=["gmail:q@Whatever:from:pat"])
check("tool: with no mailbox known a scope is stored as typed (the anchors service reports one it cannot read)", "gmail:q@Whatever:from:pat" in stored() and _wt_anchors._gmail_boxes() == {}, (stored(), out))
refuse("tool: with no mailbox known a space in a scope is still refused", lambda: anchors(add=["gmail:q@work, home:from:pat"]), "commas with no spaces")
anchors(add=["gmail:q@WORK:from:pat", "gmail:q:from:pat"])
check("tool: a scope typed with its own case is stored as typed while no mailbox is known", stored() == ["gmail:q@Whatever:from:pat", "gmail:q@WORK:from:pat", "gmail:q:from:pat"], stored())
# the service now reports its mailboxes: the entry stored as typed and the canonical spelling are one anchor
pathlib.Path(core.STATUS).write_text(saved_status)
check("tool: the mailboxes are known again", _wt_anchors._gmail_boxes() == {"home": BO, "work": ADA}, _wt_anchors._gmail_boxes())
anchors(add=["gmail:q@work:from:pat"])
check("tool: adding the canonical spelling of a scope stored as typed makes no second entry", stored().count("gmail:q@WORK:from:pat") == 1 and "gmail:q@work:from:pat" not in stored() and len(stored()) == 3, stored())
anchors(add=["gmail:q@Work:from:pat"], items=None)
check("tool: …nor does a third spelling", len(stored()) == 3, stored())
anchors(remove=["gmail:q@WORK:from:pat"])
check("tool: the spelling as stored can be removed once the mailboxes are known", "gmail:q@WORK:from:pat" not in stored() and len(stored()) == 2, stored())
anchors(add=["gmail:q@WORK:from:pat#mention=sam"])
anchors(remove=["gmail:q@work:from:pat#mention=sam"])
check("tool: the canonical spelling removes the entry stored as typed (a #mention fragment kept)", not any("mention=sam" in u for u in stored()) and len(stored()) == 2, stored())
(T / "store/anchors.json").write_text("{}")
os.remove(core.STATUS); anchors(add=["gmail:q@WORK:from:pat"]); pathlib.Path(core.STATUS).write_text(saved_status)
anchors(remove=["gmail:q@work:from:pat"])
check("tool: the canonical spelling removes an entry stored as typed", stored() == [], stored())
os.remove(core.STATUS); anchors(add=["gmail:q@work:from:pat"]); pathlib.Path(core.STATUS).write_text(saved_status)
anchors(remove=["gmail:q@WORK:from:pat"])
check("tool: …and the typed spelling removes an entry stored in the canonical one", stored() == [], stored())
# with no names configured the list line of an unscoped anchor does not name the mailboxes by address
pathlib.Path(core.STATUS).write_text(json.dumps({"google": {"accounts": [ADA, BO], "mailboxes": {ADA: ADA, BO: BO}}}))
out = anchors(add=["gmail:q:from:pat"])
check("tool: with no mailbox named the list line of an unscoped anchor carries no address", "Gmail from:pat\n" in out + "\n" and ".test ·" not in out.split("reads the mailboxes")[0], out)
pathlib.Path(core.STATUS).write_text(saved_status)

# ---- config.notes: gmail_names entries the reader skips
nt = lambda gn: _cfg_notes({"anchor_hub": {"gmail_names": gn}})
from stackshot.core import config as _cfgmod
def _cfg_notes(c): return [n for n in _cfgmod.gmail_names_notes(c)]
check("notes: no gmail_names, or a good one, says nothing", _cfg_notes({}) == [] and nt({}) == [] and nt({"work": "ada@example.test", "home-2": "bo@example.test"}) == [], nt({"work": "ada@example.test"}))
check("notes: an invalid email address is named", len(nt({"work": "not-an-address"})) == 1 and "not-an-address" in nt({"work": "not-an-address"})[0], nt({"work": "not-an-address"}))
check("notes: a name with a space, an '@' or a comma is named", all(len(nt({k: "ada@example.test"})) == 1 for k in ("my work", "ada@x", "a,b", "a:b", "")), [nt({k: "ada@example.test"}) for k in ("my work", "ada@x", "a,b")])
check("notes: two names that differ only in case are named once", len(nt({"Work": "ada@example.test", "work": "bo@example.test"})) == 1 and "only in case" in nt({"Work": "ada@example.test", "work": "bo@example.test"})[0], nt({"Work": "ada@example.test", "work": "bo@example.test"}))
check("notes: two names for one address are named once", len(nt({"a": "ada@example.test", "b": "ADA@example.test"})) == 1, nt({"a": "ada@example.test", "b": "ADA@example.test"}))
check("notes: a gmail_names that is no table is named", len(nt("work")) == 1)
check("notes: config.notes carries them, one line each, and the real config has none",
      sum("gmail_names" in n for n in _cfgmod.notes({"anchor_hub": {"gmail_names": {"my work": "x", "w": "ada@example.test"}}})) == 1 and not [n for n in _cfgmod.notes() if "gmail_names" in n], _cfgmod.notes())

# ---- the query grammar through the tool: a query the matcher cannot evaluate is refused when added (one line, nothing stored); one that works is shown as it is read
from stackshot.anchors import gmail_query as gq
pathlib.Path(core.STATUS).write_text(saved_status)
(T / "store/anchors.json").write_text("{}")
REFUSALS = [("gmail:q:from:pat AND", "AND has nothing after it"), ("gmail:q:OR from:pat", "OR has nothing before it"),
            ("gmail:q:(from:pat OR from:amy", "an opening parenthesis is never closed"), ("gmail:q@work:(from:pat", "an opening parenthesis is never closed"),
            ("gmail:q:label:x", "label: is not supported"), ("gmail:q:-from:pat", "negation (-from) is not supported"), ("gmail:q:from:()", "has nothing inside"),
            ("gmail:q@home,work:from:pat AND (", "has nothing inside"), ("gmail:q:(from:pat#mention=sam", "never closed"),
            ("gmail:q:from:pat AND#mention=sam", "AND has nothing after it"), (STOREDBAD, "")]      # the #mention fragment is no part of the query: the query before it is the one judged
for url, why in REFUSALS:
    try: anchors(add=[url]); check(f"tool grammar: {url!r} is refused when added", False, stored())
    except Exception as e:
        m = str(e)
        check(f"tool grammar: {url!r} is refused with one line naming what is wrong", m.startswith("Refused: the Gmail query in") and "is not one the matcher can evaluate: " in m and why in m and "\n" not in m, m)
        check(f"tool grammar: {url!r}: the reason is the matcher's own", gq.problem(anc.gmail_query(anc.split_fragment(url)[0])[1]) in m, m)
check("tool grammar: no refused add stored anything", stored() == [], stored())
check("tool grammar: the refusal names the terms a query may use", all(s in m for s in ("from:, to:, cc:, subject: and person:", "AND, OR and parentheses", "key:(a OR b)", "quotation marks")), m)
out = anchors(add=["gmail:q@work:from:pat AND subject:quarterly"])
check("tool grammar: an AND query in a scope is stored and the reply shows how it is read", stored() == ["gmail:q@work:from:pat AND subject:quarterly"]
      and 'It matches a mail when: from contains "pat" AND subject contains "quarterly".' in out, out)
check("tool reply: a scoped query names its mailboxes with no remark about every mailbox", "Gmail query 'from:pat AND subject:quarterly' reads the mailboxes: work." in out, out)
out = anchors(add=["gmail:q:from:(zed OR pat)"])
check("tool grammar: a key group is stored and shown as the OR of its keys", "gmail:q:from:(zed OR pat)" in stored() and 'It matches a mail when: from contains "zed" OR from contains "pat".' in out, out)
check("tool reply: an unscoped query names every mailbox, and says the other form reads one",
      "Gmail query 'from:(zed OR pat)' reads the mailboxes: home, work (every mailbox the anchors service reads; gmail:q@<mailbox>:<query> reads only the one named)." in out, out)
tail = out.split("\nThe anchors service reads each new anchor", 1)
check("tool reply: the closing text speaks of the anchors service, with no component name, and says a Gmail query is named at once",
      len(tail) == 2 and "within two minutes" in tail[1] and "hub" not in tail[1].lower() and "other than a Gmail query (named by its mailboxes at once)" in tail[1], out)
out = anchors(add=["gmail:q:from:pat subject:quarterly"])
check("tool grammar: an old query is stored as typed and read as it always was", "gmail:q:from:pat subject:quarterly" in stored() and 'It matches a mail when: from contains "pat" AND subject contains "quarterly".' in out, out)
os.remove(core.STATUS)
out = anchors(add=["gmail:q:from:pat OR from:amy"])
check("tool reply: with no mailbox known the reply says so (M35)", "reads the mailboxes: none the anchors service has named yet (every mailbox" in out and 'from contains "pat" OR from contains "amy"' in out, out)
pathlib.Path(core.STATUS).write_text(saved_status)
# a query stored before the grammar can still be listed and removed
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": STOREDBAD, "items": None, "added": 1, "by": "t"}]}))
check("tool grammar: a stored query the grammar refuses is listed", "subject:quarterly(x" in anchors(), stored())
anchors(remove=[STOREDBAD])
check("tool grammar: …and removed", stored() == [], stored())
# the wait gate
gate = lambda url: wait_gates_svc._anchor_wait_gate({}, {"wait_kind": "anchor", "wait_anchor": url, "project": "projects/alpha"}, creating=True)
refuse("wait gate: a query the matcher cannot evaluate is refused with the reason", lambda: gate("gmail:q:from:pat AND"), "cannot evaluate", "AND has nothing after it", "can never be on the list")
refuse("wait gate: a good query that is not on the list still gets the add-first refusal", lambda: gate("gmail:q:from:pat OR from:amy"), "is not on projects/alpha's anchors list")
check("tool text: the description teaches the grammar and the refusal", all(s in _wt_anchors._ANCHORS_DESC for s in ("AND", "OR", "key:(a OR b)", "in capitals", "no negation", "is refused when added")), _wt_anchors._ANCHORS_DESC[:200])

# ---- a thread link in either form the Workspace connector and the browser give is one anchor
TID = "1a2b3c4d5e6f7a8b"
FORM_A = f"https://mail.google.com/mail/u/0/#inbox/{TID}"
FORM_B = f"https://mail.google.com/mail/u/demo@example.com/#all/{TID}"
check("thread link: the browser's form gives the thread's anchor id", anc.anchor_id(FORM_A) == f"gmail:{TID}", anc.anchor_id(FORM_A))
check("thread link: the form with an address after /u/ gives the same id", anc.anchor_id(FORM_B) == anc.anchor_id(FORM_A), anc.anchor_id(FORM_B))
check("thread link: any view of the thread (all, inbox, sent, a label, a search) and an encoded address give the same id",
      all(anc.anchor_id(f"https://mail.google.com/mail/u/demo@example.com/#{v}/{TID}") == f"gmail:{TID}" for v in ("all", "inbox", "sent", "starred", "label/Team-A", "label/Team%20A/sub", "search/from%3Ademo"))
      and anc.anchor_id(f"https://mail.google.com/mail/u/demo%40example.com/#all/{TID}") == f"gmail:{TID}"
      and anc.anchor_id(f"https://mail.google.com/mail/#inbox/{TID}") == f"gmail:{TID}", [anc.anchor_id(f"https://mail.google.com/mail/u/demo@example.com/#{v}/{TID}") for v in ("all", "label/Team-A")])
BAD = [f"https://mail.google.com/mail/u/demo@example.com/{TID}", f"https://mail.google.com/mail/u/demo@example.com/#all/{TID[:-1]}", f"https://mail.google.com/mail/u/demo@example.com/#all/{TID}x",
       f"https://mail.google.com/mail/u/demo/#all/{TID}", f"https://mail.google.com/mail/u//#all/{TID}", f"https://mail.google.com/mail/u/de mo@example.com/#all/{TID}",
       f"https://mail.google.com/mail/u/demo@example.com/#all/{TID.upper()}", f"https://mail.google.com/mail/u/demo@example.com/#{TID}", f"https://mail.google.com/mail/u/demo@example.com/all/{TID}",
       f"https://example.com/mail/u/demo@example.com/#all/{TID}"]
check("thread link: a malformed one is still no anchor shape", all(anc.anchor_id(u) is None for u in BAD), [u for u in BAD if anc.anchor_id(u) is not None])
(T / "store/anchors.json").write_text("{}")
anchors(add=[FORM_B])
check("thread link: the tool accepts the connector's form and stores it", stored() == [FORM_B], stored())
anchors(add=[FORM_A])
check("thread link: the browser's form after it is the same anchor, not a second one", len(stored()) == 1, stored())
refuse("thread link: the tool still refuses a malformed one, naming the Gmail thread among the shapes", lambda: anchors(add=[BAD[0]]), "is not an anchor shape", "Gmail thread")
anchors(remove=[FORM_A])
check("thread link: removing it by the other form removes the one anchor", stored() == [], stored())

# the account part is one local part and one dotted domain (no more than the docs say), and the rest of the shape holds
ACC_OK = ["demo@example.com", "demo%40example.com", "demo%2Btag%40example.com", "demo%2btag@example.com", "demo+tag@example.com", "Demo.Name_1-x@Example.co.org", "7", "0"]
check("thread link: an address (a plus raw or as %2B, dots, capitals, %40 for the at sign) or a number after /u/ is accepted",
      all(anc.anchor_id(f"https://mail.google.com/mail/u/{a}/#all/{TID}") == f"gmail:{TID}" for a in ACC_OK), [a for a in ACC_OK if anc.anchor_id(f"https://mail.google.com/mail/u/{a}/#all/{TID}") is None])
ACC_BAD = ["a@b@c", "a@%40", "a@b:80", "a@b", "a\\b@c.d", "@example.com", "%40example.com", "a@", "a%40", "a@.example.com", "a@example..com", "a@example.com.", "a b@example.com",
           "\u1112\u1161@example.com", "a%2F@example.com", "a%zz@example.com", "a@exa%6Dple.com", "a@b/c.d", "a@b#c.d", "a@b?c.d", "demo", "", "0x", "-1"]
check("thread link: an account that is no number and no address of one local part and a dotted domain is refused",
      all(anc.anchor_id(f"https://mail.google.com/mail/u/{a}/#all/{TID}") is None for a in ACC_BAD), [a for a in ACC_BAD if anc.anchor_id(f"https://mail.google.com/mail/u/{a}/#all/{TID}") is not None])
check("thread link: a local part empty, a domain empty, and a domain that runs on into a path or a fragment are each refused",
      all(anc.anchor_id(u) is None for u in (f"https://mail.google.com/mail/u/@example.com/#all/{TID}", f"https://mail.google.com/mail/u/a@/#all/{TID}",
                                             f"https://mail.google.com/mail/u/a@b/c.d/#all/{TID}", f"https://mail.google.com/mail/u/a@b#c.d/#all/{TID}")))
check("thread link: an empty part in the view (a slash with nothing between, or nothing before it) is refused, a plain view is not",
      all(anc.anchor_id(u) is None for u in (f"https://mail.google.com/mail/u/0/#inbox//{TID}", f"https://mail.google.com/mail/u/0/#//{TID}", f"https://mail.google.com/mail/u/0/#/{TID}", f"https://mail.google.com/mail/u/0/#label//x/{TID}"))
      and anc.anchor_id(f"https://mail.google.com/mail/u/0/#label/x/{TID}") == f"gmail:{TID}")
check("thread link: the scheme is https or http, in lower case (ftp, a capital scheme, a longer word and no scheme are refused; http is accepted)",
      all(anc.anchor_id(u) is None for u in (f"ftp://mail.google.com/mail/u/0/#inbox/{TID}", f"HTTPS://mail.google.com/mail/u/0/#inbox/{TID}", f"httpss://mail.google.com/mail/u/0/#inbox/{TID}",
                                             f"file://mail.google.com/mail/u/0/#inbox/{TID}", f"mail.google.com/mail/u/0/#inbox/{TID}", f"//mail.google.com/mail/u/0/#inbox/{TID}"))
      and anc.anchor_id(f"http://mail.google.com/mail/u/0/#inbox/{TID}") == f"gmail:{TID}")
check("thread link: a host that only starts with or contains the Gmail one is refused",
      all(anc.anchor_id(u) is None for u in (f"https://mail.google.com.example.org/mail/u/0/#inbox/{TID}", f"https://mail.google.com@example.org/mail/u/0/#inbox/{TID}", f"https://notmail.google.com/mail/u/0/#inbox/{TID}",
                                             f"https://example.org/https://mail.google.com/mail/u/0/#inbox/{TID}", f"https://mail.google.com:8443/mail/u/0/#inbox/{TID}")))
check("thread link: a host whose dots are other characters, and a path root that is not /mail/, are refused",
      all(anc.anchor_id(u) is None and anc.same_url_key(u) == u for u in (f"https://mailXgoogleXcom/mail/u/0/#inbox/{TID}", f"https://mail-google-com/mail/u/0/#inbox/{TID}", f"https://mail.googleXcom/mail/u/0/#inbox/{TID}",
                                                                          f"https://mail.google.com/other/u/0/#inbox/{TID}", f"https://mail.google.com/mailx/u/0/#inbox/{TID}")))
check("thread link: a thread id is exactly 16 hex digits (17 and 32 are refused)",
      all(anc.anchor_id(f"https://mail.google.com/mail/u/0/#inbox/{i}") is None and anc.same_url_key(f"https://mail.google.com/mail/u/0/#inbox/{i}") == f"https://mail.google.com/mail/u/0/#inbox/{i}" for i in (TID + "c", TID + TID)))
check("thread link: an account that has a dotted name but no @ is refused, and a domain label that holds a slash after a dot is refused",
      all(anc.anchor_id(u) is None for u in (f"https://mail.google.com/mail/u/demo.example.com/#all/{TID}", f"https://mail.google.com/mail/u/demoexample.com/#all/{TID}", f"https://mail.google.com/mail/u/a@b.c/d/#all/{TID}",
                                             f"https://mail.google.com/mail/u/a@b.c.d/e/#all/{TID}")))
check("thread link: a plus in a search view is part of it (the id is read), a link with text before it or inside a query is no thread link",
      anc.anchor_id(f"https://mail.google.com/mail/u/0/#search/a+b/{TID}") == f"gmail:{TID}" and anc.same_url_key(f"https://mail.google.com/mail/u/0/#search/a+b/{TID}") == f"gmail:{TID}"
      and all(anc.anchor_id(u) is None and anc.same_url_key(u) == u.strip() for u in (f"see {FORM_A}", f"https://example.org/?u={FORM_A}", f"{FORM_A} and more", f"x {FORM_B}")))
check("thread link: the identity check strips the text around a link before it reads it",
      anc.same_url_key(f"  {FORM_B}\n") == f"gmail:{TID}" and anc.same_url_key(f"\t{FORM_A} ") == f"gmail:{TID}", [anc.same_url_key(f"  {FORM_B}\n"), anc.same_url_key(f"\t{FORM_A} ")])
anchors(add=[f"https://mail.google.com/mail/u/demo%2Btag%40example.com/#all/{TID}"])
check("thread link: the tool accepts an address whose plus is encoded", stored() == [f"https://mail.google.com/mail/u/demo%2Btag%40example.com/#all/{TID}"], stored())
for _bad in ("a@b@c", "a@b:80", "a@b"):
    refuse(f"thread link: the tool refuses the account {_bad}", lambda _bad=_bad: anchors(add=[f"https://mail.google.com/mail/u/{_bad}/#all/{TID}"]), "is not an anchor shape")
(T / "store/anchors.json").write_text("{}")

# two entries stored for one thread on one page (as an older store may hold them, one per form) behave as one anchor
from stackshot.anchors import anchor_scope as ascope
PAGE = "projects/alpha"
URL_I, URL_A, URL_U1 = f"https://mail.google.com/mail/u/0/#inbox/{TID}", f"https://mail.google.com/mail/u/0/#all/{TID}", f"https://mail.google.com/mail/u/1/#all/{TID}"
def pair(first, second, i1=("a1",), i2=("a2",)):
    return {PAGE: [{"url": first, "items": list(i1) if i1 else None, "added": 1.0, "by": "x"}, {"url": second, "items": list(i2) if i2 else None, "added": 2.0, "by": "x"}]}
for _lbl, _a, _b in (("#inbox and #all", URL_I, URL_A), ("/u/0/ and /u/1/", URL_A, URL_U1), ("a link and the raw id", URL_I, f"gmail:{TID}"), ("a link and the connector's form", URL_I, FORM_B)):
    st = pair(_a, _b)
    check(f"stored pair ({_lbl}): both entries are the one anchor key", anc.same_url_key(_a) == anc.same_url_key(_b) == f"gmail:{TID}", [anc.same_url_key(_a), anc.same_url_key(_b)])
    check(f"stored pair ({_lbl}): each item's list reads the thread once, with the URL of the entry that names it", ascope.scoped_map(st) == {"a1": [_a], "a2": [_b]}, ascope.scoped_map(st))
    check(f"stored pair ({_lbl}): an item's anchors are the thread once, with its own entry's items",
          [(e["url"], e["items"]) for e in ascope.anchor_scope(st, "a1", PAGE)] == [(_a, ["a1"])] and [(e["url"], e["items"]) for e in ascope.anchor_scope(st, "a2", PAGE)] == [(_b, ["a2"])],
          [ascope.anchor_scope(st, "a1", PAGE), ascope.anchor_scope(st, "a2", PAGE)])
    check(f"stored pair ({_lbl}): the page is found by either form", ascope.holders(st, _a) == [PAGE] and ascope.holders(st, _b) == [PAGE], [ascope.holders(st, _a), ascope.holders(st, _b)])
    st = pair(_a, _b)
    out = anc.remove(st, PAGE, [_b])
    check(f"stored pair ({_lbl}): removing one form removes both entries, the page's list and the store included", out == [] and PAGE not in st, [out, st])
    st = pair(_a, _b)
    anc.add(st, PAGE, [_b], ["a3"], by="x", account_ok=True)
    check(f"stored pair ({_lbl}): adding the URL of one entry with another item widens that entry and adds no third", [(e["url"], e["items"]) for e in st[PAGE]] == [(_a, ["a1"]), (_b, ["a2", "a3"])], st[PAGE])
    st = pair(_a, _b)
    anc.add(st, PAGE, [f"https://mail.google.com/mail/u/2/#sent/{TID}"], ["a3"], by="x", account_ok=True)
    check(f"stored pair ({_lbl}): adding a third form with another item widens the first entry and adds no third", [(e["url"], e["items"]) for e in st[PAGE]] == [(_a, ["a1", "a3"]), (_b, ["a2"])], st[PAGE])
st = pair(URL_I, URL_A, i1=("a1",), i2=("a1", "a2"))
check("stored pair (one item in both): the item's list has the thread once, the first URL added, and its anchors merge the items",
      ascope.scoped_map(st)["a1"] == [URL_I] and [(e["url"], e["items"]) for e in ascope.anchor_scope(st, "a1", PAGE)] == [(URL_I, ["a1", "a2"])], [ascope.scoped_map(st), ascope.anchor_scope(st, "a1", PAGE)])
st = {PAGE: [{"url": URL_I, "items": ["a1"], "added": 1.0, "by": "x"}, {"url": "https://example.org/other", "items": ["a1"], "added": 2.0, "by": "x"}]}
check("stored pair: another anchor on the page is not touched by the removal of a thread link", [e["url"] for e in anc.remove(st, PAGE, [FORM_B])] == ["https://example.org/other"], st)

# ---- a scope is a set: the same mailboxes in another order are one anchor
(T / "store/anchors.json").write_text("{}")
anchors(add=["gmail:q@work,home:from:pat"]); anchors(add=["gmail:q@home,work:from:pat"]); anchors(add=["gmail:q@WORK,Home:from:pat"])
check("set scope: the mailboxes in any order are one anchor, stored in label order", stored() == ["gmail:q@home,work:from:pat"], stored())
anchors(remove=["gmail:q@work,home:from:pat"])
check("set scope: a removal in the other order finds it", stored() == [], stored())
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "gmail:q@work,home:from:pat", "items": None, "added": 1, "by": "t"}]}))      # a hand-made order
anchors(add=["gmail:q@home,work:from:pat"])
check("set scope: an anchor stored in the other order is the one added to (no second entry)", stored() == ["gmail:q@work,home:from:pat"], stored())
anchors(add=["gmail:q@home,work:from:pat#mention=sam"])
check("set scope: a #mention variant is its own anchor (M31)", sorted(stored()) == ["gmail:q@home,work:from:pat#mention=sam", "gmail:q@work,home:from:pat"], stored())
anchors(remove=["gmail:q@home,work:from:pat"])
check("set scope: a removal takes the stored spelling and leaves the #mention variant", stored() == ["gmail:q@home,work:from:pat#mention=sam"], stored())
anchors(remove=["gmail:q@work,home:from:pat#mention=sam"])
check("set scope: …and the variant goes in the other order too", stored() == [], stored())
check("set scope: gmail_canonical sorts the labels and keeps a scope with an unknown name as written (M12)",
      anc.gmail_canonical("gmail:q@work,home:x", BX) == "gmail:q@home,work:x" and anc.gmail_canonical("gmail:q@work,nope:x", BX) == "gmail:q@work,nope:x"
      and anc.gmail_canonical("gmail:q:x", BX) == "gmail:q:x" and anc.gmail_canonical("gmail:q@:x", BX) == "gmail:q@:x" and anc.gmail_canonical("gmail:1111111111111111", BX) == "gmail:1111111111111111",
      (anc.gmail_canonical("gmail:q@work,nope:x", BX), anc.gmail_canonical("gmail:q@:x", BX)))
# a hand-made empty scope
check("empty scope: the title says no mailbox is named, never the plain anchor", anc.gmail_title(EMPTY, BX) == "from:pat · no mailbox named", anc.gmail_title(EMPTY, BX))
re_ = res(EMPTY)
check("empty scope: the reader reports it unreadable, saying why", re_.get("title") == "from:pat · no mailbox named" and "names no mailbox" in re_.get("unreadable", ""), re_)
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": EMPTY, "items": None, "added": 1, "by": "t"}]}))
check("empty scope: the tool list shows it as naming no mailbox", "no mailbox named" in anchors(), anchors())
(T / "store/anchors.json").write_text("{}")
# labels that differ only in case
for order in (({"Work": ADA, "work": BO}), ({"work": BO, "Work": ADA})):
    CB = dict(order)
    check("case labels: the exact spelling picks its mailbox, another case picks the label that sorts first", anc.gmail_resolve(["work"], CB) == (["work"], []) and anc.gmail_resolve(["Work"], CB) == (["Work"], [])
          and anc.gmail_resolve(["WORK"], CB) == (["Work"], []) and anc.gmail_resolve([ADA], CB) == (["Work"], []), (order, anc.gmail_resolve(["WORK"], CB)))
    check("case labels: a scope reads the mailbox its exact spelling names",
          anc.gmail_reads("gmail:q@work:x", BO, CB) and not anc.gmail_reads("gmail:q@work:x", ADA, CB) and anc.gmail_reads("gmail:q@Work:x", ADA, CB) and not anc.gmail_reads("gmail:q@Work:x", BO, CB)
          and anc.gmail_reads("gmail:q@WORK:x", ADA, CB) and not anc.gmail_reads("gmail:q@WORK:x", BO, CB), order)
    check("case labels: both spellings in one scope read both, written in label order", anc.gmail_canonical("gmail:q@work,Work:x", CB) == "gmail:q@Work,work:x" and anc.gmail_title("gmail:q@work,Work:x", CB) == "x · work, Work", anc.gmail_title("gmail:q@work,Work:x", CB))
n1, n2 = nt({"Work": ADA, "work": BO}), nt({"work": BO, "Work": ADA})
check("case labels: the startup note is one line, the same in either order, and says which mailbox another case reads (M39)",
      len(n1) == 1 and n1 == n2 and "'Work' and 'work' differ only in case" in n1[0] and "any other case of them reads 'Work'" in n1[0], (n1, n2))
check("case labels: the note does not say the last one wins (it is not true of case)", "last one wins" not in n1[0], n1)
n3 = nt({"a": ADA, "b": ADA})
check("names: two names for one address say the last one wins, and the reader does let it", len(n3) == 1 and "the last one wins" in n3[0], n3)
_names = core._cfg.CFG["anchor_hub"]["gmail_names"]
try:
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"a": ADA, "b": ADA}
    check("names: the reader gave the address its last name", gw.mailbox_labels([ADA]) == {"b": ADA}, gw.mailbox_labels([ADA]))
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"work": ADA, "my work": BO, "bad": "not-an-address", "home": BO, "x@y": CY}
    check("labels: an entry with a bad name or a bad address is skipped, the others name their mailbox (M17)", gw.mailbox_labels([ADA, BO, CY]) == {CY: CY, "home": BO, "work": ADA}, gw.mailbox_labels([ADA, BO, CY]))
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"bad": "not-an-address"}
    check("labels: an address that is no address names nothing, and the mailbox keeps its own address", gw.mailbox_labels([ADA]) == {ADA: ADA}, gw.mailbox_labels([ADA]))
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"w": "not an address"}
    check("labels: a name given to something that is no address is not used even for an account file of that name", gw.mailbox_labels(["not an address"]) == {"not an address": "not an address"}, gw.mailbox_labels(["not an address"]))
    core._cfg.CFG["anchor_hub"]["gmail_names"] = {"work": ADA, "home": BO}
    check("labels: the mailboxes are listed in name order, whichever order they are given (M19)", list(gw.mailbox_labels([CY, BO, ADA])) == [CY, "home", "work"] and list(gw.mailbox_labels([ADA, BO, CY])) == [CY, "home", "work"], list(gw.mailbox_labels([CY, BO, ADA])))
finally:
    core._cfg.CFG["anchor_hub"]["gmail_names"] = _names
check("restart: gmail_names is read at start, so a changed value waits for a restart; the poll interval is live (M43)",
      _cfgmod._restart_only("anchor_hub.gmail_names") is not None and _cfgmod._restart_only("anchor_hub.gmail_poll_seconds") is None, (_cfgmod._restart_only("anchor_hub.gmail_names"), _cfgmod._restart_only("anchor_hub.gmail_poll_seconds")))
# the removal on a project whose page is gone takes the same spellings as the removal on a page
(T / "store/anchors.json").write_text(json.dumps({"projects/gone": [{"url": "gmail:q@home,work:from:pat", "items": None, "added": 1, "by": "t"}, {"url": "gmail:q@work:from:amy", "items": None, "added": 1, "by": "t"}]}))
txt = _wt_anchors._anchors("projects/gone", remove=["gmail:q@Work,HOME:from:pat"], who="tester")
left = [e["url"] for e in json.loads((T / "store/anchors.json").read_text()).get("projects/gone", [])]
check("gone page: a removal in another case and order finds the anchor, as on a page that exists", left == ["gmail:q@work:from:amy"] and "names no page any more" in txt, (left, txt))
refuse("gone page: nothing can be added to it", lambda: _wt_anchors._anchors("projects/gone", add=["gmail:q:from:pat"], who="tester"), "still holds anchors")
(T / "store/anchors.json").write_text("{}")

# ---- the reader pages Gmail's history
class Paged(Account):
    """A mailbox whose history is six records, "1".."6", one mail each, served `size` to a page with a nextPageToken; the history ids are numbers, as Gmail's are."""
    def __init__(self, email, size):
        super().__init__(email); self.size, self.calls, self.stop = size, [], (lambda: None)
        self.recs = [{"id": str(i), "messagesAdded": [{"message": {"id": f"m{i}", "threadId": f"t{i}"}}]} for i in range(1, 7)]
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": "0"}
        if key == "gmail.users.history.list":
            self.calls.append(dict(kw))
            todo = [r for r in self.recs if int(r["id"]) > int(kw["startHistoryId"])]
            at = int(kw.get("pageToken", 0)); more = at + self.size < len(todo)
            if not more or len(self.calls) > 12: self.stop()      # the last page ends the run (and so does a runaway)
            return {"history": todo[at:at + self.size], **({"nextPageToken": str(at + self.size)} if more else {}), "historyId": "99"}
        if key == "gmail.users.messages.get": return {**super().handle(key, kw), "snippet": kw["id"]}
        return super().handle(key, kw)
def run_paged(cap, size):
    """One mailbox with Paged history, polled with `cap` pages to a poll: → (the mail heard, the history.list calls, the cursor at the end, whether a further poll is queued)."""
    env0 = pathlib.Path(core.ENVF).read_text(); acct0, cap0, hl0 = accts[ADA], gw.HISTORY_PAGES, gw.HEALTH
    try:
        pathlib.Path(core.ENVF).write_text(f"GMAIL_ACCOUNTS={ADA}\n")
        pg = accts[ADA] = Paged(ADA, size); gw.HISTORY_PAGES = cap; gw.HEALTH = 10 ** 12
        hp = core.Hub(); hp.status["receivers"] = {}; hp.triggers["google"] = FastQ(); hp.bindings = {UN: {"sess"}}
        got = []; hp.event = lambda anchor, summ, kind="slack": got.append(summ["text"]); pg.stop = hp.stopping.set
        n = len(caught); gw.run(hp)
        lp = next(t for t in caught[n:] if t.__name__ == "loop")
        hp.trigger("gmail", ADA); lp()
        return got, pg.calls, hp.savers["google"]()[ADA]["hist"], not hp.triggers["google"].empty()
    finally:
        pathlib.Path(core.ENVF).write_text(env0); accts[ADA], gw.HISTORY_PAGES, gw.HEALTH = acct0, cap0, hl0
        pathlib.Path(core.STATUS).write_text(saved_status)
got, calls, cur, more = run_paged(10, 2)
check("paging: every page of a busy mailbox's history is read in one poll, and its mail heard once", got == [f"m{i}" for i in range(1, 7)], got)
check("paging: the next page is asked for by the token the last one gave, and each call asks for the biggest page",
      [c.get("pageToken") for c in calls] == [None, "2", "4"] and all(c["startHistoryId"] == "0" and c["maxResults"] == gw.HISTORY_PAGE == 500 for c in calls), calls)
check("paging: the cursor ends at the history id Gmail reported, with no poll left queued", cur == "99" and not more, (cur, more))
got, calls, cur, more = run_paged(2, 2)
check("paging cap: a poll reads at most the cap's pages, and the rest is read on from where the poll stopped", [c["startHistoryId"] for c in calls] == ["0", "0", "4"] and [c.get("pageToken") for c in calls] == [None, "2", None], calls)
check("paging cap: no mail is lost or heard twice across the two polls", got == [f"m{i}" for i in range(1, 7)], got)
check("paging cap: the cursor ends at the history id Gmail reported", cur == "99", cur)
got, calls, cur, more = run_paged(2, 3)
check("paging cap: a history that ends on the last page the cap allows leaves no second poll", len(calls) == 2 and got == [f"m{i}" for i in range(1, 7)] and cur == "99" and not more, (calls, got, cur, more))

# ---- the reader tells an expired history from any other failure by the status, never by the text
_NONE = object()
def run_fake(make, bindings, total=None, saved=None, saved_all=None, peek=None, queue_of=None, poll=("gmail", ADA), push=None, **consts):
    """One mailbox (ADA) served by the fake `make()` returns, polled until the fake calls its stop(); `consts` are gworkspace constants set for the run.
    `saved` is what a service that ran before left for this mailbox (its read position as hub.saved holds it); None: a first start. `saved_all` is the whole of hub.saved["google"]
    instead (for a damaged file). `peek`, a list, gets what the saver gives right after the start, before the first pass. `queue_of(hub)` makes the trigger queue; `poll` is the first trigger.
    → (the (anchor, text) heard, the fake, the saved read position, whether a further poll is queued)."""
    consts = {"RETRY_SPACING": 0, **consts}      # the spacing of a mail's tries is its own tests' business: the other runs poll again at once
    env0 = pathlib.Path(core.ENVF).read_text(); acct0 = accts[ADA]; old = {k: getattr(gw, k, _NONE) for k in ("HEALTH", *consts)}      # _NONE: a constant the reader does not have (yet)
    try:
        pathlib.Path(core.ENVF).write_text(f"GMAIL_ACCOUNTS={ADA}\n")
        pg = accts[ADA] = make(); gw.HEALTH = 10 ** 12
        for k, v in consts.items(): setattr(gw, k, v)
        hp = core.Hub(); hp.status["receivers"] = {}; hp.triggers["google"] = FastQ(); hp.bindings = {k: {"sess"} for k in bindings}
        if queue_of: hp.triggers["google"] = queue_of(hp)
        if push is not None: hp.push = push      # what the push channels say per kind and mailbox (mode push: Google tells the hub of new inbox mail)
        if saved is not None: hp.saved = {"google": {ADA: saved}}
        if saved_all is not None: hp.saved = {"google": saved_all}
        got = []; pg.stop = hp.stopping.set; pg.poke = lambda: hp.trigger("gmail", ADA)
        def heard_(anchor, summ, kind="slack"):
            got.append((anchor, summ["text"]))
            if total is not None and len(got) >= total: hp.stopping.set()      # everything expected is heard: the pass in hand ends the run
        hp.event = heard_
        n = len(caught); gw.run(hp)
        if peek is not None: peek.append(hp.savers["google"]()[ADA])
        lp = next(t for t in caught[n:] if t.__name__ == "loop")
        hp.triggers["google"].put(poll); lp()
        return got, pg, hp.savers["google"]()[ADA], not hp.triggers["google"].empty()
    finally:
        pathlib.Path(core.ENVF).write_text(env0); accts[ADA] = acct0
        for k, v in old.items():
            if v is _NONE: gw.__dict__.pop(k, None)
            else: setattr(gw, k, v)
        pathlib.Path(core.STATUS).write_text(saved_status)
class HttpErr(Exception):
    """What googleapiclient raises: a message that spells out the request URL, and the status on .resp."""
    def __init__(self, status, text): super().__init__(text); self.resp = types.SimpleNamespace(status=status)
class Failing(Account):
    """history.list answers with one error; getProfile numbers its answers p1, p2, ... so a resync shows."""
    def __init__(self, email, status, text): super().__init__(email); self.status, self.text, self.profiles, self.gets = status, text, 0, 0
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": self.profiles += 1; return {"historyId": f"p{self.profiles}"}
        if key == "gmail.users.history.list": self.stop(); raise HttpErr(self.status, self.text)
        if key == "gmail.users.messages.get": self.gets += 1
        return super().handle(key, kw)
URL404 = "<HttpError 503 when requesting https://gmail.googleapis.com/gmail/v1/users/me/history?startHistoryId=404404&pageToken=4040&alt=json returned \"Backend Error\">"
got, pg, sv, more = run_fake(lambda: Failing(ADA, 503, URL404), [UN])
check("expired history: a 503 whose text holds '404' leaves the cursor alone (no resync from getProfile), delivers nothing and asks for no second poll",
      sv["hist"] == "p2" and pg.profiles == 2 and got == [] and not more, (sv, pg.profiles, got, more))
got, pg, sv, more = run_fake(lambda: Failing(ADA, 429, URL404.replace("503", "429")), [UN])
check("expired history: a 429 with '404' in its URL leaves the cursor alone too", sv["hist"] == "p2" and pg.profiles == 2 and got == [], (sv, pg.profiles))
got, pg, sv, more = run_fake(lambda: Failing(ADA, 404, "Requested entity was not found."), [UN])
check("expired history: Google's own 404 (the status, with no '404' in the text) resyncs the cursor from getProfile", sv["hist"] == "p3" and pg.profiles == 3 and got == [], (sv, pg.profiles))
class StatusCode(Exception):
    status_code = 404
check("expired history: the status is read from resp.status, status_code or status, never from the text",
      gw.http_status(HttpErr(404, "x")) == 404 and gw.http_status(StatusCode("404")) == 404 and gw.http_status(types.SimpleNamespace(status=404)) == 404
      and gw.http_status(Exception("HTTP 404 /history?startHistoryId=404")) is None and gw.http_status(HttpErr(503, "404")) == 503, gw.http_status(HttpErr(503, "404")))

# ---- API calls per poll: no get for a mailbox nobody reads, a cap on gets per poll, and mail never delivered twice
class Many(Account):
    """A mailbox whose history is `n` records, "1".."n", each adding `per` mails (m<i>-<j>, thread t<i>-<j>), served `size` to a page; `inclusive` makes startHistoryId inclusive
    (the record at the cursor comes back). It counts its history.list and messages.get calls and stops the run after `stop_lists` history.list calls (a runaway guard)."""
    def __init__(self, email, n, per=1, size=500, inclusive=False, stop_lists=12, dup=False):
        super().__init__(email); self.size, self.inclusive, self.stop_lists, self.lists, self.gets, self.starts = size, inclusive, stop_lists, 0, 0, []
        self.gets_at = []; self.poke = lambda: None      # the gets made when each history.list call came; a way to ask for another poll
        self.n = n; self.recs = [{"id": str(i), "messagesAdded": [{"message": {"id": f"m{i}-{j}", "threadId": f"t{i}-{j}"}} for j in range(per)]} for i in range(1, n + 1)]
        if dup:      # the first record's mail is named again in every later record (a mail changed by a later event is added to the history again)
            for r in self.recs[1:]: r["messagesAdded"].append(self.recs[0]["messagesAdded"][0])
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": "0"}
        if key == "gmail.users.history.list":
            self.lists += 1; self.gets_at.append(self.gets)
            if "pageToken" not in kw: self.starts.append(kw["startHistoryId"])
            s = int(kw["startHistoryId"]); todo = [r for r in self.recs if (int(r["id"]) >= s if self.inclusive else int(r["id"]) > s)]
            at = int(kw.get("pageToken", 0)); more = at + self.size < len(todo)
            if self.lists >= self.stop_lists: self.stop()
            return {"history": todo[at:at + self.size], **({"nextPageToken": str(at + self.size)} if more else {}), "historyId": str(self.n)}
        if key == "gmail.users.messages.get": self.gets += 1; return {**super().handle(key, kw), "snippet": kw["id"]}
        return super().handle(key, kw)
def ids(n, per=1): return [f"m{i}-{j}" for i in range(1, n + 1) for j in range(per)]
got, pg, sv, more = run_fake(lambda: Many(ADA, 10, stop_lists=1), ["gmail:q@home:from:pat"])
check("gets: a mailbox that no query anchor reads makes no messages.get call, and its cursor still moves on", pg.gets == 0 and got == [] and sv["hist"] == "10", (pg.gets, got, sv))
got, pg, sv, more = run_fake(lambda: Many(ADA, 10, stop_lists=1), ["gmail:q@home:from:pat", "gmail:t3-0"])
check("gets: a thread anchor needs the get for its own thread's mail and no other", pg.gets == 1 and got == [("gmail:t3-0", "m3-0")], (pg.gets, got))
got, pg, sv, more = run_fake(lambda: Many(ADA, 10, stop_lists=1), ["gmail:q@work:from:pat"])
check("gets: a query anchor that reads the mailbox gets every mail once", pg.gets == 10 and sorted(t for _a, t in got) == sorted(ids(10)), (pg.gets, got))
check("gets: the default cap is 200 and the default pages are 10", gw.MESSAGE_GETS == 200 and gw.HISTORY_PAGES == 10 and gw.HISTORY_PAGE == 500, (gw.MESSAGE_GETS, gw.HISTORY_PAGES))
got, pg, sv, more = run_fake(lambda: Many(ADA, 500), [UN], total=500)
check("cap: 500 added mails with the default cap take three polls", pg.lists == 3 and pg.starts == ["0", "200", "400"], (pg.lists, pg.starts))
check("cap: every mail is delivered exactly once, 500 gets in all, and no poll is left queued", sorted(t for _a, t in got) == sorted(ids(500)) and len(got) == 500 and pg.gets == 500 and not more, (len(got), pg.gets, more))
check("cap: the cursor ends at the history id Gmail reported", sv["hist"] == "500", sv)
got, pg, sv, more = run_fake(lambda: Many(ADA, 100, per=3), [UN], total=300)
check("cap: a record is never split: the poll stops before the record that would pass the cap, and the cursor is the last record handled whole",
      pg.starts == ["0", "66"] and pg.gets == 300 and sorted(t for _a, t in got) == sorted(ids(100, 3)) and len(got) == 300 and not more, (pg.starts, pg.gets, len(got), more))
got, pg, sv, more = run_fake(lambda: Many(ADA, 2, per=250), [UN], total=500)
check("cap: one record holding more mails than the cap is handled whole (the poll cannot stall), the next record in the next poll", pg.starts == ["0", "1"] and len(got) == 500 and pg.gets == 500, (pg.starts, len(got), pg.gets))
got, pg, sv, more = run_fake(lambda: Many(ADA, 6, inclusive=True), [UN], total=6, MESSAGE_GETS=2)
check("inclusive cursor: a repeated last record is neither fetched nor delivered again (capped polls)", pg.starts == ["0", "2", "4"] and pg.gets == 6 and sorted(t for _a, t in got) == sorted(ids(6)) and len(got) == 6, (pg.starts, pg.gets, got))
got, pg, sv, more = run_fake(lambda: Many(ADA, 6, size=2, inclusive=True), [UN], total=6, HISTORY_PAGES=2)
check("inclusive cursor: the record at a page cap repeats on the next poll and is delivered once", pg.starts == ["0", "4"] and sorted(t for _a, t in got) == sorted(ids(6)) and len(got) == 6 and pg.gets == 6, (pg.starts, pg.gets, got))
check("inclusive cursor: the handled mail is saved with the cursor, bounded", len(sv["sent"]) == 6 and set(sv["sent"]) == set(ids(6)), sv)
got, pg, sv, more = run_fake(lambda: Many(ADA, 12, stop_lists=1), [UN], SENT_KEEP=5)
check("inclusive cursor: only the last SENT_KEEP handled mails are kept", sv["sent"] == ids(12)[-5:], sv)
got, pg, sv, more = run_fake(lambda: Many(ADA, 3, size=1, dup=True), [UN], total=3)
check("dedupe: a mail named in several history records of one poll, also on different pages, is fetched and delivered once",
      pg.lists == 3 and pg.gets == 3 and sorted(t for _a, t in got) == ["m1-0", "m2-0", "m3-0"] and len(got) == 3, (pg.lists, pg.gets, got))
got, pg, sv, more = run_fake(lambda: Many(ADA, 3, dup=True), [UN], total=3)
check("dedupe: …and so when the records come on one page", pg.gets == 3 and sorted(t for _a, t in got) == ["m1-0", "m2-0", "m3-0"] and len(got) == 3, (pg.gets, got))
class NoId(Many):
    """History records that carry no id (Gmail gives every record one; the reader must not depend on it)."""
    def handle(self, key, kw):
        r = super().handle(key, kw)
        return {**r, "history": [{k: v for k, v in x.items() if k != "id"} for x in r["history"]]} if "history" in r else r
got, pg, sv, more = run_fake(lambda: NoId(ADA, 4, size=2, stop_lists=4), [UN], HISTORY_PAGES=1)
check("page cap: a last record with no id keeps the old cursor (no KeyError), and the mail read again is delivered once",
      sv["hist"] == "0" and pg.lists == 4 and sorted(t for _a, t in got) == ["m1-0", "m2-0"] and len(got) == 2 and pg.gets == 2, (sv, pg.lists, got))
got, pg, sv, more = run_fake(lambda: Many(ADA, 12, size=1), [UN], total=12)
check("pages: with the module's own bound (not set here) a poll reads ten pages of history and the next poll goes on from the last record read",
      pg.starts == ["0", "10"] and pg.lists == 12 and sorted(t for _a, t in got) == sorted(ids(12)) and len(got) == 12 and not more, (pg.starts, pg.lists, len(got), more))

# ---- a restart resumes from the saved read position: mail that arrives while the service is stopped is still delivered
import contextlib
@contextlib.contextmanager
def block(name):
    try: yield
    except Exception as e: check(f"{name}: raised {type(e).__name__}", False, repr(e)[:400])
class Live(Many):
    """A Many whose getProfile answers the mailbox's current position (its last history id), as Gmail's does: a start that resets the cursor to `now` skips what the mailbox gained meanwhile."""
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": str(self.n)}
        if key == "gmail.users.history.list":
            try: return super().handle(key, kw)
            finally:
                if self.lists >= self.stop_lists: self.stop()      # also when the call raised (a position it cannot read): the run ends, a failing check and not a hang
        return super().handle(key, kw)
class Flaky(Many):
    """A Many whose messages.get fails (a 500) for the mail ids in `fail`, that many times each; it asks for another poll after each history.list until its last, and counts the attempts per id."""
    def __init__(self, email, n, fail=None, **kw): super().__init__(email, n, **kw); self.fail, self.attempts = dict(fail or {}), {}
    def handle(self, key, kw):
        if key == "gmail.users.messages.get":
            mid = kw["id"]; self.attempts[mid] = self.attempts.get(mid, 0) + 1
            if self.fail.get(mid, 0) > 0: self.fail[mid] -= 1; raise HttpErr(500, "Backend Error")
        out = super().handle(key, kw)
        if key == "gmail.users.history.list" and self.lists < self.stop_lists: self.poke()
        return out
class DupRec(Many):
    """A Many whose every history record names each of its mails twice."""
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for r in self.recs: r["messagesAdded"] = r["messagesAdded"] + r["messagesAdded"][::-1]
class Sized(Many):
    """A Many whose record i holds sizes[i-1] mails."""
    def __init__(self, email, sizes, **kw):
        super().__init__(email, len(sizes), **kw)
        self.recs = [{"id": str(i), "messagesAdded": [{"message": {"id": f"m{i}-{j}", "threadId": f"t{i}-{j}"}} for j in range(k)]} for i, k in enumerate(sizes, 1)]
heardids = lambda got: sorted(t for _a, t in got)
DR = "drive:f1"
with block("restart"):
    got1, pg1, sv1, _m = run_fake(lambda: Live(ADA, 3, stop_lists=1), [UN])
    check("restart: a first start (nothing saved) begins at now: the three mails there already are not delivered, and the position is saved", got1 == [] and sv1["hist"] == "3", (got1, sv1))
    got2, pg2, sv2, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved=sv1)
    check("restart: mail that arrived while the service was stopped is delivered after the restart, once (the saved position is kept, not reset to now)",
          heardids(got2) == ["m4-0", "m5-0"] and len(got2) == 2 and sv2["hist"] == "5" and pg2.starts == ["3"], (got2, sv2, pg2.starts))
    got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": "3", "sent": ["m4-0"]})
    check("restart: a mail the saved state lists as handled is not delivered again, the others are", [t for _a, t in got] == ["m5-0"] and pg.gets == 1 and sv["sent"] == ["m4-0", "m5-0"], (got, pg.gets, sv))
    class Bind(FastQ):
        """A trigger queue that binds the anchor between the first pass and the second: the first pass sees nothing bound, and the kind becomes bound while the service runs."""
        def __init__(self, hub, anchor): super().__init__(); self.hub, self.anchor, self.calls = hub, anchor, 0
        def get(self, block=True, timeout=None):
            self.calls += 1
            if self.calls == 1: self.hub.bindings = {self.anchor: {"sess"}}; return ("gmail", ADA)
            if self.calls == 2: self.put(("gmail", ADA)); raise queue.Empty
            return super().get(block, timeout)
    got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [], saved={"hist": "3"}, queue_of=lambda hp: Bind(hp, UN))
    check("restart: a kind bound only after the start (the saved position may be old) begins at now, as a first binding does", got == [] and sv["hist"] == "5" and pg.starts == ["5"], (got, sv, pg.starts))
    pre = []
    got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": "3", "page": "d3", "sent": ["m1-0"]}, peek=pre)
    check("save: before the first pass the saver gives the position it loaded, so a start cut short does not lose it",
          pre and pre[0]["hist"] == "3" and pre[0]["page"] == "d3" and pre[0]["sent"] == ["m1-0"] and pre[0].get("retry") == [], pre)
    check("save: after a pass the position of a kind that is not bound is not saved (it goes stale; a later start must not resume it), the bound kind's is",
          sv["hist"] == "5" and sv["page"] is None, sv)
    got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN, DR], saved={"hist": "3", "page": "d3"})
    check("save: with a Drive anchor bound as well, its position is saved too", sv["page"] is not None and sv["hist"] == "5", sv)
    pre = []
    run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": "3", "sent": [f"x{i}" for i in range(12)]}, peek=pre, SENT_KEEP=5)
    check("save: the saved list of handled mails is cut to SENT_KEEP at the start", pre and pre[0]["sent"] == [f"x{i}" for i in range(7, 12)], pre)
with block("drive restart"):
    class DriveFake(Account):
        """A Drive whose change list is one change for the page token "d3" and nothing for any other; every getStartPageToken answer is new (tok1, tok2, ...); `gone` makes changes.list answer 404."""
        def __init__(self, email, gone=False): super().__init__(email); self.gone, self.tokens, self.asked = gone, 0, []
        def handle(self, key, kw):
            if key == "drive.changes.getStartPageToken": self.tokens += 1; return {"startPageToken": f"tok{self.tokens}"}
            if key == "drive.changes.list":
                self.asked.append(kw["pageToken"]); self.stop()
                if self.gone: raise HttpErr(404, "Invalid page token")
                if kw["pageToken"] == "d3": return {"changes": [{"fileId": "f1", "time": "2026-11-10T10:00:00Z", "file": {"name": "N", "lastModifyingUser": {"emailAddress": "other@example.test"}}}], "newStartPageToken": "d5"}
                if kw["pageToken"] == "d7": return {"changes": [{"changeType": "drive", "driveId": "sd1", "time": "2026-11-10T09:59:00Z"},
                    {"fileId": "f1", "time": "2026-11-10T10:00:00Z", "file": {"name": "N", "lastModifyingUser": {"emailAddress": "other@example.test"}}}], "newStartPageToken": "d8"}
                return {"newStartPageToken": kw["pageToken"]}
            return super().handle(key, kw)
    got, pg, sv, _m = run_fake(lambda: DriveFake(ADA), [DR], saved={"page": "d7"}, poll=("drive", ADA))
    check("drive no file id: a change without a fileId (a shared drive's own change) is skipped, the next change on the page is still delivered and the page token moves on", got == [(DR, "changed it")] and pg.asked == ["d7"] and sv["page"] == "d8", (got, pg.asked, sv))
    got, pg, sv, _m = run_fake(lambda: DriveFake(ADA), [DR], saved={"page": "d3"}, poll=("drive", ADA))
    check("drive restart: a change made while the service was stopped is delivered after the restart (the saved page token is kept)", got == [(DR, "changed it")] and pg.asked == ["d3"] and sv["page"] == "d5", (got, pg.asked, sv))
    got, pg, sv, _m = run_fake(lambda: DriveFake(ADA), [DR], poll=("drive", ADA))
    check("drive restart: a first start (nothing saved) reads from now", got == [] and pg.asked == ["tok2"], (got, pg.asked))
    got, pg, sv, _m = run_fake(lambda: DriveFake(ADA, gone=True), [DR], saved={"page": "d3"}, poll=("drive", ADA))
    check("drive restart: a saved page token Google answers with 404 is read again from now, once, and nothing is delivered", got == [] and pg.asked == ["d3"] and pg.tokens == 2 and sv["page"] == "tok2", (got, pg.asked, pg.tokens, sv))
with block("expired"):
    got, pg, sv, more = run_fake(lambda: Failing(ADA, 404, "Requested entity was not found."), [UN], saved={"hist": "3"})
    check("restart: a saved position Google answers with 404 (history older than about a week) is read again from now, with no crash, no flood, and no second reset", sv["hist"] == "p2" and pg.profiles == 2 and got == [] and pg.gets == 0 and not more, (sv, pg.profiles, got, more))
with block("wrong types"):
    BADH = [5, 5.5, True, "", "abc", "3x", "-3", [], ["3"], {}, {"a": 1}, None]
    BADP = [5, True, "", [], {}, ["d3"], None]
    BADS = [None, 5, 5.5, True, "m4-0", {}, {"m4-0": 1}, [1, 2], ["m4-0", 5], [["m4-0"]]]
    BADR = [None, 5, True, "abc", {}, {"m": 1}, [["zz"]], [["zz", "tzz"]], [["zz", "tzz", "1"]], [["zz", "tzz", 0]], [["zz", "tzz", 99]], [["zz", "tzz", True]], [["zz", "tzz", 1.0]], [["zz", "", 1]], [["", "tzz", 1]], [[1, 2, 3]], [5], ["zz"],
            [["zz", "tzz", 1, "9"]], [["zz", "tzz", 1, True]], [["zz", "tzz", 1, None]], [["zz", "tzz", 1, 5.0, 6]]]      # "zz" is no mail of the mailbox: fetched, it would be delivered
    for v in BADH:
        got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": v, "sent": []})
        check(f"wrong type: a saved hist {v!r} is ignored (a first binding: from now), with no crash", got == [] and sv["hist"] == "5", (got, sv))
    for v in BADP:
        got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN, DR], saved={"hist": "3", "page": v})
        check(f"wrong type: a saved page {v!r} is ignored (the Drive position starts at now) and the good hist is kept", heardids(got) == ["m4-0", "m5-0"] and sv["page"] == "p1", (got, sv))
    for v in BADS:
        got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": "3", "sent": v})
        check(f"wrong type: a saved sent {v!r} is ignored, and the good hist is kept", heardids(got) == ["m4-0", "m5-0"] and sv["sent"] == ["m4-0", "m5-0"], (got, sv))
    for v in BADR:
        got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved={"hist": "3", "retry": v})
        check(f"wrong type: a saved retry {v!r} is ignored, and the good hist is kept", heardids(got) == ["m4-0", "m5-0"] and pg.gets == 2 and sv["retry"] == [], (got, pg.gets, sv))
    for v in ([], "x", 5, True, [ADA], {ADA: []}, {ADA: "x"}, {ADA: 5}, {ADA: True}, None):
        got, pg, sv, _m = run_fake(lambda: Live(ADA, 5, stop_lists=1), [UN], saved_all=v)
        check(f"wrong type: a saved google section {v!r} is ignored (a first start)", got == [] and sv["hist"] == "5", (got, sv))
with block("duplicates"):
    got, pg, sv, _m = run_fake(lambda: DupRec(ADA, 3, stop_lists=1), [UN])
    check("dedupe: a mail named twice in one history record is fetched and delivered once", pg.gets == 3 and heardids(got) == ids(3) and len(got) == 3, (pg.gets, got))
    got, pg, sv, _m = run_fake(lambda: DupRec(ADA, 2, per=2, stop_lists=1), [UN], MESSAGE_GETS=2)
    check("dedupe: the cap counts each mail of a record once", pg.gets == 2 and pg.starts == ["0"] and len(got) == 2, (pg.gets, pg.starts, got))
with block("retry"):
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 3, fail={"m2-0": 1}, stop_lists=6), [UN], total=3)
    check("retry: a messages.get that failed is tried again at a later poll and its mail is delivered, once", heardids(got) == ids(3) and len(got) == 3 and pg.attempts["m2-0"] == 2 and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 3, fail={"m2-0": 99}, stop_lists=6), [UN])
    check("retry: a get that keeps failing is tried GET_TRIES times in all, then given up on (the others are delivered, nothing stays queued)",
          pg.attempts["m2-0"] == gw.GET_TRIES == 3 and heardids(got) == ["m1-0", "m3-0"] and sv["retry"] == [] and sv["hist"] == "3", (pg.attempts, got, sv))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 4, inclusive=True, fail={"m4-0": 99}, stop_lists=8), [UN])
    check("stall: an inclusive position whose own record's get fails advances after GET_TRIES tries, the record read again is not fetched again, and the other mail is delivered once",
          pg.attempts["m4-0"] == gw.GET_TRIES and heardids(got) == ids(3) and len(got) == 3 and sv["hist"] == "4" and sv["retry"] == [], (pg.attempts, got, sv))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 3, fail={"m2-0": 99}, stop_lists=1), [UN])
    check("retry: a failed get is saved with the position and its tries so far", heardids(got) == ["m1-0", "m3-0"] and [e[:3] for e in sv["retry"]] == [["m2-0", "t2-0", 1]] and sv["hist"] == "3", (got, sv))
    got2, pg2, sv2, _m = run_fake(lambda: Flaky(ADA, 3, stop_lists=1), [UN], saved=sv)
    check("retry: after a restart the saved failed get is tried again and delivered once, with nothing else delivered again", heardids(got2) == ["m2-0"] and pg2.attempts == {"m2-0": 1} and sv2["retry"] == [], (got2, pg2.attempts, sv2))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 3, fail={"m2-0": 99}, stop_lists=1), [UN], saved={"hist": "3", "retry": [["m2-0", "t2-0", 2]]})
    check("retry: a saved failed get on its last try that fails again is given up on", pg.attempts == {"m2-0": 1} and sv["retry"] == [] and got == [], (pg.attempts, got, sv))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 5, fail={f"m{i}-0": 99 for i in range(1, 6)}, stop_lists=1), [UN], RETRY_KEEP=3)
    check("retry: at most RETRY_KEEP failed gets are kept, the newest", [e[:3] for e in sv["retry"]] == [["m3-0", "t3-0", 1], ["m4-0", "t4-0", 1], ["m5-0", "t5-0", 1]], sv)
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 3, fail={"m2-0": 99}, stop_lists=1), ["gmail:q@home:from:pat"], saved={"hist": "3", "retry": [["m2-0", "t2-0", 1]]})
    check("retry: a saved failed get nobody reads any more is dropped without a get", pg.attempts == {} and sv["retry"] == [] and got == [], (pg.attempts, got, sv))
    got, pg, sv, more = run_fake(lambda: Flaky(ADA, 2, stop_lists=1), [UN], saved={"hist": "0", "retry": [["r1", "tr1", 1], ["r2", "tr2", 1], ["r3", "tr3", 1]]}, MESSAGE_GETS=3)
    check("retry: the tried-again gets count against MESSAGE_GETS: a poll that used the cap on them reads no new record, and goes on from where it was at once",
          heardids(got) == ["r1", "r2", "r3"] and sv["hist"] == "0" and more and sv["retry"] == [], (got, sv, more))
    got, pg, sv, more = run_fake(lambda: Flaky(ADA, 2, stop_lists=1), [UN], saved={"hist": "2", "sent": ["r1"], "retry": [["r1", "tr1", 1]]})
    check("retry: a saved failed get whose mail is already handled is not fetched again", pg.attempts == {} and got == [] and sv["retry"] == [], (pg.attempts, got, sv))
with block("retry review"):
    class LiveFlaky(Live, Flaky):
        """A Flaky whose getProfile answers the mailbox's current position, as a Live's does."""
    class Expired(LiveFlaky):
        """A LiveFlaky whose first history.list answers Google's 404 (the saved position is gone) and asks for another poll."""
        def __init__(self, *a, **kw): super().__init__(*a, **kw); self.expired = False
        def handle(self, key, kw):
            if key == "gmail.users.history.list" and not self.expired: self.expired = True; self.poke(); raise HttpErr(404, "Requested entity was not found.")
            return super().handle(key, kw)
    class GuardQ(FastQ):
        """A trigger queue that ends the run after 200 empty looks (a poll that is not asked for again would spin for ever)."""
        def __init__(self, hub): super().__init__(); self.hub, self.looks = hub, 0
        def get(self, block=True, timeout=None):
            self.looks += 1
            if self.looks > 200: self.hub.stopping.set()
            return super().get(block, timeout)
    OLD = {"hist": "3", "retry": [["m2-0", "t2-0", 1]]}
    got, pg, sv, _m = run_fake(lambda: LiveFlaky(ADA, 5, stop_lists=1), [], saved=OLD, queue_of=lambda hp: Bind(hp, UN))
    check("reset: a saved failed get is not delivered after its kind's position was reset to now (the kind was bound only after the start): nothing from before now is delivered",
          got == [] and pg.attempts == {} and sv["hist"] == "5" and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = run_fake(lambda: LiveFlaky(ADA, 5, stop_lists=1), [UN], saved={"retry": [["m2-0", "t2-0", 1]]})
    check("reset: a saved failed get with no saved position (a first binding, from now) is not delivered either", got == [] and pg.attempts == {} and sv["hist"] == "5" and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = run_fake(lambda: Expired(ADA, 5, stop_lists=1), [UN], saved=OLD)
    check("reset: a saved failed get is dropped when Google's 404 sends the position to now, and is not delivered at the next poll",
          got == [] and pg.attempts == {} and sv["hist"] == "5" and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = run_fake(lambda: Flaky(ADA, 5, stop_lists=1), [UN], saved=OLD)
    check("reset: a saved failed get whose position is kept (a restart) is still tried again and delivered", heardids(got) == ["m2-0", "m4-0", "m5-0"] and sv["retry"] == [], (got, pg.attempts, sv))
    SEVEN = {"hist": "2", "retry": [[f"r{i}", f"tr{i}", 1] for i in range(1, 8)]}
    got, pg, sv, more = run_fake(lambda: Flaky(ADA, 2, stop_lists=1), [UN], saved=SEVEN, MESSAGE_GETS=3)
    check("cap: the saved failed gets are tried at most MESSAGE_GETS a poll (7 saved, a cap of 3: 3 gets); the rest stay saved untouched and another poll is asked for at once",
          heardids(got) == ["r1", "r2", "r3"] and pg.attempts == {"r1": 1, "r2": 1, "r3": 1} and [e[:3] for e in sv["retry"]] == SEVEN["retry"][3:] and more, (got, pg.attempts, sv, more))
    got, pg, sv, more = run_fake(lambda: Flaky(ADA, 2, stop_lists=3), [UN], saved=SEVEN, MESSAGE_GETS=3, total=7)
    check("cap: the left-over failed gets are tried by the next polls, 3 a poll, and each is delivered once", pg.gets_at == [0, 3, 6] and heardids(got) == [f"r{i}" for i in range(1, 8)] and len(got) == 7 and sv["retry"] == [], (pg.gets_at, got, sv))
    got, pg, sv, more = run_fake(lambda: Flaky(ADA, 2, fail={"r1": 99}, stop_lists=1), [UN], saved={"hist": "2", "retry": [["r1", "tr1", 2], ["r2", "tr2", 1], ["r3", "tr3", 1]]}, MESSAGE_GETS=1)
    check("cap: an entry left over keeps its tries, and the entry on its last try that fails again is given up on when its turn comes",
          pg.attempts == {"r1": 1} and got == [] and [e[:3] for e in sv["retry"]] == [["r2", "tr2", 1], ["r3", "tr3", 1]] and "r1" in sv["sent"], (pg.attempts, got, sv))
    clk = [1000.0]
    class Ticking(Flaky):
        """A Flaky whose injected clock moves `step` s at each history.list (the poll's own look at the clock comes after it)."""
        def __init__(self, *a, step=1, **kw): super().__init__(*a, **kw); self.step = step
        def handle(self, key, kw):
            if key == "gmail.users.history.list": clk[0] += self.step
            return super().handle(key, kw)
    def ticking(step, saved=None, polls=6, fail=99):
        clk[0] = 1000.0
        return run_fake(lambda: Ticking(ADA, 3, fail={"m2-0": fail}, step=step, stop_lists=polls), [UN], saved=saved, CLOCK=lambda: clk[0], RETRY_SPACING=60)
    got, pg, sv, _m = ticking(1)
    check("spacing: a failed get is not tried again within RETRY_SPACING s, however many polls come (6 polls a second apart: one try), and it is saved with the time of its try",
          pg.attempts["m2-0"] == 1 and sv["retry"] == [["m2-0", "t2-0", 1, 1001.0]] and heardids(got) == ["m1-0", "m3-0"], (pg.attempts, sv, got))
    got, pg, sv, _m = ticking(59, polls=2)
    check("spacing: 59 s after its try a failed get is not yet tried again", pg.attempts["m2-0"] == 1 and sv["retry"] == [["m2-0", "t2-0", 1, 1059.0]], (pg.attempts, sv))
    got, pg, sv, _m = ticking(60)
    check("spacing: 60 s after its try it is tried again: GET_TRIES tries in all, then given up on, and the other mail is delivered", pg.attempts["m2-0"] == gw.GET_TRIES and sv["retry"] == [] and heardids(got) == ["m1-0", "m3-0"], (pg.attempts, sv, got))
    got, pg, sv, _m = ticking(60, fail=1, polls=2)
    check("spacing: a get that fails once and is tried again after the spacing is delivered, once", pg.attempts["m2-0"] == 2 and heardids(got) == ids(3) and sv["retry"] == [], (pg.attempts, got, sv))
    got, pg, sv, _m = ticking(1, saved={"hist": "3", "retry": [["m2-0", "t2-0", 1, 900.0]]}, polls=4)
    check("spacing: a second failed try is timed too (a due entry that fails again waits for its next try: one try in 4 polls a second apart, then saved with tries 2 and its time)",
          pg.attempts == {"m2-0": 1} and sv["retry"] == [["m2-0", "t2-0", 2, 1001.0]] and "m2-0" not in sv["sent"], (pg.attempts, sv))
    got, pg, sv, _m = ticking(1, saved={"hist": "3", "retry": [["m2-0", "t2-0", 1]]}, polls=1, fail=0)
    check("spacing: a saved entry with no time (saved by an earlier version) is tried at once", heardids(got) == ["m2-0"] and pg.attempts == {"m2-0": 1} and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = ticking(1, saved={"hist": "3", "retry": [["m2-0", "t2-0", 1, 9e9]]}, polls=1, fail=0)
    check("spacing: a time in the future (the clock went back) does not hold an entry for ever: it is tried at once", heardids(got) == ["m2-0"] and sv["retry"] == [], (got, pg.attempts, sv))
    got, pg, sv, _m = ticking(1, saved={"hist": "3", "retry": [["m2-0", "t2-0", 1, 1000.0]]}, polls=1, fail=0)
    check("spacing: a saved entry tried a second ago waits, saved as it was, and its mail is not delivered", got == [] and pg.attempts == {} and sv["retry"] == [["m2-0", "t2-0", 1, 1000.0]], (got, pg.attempts, sv))

with block("drive pages"):
    class DrivePaged(Account):
        """A Drive whose changes are three pages, "d3" (one change, next page "d4"), "d4" (one change, "d5") and "d5" (one change, the new start token "d6"); the run ends after the third."""
        def __init__(self, email): super().__init__(email); self.asked = []
        def handle(self, key, kw):
            if key == "drive.changes.getStartPageToken": return {"startPageToken": "tok"}
            if key == "drive.changes.list":
                self.asked.append(kw["pageToken"]); n = int(kw["pageToken"][1:])
                if n == 5: self.stop()
                ch = [{"fileId": f"f{n}", "time": "2026-11-10T10:00:00Z", "file": {"name": f"N{n}", "lastModifyingUser": {"emailAddress": "other@example.test"}}}]
                return {"changes": ch, **({"nextPageToken": f"d{n + 1}"} if n < 5 else {"newStartPageToken": "d6"})}
            return super().handle(key, kw)
    got, pg, sv, more = run_fake(lambda: DrivePaged(ADA), ["drive:f3", "drive:f4", "drive:f5"], saved={"page": "d3"}, poll=("drive", ADA), queue_of=GuardQ)
    check("drive pages: while Drive's answer has a next page the poll is asked for again at once, so a downtime's many changes are read by the polls in a row and each is delivered once",
          pg.asked == ["d3", "d4", "d5"] and sorted(a for a, _t in got) == ["drive:f3", "drive:f4", "drive:f5"] and sv["page"] == "d6" and not more, (pg.asked, got, sv, more))
    got, pg, sv, more = run_fake(lambda: DrivePaged(ADA), ["drive:f5"], saved={"page": "d5"}, poll=("drive", ADA), queue_of=GuardQ)
    check("drive pages: the last page (a new start token, no next page) asks for no further poll", pg.asked == ["d5"] and sv["page"] == "d6" and not more, (pg.asked, sv, more))
with block("oversize"):
    got, pg, sv, _m = run_fake(lambda: Sized(ADA, [250, 1, 1], stop_lists=6), [UN], total=252)
    check("oversize: one history record holding more mails than MESSAGE_GETS is handled whole in one poll (250 gets against the cap of 200); the next record waits for the next poll",
          pg.gets_at[:2] == [0, 250] and pg.starts == ["0", "1"] and len(got) == 252 and sv["hist"] == "3", (pg.gets_at, pg.starts, len(got), sv))

# ---- the sent-mail watch: while the server's watch file says count or on, the reader also reads the mail the user sends and leaves one private file (mode 0600) for each; off reads none
from stackshot.anchors import sent_mail as SMAIL
class SentBox(Many):
    """A Many of four history records: an inbox mail, a sent mail (To Jane, Cc Sam), a draft and a second sent mail with a To of two; the history carries each mail's labels as Gmail's does."""
    LABELS = {"m1-0": ["INBOX"], "m2-0": ["SENT"], "m3-0": ["DRAFT"], "m4-0": ["SENT", "INBOX"]}
    TO = {"m2-0": "Jane Roe <Jane@Example.org>", "m4-0": '"Roe, Jane" <jane@example.org>, sam@example.org'}
    def __init__(self, email, **kw):
        super().__init__(email, 4, **kw); self.got = []
        for r in self.recs:
            for m in r["messagesAdded"]: m["message"]["labelIds"] = list(self.LABELS[m["message"]["id"]])
    def handle(self, key, kw):
        if key == "gmail.users.messages.get":
            self.gets += 1; mid = kw["id"]; self.got.append(mid)
            hd = [{"name": "From", "value": "Ada <ada@example.test>" if "SENT" in self.LABELS[mid] else "Pat <pat@example.test>"}, {"name": "Subject", "value": f"Re: SUBJMARK {mid}"}]
            if mid in self.TO: hd += [{"name": "To", "value": self.TO[mid]}, {"name": "Cc", "value": "Sam Poe <sam@example.org>" if mid == "m2-0" else ""}]
            return {"labelIds": list(self.LABELS[mid]), "snippet": f"SNIPMARK {mid}", "internalDate": "1700000000000", "payload": {"headers": hd}}
        return super().handle(key, kw)
class SentFlaky(SentBox):
    """The get of the first sent mail fails once (a 500); the fake asks for another poll after each history.list until its last."""
    def __init__(self, *a, **kw): super().__init__(*a, **kw); self.failed = False
    def handle(self, key, kw):
        if key == "gmail.users.messages.get" and kw["id"] == "m2-0" and not self.failed: self.failed = True; self.gets += 1; raise HttpErr(500, "Backend Error")
        out = super().handle(key, kw)
        if key == "gmail.users.history.list" and self.lists < self.stop_lists: self.poke()
        return out
def watch(mode, at=None, threads=(), addrs=("jane@example.org",), words=()):
    """The server's watch file: the mode, when it was written, and the lists of what could matter (the threads of the open send steps' items, the addresses they name, the words of their steps)."""
    for p in (SMAIL.watch_path(),): p.unlink(missing_ok=True)
    for r in SMAIL.rows(): SMAIL.drop(r["mid"])
    if mode: SMAIL.watch_path().parent.mkdir(parents=True, exist_ok=True); SMAIL.watch_path().write_text(json.dumps({"mode": mode, "at": time.time() if at is None else at, "threads": list(threads), "addrs": list(addrs), "words": list(words)}))
def spooled_ids(): return sorted(r["mid"] for r in SMAIL.rows())
class StopQ(FastQ):
    """A trigger queue for a run in which nothing is read (the fake never stops it): the run ends after a few passes."""
    def __init__(self, hub): super().__init__(); self.hub, self.n = hub, 0
    def get(self, block=True, timeout=None):
        self.n += 1
        if self.n > 4: self.hub.stopping.set()
        return super().get(block=False)
with block("sent mail"):
    watch(None)
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [], queue_of=StopQ)
    check("sent watch: with no watch file the reader reads nothing when no anchor is bound (no history.list, no get), and leaves no file", pg.lists == 0 and pg.gets == 0 and spooled_ids() == [], (pg.lists, pg.gets, spooled_ids()))
    watch("on", at=time.time() - 2 * 3600)
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [], queue_of=StopQ)
    check("sent watch: a watch file the server stopped refreshing (two hours old) reads as off", pg.lists == 0 and pg.gets == 0 and spooled_ids() == [], (pg.lists, pg.gets, spooled_ids()))
    watch("off")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [], queue_of=StopQ)
    check("sent watch: a watch file saying off reads nothing", pg.lists == 0 and pg.gets == 0 and spooled_ids() == [], (pg.lists, pg.gets))
    watch("on")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: on, with no anchor bound, the mailbox is read and the mail he sent is got (the inbox mail and the draft are not)", pg.lists == 1 and sorted(pg.got) == ["m2-0", "m4-0"] and spooled_ids() == ["m2-0", "m4-0"], (pg.lists, pg.got, spooled_ids()))
    r2 = next((r for r in SMAIL.rows() if r["mid"] == "m2-0"), {})
    check("sent watch: the file holds who it went to (To and Cc, address in lower case), the subject, the first words, the mailbox and the time it left",
          r2.get("to") == [["Jane Roe", "jane@example.org"]] and r2.get("cc") == [["Sam Poe", "sam@example.org"]] and r2.get("subject") == "Re: SUBJMARK m2-0"
          and r2.get("snip") == "SNIPMARK m2-0" and r2.get("box") == ADA and r2.get("tid") == "t2-0" and r2.get("ts") == 1700000000.0, r2)
    r4 = next((r for r in SMAIL.rows() if r["mid"] == "m4-0"), {})
    check("sent watch: a To of two with a quoted comma name reads as two addresses, the same address once", r4.get("to") == [["Roe, Jane", "jane@example.org"], ["", "sam@example.org"]] and r4.get("cc") == [], r4)
    check("sent watch: no event is made for his own mail (self-suppression stays), and the files are private (mode 0600)",
          got == [] and all((p.stat().st_mode & 0o077) == 0 for p in SMAIL.spool_dir().glob("*.json")) and (SMAIL.spool_dir().stat().st_mode & 0o077) == 0, (got, oct(SMAIL.spool_dir().stat().st_mode)))
    check("sent watch: the mail is saved as handled with the position", set(sv["sent"]) == {"m2-0", "m4-0"} and sv["hist"] == "4", sv)
    watch("count")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: count reads the same (the server only counts)", spooled_ids() == ["m2-0", "m4-0"], spooled_ids())
    watch("on")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [UN, "gmail:t2-0"])
    check("sent watch: beside anchors the inbox mail is still heard once; his own mail (one also on a thread an anchor holds, and one that carries the inbox label too) and the draft make no event; the sent mail is still left",
          got == [(UN, "SNIPMARK m1-0")] and spooled_ids() == ["m2-0", "m4-0"], (got, spooled_ids()))
    check("sent watch: no more gets than mail: four mails, four gets", pg.gets == 4, pg.gets)
    watch("on")
    got, pg, sv, _m = run_fake(lambda: SentFlaky(ADA, stop_lists=3), [])
    check("sent watch: a get of a sent mail that failed is tried again at the next poll and the mail is left then", pg.got.count("m2-0") == 1 and spooled_ids() == ["m2-0", "m4-0"] and pg.failed, (pg.got, spooled_ids()))
    # A file is left only for a mail that could fit an open send step: on a thread a step's item anchors, or to an address the steps name
    watch("on", addrs=("zed@example.net",))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: a sent mail to nobody an open step names is read (one get) but leaves no file", sorted(pg.got) == ["m2-0", "m4-0"] and spooled_ids() == [], (pg.got, spooled_ids()))
    watch("on", addrs=(), threads=("t2-0",))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: a mail on a thread a step's item anchors leaves a file; one elsewhere to nobody named does not", spooled_ids() == ["m2-0"], spooled_ids())
    watch("on", addrs=("sam@example.org",))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: a mail to an address the steps name (here the Cc) leaves a file", spooled_ids() == ["m2-0", "m4-0"], spooled_ids())
    class SentBoxRecv(SentBox):
        """A received mail and a draft that name the party in To and list the user in Cc, on threads the lists name: neither is a mail he sent. The draft also carries the SENT label here, so only the draft label keeps it out."""
        LABELS = {"m1-0": ["INBOX"], "m2-0": ["SENT"], "m3-0": ["DRAFT", "SENT"], "m4-0": ["SENT", "INBOX"]}
        TO = {"m1-0": "Jane Roe <jane@example.org>", "m2-0": "Jane Roe <Jane@Example.org>", "m3-0": "Jane Roe <jane@example.org>", "m4-0": '"Roe, Jane" <jane@example.org>, sam@example.org'}
        def handle(self, key, kw):
            out = super().handle(key, kw)
            if key == "gmail.users.messages.get" and kw["id"] in ("m1-0", "m3-0"):
                for h in out["payload"]["headers"]:
                    if h["name"] == "Cc": h["value"] = f"Ada <{ADA}>"
            return out
    watch("on", addrs=("jane@example.org",), threads=("t1-0", "t3-0"))
    got, pg, sv, _m = run_fake(lambda: SentBoxRecv(ADA, stop_lists=1), ["gmail:t1-0", "gmail:t3-0"])      # the threads are anchored, so the received mail is got too
    check("sent watch: a received mail (the party in To, the user in Cc, on an anchored thread) and a draft are never left as mail he sent; only the two sent mails are", spooled_ids() == ["m2-0", "m4-0"], spooled_ids())
    watch("on", addrs=(), threads=("t2-9", "t4-0x", "t2"))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: a thread id that only starts like a listed one (a longer or a shorter id) is another thread: no file", spooled_ids() == [], spooled_ids())
    watch("on", addrs=(), words=("jane",))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [])
    check("sent watch: a lone first name of four letters in a step names no address (too many mails would qualify)", spooled_ids() == [], spooled_ids())
    class SentSelf(SentBox):
        """Both sent mails go to himself (and m2-0 Cc Sam, who the lists do not name)."""
        TO = {"m2-0": f"Ada <{ADA}>", "m4-0": f"Ada <{ADA}>"}
    watch("on", addrs=(ADA,))
    got, pg, sv, _m = run_fake(lambda: SentSelf(ADA, stop_lists=1), [])
    check("sent watch: a mail to nobody but himself is never a candidate, whatever the lists name", spooled_ids() == [], spooled_ids())
    class SentAuto(SentBox):
        """The get of m2-0 carries Auto-Submitted: a mail a machine sent in his name (an auto-reply, a calendar answer)."""
        def handle(self, key, kw):
            out = super().handle(key, kw)
            if key == "gmail.users.messages.get" and kw["id"] == "m2-0": out["payload"]["headers"].append({"name": "Auto-Submitted", "value": "auto-replied"})
            return out
    watch("on")
    got, pg, sv, _m = run_fake(lambda: SentAuto(ADA, stop_lists=1), [])
    check("sent watch: a mail marked Auto-Submitted is no mail he sent: no file (the plain sent mail beside it still leaves one)", spooled_ids() == ["m4-0"], spooled_ids())
    # The watch setting gates every write and read of the sent mailbox, a bound anchor or not
    for label, mode, at in (("no watch file", None, None), ("a stale watch file", "on", time.time() - 2 * 3600), ("off", "off", None)):
        watch(mode, at=at)
        got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [UN])
        check(f"sent watch: with an anchor bound and {label}, no file is written for a sent mail (the spool put is gated by the setting)", spooled_ids() == [], spooled_ids())
        got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), ["gmail:t9-9"])
        check(f"sent watch: with a thread anchor bound that none of the mail is on and {label}, no sent mail is got at all (a get costs a quota unit: the setting gates the read)", pg.lists == 1 and pg.got == [], (pg.lists, pg.got))
    # A mailbox Google pushes for its inbox is read at the poll pace while the watch is on (Gmail pushes nothing for sent mail), and left to its push when it is off
    class Pinned(dict):
        """The push channel's say for the mailbox: push, whatever the failed registration (no Pub/Sub topic in a test) writes after it."""
        def __setitem__(self, k, v): pass
    def pushed(): return {"gmail": Pinned({ADA: {"mode": "push"}})}
    watch("on")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [], queue_of=StopQ, push=pushed(), poll=("none", "none"), _gmail_poll=lambda: 1)
    check("sent watch: a pushed mailbox is still polled while the watch is on, so a sent mail is read", pg.lists >= 1 and spooled_ids() == ["m2-0", "m4-0"], (pg.lists, spooled_ids()))
    watch("off")
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [UN], queue_of=StopQ, push=pushed(), poll=("none", "none"), _gmail_poll=lambda: 1)
    check("sent watch: with the watch off a pushed mailbox is not polled at all (the push is its way in)", pg.lists == 0 and pg.gets == 0, (pg.lists, pg.gets))
    # The hub deletes a spool file older than three hours itself, in its own pass, whatever the setting
    watch("off")
    for mid, age in (("old1", 5 * 3600), ("new1", 0)):
        SMAIL.put({"mid": mid, "tid": "t" + mid, "box": ADA, "ts": time.time() - age, "to": [["J", "j@example.org"]], "cc": [], "subject": "s", "snip": "b"})
    os.utime(SMAIL.spool_dir() / "old1.json", (time.time() - 5 * 3600, time.time() - 5 * 3600))
    got, pg, sv, _m = run_fake(lambda: SentBox(ADA, stop_lists=1), [], queue_of=StopQ)
    check("sent watch: the hub's own pass deletes a spool file older than three hours (the server need not run) and keeps a fresh one", spooled_ids() == ["new1"], spooled_ids())
    watch(None)

# ---- the tool text teaches the syntax
desc = _wt_anchors._ANCHORS_DESC
check("text: the tool description teaches the scope and says the list names the mailboxes", "gmail:q@<mailbox>:<query>" in desc and "every mailbox" in desc and "mailboxes each Gmail anchor reads" in desc, desc[:300])
check("text: the shapes a refusal lists include the scoped form", "gmail:q@<mailbox>:<query>" in _wt_text._ANCHOR_SHAPES, _wt_text._ANCHOR_SHAPES)

# ---- the query grammar itself: pure header fixtures, run in this process (it reads no config and touches no state the parts above set up)
def part_grammar():
    def LEGACY(q, hdr):
        """The matcher before the grammar (anchorhub/gworkspace.py header_match), copied verbatim: the oracle for 'a query that worked means what it meant'."""
        terms = re.findall(r'\s*(?:(from|to|cc|subject|person):)?\s*("[^"]*"|[^\s"][^"]*?)(?=\s+(?:from|to|cc|subject|person):|$)', q.strip())
        if not terms: return False
        for k, v in terms:
            v = v.strip().strip('"').lower(); k = k or "subject"
            if not v: continue
            if k == "person":
                if not any(v in hdr.get(h, "").lower() for h in ("from", "to", "cc")): return False
            elif v not in hdr.get(k, "").lower(): return False
        return True

    GRID = {
        "H1": {"from": "Pat Lee <pat@example.test>", "to": "ada@example.test", "subject": "Quarterly numbers"},
        "H2": {"from": "Sam <sam@example.test>", "to": "Pat Lee <pat@example.test>", "cc": "bo@example.test", "subject": "Re: anchor test notes"},
        "H3": {"from": "billing@vendor.test", "to": "ada@example.test", "subject": "Invoice 42 (March)"},
        "H4": {"from": "news@list.test", "cc": "pat@example.test", "subject": "War or Peace"},
        "H5": {},
        "H6": {"from": "Pat Lee <pat@example.test>", "to": "ada@example.test", "subject": "quarterly  numbers"},
        "H7": {"from": "x@y.test", "subject": "War OR Peace"},
        "H8": {"from": "Pat <pat@example.test>", "to": "bo@example.test", "cc": "sam@example.test", "subject": "Fwd: Quarterly numbers (final)"},
        "H13": {"from": "x@y.test", "subject": "Peace talks"},
    }
    def hit(q): return sorted(n for n, h in GRID.items() if gq.matches(q, h))
    def says(name, q, *want): got = hit(q); check(f"{name}: {q}", got == sorted(want), got)

    # ---- the operators
    says("term", "from:pat", "H1", "H6", "H8")
    says("term: to", "to:ada", "H1", "H3", "H6")
    says("term: cc", "cc:bo", "H2")
    says("term: person is from, to or cc", "person:pat", "H1", "H2", "H4", "H6", "H8")
    says("term: a bare word is a subject term", "quarterly", "H1", "H6", "H8")
    says("term: matching ignores case in the query and the header", "FROM-NOT-A-KEY OR subject:QUARTERLY", "H1", "H6", "H8")
    says("term: a missing header matches nothing", "cc:pat", "H4")
    check("term: an empty header set matches nothing", not gq.matches("subject:a", {}) and not gq.matches("person:a OR from:b", {}))
    says("and: a space between keyed terms", "from:pat subject:quarterly", "H1", "H6", "H8")
    says("and: AND is the same", "from:pat AND subject:quarterly", "H1", "H6", "H8")
    says("and: three terms", "from:pat to:ada subject:numbers", "H1", "H6")
    says("and: AND between bare words", "quarterly AND final", "H8")
    says("and: plain words run together are one phrase, as they always were", "quarterly numbers", "H1", "H8")
    says("and: …so two words that are not adjacent in the subject do not match as a phrase", "invoice march")
    check("phrase: a value of three words is one phrase, so words that are not adjacent do not match and the same words in a row do",
          not gq.matches("subject:a b c", {"subject": "a b x c"}) and gq.matches("subject:a b c", {"subject": "a b c"}) and not gq.matches("subject:a b c", {"subject": "c b a"}) and gq.matches("subject:a b c d", {"subject": "x a b c d"})
          and not gq.matches("subject:a b c d", {"subject": "a b c x d"}) and gq.describe("subject:a b c") == 'subject contains "a b c"', gq.describe("subject:a b c"))
    says("or: two values", "from:pat OR from:sam", "H1", "H2", "H6", "H8")
    says("or: three terms", "from:billing OR cc:bo OR subject:war", "H2", "H3", "H4", "H7")
    says("or: on different keys", "to:bo OR subject:invoice", "H3", "H8")
    says("precedence: AND binds tighter than OR (a query whose answer would change)", "from:billing OR from:pat subject:numbers", "H1", "H3", "H6", "H8")
    says("precedence: …also written with AND", "from:billing OR from:pat AND subject:numbers", "H1", "H3", "H6", "H8")
    says("precedence: OR first, then AND", "from:pat subject:numbers OR from:billing", "H1", "H3", "H6", "H8")
    says("precedence: parentheses change it", "(from:billing OR from:pat) subject:invoice", "H3")
    says("parentheses: around the whole query", "(from:pat)", "H1", "H6", "H8")
    says("parentheses: a group beside a term, in either order", "subject:numbers (from:pat OR from:sam)", "H1", "H6", "H8")
    says("parentheses: two groups", "(from:pat OR from:sam) AND (subject:anchor OR subject:numbers)", "H1", "H2", "H6", "H8")
    says("nesting: a group in a group", "from:pat AND (subject:final OR (subject:quarterly AND to:ada))", "H1", "H6", "H8")
    says("nesting: deeper", "((((from:billing))) OR ((from:sam)))", "H2", "H3")
    says("key group: one key over two values", "subject:(quarterly OR invoice)", "H1", "H3", "H6", "H8")
    says("key group: is the same as the long form", "subject:quarterly OR subject:invoice", "H1", "H3", "H6", "H8")
    says("key group: with another term after it", "from:(pat OR billing) to:ada", "H1", "H3", "H6")
    says("key group: person", "person:(sam OR bo)", "H2", "H8")
    says("key group: a group inside a key group", "subject:(invoice OR (war AND peace))", "H3", "H4", "H7")
    says("key group: AND inside", "subject:(quarterly AND final)", "H8")
    says("key group: a space between quoted values is an AND", 'subject:("quarterly" "numbers")', "H1", "H6", "H8")
    says("key group: one value in it", "from:(pat)", "H1", "H6", "H8")
    says("key group: a bare group with no key after a keyed term", "to:ada (quarterly OR invoice)", "H1", "H3", "H6")
    says("quote: a phrase with a space", 'subject:"quarterly numbers"', "H1", "H8")
    says("quote: a bare quoted phrase is a subject term", '"war or peace"', "H4", "H7")
    says("quote: a quoted OR is text, not an operator (the mail with only peace in it does not match)", 'subject:"war OR peace"', "H4", "H7")
    says("quote: …the same words with OR unquoted are an operator", "subject:war OR peace", "H4", "H7", "H13")
    says("quote: …and a lowercase or in an unquoted phrase is text too", "subject:war or peace", "H4", "H7")
    says("quote: …so is a lowercase and", "subject:war and peace")
    says("quote: a quoted parenthesis is text", 'subject:"invoice 42 (march)"', "H3")
    says("quote: a quoted colon is text", 'subject:"re: anchor"', "H2")
    says("quote: key:value with a quoted value and an unquoted one", 'from:"pat lee" subject:numbers', "H1", "H6")
    says("quote: phrases in an OR", '"war or peace" OR "invoice 42"', "H3", "H4", "H7")
    says("value: runs to the next key, spaces kept", "subject:anchor test person:sam@example.test", "H2")
    says("value: a double space inside is kept as typed", "subject:quarterly  numbers", "H6")
    says("value: a colon in the value is text", "subject:re: anchor", "H2")
    says("value: an address", "from:pat@example.test", "H1", "H6", "H8")
    says("value: after a space following the key", "from: pat", "H1", "H6", "H8")
    says("value: an attached key remainder and the next word are one phrase", "subject:Fwd: Quarterly", "H8")
    says("value: a hyphen and a URL are text", "subject:well-known OR subject:https://x.test")
    says("limits: twenty nested parentheses are read", "(" * 20 + "from:pat" + ")" * 20, "H1", "H6", "H8")

    # ---- the reading the add reply shows
    D = gq.describe
    check("describe: a term", D("from:pat") == 'from contains "pat"', D("from:pat"))
    check("describe: a bare word is a subject term, and the value is lower-cased", D("Invoice") == 'subject contains "invoice"', D("Invoice"))
    check("describe: AND over OR is shown with the parentheses it reads as", D("a OR b AND c") == 'subject contains "a" OR (subject contains "b" AND subject contains "c")', D("a OR b AND c"))
    check("describe: parentheses are kept where they change the reading", D("(a OR b) c") == '(subject contains "a" OR subject contains "b") AND subject contains "c"', D("(a OR b) c"))
    check("describe: a key group is spelled out", D("from:(a OR b)") == 'from contains "a" OR from contains "b"', D("from:(a OR b)"))
    check("describe: a phrase is one term", D("subject:anchor test person:sam") == 'subject contains "anchor test" AND person contains "sam"', D("subject:anchor test person:sam"))
    check("describe: a quoted phrase", D('from:"Pat Lee"') == 'from contains "pat lee"', D('from:"Pat Lee"'))
    check("describe: a query it cannot read is empty", D("(a") == "" and D("") == "", (D("(a"), D("")))

    # ---- a query that worked keeps its meaning (the old matcher is the oracle)
    OLD = [
        "from:pat", "to:ada", "cc:bo", "subject:quarterly", "person:pat", "quarterly", "Quarterly Numbers", "pat", "from:pat subject:quarterly", "from: pat", "from:  pat",
        "from:pat to:ada subject:numbers", "subject:anchor test person:sam@example.test", "subject:quarterly numbers", "subject:quarterly  numbers",
        'subject:"quarterly numbers"', '"quarterly numbers"', 'from:"pat lee" to:ada', 'from:"pat lee"', 'subject:"war or peace"', "subject:re: anchor", "subject:re:",
        "person:sam person:bo", "cc:bo person:pat", "from:pat@example.test", "from:billing@vendor.test", "subject:invoice 42", "subject:Fwd: Quarterly",
        "subject:war or peace", "subject:war and peace", "  from:pat  ", "FROM-NOT-A-KEY", "subject:well-known", "subject:https://x.test", "to:ada from:pat",
        "subject:a", "from:x@y.test", 'subject:"war OR peace"', "subject:Quarterly numbers cc:bo", "person:pat subject:quarterly numbers",
    ]
    bad = [(q, [n for n, h in GRID.items() if gq.matches(q, h) != LEGACY(q, h)]) for q in OLD]
    check("old: every query that worked before the grammar answers as the old matcher did, on every header", not [x for x in bad if x[1]], [x for x in bad if x[1]])
    check("old: …and the corpus is read by the grammar itself (the fallback is not what keeps it)", not [q for q in OLD if gq.problem(q)], [q for q in OLD if gq.problem(q)])
    check("old: the corpus is not trivial (some queries match some headers, none match all)", all(0 < len([1 for h in GRID.values() if LEGACY(q, h)]) < len(GRID) for q in ("from:pat", "person:pat", "subject:anchor test person:sam@example.test")))

    # ---- a query the grammar refuses
    REFUSED = [
        ("(from:a", "opening parenthesis is never closed"), ("(from:a OR from:b", "opening parenthesis is never closed"), ("from:a)", "closing parenthesis has no opening"),
        (") from:a", "closing parenthesis has no opening"), ("(a OR b) )", "closing parenthesis has no opening"), ("a OR", "OR has nothing after it"), ("a OR )", "OR has nothing after it"),
        ("(a OR)", "OR has nothing after it"), ("OR a", "OR has nothing before it"), ("a OR OR b", "OR has nothing before it"), ("a AND", "AND has nothing after it"),
        ("AND a", "AND has nothing before it"), ("a AND OR b", "OR has nothing before it"), ("a OR AND b", "AND has nothing before it"), ("()", "nothing inside"),
        ("a ()", "nothing inside"), ("subject:()", "subject:( ) has nothing inside"), ("from:", "from: has no value"), ("from: OR to:x", "from: has no value"),
        ("to:x from:", "from: has no value"), ("from: to:x", "from: has no value"), ("subject:(from:a)", "sits inside the parentheses of subject:("),
        ("subject:(a OR cc:b)", "sits inside the parentheses of subject:("), ("label:inbox", "label: is not supported"), ("from:a has:attachment", "has: is not supported"),
        ("after:2026/01/01", "after: is not supported"), ("in:inbox from:a", "in: is not supported"), ("LABEL:x", "LABEL: is not supported"), ("bcc:a", "bcc: is not supported"),
        ("fom:pat", "fom: is not a key the matcher knows"), ("From:pat", "From: is not a key the matcher knows"), ("xfrom:pat", "xfrom: is not a key"),
        ("-from:pat", "negation (-from) is not supported"), ("-pat", "negation (-pat) is not supported"), ("from:a -subject:b", "negation (-subject) is not supported"),
        ("-(a OR b)", "negation (-) is not supported"), ('-"a b"', "negation (-) is not supported"), ("{a b}", "{ } is not supported"), ("{from:a from:b}", "{ } is not supported"),
        ('"abc', "quotation mark is never closed"), ('from:"abc', "quotation mark is never closed"), ('""', "quoted phrase is empty"), ('subject:"  "', "quoted phrase is empty"),
        ("", "no terms"), ("   ", "no terms"), ("a(b)", "runs straight into"), ("subject:foo(bar)", "runs straight into"), ('a"b"', "runs straight into"),
        ('"a"b', "follows a closing quotation mark"), ("(a)b", "follows a closing parenthesis"), ("(a)(b)", "follows a closing parenthesis"), ('subject:a"b"', "runs straight into"),
        ("(" * 21 + "a" + ")" * 21, "nested more than 20"), ("a" * 1001, "longer than 1000"),
    ]
    for q, why in REFUSED:
        p = gq.problem(q)
        check(f"refused: {q[:40]!r} says {why!r}", why in p and "\n" not in p and p, p)
    ACCEPTED = ["from:pat", "Re: x", "https://example.test/x", "subject:Fwd:Quarterly", "well-known", "a - b", "subject:re:", "10:30", "(a)", "((a) OR (b))", "from:a OR from:b",
                "subject:(a OR b)", "to:ada (from:pat OR from:sam)", 'subject:"x (y)"', "orange android", "or and", "a" * 1000, "(" * 20 + "a" + ")" * 20,
                'from:(a OR "b c")', "http://x.test OR https://y.test", "Order #12", "a/b", "50% off", "q&a"]
    check("accepted: ordinary text and every form above reads", not [(q[:30], gq.problem(q)) for q in ACCEPTED if gq.problem(q)], [(q[:30], gq.problem(q)) for q in ACCEPTED if gq.problem(q)])

    # ---- a stored query the grammar refuses keeps the meaning it had
    STORED = ["subject:foo(bar)", "(a OR b", "label:inbox", "From:pat", "fom:pat", "-from:pat", "{a b}", "a(b)", 'subject:"unclosed', "(from:pat)(subject:x)", "from:", "a OR", '""']
    GRID2 = dict(GRID, H9={"subject": "foo(bar) baz", "from": "From:pat <x@y.test>"}, H10={"subject": "(a or b)"}, H11={"subject": "label:inbox"}, H12={"subject": "a or"})
    diff = [(q, n) for q in STORED for n, h in GRID2.items() if gq.matches(q, h) != LEGACY(q, h)]
    check("fallback: every query the grammar refuses answers as the old matcher did, on every header", not diff, diff)
    check("fallback: …and the grammar does refuse them", all(gq.problem(q) for q in STORED), [q for q in STORED if not gq.problem(q)])
    check("fallback: …so a stored `subject:foo(bar)` still matches a subject holding it", gq.matches("subject:foo(bar)", GRID2["H9"]) and not gq.matches("subject:foo(bar)", GRID2["H1"]))
    check("fallback: an unclosed group reads as text, as before", gq.matches("(a OR b", {"subject": "a b"}) is False and gq.matches("(a OR b", {"subject": "x (a or b"}) is True)
    check("fallback: the old matcher in the module is the one copied here", all(gq.legacy_match(q, h) == LEGACY(q, h) for q in OLD + STORED for h in GRID2.values()))

part_grammar()

# ---- a query anchor added after its mail arrived reads the past (the backfill)
NOW = 1_800_000_000
DAY = 86400
QB = "gmail:q:subject:verified"            # the anchor of the case: added after its mail came
class Staged(Account):
    """A mailbox whose history is empty (or names the staged mail on the poll `hist_at`) and whose search holds staged mail: [(id, thread, internalDate seconds, labels, subject)]. Gmail's messages.list
    answers the ids newer than the `after:` of its q (all labels but spam and trash); the fake records every list call. It asks for another poll after each history.list until `stop_lists`."""
    def __init__(self, email, mails, hist_at=None, stop_lists=2):
        super().__init__(email); self.mails, self.hist_at, self.stop_lists = {m[0]: m for m in mails}, hist_at, stop_lists
        self.lists, self.list_calls, self.gets = 0, [], 0; self.poke = lambda: None
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": "0"}
        if key == "gmail.users.history.list":
            self.lists += 1
            rec = [{"id": "1", "messagesAdded": [{"message": {"id": self.hist_at[0], "threadId": self.mails[self.hist_at[0]][1]}}]}] if self.hist_at and self.lists == self.hist_at[1] else []
            if self.lists >= self.stop_lists: self.stop()
            else: self.poke()
            return {"history": rec, "historyId": "0"}
        if key == "gmail.users.messages.list":
            self.list_calls.append(kw)
            after = int(re.match(r"after:(\d+)$", kw["q"]).group(1))
            return {"messages": [{"id": m[0], "threadId": m[1]} for m in sorted(self.mails.values(), key=lambda m: -m[2]) if m[2] > after]}
        if key == "gmail.users.messages.get":
            self.gets += 1; m = self.mails[kw["id"]]
            return {"labelIds": m[3], "snippet": m[0], "internalDate": str(m[2] * 1000),
                    "payload": {"headers": [{"name": "From", "value": "Notices <notices@example.test>"}, {"name": "Subject", "value": m[4]}]}}
        return super().handle(key, kw)
SKIP = ["Label_7"]                         # a mail a filter kept out of the inbox: no INBOX label
VERIFIED = ("mv", "tv", NOW - 3 * DAY, SKIP, "Example Publisher is now verified")
OLD = ("mo", "to", NOW - 20 * DAY, SKIP, "Example Publisher is now verified (a month ago)")      # older than the window
OTHERMAIL = ("mx", "tx", NOW - 2 * DAY, ["INBOX"], "Weekly digest")
MAILS = [VERIFIED, OLD, OTHERMAIL]
def heard_at(got, a): return [t for x, t in got if x == a]
with block("backfill"):
    bound_later = lambda: (lambda hp: Bind(hp, QB))
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS), [], queue_of=bound_later(), CLOCK=lambda: NOW)
    check("backfill: a query anchor bound after its mail arrived (under a skip-inbox label) reports it, once, across two polls",
          heard_at(got, QB) == ["mv"] and pg.lists == 2, (got, pg.lists))
    check("backfill: the second poll lists nothing again and gets nothing (the anchor is known by then)", len(pg.list_calls) == 1 and pg.gets == 2, (pg.list_calls, pg.gets))
    check("backfill: the list asks for the last 14 days and puts no label filter on it (a skip-inbox mail is listed)",
          pg.list_calls[0]["q"] == f"after:{NOW - 14 * DAY}" and "labelIds" not in pg.list_calls[0], pg.list_calls)
    check("backfill: mail older than 14 days is not reported, nor mail the query does not match", "mo" not in heard_at(got, QB) and "mx" not in heard_at(got, QB), got)
    check("backfill: the anchor is saved as known, the mail as reported to it, and no backfill is left", QB in sv["q"]["known"] and "mv" in sv["q"]["seen"][QB] and sv["q"]["back"] is None, sv["q"])
    # a start of an upgraded service: the anchors bound already were read from now on, and replay nothing
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS), [QB], saved={"hist": "0"}, CLOCK=lambda: NOW)
    check("backfill: an anchor bound before the backfill existed (a saved position with no query state) is known, and replays nothing", got == [] and pg.list_calls == [] and QB in sv["q"]["known"], (got, pg.list_calls, sv["q"]))
    # a restart: the saved state says the anchor is not known yet
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW)
    check("backfill: an anchor the saved state does not know yet reports its mail once", heard_at(got, QB) == ["mv"], got)
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS), [QB], saved={"hist": "0", "q": sv["q"]}, CLOCK=lambda: NOW)
    check("backfill: a restart with the anchor known reports nothing again", got == [] and pg.list_calls == [], (got, pg.list_calls))
    # the history and the backfill name the same mail
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS, hist_at=("mv", 1)), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW)
    check("backfill: a mail the history names in the same poll is reported once (the history path first)", heard_at(got, QB) == ["mv"], got)
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS, hist_at=("mv", 2)), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW)
    check("backfill: a mail the history names in a later poll is reported once (the backfill first)", heard_at(got, QB) == ["mv"], got)
    # an anchor that is known hears new mail from the history as before, and a second anchor added later backfills alone
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, MAILS), [QB, UN], saved={"hist": "0", "q": {"known": [QB]}}, CLOCK=lambda: NOW)
    check("backfill: only the new anchor reads the past; the known one hears nothing again", heard_at(got, QB) == [] and heard_at(got, UN) == [], got)
    # a failed get is asked for again at the next poll, and the mail is reported once
    class FlakyBack(Staged):
        def __init__(self, *a, **kw): super().__init__(*a, **kw); self.failed = 0
        def handle(self, key, kw):
            if key == "gmail.users.messages.get" and kw["id"] == "mv" and self.failed < 1: self.failed += 1; raise HttpErr(500, "Backend Error")
            return super().handle(key, kw)
    got, pg, sv, _m = run_fake(lambda: FlakyBack(ADA, MAILS), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW)
    check("backfill: a mail whose get failed is asked for at the next poll and reported once", heard_at(got, QB) == ["mv"] and sv["q"]["back"] is None, (got, sv["q"]))
    # the cap on gets: the backfill goes on at the next poll, where it stopped
    many = [(f"b{i}", f"tb{i}", NOW - DAY - i, SKIP, "Example Publisher is now verified") for i in range(5)]
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, many, stop_lists=3), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW, MESSAGE_GETS=2)
    check("backfill: with 2 gets a poll the five mails are read over the polls, each reported once", sorted(heard_at(got, QB)) == sorted(m[0] for m in many) and sv["q"]["back"] is None, (got, sv["q"]))
    # a saved state of the wrong shape is ignored
    for bad in (None, 5, "x", [], {"known": "x"}, {"known": [1, None]}, {"seen": 5}, {"back": {"anchors": [], "since": 1}}, {"back": {"anchors": ["a"], "since": True}}, {"back": 7}):
        sq = gw.saved_q(bad)
        check(f"backfill: a saved query state {bad!r} reads as a state with nothing in it", sq["known"] in (None, []) and sq["seen"] == {} and sq["back"] is None, sq)
    # a send-only mail is not reported
    SENTMAIL = ("ms", "ts", NOW - DAY, ["SENT"], "Example Publisher is now verified (my reply)")
    got, pg, sv, _m = run_fake(lambda: Staged(ADA, [SENTMAIL]), [QB], saved={"hist": "0", "q": {"known": []}}, CLOCK=lambda: NOW)
    check("backfill: a mail the user sent is not reported (the history's self-suppression)", got == [], got)

# ---- a reply Gmail files as a new thread: a thread anchor also hears a mail elsewhere whose In-Reply-To or References names a mail of its thread
TA, TB = "gmail:aaaa000000000001", "gmail:bbbb000000000002"
A, B, NEW = TA[6:], TB[6:], "cccc000000000003"      # the anchored threads, and the one Gmail opened for the reply
ROOT, OURS, ROOTB = "<root-1@mail.example.test>", "<ours-2@mail.example.test>", "<root-b@mail.example.test>"
def mail(tid, labels=("INBOX",), subject="Re： Quarterly numbers", **hdr):
    """(thread, labels, headers): `reply_to` is In-Reply-To, `refs` is References."""
    names = {"reply_to": "In-Reply-To", "refs": "References"}
    return (tid, list(labels), {"From": "Pat <pat@example.test>", "Subject": subject, **{names[k]: v for k, v in hdr.items()}})
class Split(Account):
    """A mailbox whose k-th history.list names the mails `polls[k-1]` (it asks for a further poll until the last). `mails` is {id: mail(...)}, `threads` {thread id: [Message-ID, ...]}; a thread it
    does not hold answers 404. messages.get and threads.get give only the headers asked for, as Gmail does. `thread_errors` and `get_errors` ({id: how many times}) answer `status` instead (429, a rate limit)."""
    def __init__(self, email, polls, mails, threads, thread_errors=None, get_errors=None, status=429):
        super().__init__(email); self.polls, self.mails, self.threads, self.status = polls, mails, threads, status
        self.thread_errors, self.get_errors = dict(thread_errors or {}), dict(get_errors or {})
        self.lists, self.gets, self.thread_reads = 0, [], []; self.poke = lambda: None
    def handle(self, key, kw):
        if key == "gmail.users.getProfile": return {"historyId": "0"}
        if key == "gmail.users.history.list":
            self.lists += 1
            now = self.polls[self.lists - 1] if self.lists <= len(self.polls) else []
            if self.lists >= len(self.polls): self.stop()
            else: self.poke()
            added = [{"message": {"id": m, "threadId": self.mails[m][0], "labelIds": self.mails[m][1]}} for m in now]
            return {"history": [{"id": str(self.lists), "messagesAdded": added}] if added else [], "historyId": str(self.lists)}
        if key == "gmail.users.messages.get":
            mid = kw["id"]; self.gets.append(mid)
            if self.get_errors.get(mid, 0) > 0: self.get_errors[mid] -= 1; raise HttpErr(self.status, "Rate Limit Exceeded" if self.status == 429 else "Backend Error")
            tid, labels, hdr = self.mails[mid]; asked = {h.lower() for h in kw["metadataHeaders"]}
            return {"labelIds": labels, "snippet": mid, "internalDate": "1", "payload": {"headers": [{"name": k, "value": v} for k, v in hdr.items() if k.lower() in asked]}}
        if key == "gmail.users.threads.get":
            tid = kw["id"]; self.thread_reads.append(tid)
            if self.thread_errors.get(tid, 0) > 0: self.thread_errors[tid] -= 1; raise HttpErr(self.status, "Rate Limit Exceeded" if self.status == 429 else "Backend Error")
            if tid not in self.threads: raise HttpErr(404, "Requested entity was not found.")
            asked = {h.lower() for h in kw["metadataHeaders"]}
            return {"messages": [{"payload": {"headers": [{"name": "Message-Id", "value": x}] if "message-id" in asked else []}} for x in self.threads[tid]]}
        return super().handle(key, kw)
class Lines:
    """The reader's log, kept as text."""
    def __init__(self): self.lines = []
    def __getattr__(self, level): return lambda msg, *a: self.lines.append(f"{level} " + (msg % a if a else msg))
def split_run(polls, mails, bindings=(TA,), threads=None, saved=None, consts=None, **errors):
    lines = Lines()
    got, pg, sv, more = run_fake(lambda: Split(ADA, polls, mails, {A: [ROOT]} if threads is None else threads, **errors), list(bindings), saved=saved, log=lines, **(consts or {}))
    return got, pg, sv, lines.lines
SPLIT = mail(NEW, reply_to=ROOT, refs=ROOT)
with block("split reply"):
    got, pg, sv, lines = split_run([["r1"]], {"r1": SPLIT})
    check("split: a reply filed as a new thread, whose headers name a mail of the anchored thread, is heard on the thread anchor", got == [(TA, "r1")], (got, pg.gets, pg.thread_reads))
    check("split: the log says it was matched by header", any("matched by header" in x and "r1" in x and TA in x for x in lines), lines)
    check("split: it costs one get of the mail and one read of the anchored thread", pg.gets == ["r1"] and pg.thread_reads == [A], (pg.gets, pg.thread_reads))
    got, pg, sv, _l = split_run([["r1"]], {"r1": mail(NEW, reply_to=ROOT)})
    check("split: In-Reply-To alone is enough", got == [(TA, "r1")], got)
    got, pg, sv, _l = split_run([["r1"]], {"r1": mail(NEW, reply_to="<theirs@other.example.test>", refs=f"<x@other.example.test>\r\n\t{ROOT} <theirs@other.example.test>")})
    check("split: References alone is enough, one id among several on folded lines", got == [(TA, "r1")], got)
    looks = {"s1": mail(NEW, subject="Re： Quarterly numbers"), "s2": mail(NEW, subject="Re: Quarterly numbers", reply_to="<other@mail.example.test>", refs="<other@mail.example.test>")}
    got, pg, sv, _l = split_run([["s1", "s2"]], looks)
    check("split: a subject that looks like a reply, with no header naming the thread, is not heard", got == [] and sorted(pg.gets) == ["s1", "s2"], (got, pg.gets))
    got, pg, sv, _l = split_run([["o1", "o2"]], {"o1": mail(NEW, labels=["SENT"], reply_to=ROOT), "o2": mail(NEW, labels=["DRAFT"], reply_to=ROOT)})
    check("split: the user's own sent mail and drafts are not heard (as in the thread itself), and cost no get", got == [] and pg.gets == [], (got, pg.gets))
    got, pg, sv, _l = split_run([["r1"], ["r1"], []], {"r1": SPLIT})
    check("split: a reply the history names on two polls is heard once", got == [(TA, "r1")] and pg.lists == 3, (got, pg.lists))
    got2, pg2, _s, _l = split_run([["r1"]], {"r1": SPLIT}, saved=sv)
    check("split: ... and not again after a restart", got2 == [] and pg2.gets == [], (got2, pg2.gets))
    got, pg, sv, _l = split_run([[]], {"r1": SPLIT}, saved={"hist": "7", "sent": [], "retry": [], "q": {"known": [], "seen": {}, "back": None}})
    check("split: the first start after the release (a state saved without it) says nothing about a reply already in the mailbox, and reads no mail", got == [] and pg.gets == [] and pg.thread_reads == [], (got, pg.gets, pg.thread_reads))
    # the thread grows: the user answers in it, and the reply to that answer is split off, naming only the answer
    th = {A: [ROOT]}
    class Grows(Split):
        def handle(self, key, kw):
            if key == "gmail.users.history.list" and self.lists == 1: self.threads[A] = [ROOT, OURS]
            return super().handle(key, kw)
    grow = {"u1": mail(NEW, reply_to="<nothing@mail.example.test>"), "mine": mail(A, labels=["SENT"]), "r2": mail(NEW, reply_to=OURS)}
    got, pg, sv, _m = run_fake(lambda: Grows(ADA, [["u1"], ["mine"], ["r2"]], grow, th), [TA])
    check("split: a reply naming a mail added to the thread since it was last read is heard", got == [(TA, "r2")], (got, pg.thread_reads))
    check("split: the thread is read again only after it gained a mail", pg.thread_reads == [A, A], pg.thread_reads)
    got, pg, sv, _l = split_run([["x1", "x2"]], {"x1": mail(NEW, reply_to=ROOT), "x2": mail("dddd000000000004", reply_to=ROOT)}, threads={})
    check("split: a mailbox that does not hold the anchored thread gets no other mail, and asks for the thread once", got == [] and pg.gets == [] and pg.thread_reads == [A], (got, pg.gets, pg.thread_reads))
    # the lookup fails: the thread's own mail is heard as before
    both = {"in": mail(A, reply_to=ROOT), "r1": SPLIT}
    got, pg, sv, lines = split_run([["in", "r1"]], both, thread_errors={A: 9})
    check("split: with the thread read rate limited, a reply in the thread itself is heard as before and the position moves on", got == [(TA, "in")] and sv["hist"] == "1", (got, sv["hist"]))
    check("split: ... and the log says the lookup stopped on a rate limit", any(x.startswith("warning") and "rate limit" in x for x in lines), lines)
    got, pg, sv, lines = split_run([["in", "r1"]], both, get_errors={"r1": 9})
    check("split: with the get of the other mail rate limited, a reply in the thread itself is heard as before", got == [(TA, "in")] and sv["hist"] == "1" and sv["retry"] == [], (got, sv))
    got, pg, sv, _l = split_run([["r1"], [], []], {"r1": SPLIT}, thread_errors={A: 1}, status=500)
    check("split: after one failed thread read the reply is heard at a later poll, once", got == [(TA, "r1")], (got, pg.thread_reads))
    got, pg, sv, _l = split_run([["r1"], [], []], {"r1": SPLIT}, get_errors={"r1": 1})
    check("split: after one failed get the reply is heard at a later poll, once", got == [(TA, "r1")], (got, pg.gets))
    got, pg, sv, lines = split_run([["r1"], [], [], [], []], {"r1": SPLIT}, get_errors={"r1": 99}, status=500)
    check("split: a get that keeps failing is given up after GET_TRIES, with a log line", got == [] and len(pg.gets) == gw.GET_TRIES and sv["split"] == [] and any("gave up" in x and "r1" in x for x in lines), (pg.gets, sv, lines))
    got, pg, sv, _l = split_run([["r1"]], {"r1": SPLIT}, thread_errors={A: 1}, status=500)
    got2, pg2, _s, _l = split_run([[]], {"r1": SPLIT}, saved=sv)
    check("split: a reply still to be looked at when the service stops is heard after the restart", got == [] and got2 == [(TA, "r1")], (got, got2, sv))
    got, pg, sv, _l = split_run([["r3"], [], []], {"r3": mail(NEW, refs=f"{ROOT} {ROOTB}")}, bindings=(TA, TB), threads={A: [ROOT], B: [ROOTB]}, thread_errors={B: 1}, status=500)
    check("split: with two anchored threads and one of them unreadable once, each anchor hears the reply once", sorted(got) == [(TA, "r3"), (TB, "r3")], (got, pg.thread_reads))
    many = {f"n{i}": mail(f"eeee00000000000{i}", reply_to=ROOT) for i in range(5)}
    got, pg, sv, _l = split_run([list(many), [], []], many, consts={"SPLIT_GETS": 2})
    check("split: with 2 gets a poll, five replies are heard over three polls, each once", sorted(t for _a, t in got) == sorted(many) and pg.lists == 3, (got, pg.lists))
    got, pg, sv, _l = split_run([list(many)], many, consts={"SPLIT_GETS": 2})
    check("split: ... and one poll makes no more than 2", len(pg.gets) == 2 and len(sv["split"]) == 3, (pg.gets, sv))
    got, pg, sv, _l = split_run([["r1"]], {"r1": SPLIT}, bindings=(TA, UN))
    check("split: beside a query anchor the mail is got once and each anchor hears it once", sorted(got) == sorted([(TA, "r1"), (UN, "r1")]) and pg.gets == ["r1"], (got, pg.gets))
with block("split reply: mail that is not announced"):
    junk = {"j1": mail(NEW, labels=["SPAM"], subject="Secret words", reply_to=ROOT), "j2": mail(NEW, labels=["TRASH"], reply_to=ROOT)}
    got, pg, sv, lines = split_run([["j1", "j2"]], junk)
    check("split: a mail in spam or trash that names a mail of the anchored thread is not heard", got == [] and sv["split"] == [], (got, sv))
    check("split: ... and the log says why, by id, with nothing of the mail",
          all(any(m in x and why in x and "skipped" in x for x in lines) for m, why in (("j1", "SPAM"), ("j2", "TRASH"))) and not any("Secret words" in x or "pat@" in x or ROOT in x for x in lines), lines)
    got, pg, sv, _l = split_run([["in"]], {"in": mail(A, labels=["SPAM"])})
    check("split: a mail in the anchored thread itself is heard as before, whatever those labels say", got == [(TA, "in")], got)
    class Unlabeled(Split):
        """The history names its mails with no labels; only messages.get says what they are."""
        def handle(self, key, kw):
            r = super().handle(key, kw)
            if key == "gmail.users.history.list":
                for h in r["history"]:
                    for m in h["messagesAdded"]: del m["message"]["labelIds"]
            return r
    own_mail = {"o1": mail(NEW, labels=["SENT"], reply_to=ROOT), "o2": mail(NEW, labels=["DRAFT"], reply_to=ROOT)}
    got, pg, sv, _m = run_fake(lambda: Unlabeled(ADA, [["o1", "o2"]], own_mail, {A: [ROOT]}), [TA])
    check("split: sent mail and a draft that only the get shows to be such are not heard", got == [] and sorted(pg.gets) == ["o1", "o2"], (got, pg.gets))
with block("split reply: one get fails"):
    three = {m: mail(NEW, reply_to=ROOT) for m in ("f1", "f2", "f3")}
    got, pg, sv, more = run_fake(lambda: Split(ADA, [list(three)], three, {A: [ROOT]}, get_errors={"f1": 1}, status=500), [TA], RETRY_SPACING=60)
    check("split: after a failed get the other waiting mails are looked at in the same poll", got == [(TA, "f2"), (TA, "f3")], (got, pg.gets))
    check("split: ... the failed one waits for a later poll, with no further poll asked for at once", pg.gets == ["f1", "f2", "f3"] and [e[:3] for e in sv["split"]] == [["f1", NEW, 1]] and not more, (pg.gets, sv["split"], more))
    got, pg, sv, more = run_fake(lambda: Split(ADA, [list(three)], three, {A: [ROOT]}, get_errors={"f1": 1}, status=500), [TA], RETRY_SPACING=60, SPLIT_GETS=2)
    check("split: a failed get among those the cap allows still asks at once for the poll that takes the rest", got == [(TA, "f2")] and more, (got, pg.gets, more))
    got, pg, sv, more = run_fake(lambda: Split(ADA, [list(three)], three, {A: [ROOT]}, get_errors={m: 9 for m in three}, status=500), [TA], RETRY_SPACING=60, SPLIT_GETS=2)
    check("split: a poll whose every get failed asks for no further poll at once", got == [] and pg.gets == ["f1", "f2"] and len(sv["split"]) == 3 and not more, (pg.gets, sv["split"], more))
class Outage(Split):
    """Each poll comes 61 s after the one before. For the first `down` polls every call named in `calls` is refused with `status` (a 403 gives `reason` in its body, as Google does)."""
    def __init__(self, polls, mails, down, status, reason="", calls=("gmail.users.messages.get",)):
        super().__init__(ADA, polls, mails, {A: [ROOT]}); self.down, self.status, self.reason, self.calls, self.at = down, status, reason, calls, 1_800_000_000.0
    def handle(self, key, kw):
        if key == "gmail.users.history.list": self.at += 61
        if key in self.calls and self.lists <= self.down:
            (self.gets if key == "gmail.users.messages.get" else self.thread_reads).append(kw["id"])
            e = HttpErr(self.status, "refused"); e.content = json.dumps({"error": {"code": self.status, "errors": [{"reason": self.reason}]}}).encode(); raise e
        return super().handle(key, kw)
def outage(n, down, status, reason="", after=3, **kw):
    """`n` replies arrive, Gmail refuses for `down` polls, then answers for `after` more. → (heard ids, the fake, the saved state, a further poll queued, the log)."""
    mails = {f"w{i:03d}": mail(NEW, subject="Secret words", reply_to=ROOT) for i in range(n)}
    lines = Lines(); made = []
    def make(): made.append(Outage([list(mails)] + [[]] * (down + after - 1), mails, down, status, reason, **kw)); return made[0]
    got, pg, sv, more = run_fake(make, [TA], log=lines, RETRY_SPACING=60, CLOCK=lambda: made[0].at)
    return [t for _a, t in got], pg, sv, more, lines.lines
with block("split reply: Gmail refuses for its rate limit"):
    for n in (40, 120):
        for status, reason in ((429, ""), (403, "rateLimitExceeded"), (403, "userRateLimitExceeded")):
            what = f"split: {n} mails waiting, {status} {reason} on every get for three polls"
            heard_ids, pg, sv, more, lines = outage(n, 3, status, reason)
            check(f"{what}: each of those polls stops at its first get", pg.gets[:3] == ["w000"] * 3, pg.gets[:8])
            check(f"{what}: then every mail is looked at and heard once, none given up",
                  sorted(heard_ids) == [f"w{i:03d}" for i in range(n)] and sv["split"] == [] and not any("gave up" in x for x in lines), (len(heard_ids), len(sv["split"]), [x for x in lines if "gave up" in x][:3]))
            stops = [x for x in lines if "rate limit" in x]
            check(f"{what}: one log line per refused poll, with ids and nothing of the mail", len(stops) == 3 and not any("Secret words" in x or "pat@" in x or ROOT in x for x in lines), stops)
    heard_ids, pg, sv, more, lines = outage(120, 1, 429, after=0)
    check("split: a rate limit charges no try, not even to the mail that was refused, and asks for no further poll at once",
          pg.gets == ["w000"] and len(sv["split"]) == 120 and all(e[2] == 0 for e in sv["split"]) and not more, (pg.gets, sv["split"][:2], more))
    heard_ids, pg, sv, more, lines = outage(40, 3, 429, calls=("gmail.users.threads.get",))
    check("split: the anchored thread's read rate limited for three polls: no mail is got meanwhile, then every one is heard once",
          pg.thread_reads == [A] * 4 and len(pg.gets) == 40 and sorted(heard_ids) == [f"w{i:03d}" for i in range(40)] and sv["split"] == [], (pg.thread_reads, len(pg.gets), len(heard_ids)))
    heard_ids, pg, sv, more, lines = outage(5, 1, 403, "forbidden", after=0)
    check("split: a 403 that is no rate limit is charged to its mail like any other failure", sv["split"] and sv["split"][0][2] == 1, (pg.gets, sv["split"]))
with block("split reply: Gmail answers every get with a server error"):
    for n in (40, 120):
        heard_ids, pg, sv, more, lines = outage(n, 3, 503)
        check(f"split: {n} mails waiting, 503 on every get for three polls: each of those polls stops after {3} failures in a row, so 3 mails are given up and no more",
              pg.gets[:9] == ["w000", "w001", "w002"] * 3 and sorted(heard_ids) == [f"w{i:03d}" for i in range(3, n)] and sv["split"] == [], (pg.gets[:12], len(heard_ids), len(sv["split"])))
    heard_ids, pg, sv, more, lines = outage(40, 1, 503, after=0)
    check("split: ... and the poll that stops says so and asks for no further poll at once", len(pg.gets) == 3 and not more and sum("in a row" in x for x in lines) == 1, (pg.gets, more, lines))
    many = {f"g{i}": mail(NEW, reply_to=ROOT) for i in range(10)}
    got, pg, sv, more = run_fake(lambda: Split(ADA, [list(many)], many, {A: [ROOT]}, get_errors={"g0": 1, "g1": 1, "g3": 1, "g4": 1, "g6": 1}, status=500), [TA], RETRY_SPACING=60)
    check("split: failures that are not in a row do not stop the poll", sorted(t for _a, t in got) == ["g2", "g5", "g7", "g8", "g9"] and len(pg.gets) == 10, (got, pg.gets))
with block("split reply: a damaged saved queue"):
    damaged = {"hist": "0", "sent": [], "retry": [], "split": [["bad", NEW, 1], ["r1", NEW, 0, 0]], "q": {"known": [], "seen": {}, "back": None}}
    got, pg, sv, lines = split_run([[]], {"r1": SPLIT}, saved=damaged)
    check("split: a saved entry with a field missing is dropped, and the rest of the queue is looked at", got == [(TA, "r1")] and sv["split"] == [] and pg.gets == ["r1"], (got, pg.gets, sv["split"], lines))

print(f"{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
