"""Scenario test for a pull request that ties itself to its item (service/pr_link.py, model/pr_ref.py, called from the green pull request pass): a pull request of the repository itself whose body or
head branch holds the item's public-safe name (`bx-` and eight characters, shown by `get`, never a board id) is anchored to the item by the server, so the item follows its merge with no builder write.
GitHub is a fake client; the scratch folder is the suite's own (tests/_scratch.py: removed and locked while it runs).

  1  the name: made from a key of the server's, stable, shown by get, read from a body or a branch
  2  the link: body, branch, a fork, an unknown name, a closed item, twice, and the merge tie that follows

    tests/run-suite pr_link       -> exit 0 / 1"""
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
from stackshot.anchors import anchors as _anc
from stackshot.web.tools import get as _get
from stackshot.service import merge_progress as _mp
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
