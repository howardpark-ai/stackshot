"""Scenario test for `GET /client/search?q=<words>` and `client.py get search <words>`: a script finds a board's items by words, read only. Fixture data, no live store, no network.

Covers: open and closed items; any-word ranking (more of the words first, then a subject match above a body match, then the more recently changed); Korean words found inside a word that carries a particle;
each row's number, state, last change, subject and one matching line; the default limit and `--limit`; a test item and a deleted item are never listed; a write shows in the next search; a query or a limit
that does not fit is 400; the gate is the one `item-record` has (no token, a wrong token and a caller key's pass are 401 and tell nothing); the store is not written; a read-only standby answers; on a board with a name the index answers what the files say and
the name is read once a search, not once an item; the command line's output, its usage on a wrong call and its refusal when the server refuses.

    tests/run-suite client_search        -> exit 0 / 1"""
import contextlib, hashlib, io, json, os, re, shutil, sys, pathlib, logging, time, urllib.error, urllib.parse
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="clientsearch-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "brain/projects", "state"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text('{"pages": {}}')
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
logging.disable(logging.INFO)

from stackshot.core import readonly as _ro
from stackshot.fleet import client
from stackshot.github import ghsync as _gh
from stackshot.service import caller_pass as _cp
from stackshot.web import server
from starlette.testclient import TestClient

now0 = time.time(); DAY = 86400.0
def put(i, subject, description="", status="open", age=10, **meta):
    rec = {"id": str(i), "subject": subject, "description": description, "status": status, "updated": now0 - age * DAY, "metadata": meta}
    (T / f"store/a/{i}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
put(1, "[home] Repair the garden hose", "The tap end drips.", age=9)
put(2, "[home] Sort the shed", "First line.\nThe garden tools and the hose go on the left wall.", status="completed", age=1)
put(3, "[home] Plan the garden", "Beds and paths.", age=8)
put(4, "[home] Buy paint", "For the garden gate.", age=2)
put(5, "[home] Mow the lawn", "Behind the garden wall.", age=5)
def ko(codes): return "".join(chr(int(c, 16)) for c in codes.split())      # Korean made-up text, written as code points
KO_QUERY = ko("c815 c6d0 20 d638 c2a4")      # "garden hose": both stand in item 6 with a particle glued on
put(6, "[home] " + ko("c815 c6d0 c5d0 c11c 20 d638 c2a4 b97c 20 ad50 ccb4 d558 ae30"), ko("c218 b3c4 af2d c9c0 20 cabd c774 20 c0cc b2e4 2e"), age=3)
put(7, "[home] " + ko("cc3d ace0 20 c815 b9ac"), ko("d638 c2a4 b294 20 c67c cabd 20 bcbd c5d0 20 b454 b2e4 2e"), status="completed", age=4)
put(8, "[home] garden hose, a test item", "garden hose", test=True)
put(9, "[home] garden hose, deleted", "garden hose", status="deleted")
put(10, "[home] Nothing here", "Unrelated text.", goal="a quiet goal about marmalade")
for i in range(20, 35): put(i, f"[home] filler walnut {i}", "x", age=100 - i)

tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
(T / "secrets/client.token").write_text(tok)
sid = lambda n: _gh.shown(f"a{n}")
def snapshot(): return {p.name: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted((T / "store/a").glob("*.json"))}
app = server.mcp.http_app()
with TestClient(app) as web:
    def find(q, h=None, **extra): return web.get("/client/search", params={"q": q, **extra}, headers=H if h is None else h)
    def ids(q, **extra):
        r = find(q, **extra)
        return [x["shown"] for x in r.json()["items"]] if r.status_code == 200 else (r.status_code, r.text[:200])
    before = snapshot()
    first = find("garden hose")
    check("a search with the machine's token answers 200 no-store JSON", first.status_code == 200 and first.headers["cache-control"] == "no-store" and first.headers["content-type"].startswith("application/json"), (first.status_code, first.text[:200]))
    got = ids("garden hose")
    check("more of the words first (subject before body at the same count), then a subject match above a body match, then the newer", got == [sid(1), sid(2), sid(3), sid(4), sid(5)], got)
    rows = first.json()["items"] if first.status_code == 200 else []
    check("each row: number, state, last change, subject and one line, nothing else", rows and all(list(x) == ["shown", "state", "updated", "subject", "line"] for x in rows), rows[:1])
    by = {x["shown"]: x for x in rows}
    check("open and closed items are both found and say which they are", by.get(sid(1), {}).get("state") == "open" and by.get(sid(2), {}).get("state") == "closed", by)
    check("the subject has no filing prefix and no id words", by.get(sid(1), {}).get("subject") == "Repair the garden hose", by.get(sid(1)))
    check("the last change is the item's own, in epoch seconds", by.get(sid(2), {}).get("updated") == now0 - DAY, by.get(sid(2)))
    check("the line is the body line that matches", by.get(sid(2), {}).get("line") == "The garden tools and the hose go on the left wall.", by.get(sid(2)))
    check("with a match in the subject only, the line is the subject", by.get(sid(3), {}).get("line") == "Plan the garden", by.get(sid(3)))
    check("a test item and a deleted item are not listed", rows and not ({sid(8), sid(9)} & set(by)), list(by))
    check("total counts every match", first.status_code == 200 and first.json()["total"] == 5, first.text[:100])
    check("case does not matter", ids("GARDEN HOSE") == got)
    check("the goal is searched too", ids("marmalade") == [sid(10)], ids("marmalade"))
    korean = ids(KO_QUERY)
    check("Korean words are found inside a word that carries a particle, ranked the same way", korean == [sid(6), sid(7)], korean)
    check("part of an English word is found", ids("marmal") == [sid(10)])
    check("no match is an empty list", ids("zeppelin") == [])
    check("an id word is no match for every item", ids("board") == [], ids("board"))
    check("the default limit is 10, the newest first among equals", ids("walnut") == [sid(i) for i in range(34, 24, -1)], ids("walnut"))
    check("limit raises it", len(ids("walnut", limit="15")) == 15)
    check("limit lowers it, and total still counts all", ids("walnut", limit="2") == [sid(34), sid(33)] and find("walnut", limit="2").json()["total"] == 15)
    bad = [find(""), find("a"), web.get("/client/search", headers=H), find("walnut", limit="0"), find("walnut", limit="x"), find("walnut", limit="101")]
    check("no words, a one-letter query and a limit outside 1 to 100 are 400", [r.status_code for r in bad] == [400] * 6, [r.status_code for r in bad])
    check("a search writes nothing in the store", snapshot() == before)

    PASS = _cp.PASS_PREFIX + "p" * 43
    _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
    _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
    try:
        denied = [find("garden", {}), find("garden", {"Authorization": "Bearer " + "x" * 43}), web.get("/client/search", params={"q": "garden", "token": tok}), find("garden", {"Authorization": "Bearer " + PASS})]
        record = [web.get("/client/item-record", params={"key": "a1"}, headers=h) for h in ({}, {"Authorization": "Bearer " + "x" * 43}, {"Authorization": "Bearer " + PASS})]
    finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
    check("a caller that cannot read an item cannot search: no token, a wrong token, a token in the query and a pass are 401 and tell nothing",
          [r.status_code for r in denied] == [401] * 4 and not any("garden" in r.text.lower() for r in denied) and [r.status_code for r in record] == [401] * 3, ([r.status_code for r in denied], [r.status_code for r in record]))

    put(10, "[home] Nothing here", "Now about a zeppelin.", age=0)
    check("a write shows in the next search", ids("zeppelin") == [sid(10)], ids("zeppelin"))
    (T / "store/a/10.json").unlink()
    check("a removed item is no longer listed", ids("zeppelin") == [], ids("zeppelin"))

    _ro._reload_for_test(True)
    try: standby = ids("garden hose")
    finally: _ro._reload_for_test(False)
    check("a read-only standby answers it", standby == got, standby)

    class _Reply(io.BytesIO):
        status = 200
    def fake_open(req, timeout=None):
        u = urllib.parse.urlsplit(req.full_url)
        r = web.get(u.path[u.path.index("/client/"):] + "?" + u.query, headers=dict(req.header_items()))
        if r.status_code >= 400: raise urllib.error.HTTPError(req.full_url, r.status_code, "no", {}, io.BytesIO(r.content))
        return _Reply(r.content)
    def cli(*args):
        out, err = io.StringIO(), io.StringIO()
        real = client.urllib.request.urlopen; client.urllib.request.urlopen = fake_open
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = client.main(["client.py", *args])
        finally: client.urllib.request.urlopen = real
        return code, out.getvalue(), err.getvalue()
    c, o, e = cli("get", "search", "garden", "hose", "--limit", "2")
    check("client.py get search <words> --limit N prints the server's JSON and exits 0", c == 0 and [x["shown"] for x in json.loads(o or "{}").get("items", [])] == [sid(1), sid(2)], (c, o, e))
    c, o, e = cli("get", "search", KO_QUERY)
    check("a quoted argument with spaces is several words", c == 0 and [x["shown"] for x in json.loads(o or "{}").get("items", [])] == [sid(6), sid(7)], (c, o, e))
    wrong = [cli("get", "search"), cli("get", "search", "walnut", "--limit"), cli("get", "search", "walnut", "--nope", "1")]
    check("a wrong call prints the usage on stderr, nothing on stdout, exit 1", all(c == 1 and not o and "usage: client.py get search" in e for c, o, e in wrong), wrong)
    c, o, e = cli("get", "search", "walnut", "--limit", "500")
    check("a refusal by the server is exit 1 with its reason", c == 1 and not o and "[400]" in e, (c, o, e))
    (T / "secrets/client.token").write_text("x" * 43)
    c, o, e = cli("get", "search", "walnut")
    check("a machine whose token the board does not know gets 401 and no item", c == 1 and not o and "[401]" in e and "walnut 2" not in e, (c, o, e))

# a board with a name and an alias: the index answers what the files say, and the board's name is read once a search, not once an item
from stackshot.core import config as _cfg
from stackshot.web import client_search as _cs, search as _search
(T / "store/g").mkdir()
def put_numbered(first, last):
    for i in range(first, last):
        rec = {"id": str(i), "subject": f"[home] walnut shelf {i}", "description": "Oil it.\nThe north wall holds it.", "status": "completed" if i % 3 else "open", "updated": now0 - i, "metadata": {}}
        (T / f"store/g/{i}.json").write_text(json.dumps(rec), encoding="utf-8")
def index(all_rows):
    with _search._LOCK: _search._con().execute("delete from doc where kind='item'")
    for r in _cs._item_rows() if all_rows else ():
        p = _search._prepare_item(None, r, history=False)
        with _search._LOCK: _search._write_item(_search._con(), p)
QUERIES = ("garden hose", "walnut", "north wall", "board", "nn", KO_QUERY)
def answers(): return [_cs.payload({"q": q, "limit": "100"}) for q in QUERIES]
def name_reads():
    """How often one search that lists one item reads the board's name."""
    reads = []
    real = _cfg.path_prefix
    _cfg.path_prefix = lambda *a, **k: reads.append(1) or real(*a, **k)
    try: _cs.payload({"q": "walnut", "limit": "1"})
    finally: _cfg.path_prefix = real
    return len(reads)
saved = {k: dict(_cfg.CFG.get(k) or {}) for k in ("web", "board")}
_cfg.CFG["web"] = {**saved["web"], "path_prefix": "north"}; _cfg.CFG["board"] = {**saved["board"], "aliases": ["nn"]}
try:
    put_numbered(1, 40)
    index(False); from_files = answers()
    index(True); from_index = answers()
    check("a named board: the index answers exactly what the files say, in the same order", from_index == from_files, [(q, a, b) for q, a, b in zip(QUERIES, from_index, from_files) if a != b][:1])
    walnut, own_name = from_index[1][1], from_index[3][1]
    first_row = next((x for x in walnut["items"] if x["shown"] == _gh.shown("g1")), None)
    check("a named board: ids carry its name, and the id words are in no subject and match nothing",
          _gh.shown("g1").startswith("north") and first_row and first_row["subject"] == "walnut shelf 1" and own_name["total"] == 0, (first_row, own_name["total"]))
    few = name_reads()
    put_numbered(40, 120); index(True)
    many = name_reads()
    check("80 more items read the board's name no more often: no read per item", 0 < few == many, (few, many))
finally:
    _cfg.CFG.update(saved)
    _search.reset()

usage = client._usage()
check("client.py knows the read and its usage text names the form", "search" in client.READS and "client.py get search <words>" in usage, "search" in client.READS)

shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": client search scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
