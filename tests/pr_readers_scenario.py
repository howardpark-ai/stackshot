"""The readers of a pull request: its tie to an item, its merged state and its title.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite pr_readers  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_pr_link():
    """Scenario test for a pull request that ties itself to its item (service/pr_link.py, model/pr_ref.py, called from the green pull request pass): a pull request of the repository itself whose body or
head branch holds the item's public-safe name (`bx-` and eight characters, shown by `get`, never a board id) is anchored to the item by the server, so the item follows its merge with no builder write.
GitHub is a fake client; the scratch folder is the suite's own (tests/_scratch.py: removed and locked while it runs).

  1  the name: made from a key of the server's, stable, shown by get, read from a body or a branch
  2  the link: body, branch, a fork, an unknown name, a closed item, twice, and the merge tie that follows

    tests/run-suite pr_readers       -> exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="greentick-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml = _instance.set_person(toml)
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
    NAMES = ("home-front", "team-back", "home-docs", "home-peer", "home-stew", "home-fleet")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    ALPHA = {"home-front": "the front", "home-docs": "keeps the pages", "team-back": "builds, merges and releases the code"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                  "agents": ALPHA, "back_agents": {k: ALPHA[k] for k in ("home-docs", "team-back")}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    home-docs: keeps the pages\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nSTATE-OF-ALPHA: the sample task is in progress.\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
    (T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
    MIN = 60.0; H = 3600.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]}" if got is not None else ""))
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server, wiring; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes
    from stackshot.service import checks as checks_svc, green_tick as gt, stall as stall_svc, telling
    from stackshot.service import store as _service_store
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _cfg.CFG["model"] = {}; _cfg.CFG["stall"] = {}; _cfg.CFG["check"] = {"github_minutes": 0}; _cfg.CFG["green_pr"] = {"repos": ["acme/widgets"], "minutes": 30}
    _cfg.CFG.setdefault("fleet", {})["operator_session"] = "home-fleet"
    _cfg.CFG.setdefault("github", {})["issues_letter"] = "a"

    from stackshot.service import checks as checks_svc, green_tick as gt, pr_link
    from stackshot.model import pr_ref
    from stackshot.anchors import anchors as _anc, event_log as EL
    from stackshot.web.tools import get as _get
    from stackshot.service import event_activity, merge_progress as _mp, released_live as _released_live
    MIN = 60.0
    def put(i, status="open", **meta):
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "home-peer: do the thing", "state": "doing", "needs": ["home-peer"], "mover": "home-peer"}
        base.update(meta); at = now0 - 60 * MIN
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status, "updated": at, "state_updated": at,
                                                           "confirmed": at, "activity": at, "written_at": at, "written_by": "home-front", "metadata": base}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def history(i): return [e["text"] for e in ((rd(i)["metadata"].get("stall") or {}).get("log") or [])]
    def stored(): return json.loads((T / "store/anchors.json").read_text())
    class Hub:
        def __init__(self): self.prs = {}
        def pr(self, n, body="", ref="fix/x", head_repo="acme/widgets"):
            self.prs[n] = {"number": n, "body": body, "head": {"sha": "s%d" % n, "ref": ref, "repo": {"full_name": head_repo}}, "draft": False, "state": "open", "merged": False, "mergeable_state": "blocked", "auto_merge": None, "base": {"ref": "main"}}
        def request(self, method, path, body=None, params=None, etag=False, **k):
            if path.endswith("/pulls"): return list(self.prs.values())
            if path.endswith("/graphql"): return {"data": {"repository": {"mergeQueue": None}}}
            if path.endswith("/check-runs") or path.endswith("/comments"): return {"check_runs": []} if path.endswith("/check-runs") else []
            return self.prs[int(path.rsplit("/", 1)[1])]
    HUB = Hub(); _orig_gh = checks_svc.check_gh; checks_svc.check_gh = lambda repo: HUB
    def tick():
        gt.LAST[0] = 0.0
        return gt.green_tick(time.time())
    URL = "https://github.com/acme/widgets/pull/"
    try:
        put(1); put(2); put(3, status="completed")
        check("a read (name_of, get) makes no key: the secrets folder stays as it was", pr_link.name_of("a1") == "" and not (T / "secrets/pr-ref.key").exists(), list((T / "secrets").glob("*")) if (T / "secrets").exists() else None)
        check("the green pass makes the key even with no pull request open", pr_link.link([]) == [] and (T / "secrets/pr-ref.key").exists())
        N1, N2, N3 = (pr_link.name_of(f"a{i}") for i in (1, 2, 3))
        check("a name is bx- and eight base32 characters, one per item, the same each time", all(re.fullmatch(r"bx-[a-z2-7]{8}", n) for n in (N1, N2)) and N1 != N2 and N1 == pr_link.name_of("a1"), (N1, N2))
        check("the key is the server's own file, not the item number: a name made with another key differs", pr_ref.token(b"x" * 32, "a1") != N1 and (T / "secrets/pr-ref.key").exists())
        check("read from a body (any line) or a branch, once each, any case; a longer word is no name", pr_ref.found(f"Why\n\nRef: {N1.upper()}\n", f"fix/y-{N1}") == [N1] and not pr_ref.found("bx-abcdefghi\nbx-abc\nxbx-abcdefgh", "xbx-abcdefgh"))
        shown = _get._fmt([t for t in _anc.items() if t["gid"] == "a1"][0])
        check("get shows the name of an open item, with what to do", f"pr ref: {N1}" in shown, shown[-400:])
        check("…and shows none for a closed item", "pr ref:" not in _get._fmt([t for t in _anc.items() if t["gid"] == "a3"][0]))
        HUB.pr(11, f"Why\n\nRef: {N1}\n")
        got = tick()
        sc = [e for e in stored().get("projects/alpha", []) if e["url"] == URL + "11"]
        check("an own pull request whose body holds the name is anchored to that item alone", got == ["a1"] and len(sc) == 1 and sc[0]["items"] == ["a1"] and sc[0]["by"] == "server", (got, stored()))
        check("…and the item says so in its History", any("acme/widgets#11" in h and "anchored" in h for h in history(1)), history(1))
        check("…and the merge tie now ties the pull request to the item (anchored)", "a1" in dict((k, t) for _r, k, t in _mp._merge_tied([{"repo": "acme/widgets", "n": 11, "refs": []}], time.time())).get("acme/widgets#11", {}), None)
        check("a second pass adds nothing", tick() == [] and len(stored()["projects/alpha"]) == 1 and len(history(1)) == 1, (stored(), history(1)))
        HUB.pr(12, "Why\n\nnothing here", ref=f"fix/thing-{N2}")
        check("the head branch alone names the item", tick() == ["a2"] and any(e["url"] == URL + "12" and e["items"] == ["a2"] for e in stored()["projects/alpha"]), stored())
        HUB.pr(13, f"Ref: {N1}", head_repo="stranger/widgets")
        check("a fork's pull request that quotes a name is not linked", tick() == [] and not any(e["url"] == URL + "13" for e in stored()["projects/alpha"]), stored())
        HUB.pr(14, "Ref: bx-zzzzzzzz")
        check("a name no item has is no link", tick() == [] and not any(e["url"] == URL + "14" for e in stored()["projects/alpha"]), stored())
        HUB.pr(15, f"Ref: {N3}")
        check("a closed item is not linked", tick() == [] and not any(e["url"] == URL + "15" for e in stored()["projects/alpha"]), stored())
        # ---- what counts as a name
        put(4); put(5); N4, N5 = pr_link.name_of("a4"), pr_link.name_of("a5")
        def linked(n): return any(e["url"] == URL + str(n) for e in stored().get("projects/alpha", []))
        HUB.pr(21, f"Why\n\n```\nRef: {N4}\n```\n")
        check("a name inside a code fence is none", tick() == [] and not linked(21), stored())
        HUB.pr(22, f"Why\n\n> Ref: {N4}\n")
        check("a name inside a quote is none", tick() == [] and not linked(22), stored())
        HUB.pr(23, f"see https://example.test/x/{N4} and also {N4} in a sentence, or {N4}x, or x{N4}\n")
        check("a name inside a URL, a sentence or a longer word is none", tick() == [] and not linked(23), stored())
        HUB.pr(24, f"Ref: {N4}\nRef: {N5}\n")
        before = (json.dumps(stored(), sort_keys=True), json.dumps(rd(4), sort_keys=True), json.dumps(rd(5), sort_keys=True))
        check("one pull request that holds the names of two open items is linked to none, and nothing is written", tick() == [] and not linked(24) and before == (json.dumps(stored(), sort_keys=True), json.dumps(rd(4), sort_keys=True), json.dumps(rd(5), sort_keys=True)), stored())
        HUB.pr(25, f"Ref: {N4}\n", ref=f"fix/y-{N5}")
        check("a body name and a branch name of two items: none", tick() == [] and not linked(25), stored())
        HUB.pr(26, "", ref=f"{N4}/foo")
        check("a branch with the name in the middle (`bx-name/foo`) is none", tick() == [] and not linked(26), stored())
        HUB.pr(27, "", ref=f"feat/{N4}")
        check("a branch that ends `/<name>` names the item", tick() == ["a4"] and linked(27), stored())
        HUB.pr(28, f"  {N5.upper()}  \n\nWhy: x\n")
        check("the name alone on a trimmed line, in any case, counts", tick() == ["a5"] and linked(28), stored())
        # ---- a pull request someone already anchored project-wide
        put(6); N6 = pr_link.name_of("a6")
        st = _anc.load(); _anc.add(st, "projects/alpha", [URL + "31"], None, by="home-front"); _anc.save(st)
        def at31(): return [e for e in stored()["projects/alpha"] if e["url"] == URL + "31"]
        HUB.pr(31, f"Ref: {N6}\n")
        first, second = tick(), tick()
        check("a pull request already anchored project-wide is linked once: a second pass adds nothing", first == ["a6"] and second == [] and len(history(6)) == 1, (first, second, history(6)))
        check("…and the project's watch on it stays project-wide", len(at31()) == 1 and at31()[0]["items"] is None and at31()[0]["by"] == "home-front", at31())
        EL.note("github:acme/widgets#31", URL + "31", "pr_merged", "alice", [], time.time(), vouched=frozenset())
        event_activity._event_activity_tick(time.time())
        check("…and its merge is the item's last progress", (rd(6)["metadata"].get("last_pr_event") or {}).get("what") == "PR 31 merged", rd(6)["metadata"].get("last_pr_event"))
        check("…and the release reads count the pull request as the item's", "acme/widgets#31" in _released_live.released_anchors().get("a6", set()), _released_live.released_anchors())
        # ---- the key file
        kf = T / "secrets/pr-ref.key"
        good = kf.read_text()
        check("the key file is 64 hex characters, mode 0600, and no temp file is left beside it", len(good.strip()) == 64 and (kf.stat().st_mode & 0o777) == 0o600 and not list(kf.parent.glob(".pr-ref.*")), (good[:4], list(kf.parent.iterdir())))
        kf.write_text("")
        k2 = pr_link.key()
        check("an empty key file is made again (valid, not empty) and kept", len(k2) == 32 and len(kf.read_text().strip()) == 64 and pr_link.key() == k2 and not list(kf.parent.glob(".pr-ref.*")), kf.read_text())
        kf.write_text("not hex at all, and long enough to be sixty-four characters ok ok ok")
        check("a malformed key file is made again", len(pr_link.key()) == 32 and len(kf.read_text().strip()) == 64, kf.read_text())
        import types, stat
        ro = T / "ro-secrets"; ro.mkdir(); ro.chmod(0o500)
        real_cfg = pr_link._cfg
        pr_link._cfg = types.SimpleNamespace(secrets=lambda *a: ro / "sub" / "pr-ref.key")
        try:
            got_key, got_name = pr_link.key(), pr_link.name_of("a1")
            got_link = pr_link.link([{"repo": "acme/widgets", "n": 99, "body": f"Ref: {N4}", "head_ref": "x", "own": True}])
        finally:
            pr_link._cfg = real_cfg; ro.chmod(0o700)
        check("a secrets folder that cannot be written gives no key, no name and no link, and raises nothing", got_key == b"" and got_name == "" and got_link == [] and not list(ro.iterdir()), (got_key, got_name, got_link))
        # ---- a key file of bytes that are not UTF-8
        kf.write_bytes(b"\xff\xfe\x80" * 30)
        check("a binary key file counts as malformed: name_of gives none, key(create=False) is empty, nothing raises", pr_link.name_of("a1") == "" and pr_link.key(create=False) == b"")
        shown_bin = _get._fmt([t for t in _anc.items() if t["gid"] == "a1"][0])
        check("…and get reads on without raising (no name shown)", "pr ref:" not in shown_bin)
        k3 = pr_link.key()
        check("…and the pass repairs it: a new key, mode 0600, no temp left", len(k3) == 32 and len(kf.read_text().strip()) == 64 and (kf.stat().st_mode & 0o777) == 0o600 and not list(kf.parent.glob(".pr-ref.*")), kf.read_bytes()[:8])
        # ---- two open items with one name: the greater id wins whatever order the store lists them in, and the clash is logged
        import io, contextlib, types as _types
        real_ref = pr_link._ref
        real_items = _anc.items
        pr_link._ref = _types.SimpleNamespace(token=lambda k, gid: "bx-clashclash" if gid in ("a4", "a5") else real_ref.token(k, gid), found=lambda body, ref: ["bx-clashclash"])
        seen = {}
        try:
            for label, order in (("listed a4 first", lambda xs: xs), ("listed a4 last", lambda xs: xs[::-1])):
                _anc.items = lambda order=order: order(real_items())
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    seen[label] = (pr_link.link([{"repo": "acme/widgets", "n": 98, "body": "", "head_ref": "x", "own": True}]), err.getvalue())
                _anc.items = real_items
                st = _anc.load()      # drop the anchor this pass wrote, so the next pass links again
                for k in list(st):
                    st[k] = [e for e in st[k] if not e["url"].endswith("/98")]
                _anc.save(st)
        finally:
            pr_link._ref = real_ref
            _anc.items = real_items
        check("two open items with one name: the greater id is linked whatever order the items are listed in, and one line names both ids",
              len(seen) == 2 and all(r == ["a5"] and e.count("same name") == 1 and "a4" in e and "a5" in e and "a5 is the one linked" in e for r, e in seen.values()), seen)
        # ---- a folder the pass makes is 0700 (umask 0, so the mode is the one asked for)
        fresh = T / "fresh-secrets"
        real_cfg = pr_link._cfg
        pr_link._cfg = types.SimpleNamespace(secrets=lambda *a: fresh / "pr-ref.key")
        old_umask = os.umask(0)
        try:
            made = pr_link.key()
        finally:
            os.umask(old_umask); pr_link._cfg = real_cfg
        check("a secrets folder made by the pass is mode 0700", len(made) == 32 and (fresh.stat().st_mode & 0o777) == 0o700, oct(fresh.stat().st_mode & 0o777))
        pre = T / "pre-secrets"; pre.mkdir(); pre.chmod(0o750)
        pr_link._cfg = types.SimpleNamespace(secrets=lambda *a: pre / "pr-ref.key")
        try:
            pr_link.key()
        finally:
            pr_link._cfg = real_cfg
        check("an existing secrets folder keeps its mode", (pre.stat().st_mode & 0o777) == 0o750, oct(pre.stat().st_mode & 0o777))
        # ---- a failure inside link() never aborts the pass
        real_link = gt._prlink.link
        def boom(*a, **k): raise RuntimeError("link broke")
        gt._prlink.link = boom
        stp = T / "state/green-pr.json"; stp.unlink(missing_ok=True)
        try:
            raised = None
            try: tick()
            except Exception as e: raised = e
        finally:
            gt._prlink.link = real_link
        check("an exception inside link() does not abort the green pass (it still ran and saved its state)", raised is None and stp.exists(), raised)
    finally:
        checks_svc.check_gh = _orig_gh

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_pr_state():
    """Scenario test for pr_state.py, the one reader of a pull request's merged state behind checks_svc.pr_merged — fixture data, a fake GitHub on a local
port (with ETags and 304s), no live store, no network.

Covers: the reader on its own (pr_state.merged with a real ghsync client): merged, open, closed without a merge (the record carries `dead`), a refusal
(404: an error tried again at the normal pace), GitHub down (the backoff doubles from the pace and stops at the cap, or follows what GitHub asked) and a
spent budget; the pace (a second call inside it makes no request, a call after it asks again and a 304 keeps the answer); the shared store (a second
caller's own dict is filled from the first caller's read, the freshest of the caller's persisted record and the shared one wins, which is what a restart
leans on, and two threads asking for one PR at once make one request); the ledger (each read is kept under the caller tag in force: done_check, step_proof,
event_wait; a 304 is not counted). Then the server's three callers on one pull request, through their own paths (the done check pass, the event wait's early
read, the step proof's sweep): one request in a window instead of three, the next window one more, and the same return values and records as before.

    tests/run-suite pr_readers        → exit 0 / 1"""
    import json, os, re, sys, pathlib, threading, time, logging
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import urlparse
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="prstatetest-"); T = pathlib.Path(tmp)


    # ---- a fake GitHub: the pull-request read, one repo "o/r", ETags (a 304 for an unchanged PR), a delay, an outage
    class Fake:
        def __init__(self):
            self.prs = {}                 # n -> "open" | "merged" | "closed" (closed without a merge)
            self.version = {}             # n -> the ETag's counter: moves when the PR's state does
            self.down = False
            self.delay = 0.0
            self.log = []                 # (path, status answered)
            self.lock = threading.Lock()
        def put(self, n, state):
            with self.lock:
                self.prs[n] = state; self.version[n] = self.version.get(n, 0) + 1
        def requests(self, n):
            return [s for p, s in self.log if p == f"/repos/o/r/pulls/{n}"]


    F = Fake()


    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, code, obj=None, headers=None):
            body = json.dumps(obj).encode() if obj is not None else b""
            self.send_response(code); self.send_header("Content-Type", "application/json")
            for k, v in {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "4000", "x-ratelimit-resource": "core", **(headers or {})}.items(): self.send_header(k, v)
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            path = urlparse(self.path).path
            if F.delay: time.sleep(F.delay)
            with F.lock:
                if self.headers.get("Authorization") != "Bearer test-token":
                    F.log.append((path, 401)); return self._send(401, {"message": "bad credentials"})
                m = re.fullmatch(r"/repos/o/r/pulls/(\d+)", path)
                if F.down:
                    F.log.append((path, 503)); return self._send(503, {"message": "down"})
                if not m or int(m.group(1)) not in F.prs:
                    F.log.append((path, 404)); return self._send(404, {"message": "Not Found"})
                n = int(m.group(1)); st = F.prs[n]; tag = f'"v{n}-{F.version[n]}"'
                if self.headers.get("If-None-Match") == tag:
                    F.log.append((path, 304)); return self._send(304, None, {"ETag": tag})
                F.log.append((path, 200))
                return self._send(200, {"number": n, "state": "open" if st == "open" else "closed", "merged": st == "merged",
                                        "merged_at": "2026-11-03T00:00:00Z" if st == "merged" else None}, {"ETag": tag})


    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    API = f"http://127.0.0.1:{srv.server_address[1]}"
    (T / "github.token").write_text("test-token\n")

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^api_url = "[^"]*"', f'api_url = "{API}"', toml); assert n == 1
    toml, n = re.subn(r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/releases", "brain/projects"): (T / d).mkdir(parents=True)
    BUILDER = "00000000-0000-4000-8000-000000000001"
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILDER: {"name": "home-builder", "machine": "a", "seen": now0}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-builder", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-builder": "the front"}, "back_agents": {}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\nagents:\n  home-builder: the front\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.github import ghsync as G; from stackshot.core import ghbudget as GB; from stackshot.github import pr_state as PS
    EVERY = 300.0
    def client(**kw): return G.GitHub("o/r", API, "test-token", pace=0.0, shared=True, **kw)
    CL = client()
    def read(n, now, st, cl=None, every=EVERY, cap=3600.0, tag=None):
        f = lambda repo: cl or CL
        if tag:
            with GB.tag(tag): return PS.merged(f"o/r#{n}", now, st, f, every, cap)
        return PS.merged(f"o/r#{n}", now, st, f, every, cap)

    # ---- 1. the reader on its own: the states
    F.put(1, "merged"); F.put(2, "open"); F.put(3, "closed")
    st = {}
    check("merged: (True, no error), the record kept with `seen` and no `dead`", read(1, 1000.0, st) == (True, "") and st["o/r#1"]["merged"] is True and st["o/r#1"]["seen"] == 1000.0 and "dead" not in st["o/r#1"]
          and st["o/r#1"]["next"] == 1000.0 + EVERY and st["o/r#1"]["back"] == 0.0 and st["o/r#1"]["err"] == "", st)
    check("open: (False, no error), nothing marks it dead", read(2, 1000.0, st) == (False, "") and st["o/r#2"]["merged"] is False and "dead" not in st["o/r#2"], st)
    check("closed without a merge: (False, no error) and the record says it can never pass", read(3, 1000.0, st) == (False, "") and st["o/r#3"].get("dead") == "its pull request was closed without being merged", st)
    check("a refusal (the PR is not there): an error naming the read, tried again at the normal pace, no backoff",
          read(4, 1000.0, st)[1].startswith("GitHub refused the read (HTTP 404") and st["o/r#4"]["next"] == 1000.0 + EVERY and st["o/r#4"]["back"] == 0.0 and st["o/r#4"]["merged"] is False, st["o/r#4"])
    bad = G.GitHub("o/r", API, "wrong-token", pace=0.0, shared=True)
    check("a token GitHub does not accept reads as a refusal too (unreadable), not a merge", read(1, 5000.0, {}, cl=bad)[0] is False and "refused the read" in read(1, 5000.0, {}, cl=bad)[1], None)

    # ---- 2. the pace, the 304 and the backoff
    F.log.clear(); st = {}; CL = client()      # a client of its own: the ETag cache is the client's, so the first read here is a 200
    read(2, 2000.0, st)
    a = len(F.requests(2))
    r1 = read(2, 2000.0 + EVERY - 1, st)
    check("inside the pace a second call makes no request and answers from the record", a == 1 and len(F.requests(2)) == 1 and r1 == (False, ""), F.requests(2))
    r2 = read(2, 2000.0 + EVERY, st)
    check("after the pace it asks again with the ETag: GitHub answers 304 and the answer stands", F.requests(2) == [200, 304] and r2 == (False, "") and st["o/r#2"]["next"] == 2000.0 + 2 * EVERY, F.requests(2))
    F.put(2, "merged")
    check("…and when the PR changed meanwhile the next read sees it", read(2, 2000.0 + 2 * EVERY, st) == (True, "") and F.requests(2)[-1] == 200, F.requests(2))
    F.down = True; st = {}
    e1 = read(5, 3000.0, st); b1 = st["o/r#5"]["back"]
    e2 = read(5, 3000.0 + 1, st); n_inside = len(F.requests(5))
    c2 = read(5, 3000.0 + b1, st); b2 = st["o/r#5"]["back"]
    check("GitHub down: an error saying it did not answer, backing off by the pace and not asking again inside it",
          e1[0] is False and e1[1].startswith("GitHub did not answer") and b1 == EVERY and st["o/r#5"]["next"] > 3000.0 and e2 == e1 and n_inside == 1 and len(F.requests(5)) == 2, (e1, e2, F.requests(5)))
    read(5, st["o/r#5"]["next"], st); b3 = st["o/r#5"]["back"]
    check("…doubling while it stays down", b2 == 2 * EVERY and b3 == 4 * EVERY, (b1, b2, b3))
    for _ in range(6): read(5, st["o/r#5"]["next"], st)
    check("…and stopping at the cap", st["o/r#5"]["back"] == 3600.0, st["o/r#5"])
    F.down = False
    check("…and the first answer after the outage clears the backoff", read(5, st["o/r#5"]["next"], st)[1].startswith("GitHub refused the read (HTTP 404") and st["o/r#5"]["back"] == 0.0, st["o/r#5"])
    class Spent:
        repo_id = 0
        def repo_path(self, rest=""): return "/repos/o/r" + rest
        def request(self, *a, **k): raise G.GitHubBudget(100, 900.0)
    st = {}
    sp = read(1, 7000.0, st, cl=Spent())
    check("a spent hourly budget is an error with GitHub's own words, held for what the ledger asked (more than the pace)",
          sp[0] is False and "hourly cap" in sp[1] and st["o/r#1"]["next"] == 7000.0 + 900.0 and st["o/r#1"]["err"] == sp[1], st)
    class ById:
        repo_id = 4242; asked = []
        def repo_path(self, rest=""): return "/repositories/4242" + rest
        def request(self, method, path, **k): ById.asked.append((method, path, k.get("etag"))); return {"merged": True}
    check("a client with the repository's id reads by it, and asks for the ETag", read(9, 1.0, {}, cl=ById()) == (True, "") and ById.asked == [("GET", "/repositories/4242/pulls/9", True)], ById.asked)

    # ---- 3. the shared store: callers read one record
    PS.reset(); F.log.clear(); F.put(6, "open")
    done_st, proof_st, evw_st = {}, {}, {}
    x1 = read(6, 10000.0, done_st); x2 = read(6, 10010.0, proof_st); x3 = read(6, 10020.0, evw_st)
    check("three callers with three dicts of their own make one request in a window and get one answer", F.requests(6) == [200] and x1 == x2 == x3 == (False, ""), F.requests(6))
    check("…each caller's own dict holds the record (it persists it and reads `dead` from it), the same for all",
          done_st["o/r#6"] == proof_st["o/r#6"] == evw_st["o/r#6"] and PS.known("o/r#6") == done_st["o/r#6"] and done_st["o/r#6"] is not proof_st["o/r#6"], (done_st, proof_st, evw_st))
    check("fresh() tells a caller a read costs nothing now (its own record or the shared one), and not once the pace is over",
          PS.fresh("o/r#6", {}, 10100.0) and PS.fresh("o/r#6", done_st, 10100.0) and not PS.fresh("o/r#6", {}, 10000.0 + EVERY) and not PS.fresh("o/r#7", {}, 1.0), None)
    F.put(7, "closed")
    d_st = {}
    read(7, 20000.0, d_st); p_st = {}
    check("a closed-unmerged answer reaches every caller as `dead`", read(7, 20001.0, p_st) == (False, "") and p_st["o/r#7"].get("dead") and len(F.requests(7)) == 1, p_st)
    PS.reset(); F.log.clear()
    persisted = {"o/r#6": {"next": 30000.0 + 200, "back": 0.0, "err": "", "merged": False, "seen": 30000.0}}
    check("after a restart (the shared store empty) the caller's persisted record still holds: no request inside its pace", read(6, 30000.0, persisted) == (False, "") and F.requests(6) == [], F.log)
    read(6, 30100.0, {}); newer = {"o/r#6": {"next": 40000.0, "back": 0.0, "err": "", "merged": True, "seen": 39700.0}}
    check("the fresher record wins, the caller's or the shared one", read(6, 30101.0, newer) == (True, "") and PS.known("o/r#6")["next"] == 30100.0 + EVERY and read(6, 30102.0, {}) == (False, ""), PS.known("o/r#6"))
    PS.reset(); F.log.clear(); F.delay = 0.3; CL = client()
    out = []; ths = [threading.Thread(target=lambda: out.append(read(6, 50000.0, {}))) for _ in range(5)]
    for t in ths: t.start()
    for t in ths: t.join()
    F.delay = 0.0
    check("five threads asking for one PR at once make one request and get the same answer", F.requests(6) == [200], F.requests(6))
    check("…every thread got the answer", len(out) == 5 and all(o == (False, "") for o in out), out)
    PS.reset()
    for i in range(PS._KEEP + 50): PS._store(f"o/r#{100 + i}", {"next": float(i)})
    check("the shared store is bounded: the oldest records go first", len(PS._SHARED) == PS._KEEP and "o/r#100" not in PS._SHARED and f"o/r#{100 + PS._KEEP + 49}" in PS._SHARED, len(PS._SHARED))
    PS.reset()

    # ---- 4. the ledger: the caller tag in force is the tag of the read; a 304 is none
    def by(): return GB.by_caller()["reads"]
    def delta(a, b, who): return b.get(who, 0) - a.get(who, 0)
    F.put(8, "open"); PS.reset(); b0 = dict(by())
    read(8, 60000.0, {}, tag="done_check"); b1 = dict(by())
    F.put(8, "merged")
    read(8, 60000.0 + EVERY, {}, tag="step_proof"); b2 = dict(by())
    F.put(8, "closed")
    read(8, 60000.0 + 2 * EVERY, {}, tag="event_wait"); b3 = dict(by())
    read(8, 60000.0 + 3 * EVERY, {}, tag="event_wait"); b4 = dict(by())
    check("each read is counted once under the tag in force (done_check, step_proof, event_wait), none under 'other'",
          delta(b0, b1, "done_check") == 1 and delta(b1, b2, "step_proof") == 1 and delta(b2, b3, "event_wait") == 1 and all(delta(b0, b3, w) == 0 for w in ("other", "ghsync", "release")), (b0, b1, b2, b3))
    check("…a 304 (the PR unchanged) is not counted at all", F.requests(8)[-1] == 304 and b4 == b3, (F.requests(8), b3, b4))
    check("…and the tag is gone after the call", GB.current() == "", GB.current())

    # ---- 5. the server's three callers on one pull request, through their own paths
    from stackshot.web import server
    from stackshot.service import wait_gates as wait_gates_svc, released as released_svc
    from stackshot.waits import waiting as _wt
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import checks as checks_svc, proofs as proofs_svc, released_live as rlive_svc
    from stackshot.service import event_waits as evwaits_svc
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _wt.cap_needs_owner = lambda: False
    _web_page_debts._owing_note = lambda debtor: ""
    released_svc._OWN_REPO[:] = ["example-owner/stackshot"]
    rlive_svc.HERE = T / "repo"
    def gid(i): return f"a{i}"
    def put_item(i, nxt, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing. It lives here. Done when done.", "status": "open",
                                                           "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600,
                                                           "metadata": {"owner": BUILDER, "mover": BUILDER, "project": "projects/alpha", "next": nxt, **meta}}))
    PRN = 21
    F.put(PRN, "open")
    put_item(1, "home-builder: keep going", check=f"pr_merged o/r#{PRN}")                                              # the done check
    put_item(2, f"home-builder: merge https://github.com/o/r/pull/{PRN}")                                              # the step proof (a URL counts anywhere)
    PS.reset(); evwaits_svc.EVW_GH.clear(); evwaits_svc.EVW_POLLED.clear()
    for f in (T / "state/checks.json", T / "state/step-proof.json"): f.unlink(missing_ok=True)
    checks_svc.CHECK_LAST[0] = 0.0
    F.log.clear(); b0 = dict(by()); t0 = time.time()
    wait_gates_svc._evwait_preread("event", f"pr_merged o/r#{PRN}")                                  # the event wait's early read (a request thread)
    checks_svc.check_tick(t0 + 1)                                                                # the done check's pass
    rows = proofs_svc.sweep_proofs(dry=True, save=True)["items"]                                 # the step proof's pass (a dry one reads GitHub and keeps the answers)
    reads_after_window_1 = len(F.requests(PRN))
    b1 = dict(by())
    check("one window, the three callers on one pull request: one request to GitHub, not three", reads_after_window_1 == 1 and F.requests(PRN) == [200], F.requests(PRN))
    check("…counted once in the ledger, under the first reader's tag (event_wait)", delta(b0, b1, "event_wait") == 1 and delta(b0, b1, "done_check") == 0 and delta(b0, b1, "step_proof") == 0, (b0, b1))
    chk = json.loads((T / "state/checks.json").read_text()); pf = json.loads((T / "state/step-proof.json").read_text())
    check("…each caller still keeps the record in its own file (checks.json, step-proof.json) and in the event waits' memory",
          chk["github"][f"o/r#{PRN}"]["merged"] is False and pf["github"][f"o/r#{PRN}"]["merged"] is False and evwaits_svc.EVW_GH[f"o/r#{PRN}"]["merged"] is False, (chk, pf, evwaits_svc.EVW_GH))
    check("…the open pull request ticks nothing and closes nothing", rows == [] and json.loads((T / "store/a/1.json").read_text())["status"] == "open", rows)
    F.put(PRN, "merged"); F.log.clear(); b1 = dict(by())
    t1 = PS.known(f"o/r#{PRN}")["next"] + 5                          # five seconds past the stored pace, however long the runner stalled since t0
    checks_svc.CHECK_LAST[0] = 0.0
    closed = checks_svc.check_tick(t1)
    rows2 = proofs_svc.sweep_proofs(dry=True, save=True)["items"]
    check("the next window: one more request (the first caller to ask), the PR's merge seen by the done check, and the proof pass finds it without asking again",
          F.requests(PRN) == [200] and closed == [gid(1)] and any(r.get("item") == gid(2) for r in rows2), (F.requests(PRN), closed, rows2))
    b2 = dict(by())
    check("…and that read is counted once, under the done check", delta(b1, b2, "done_check") == 1 and delta(b1, b2, "step_proof") == 0 and delta(b1, b2, "event_wait") == 0, (b1, b2))
    check("checks_svc.pr_merged is the reader's entry: same signature, same (merged, error) pair, the PR by its current name",
          checks_svc.pr_merged(f"o/r#{PRN}", t1 + 1, {}) == (True, "") and len(F.requests(PRN)) == 1, F.requests(PRN))
    class _Spy:
        repo_id = 0
        def repo_path(self, rest=""): return "/repos/o/r" + rest
        def request(self, *a, **k): raise AssertionError("no read expected")
    _cg = checks_svc.check_gh; checks_svc.check_gh = lambda repo: _Spy()
    try:
        checks_svc.pr_merged(f"o/r#{PRN}", t1 + 2, {}); spy_ok = True
    except AssertionError:
        spy_ok = False
    finally:
        checks_svc.check_gh = _cg
    check("checks_svc.pr_merged goes through checks_svc.check_gh at call time (a stub in its place is used) and a fresh shared record needs no client", spy_ok, None)

    print(("ok" if not fails else "FAILED") + f": pr_state scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_pr_title():
    """Scenario test for tools/title_check.py, the advisory check of a pull request title: which titles are Conventional, what each means
for a 0.x release, that the output never carries the title and that no title makes the tool fail. It also reads the workflow step
that runs it. The tool is run as a process, the way CI and tools/prepush run it.

    tests/run-suite pr_readers   (or python3: stdlib only)   → exit 0 / 1"""
    import importlib.util, os, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR)
    import _scratch
    TOOL = os.path.join(STACK, "tools", "title_check.py")
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("title_check", TOOL); tc = importlib.util.module_from_spec(spec); spec.loader.exec_module(tc)

    # (title, kind, breaking, bump): the table that the version job mirrors
    TABLE = [
        ("feat: add the card", "releasable", False, "patch"),
        ("feat(ui): add the card", "releasable", False, "patch"),
        ("fix(web/routes): wrap the row", "releasable", False, "patch"),
        ("perf(core): cache the read", "releasable", False, "patch"),
        ("refactor: split the module", "releasable", False, "patch"),
        ("build(deps): bump a pin", "releasable", False, "patch"),
        ("revert: put the card back", "releasable", False, "patch"),
        ("feat!: drop the old card", "releasable", True, "minor"),
        ("feat(api)!: drop the old card", "releasable", True, "minor"),
        ("docs!: rewrite the guide", "quiet", True, "minor"),
        ("docs: explain the card", "quiet", False, "none"),
        ("test(ui): cover the card", "quiet", False, "none"),
        ("chore: tidy", "quiet", False, "none"),
        ("ci: pin a runner", "quiet", False, "none"),
        ("style: format", "quiet", False, "none"),
        ("fix(a.b_c-d/e1): dotted scope", "releasable", False, "patch"),
        ("Fix: capital type", "untyped", False, "patch"),
        ("FEAT: upper case type", "untyped", False, "patch"),
        ("feat(UI): capital scope", "untyped", False, "patch"),
        ("feat(): empty scope", "untyped", False, "patch"),
        ("feat:no space", "untyped", False, "patch"),
        ("feat: ", "untyped", False, "patch"),
        ("feat", "untyped", False, "patch"),
        ("feature: not a type", "untyped", False, "patch"),
        ("feat !: space before the bang", "untyped", False, "patch"),
        ("feat(x)!!: two bangs", "untyped", False, "patch"),
        ("Add the card", "untyped", False, "patch"),
        ("Merge remote-tracking branch 'origin/main' into fix/x", "untyped", False, "patch"),
        ("Merge pull request #5 from a/b", "untyped", False, "patch"),
        ("", "untyped", False, "patch"),
        (" feat: leading space", "untyped", False, "patch"),
        ("x" * 100000, "untyped", False, "patch"),
        ("fix: " + "x" * 100000, "releasable", False, "patch"),
    ]
    for title, kind, breaking, bump in TABLE:
        shown = repr(title if len(title) < 60 else title[:20] + "...")
        got = tc.classify(title)
        check(f"{shown} is {kind}{', breaking' if breaking else ''}", got == (kind, breaking), got)
        check(f"{shown} bumps {bump}", tc.bump(kind, breaking) == bump, tc.bump(kind, breaking))
    check("the types are the worker rule's list: eleven, releasable and quiet disjoint",
          len(tc.TYPES) == 11 and not set(tc.RELEASABLE) & set(tc.QUIET) and set(tc.QUIET) == {"docs", "test", "chore", "ci", "style"}, tc.TYPES)

    def run(*args, env=None, cwd=None):
        e = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", **(env or {})}
        r = subprocess.run([sys.executable, "-B", TOOL, *args], cwd=cwd, env=e, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    # ---- the process: one line, exit 0, whatever the title
    rc, out, err = run("--title", "feat(ui)!: drop the old card")
    check("a breaking title prints one ok line naming type and bump", rc == 0 and out == "ok title: feat (releasable), breaking: bumps minor while the version is 0.x\n" and not err, (rc, out, err))
    rc, out, err = run("--title", "docs: explain")
    check("a quiet title says it makes no release", rc == 0 and out.startswith("ok title: docs (quiet): bumps none"), (rc, out))
    rc, out, err = run("--title", "Add the card")
    check("an untyped title prints one warn line", rc == 0 and out.startswith("warn title: no Conventional prefix") and out.count("\n") == 1, (rc, out))
    check("the warn line names the types and the 0.x patch", all(t in out for t in tc.TYPES) and "patch release" in out, out)
    rc, out, err = run("--title", "")
    check("an empty title warns and exits 0", rc == 0 and out.startswith("warn title:"), (rc, out, err))
    rc, out, err = run("--title", "fix: y" * 20000)
    check("a very long title exits 0 with one line", rc == 0 and out.count("\n") == 1, (rc, len(out)))

    # ---- the workflow annotation: a warning for a bad title, nothing for a good one, never the title itself
    rc, out, err = run("--title", "Add the card", "--github")
    check("--github prints a warning command with a fixed text", rc == 0 and out.startswith("::warning title=PR title::no Conventional prefix") and out.count("\n") == 1, (rc, out))
    rc, out, err = run("--title", "fix(x): y", "--github")
    check("--github prints nothing for a Conventional title", rc == 0 and out == "" and not err, (rc, out, err))
    hostile = "::error::pwned%0A$(touch pwned) `touch pwned2` ; touch pwned3 \" ' \\ \n::warning::second line"
    T = _scratch.mkdtemp(prefix="title-check-")
    rc, out, err = run("--github", "--from-env", env={"PR_TITLE": hostile}, cwd=T)
    check("a title of shell and workflow-command text is read from the environment as data: no file made, not echoed",
          rc == 0 and os.listdir(T) == [] and "pwned" not in out and "second line" not in out and out.count("\n") == 1 and out.startswith("::warning title=PR title::"),
          (rc, out, os.listdir(T)))
    rc, out, err = run("--from-env", env={"PR_TITLE": "fix(x): y"}, cwd=T)
    check("--from-env reads PR_TITLE", rc == 0 and out.startswith("ok title: fix"), (rc, out))
    rc, out, err = run("--from-env", env={}, cwd=T)
    check("--from-env with no PR_TITLE reads an empty title and warns", rc == 0 and out.startswith("warn title:"), (rc, out))
    check("the titles in this table never reach the output", all(t[:12] not in run("--title", t)[1] for t, *_ in TABLE if len(t) > 12 and t.strip() and t != "x" * 100000
                                                                     and not t.startswith("fix: x")), "echoed")

    # ---- wrong usage is the only non-zero exit
    rc, out, err = run()
    check("no title is wrong usage, exit 2", rc == 2, (rc, out, err))
    rc, out, err = run("--title", "a", "--from-env")
    check("both sources is wrong usage, exit 2", rc == 2, (rc, out, err))

    # ---- the workflow step
    wf = open(os.path.join(STACK, ".github", "workflows", "clean-text.yml"), encoding="utf-8").read()
    i = wf.find("title prefix (advisory")
    step = wf[i:] if i >= 0 else ""
    check("the workflow has the advisory title step, after the text check", i > wf.find("tools/clean_text.py --from-env") > 0, i)
    check("the step runs the tool on PR_TITLE from the environment and never fails the job",
          "python3 tools/title_check.py --from-env --github" in step and "continue-on-error: true" in step, step)
    check("the step runs on a pull request only, and after a failed text check", "github.event_name == 'pull_request'" in step and "!cancelled()" in step, step)
    check("no event value is written into the shell text of the step", "${{" not in step.split("run:")[1], step)

    if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: pr_title, {len(ran)} checks"); sys.exit(0)


_parts.main(__file__, "pr_readers", [("pr_link", part_pr_link, []), ("pr_state", part_pr_state, []), ("pr_title", part_pr_title, [])])
