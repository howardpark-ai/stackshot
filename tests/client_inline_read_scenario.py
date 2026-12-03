"""Scenario test for `GET /client/canvases/{n}` of the client API: the current page of one canvas for a client caller (the item view draws it inline), read only — fixture data, no live store, no network.

Covers: a canvas with a current page answers `{number, title, html}` with the page as the raw address serves it (the stored markup, the base theme added where the page needs it, byte for byte what `/canvas/<n>/raw` gives
with no theme); the newest page, not an older version; a number that is no canvas number (zero, a word, a negative one, one with a letter), a canvas the store lacks and one with no current page yet are 404 with a JSON error;
a record that is not a canvas record is 500 with a JSON error and no traceback; a page that is not UTF-8 reads with U+FFFD; no token, a wrong token, the token in the query string, a Basic credential and a bare Authorization value are
401 and tell nothing of the canvas; a machine's token and a live pass of an approved key are 200, a pass that was never given is 401; a POST is not a write; the answer is no-store JSON, made in a worker thread; a read-only standby
serves it.

    tests/run-suite client_inline_read        -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="clientcanvasread-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "brain/projects", "state/canvas"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
now0 = time.time()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.core import readonly as _ro
from stackshot.fleet import client
from stackshot.service import caller_pass as _cp
from stackshot.web import server
from stackshot.web.routes import client_api as _rt_client

OLD = b"<!doctype html><html><body><p>the old page</p></body></html>"
NEW = "<!doctype html><html><head><title>t</title></head><body><p>the new page, with a <a href=\"https://example.test/x\">link</a> and a dot ·</p></body></html>".encode("utf-8")
BAD = b"<!doctype html><html><body><p>bad byte \xff here</p></body></html>"
def canvas(n, title, pages=None, current=True, record=None):
    """a canvas record with `pages` (bytes, oldest first); the last is the current page when `current`"""
    d = T / "state/canvas" / str(n); d.mkdir(parents=True)
    if record is not None:
        (d / "canvas.json").write_text(record); return
    entries = []
    for i, data in enumerate(pages or []):
        sha = hashlib.sha256(data).hexdigest(); (d / f"{sha}.html").write_bytes(data)
        entries.append({"id": f"20261203T0{i}0000.000000Z", "sha256": sha, "bytes": len(data), "modified": now0 - 100 + i, "session": "alpha-main"})
    cur = ({"sha256": entries[-1]["sha256"], "bytes": entries[-1]["bytes"], "modified": entries[-1]["modified"], "session": "alpha-main"} if entries and current else None)
    (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": title, "item": "a1", "current": cur, "versions": entries}))
canvas(7, "the view", [OLD, NEW]); canvas(8, "no page yet", [], current=False); canvas(9, "raw bytes", [BAD]); canvas(10, "x", record="not a record")

tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
from starlette.testclient import TestClient
seen_threads = []; _real = _rt_client._rt_canvas.client_payload
def spy(n):
    seen_threads.append(threading.current_thread().name); return _real(n)
_rt_client._rt_canvas.client_payload = spy
app = server.mcp.http_app()
try:
    with TestClient(app) as web:
        got = lambda n, h=None: web.get(f"/client/canvases/{n}", headers=H if h is None else h)
        c7, c8, c9, c10, c99 = got(7), got(8), got(9), got(10), got(99)
        junk = [got(x) for x in ("0", "abc", "-3", "7a", "07x", "12345678901")]
        r0 = got(7, {}); r1 = got(7, {"Authorization": "Bearer " + "x" * 43})
        r2 = web.get("/client/canvases/7", params={"token": tok}); r3 = got(7, {"Authorization": "Basic " + tok}); r4 = got(7, {"Authorization": tok})
        PASS = _cp.PASS_PREFIX + "p" * 43
        never = got(7, {"Authorization": "Bearer " + PASS})
        _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
        _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
        try: rp = got(7, {"Authorization": "Bearer " + PASS})
        finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
        wr = web.post("/client/canvases/7", headers=H, json={})
        raw7 = web.get("/canvas/7/raw")
        _ro._reload_for_test(True)
        try: sb = got(7)
        finally: _ro._reload_for_test(False)
finally: _rt_client._rt_canvas.client_payload = _real

j7 = c7.json()
check("a canvas with a current page: 200 and exactly {number, title, html}", c7.status_code == 200 and sorted(j7) == ["html", "number", "title"] and j7["number"] == 7 and j7["title"] == "the view", (c7.status_code, list(j7)))
check("html is the newest page, not an older version", "the new page" in j7["html"] and "the old page" not in j7["html"], j7["html"][:200])
check("html keeps the page's own markup, a link and a non-ASCII character whole", 'href="https://example.test/x"' in j7["html"] and "·" in j7["html"], j7["html"][:300])
check("html is what the raw address serves for the same canvas with no theme", raw7.status_code == 200 and raw7.text == j7["html"], (raw7.status_code, raw7.text[:100], j7["html"][:100]))
check("a canvas with no current page is 404 with a JSON error", c8.status_code == 404 and "error" in c8.json(), (c8.status_code, c8.text[:100]))
check("a canvas the store lacks is 404 with a JSON error", c99.status_code == 404 and "error" in c99.json(), (c99.status_code, c99.text[:100]))
check("a number that is no canvas number is 404 with a JSON error and no traceback", all(x.status_code == 404 and "error" in x.json() for x in junk) and "Traceback" not in "".join(x.text for x in junk), [(x.status_code, x.text[:60]) for x in junk])
check("a record that is no canvas record is 500 with a JSON error and no traceback", c10.status_code == 500 and "error" in c10.json() and "Traceback" not in c10.text, (c10.status_code, c10.text[:120]))
check("a page that is not UTF-8 reads with U+FFFD for the bad byte", c9.status_code == 200 and "bad byte � here" in c9.json()["html"], (c9.status_code, c9.text[:200]))
check("http: no token, a wrong token, the token in the query string, a Basic credential and a bare Authorization value are 401 and tell nothing of the canvas",
      [x.status_code for x in (r0, r1, r2, r3, r4)] == [401] * 5 and not any("the view" in x.text or "new page" in x.text for x in (r0, r1, r2, r3, r4)), [x.status_code for x in (r0, r1, r2, r3, r4)])
check("http: a pass that was never given is 401", never.status_code == 401, never.status_code)
check("http: a live pass of an approved key reads the canvas as the machine's token does", rp.status_code == 200 and rp.json() == j7, (rp.status_code, rp.text[:100]))
check("http: the route reads only: a POST to it is not a write", wr.status_code in (404, 405), wr.status_code)
check("http: no-store JSON, answered in a worker thread (it reads the store)", c7.headers["cache-control"] == "no-store" and c7.headers["content-type"].startswith("application/json")
      and seen_threads and all("worker" in t.lower() or "anyio" in t.lower() for t in seen_threads), (c7.headers, seen_threads))
check("http: a read-only standby serves it", sb is not None and sb.status_code == 200 and sb.json() == j7, (None if sb is None else (sb.status_code, sb.text[:200])))

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": client inline read scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
