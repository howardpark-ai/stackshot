"""Scenario test for the verdict-only crossing of the personal-source consent (stage 3; service/consent_cross.py, `POST /client/consent-verdict`, client.py `post consent-verdict`) — made-up data, a temp
folder, the route through Starlette's test client and the client script in process, no live store, no network. The board is built as tests/consent_fix_scenario.py builds it: a shared board with
`[consent] enforce_from` set, items that wait on a mail thread, each with the consent record the member's answer B leaves.

  * the member (or a session in their agents) tells an item "arrived" after their own check: the item's wait is arrived and the consent record and the rest of the item stay as they were;
  * a notice writes one timeline line and marks nothing; a summary crosses only where the member ticked it, and is refused where they did not;
  * refused, each leaving the item as it was: a field outside the closed set (raw text in an unknown field), a forged consent id, the id of another item's consent, a record that names another item, a colleague
    (and a colleague's agent), a consent that was stopped, declined, only asked or never given, an item with no consent record at all, a verdict that is neither flag nor notice;
  * no refusal and no success writes the text that was sent in a refused field anywhere in the store;
  * the client script prints the server's line and exits 0, and prints the refusal and exits 1.

    tests/run-suite consent_cross  → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="consent-cross-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch", "locale"): (T / d).mkdir(parents=True)
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now},
    "00000000-0000-4000-8000-0000000000a1": {"name": "member-a", "machine": "a", "seen": now}, "00000000-0000-4000-8000-0000000000a2": {"name": "agent-a", "machine": "a", "seen": now}}))      # the member and their agent run on box-a: a verdict is taken only from a session on the machine of the token
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
# the test locale: ASCII only, every consent text wrapped as [x:...] so a page in it cannot be mistaken for English
EN_CATALOG = json.loads((pathlib.Path(STACK) / "stackshot/web/i18n_catalog.json").read_text(encoding="utf-8"))
(T / "locale/ko.json").write_text(json.dumps({k: "[x:" + v + "]" for k, v in EN_CATALOG.items() if k.startswith("consent.")}), encoding="utf-8")


def item(i, subject="", status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


GM = "gmail:0123456789abcdef"
def waits(i, anchor=GM, **meta):
    base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
    base.update(meta)
    item(i, **base)
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
    (T / f"store/a/{i}.json").write_text(json.dumps(d))

RAW = "RAWMAILTEXT-quarterly figures attached, please sign by Friday"      # the text of a mail: it must never reach the store
def rec(i, state="B", may="none", member="member-a", item_=None):
    return {"source": "the mail thread", "condition": "a reply", "item": item_ or f"a{i}", "member": member, "state": state, "may_cross": may}
# 1 flag by the member; 2 notice by an agent; 3 flag with a ticked summary; 4 summary, no tick; 5 raw text in an unknown field; 6 forged and foreign ids; 7 colleague; 8 states that do not cross;
# 9 no record; 10 a record that names another item; 11 an item that is not waiting on a personal source
for i in (1, 2, 5, 6, 7, 9, 10, 11): waits(i)
waits(3); waits(4)
for i in (12, 13, 14, 15): waits(i)
CONSENTS = {1: rec(1), 2: rec(2), 3: rec(3, may="summary"), 4: rec(4), 5: rec(5), 6: rec(6), 7: rec(7), 10: rec(10, item_="a5"),
            12: rec(12, "stopped"), 13: rec(13, "declined"), 14: rec(14, "asked"), 15: rec(15, "none")}
for i, c in CONSENTS.items():
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["metadata"]["consent"] = c; (T / f"store/a/{i}.json").write_text(json.dumps(d))
item(11, subject="waits on a pull request, not a personal source", wait_kind="anchor", wait_anchor="https://github.com/example-org/example-repo/pull/7", wait_event="a merge",
     ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the merge")
d = json.loads((T / "store/a/11.json").read_text()); d["created"] = now; d["metadata"]["consent"] = rec(11); (T / "store/a/11.json").write_text(json.dumps(d))

(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))

from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.service import telling
from stackshot.web import board_home
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.model import consent as K
from stackshot.fleet import client

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append(gid)
telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
telling.tell_own_move = lambda gid, owner, note, **k: told.append(gid)
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA], "agents": ["agent-b"]}]
_cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
_cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

from starlette.testclient import TestClient

TOK = open(client.mint("box-a")).read().strip()
H = {"Authorization": "Bearer " + TOK}
def meta(i): return rd(i)["metadata"]
def waiting(i): return meta(i).get("wait_kind") == "anchor" and bool(meta(i).get("wait_anchor"))
def store_text(): return "".join(p.read_text(errors="replace") for p in sorted((T / "store").rglob("*")) if p.is_file() and ".git" not in p.parts)
def history(i): return json.dumps(rd(i), sort_keys=True)      # the item as stored: its wait, its timeline and the words its turn recorded
def timeline(i): return [e["text"] for e in meta(i).get("timeline", [])]
DERIVED = ("phase", "waits_on", "timeline")      # fields a save derives from the rest of the item
def core(i): return {k: v for k, v in rd(i)["metadata"].items() if k not in DERIVED}
SNAP = {i: rd(i) for i in (*CONSENTS, 9, 11)}
def untouched(i): return rd(i) == SNAP[i]
def body(i, verdict="flag", consent=None, sender="member-a", **more):
    return {"item": f"a{i}", "consent": consent or f"a{i}", "verdict": verdict, "sender": sender, **more}

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    def send(b, hdr=H):
        r = c.post("/client/consent-verdict", json=b, headers=hdr)
        board_home._board_home_drop()
        try: return r.status_code, r.json()
        except Exception: return r.status_code, {"error": r.text}
    def refused(name, i, b, why=""):
        st, d = send(b)
        check(f"refused: {name}", st in (400, 404) and "Refused" in str(d.get("error")) and why in str(d.get("error")) and untouched(i), (st, d))
        return st, d

    check("fixture: five items wait on the mail thread with a consent record and none has arrived", all(waiting(i) and K.of(meta(i)) for i in (1, 2, 3, 4, 5, 6, 7)), [meta(i) for i in (1, 2)])
    st, d = send(body(1), {})
    check("no machine token: 401 and the item is untouched", st == 401 and untouched(1), (st, d))

    # ---- 1. the member tells the item "arrived" after their own mail check
    before = rd(1)
    st, d = send(body(1))
    check("flag from the member: 200", st == 200 and d.get("verdict") == "flag", (st, d))
    check("flag: the wait is arrived (no wait of that source is left on the item)", not waiting(1), meta(1))
    check("flag: the consent record is as it was", K.of(meta(1)) == CONSENTS[1], K.of(meta(1)))
    check("flag: the item records that a verdict arrived from the member's own check", "a verdict arrived" in history(1) and "member-a's own check" in history(1), history(1)[-600:])
    keep = ("subject", "description", "status")
    check("flag: subject, description and status are as they were", all(rd(1)[k] == before[k] for k in keep), rd(1))
    check("flag: no other item changed", all(untouched(i) for i in CONSENTS if i != 1), [i for i in CONSENTS if i != 1 and not untouched(i)])
    st, d = send(body(1))
    check("a second flag for the same wait changes nothing more (409, nothing to mark)", st == 409 and not waiting(1), (st, d))

    # ---- 2. a notice, from the member's agent
    before = rd(2)
    st, d = send(body(2, "notice", sender="agent-a"))
    check("notice from the member's agent: 200", st == 200 and d.get("verdict") == "notice", (st, d))
    check("notice: one timeline line says a verdict arrived from the member's own check, with no source text", timeline(2) == ["member-a's own check of the mail thread: a verdict arrived"], timeline(2))
    check("notice: the wait is still waiting and the record is as it was", waiting(2) and meta(2).get("wait_anchor") == before["metadata"]["wait_anchor"] and K.of(meta(2)) == CONSENTS[2], meta(2))
    check("notice: nothing else of the item changed (metadata but the timeline and what a save derives, subject, description and status)", core(2) == {k: v for k, v in SNAP[2]["metadata"].items() if k not in DERIVED} and all(rd(2)[k] == SNAP[2][k] for k in ("subject", "description", "status")), rd(2))

    # ---- 3. a summary the member ticked
    st, d = send(body(3, summary="the signed copy is in, nothing else needed", sender="agent-a"))
    check("flag with a ticked summary: 200 and the wait is arrived", st == 200 and not waiting(3), (st, d, meta(3)))
    check("the ticked summary is on the item", "the signed copy is in" in history(3), history(3)[-600:])
    refused("a summary of two lines", 5, body(5, summary="line one\nline two"), "one line")

    # ---- 4. a summary the member did not tick
    refused("a summary with no tick", 4, body(4, summary="the signed copy is in"), "ticked")
    st, d = send(body(4, summary="x" * 5, verdict="notice"))
    check("a summary on a notice with no tick is refused too", st == 400 and untouched(4), (st, d))
    st, d = send(body(4))
    check("the same verdict with no summary is taken", st == 200 and not waiting(4), (st, d))

    # ---- 5. raw text in an unknown field
    for f in ("body", "text", "mail", "snippet", "subject"):
        refused(f"mail text in the field {f!r}", 5, body(5, **{f: RAW}), "not a field")
    refused("mail text as the verdict", 5, body(5, verdict=RAW), "verdict")
    refused("mail text as the sender", 5, body(5, sender=RAW + "\nmore"), "sender")
    refused("a non-text consent id", 5, {**body(5), "consent": {"x": RAW}}, "consent")

    # ---- 6. forged and foreign consent ids
    refused("a forged consent id", 6, body(6, consent="a999"), "no such consent")
    refused("the id of another item's consent", 6, body(6, consent="a1"), "no such consent")
    refused("a consent id that is no id at all", 6, body(6, consent="not an id !"), "no such consent")
    st, d = send(body(8, consent="a8"))
    check("an item that has no file is refused", st == 404, (st, d))
    refused("a record copied from another item (it names a5)", 10, body(10, consent="a5"), "no such consent")
    refused("a record copied from another item (it names a5), the id of this item", 10, body(10), "no such consent")

    # ---- 7. a colleague, and whoever is not the member's own
    refused("a colleague", 7, body(7, sender="member-b"), "only member-a")
    refused("a colleague by alias", 7, body(7, sender="MB"), "only member-a")
    refused("a colleague's agent", 7, body(7, sender="agent-b"), "only member-a")
    refused("a session no member lists", 7, body(7, sender="alpha-main"), "only member-a")
    refused("the member's agent under another letter case (the registry's name is exact)", 7, body(7, sender="AGENT-A"), "registered on the machine")
    st, d = send(body(7, sender="agent-a"))
    check("the member's agent, as the registry names it, is taken", st == 200 and not waiting(7), (st, d))

    # ---- 7b. the sender must be a session registered on the machine the token stands for
    TOK_FAR = open(client.mint("box-far")).read().strip()
    refused_far = send(body(6, sender="agent-a"), {"Authorization": "Bearer " + TOK_FAR})
    check("a session of the member's on another machine than the token's is refused", refused_far[0] == 400 and "registered on the machine" in str(refused_far[1]) and untouched(6), refused_far)
    _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "agents": ["agent-a", "agent-ghost"]}
    st, d = send(body(6, sender="agent-ghost"))
    check("an agent the member lists, that no session carries, is refused", st == 400 and "registered on the machine" in str(d) and untouched(6), (st, d))
    _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "agents": ["agent-a"]}

    # ---- 8. a consent that does not let anything cross
    for i, state in ((12, "stopped"), (13, "declined"), (14, "asked"), (15, "none")):
        refused(f"a consent in state {state}", i, body(i), "not given")
    refused("no consent record at all (an item as it always was)", 9, body(9), "no such consent")
    refused("a verdict that is neither flag nor notice", 6, body(6, verdict="arrived"), "verdict")
    check("a wait on a pull request is not a personal source: a flag marks nothing and says so", send(body(11))[0] == 409 and untouched(11), meta(11))

    # ---- 9. nothing that was sent as raw text is in the store
    check("no refused text is anywhere in the store", "RAWMAILTEXT" not in store_text(), "")
    check("no item that was only refused changed", all(untouched(i) for i in (5, 6, 9, 10, 12, 13, 14, 15)), [i for i in (5, 6, 9, 10, 12, 13, 14, 15) if not untouched(i)])

    # ---- 10. the client script
    import contextlib, io
    def cli(*a):
        client.post = lambda what, b, timeout=20.0: (lambda r: (r.status_code, r.json()))(c.post("/client/" + what, json=b, headers=H))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = getattr(client, "consent_verdict", lambda argv: (print("no such call", file=sys.stderr), 2)[1])(list(a))
        board_home._board_home_drop()
        return rc, out.getvalue(), err.getvalue()
    waits(20); (T / "store/a/20.json").write_text(json.dumps({**json.loads((T / "store/a/20.json").read_text()), "metadata": {**json.loads((T / "store/a/20.json").read_text())["metadata"], "consent": rec(20, may="summary")}}))
    rc, out, err = cli("a20", "--consent", "a20", "--verdict", "notice", "--sender", "agent-a", "--summary", "the reply is in")
    check("client: a notice is sent, the server's line is printed, exit 0", rc == 0 and "a verdict arrived" in out and "the reply is in" in out, (rc, out, err))
    rc, out, err = cli("a20", "--consent", "a21", "--verdict", "flag", "--sender", "agent-a")
    check("client: a refusal is printed on stderr, exit 1", rc == 1 and "no such consent" in err and not out, (rc, out, err))
    rc, out, err = cli("a20", "--verdict", "flag")
    check("client: a call with no consent id and no sender prints the usage, exit 1", rc == 1 and "usage" in err, (rc, out, err))
    check("client: the usage text names the call and its fields", all(w in getattr(client, "CONSENT_VERDICT_USAGE", "") for w in ("consent-verdict", "--consent", "--verdict", "--sender", "--summary")), getattr(client, "CONSENT_VERDICT_USAGE", ""))

    # ---- 11. [consent] enforce_from unset: an item with no consent record is as it always was
    _cfg.CFG["consent"] = {}
    st, d = send(body(9))
    check("with enforce_from unset an item with no record is refused as before and unchanged", st == 400 and rd(9)["metadata"].get("consent") is None, (st, d))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)

