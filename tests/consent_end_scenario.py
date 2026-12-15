"""Scenario test for the end of a personal-source consent (stage 5): the member stops it, or the shared item closes, and the twin on the personal board goes — made-up data, temp folders, no live store.

Two boards as in tests/consent_two_board_scenario.py (tests/_twoboards.py): the SHARED board is a child server with four items that wait on member-a's mail thread (items 1, 2 and 4 in consent state A, item 3 in
state B with a ticked summary); the PERSONAL board is this process (one member, kind personal), its routes through Starlette's test client. `client.py` runs here; a call with `--board shared` goes over HTTP.

  * stop (shared board): the member's agent on the calling machine stops a given consent (`post consent-stop`): the record is stopped with nothing that may cross, one timeline line says so, the item stays open,
    a later verdict is refused and `get consents` no longer lists it; a consent that is not given, a colleague, a wrong machine, another item's consent id and a field outside the three each leave the shared store as it was;
  * end (personal board, `post consent-twin-end`): twins of the shared board whose item is absent from the list `get consents` gave are ended; a twin of another board and a twin whose item is listed are not;
    log-only until `[consent] end_twins_from` (unset, or a day to come): the call says what it would end and changes nothing, the answer says `live` false;
  * the anchor: the first twin put it on the project and the second found it there; the anchor stays while one twin waits on it and goes with the last; an anchor the member had before the twin is never taken off;
  * refusals leave BOTH stores as they were: the shared board refuses `consent-twin-end` (it is not personal), a colleague, a wrong machine, a body field outside the three, `[consent] enforce_from` unset;
  * a shared item that closed (its file now completed, as the shared board's own close writes it) ends its twin the same way.

    tests/run-suite consent_end  → exit 0 / 1"""
import contextlib, datetime as dt, io, json, logging, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
import _twoboards as TB
sys.path.insert(0, STACK)
GM = TB.GM

tmp = _scratch.mkdtemp(prefix="consent-end-"); T = pathlib.Path(tmp)
TB.build("personal", tmp, TB.free_port())
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def state(root):      # what a refusal must not change: the items, the anchors and the counter (the state dir's logs are not the store)
    return TB.tree(root / "store"), (root / "store/anchors.json").read_text() if (root / "store/anchors.json").exists() else ""


sh = TB.Shared(tmp, items=4)
try:
    sh.__enter__()
    SHD = sh.dir
    sitem = lambda i: json.loads((SHD / f"store/a/{i}.json").read_text())

    from stackshot.core import config as _cfg
    from stackshot.fleet import client
    TB.wire("personal")
    from stackshot.web import server
    from starlette.testclient import TestClient

    (T / "boards/shared/puller").mkdir(parents=True); (T / "boards/shared/secrets").mkdir()
    (T / "boards/shared/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/shared/secrets"\n[client]\nurl = "{sh.url}"\n')
    (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
    _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}

    H = {"Authorization": "Bearer " + open(client.mint("box-a")).read().strip()}
    HFAR = {"Authorization": "Bearer " + open(client.mint("box-far")).read().strip()}
    real_post = client.post
    with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
        def own_post(what, body, far=False):
            r = c.post("/client/" + what, json=body, headers=HFAR if far else H)
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
        client.post = lambda what, body, timeout=20.0: real_post(what, body, timeout) if client._CALL.get("token_file") else own_post(what, body)
        def cli(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
            return rc, out.getvalue(), err.getvalue()
        def pitems(): return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}
        def twin_of(pointer): return next((k for k, v in pitems().items() if (v["metadata"] or {}).get("consent_twin") == pointer and v["status"] == "open"), "")
        def p_anchors(): return [e["url"] for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])]
        def twin_args(r): return ["post", "consent-twin", r["item"], "--shared", "shared", "--anchor", r["anchor"], "--source", r["source"], "--condition", r["condition"], "--member", r["member"], "--project", "projects/alpha", "--sender", "agent-a"]
        def stop_args(i, who="agent-a", cid=None): return ["post", "consent-stop", f"a{i}", "--consent", cid or f"a{i}", "--sender", who, "--board", "shared"]
        def end_args(active, who="agent-a", *more, board="shared"): return ["post", "consent-twin-end", "--shared", board, "--active", active, "--sender", who, *more]
        def active_now(): return ",".join(r["item"] for r in sh.rows()) or "-"
        def both_unchanged(name, fn):
            before = (state(T), state(SHD))
            out = fn()
            check(name, (state(T), state(SHD)) == before, out)
            return out

        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}      # the personal board's own view; the shared child has its own
        rows = sh.rows()
        R1, R2, R4 = rows
        check("shared board: three state-A rows (items 1, 2 and 4; 3 is state B)", [r["item"] for r in rows] == ["a1", "a2", "a4"], rows)

        # ---- 1. two twins on one anchor: the first adds it, the second finds it there
        rc, o, e = cli(*twin_args(R1)); tw1 = twin_of("shared#a1")
        check("twin of item 1 is made and its anchor added by the twin", rc == 0 and tw1 and pitems()[tw1]["metadata"].get("consent_twin_anchor") == "added" and GM in p_anchors(), (rc, o, e, p_anchors()))
        rc, o, e = cli(*twin_args(R2)); tw2 = twin_of("shared#a2")
        check("twin of item 2 finds the anchor there and carries the mark on (the last twin takes it off)", rc == 0 and tw2 and pitems()[tw2]["metadata"].get("consent_twin_anchor") == "added", (rc, o, e, pitems().get(tw2)))
        rc, o, e = cli("post", "consent-twin", "a1", "--shared", "other", "--anchor", R1["anchor"], "--source", R1["source"], "--condition", R1["condition"], "--member", "member-a", "--project", "projects/alpha", "--sender", "agent-a")
        tw_other = twin_of("other#a1")
        check("a twin of ANOTHER shared board exists (its pointer names that board)", rc == 0 and tw_other, (rc, o, e))

        # ---- 2. refusals of stop, each leaving both stores as they were
        def refused(name, args, why, far=False):
            rc, o, e = both_unchanged(f"refused: {name}: both stores unchanged", lambda: cli(*args))
            check(f"refused: {name}", rc == 1 and why in e, (rc, o, e))
        refused("a colleague stops it", stop_args(1, who="member-b"), "only member-a")
        refused("a consent id that is not the item's", stop_args(1, cid="a2"), "no such consent")
        refused("an item that is not open", stop_args(99), "not an open item")
        refused("a name no member lists", stop_args(1, who="alpha-main"), "only member-a")
        (T / "boards/shared/secrets/client.token").write_text(sh.token_far + "\n")
        try: refused("the member's agent from another machine than the token's", stop_args(1), "registered on the machine")
        finally: (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
        st, d = both_unchanged("refused: a field the call does not take writes nothing", lambda: sh.post("consent-stop", {"item": "a1", "consent": "a1", "sender": "agent-a", "text": "RAWMAILBODY"}))
        check("refused: the extra field is named", st == 400 and "not a field" in str(d), (st, d))
        st, d = both_unchanged("refused: no token writes nothing", lambda: sh.post("consent-stop", {"item": "a1", "consent": "a1", "sender": "agent-a"}, headers={}))
        check("refused: no token is 401", st == 401, (st, d))

        # ---- 3. stop: item 1 on the shared board
        rc, o, e = cli(*stop_args(1))
        m1 = sitem(1)["metadata"]
        check("stop: exit 0 and the line says stopped", rc == 0 and "stopped" in o, (rc, o, e))
        check("stop: the record is stopped, nothing may cross, the item is open and still waits", m1["consent"]["state"] == "stopped" and m1["consent"]["may_cross"] == "none" and sitem(1)["status"] == "open" and m1.get("wait_anchor"), m1)
        check("stop: one timeline line says the member stopped it", "stopped the consent" in json.dumps(sitem(1)), "")
        check("stop: `get consents` no longer lists item 1", [r["item"] for r in sh.rows()] == ["a2", "a4"], sh.rows())
        refused("a verdict for a stopped consent", ["post", "consent-verdict", "a1", "--consent", "a1", "--verdict", "flag", "--sender", "agent-a", "--board", "shared"], "stopped")
        refused("a second stop of a stopped consent", stop_args(1), "not given")
        check("stop: item 2's consent is untouched", sitem(2)["metadata"]["consent"]["state"] == "A", sitem(2)["metadata"])

        # ---- 4. end, log-only: end_twins_from unset, and a day to come
        for label, val in (("unset", None), ("a day to come", (dt.date.today() + dt.timedelta(days=30)).isoformat())):
            _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", **({"end_twins_from": val} if val else {})}
            before = (state(T), state(SHD))
            rc, o, e = cli(*end_args(active_now()))
            check(f"log-only ({label}): the answer lists the twin it would end", rc == 0 and "would end (log-only)" in o and o.count("would end") == 1, (rc, o, e))
            check(f"log-only ({label}): both stores are as they were, the twin is open", (state(T), state(SHD)) == before and twin_of("shared#a1") == tw1, (o, e))
            check(f"log-only ({label}): a stderr line says it would end", "would end" in e, e)

        # ---- 5. end, live: today
        today = dt.datetime.now(_cfg.tz()).date().isoformat()
        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", "end_twins_from": today}
        refused("a colleague ends twins", end_args(active_now(), who="member-b"), "member")
        refused("a sender no session carries", end_args(active_now(), who="ghost"), "member")
        st, d = both_unchanged("refused: a field outside the three writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a", "text": "x"}))
        check("refused: the extra field is named (400)", st == 400 and "not a field" in str(d), (st, d))
        st, d = both_unchanged("refused: a wrong machine writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}, far=True))
        check("refused: wrong machine is 400", st == 400 and "registered on the machine" in str(d), (st, d))
        st, d = both_unchanged("refused: the shared board is not a personal board", lambda: sh.post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}))
        check("refused: shared board says so", st == 400 and "not a personal board" in str(d), (st, d))
        _cfg.CFG["consent"] = {"end_twins_from": today}
        st, d = both_unchanged("refused: enforce_from unset writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}))
        check("refused: unset enforce_from is 400", st == 400 and "enforce_from" in str(d), (st, d))
        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", "end_twins_from": today}

        rc, o, e = cli(*end_args(active_now()))
        pi = pitems()
        check("end: twin 1 is ended (completed), twin 2 and the other board's twin stay open", rc == 0 and pi[tw1]["status"] == "completed" and pi[tw2]["status"] == "open" and pi[tw_other]["status"] == "open", (rc, o, e))
        check("end: the anchor stays while twin 2 waits on it", GM in p_anchors(), p_anchors())
        rc, o, e = cli(*end_args(active_now()))
        check("end: a repeat ends nothing", rc == 0 and "no twin to end" in o, (rc, o, e))

        # ---- 6. the shared item closes: its file is completed as a close writes it
        s2 = sitem(2); s2["status"] = "completed"; (SHD / "store/a/2.json").write_text(json.dumps(s2))
        check("closed: `get consents` no longer lists item 2", [r["item"] for r in sh.rows()] == ["a4"], sh.rows())
        rc, o, e = cli(*end_args(active_now()))
        check("closed: twin 2 is ended", rc == 0 and pitems()[tw2]["status"] == "completed", (rc, o, e))
        check("closed: the anchor stays while the other board's twin waits on it, and that twin was never touched", GM in p_anchors() and pitems()[tw_other]["status"] == "open", p_anchors())
        rc, o, e = cli(*end_args("-", board="other"))
        check("closed: ended for the other board, its last twin takes the anchor off (the twins put it there)", rc == 0 and pitems()[tw_other]["status"] == "completed" and GM not in p_anchors(), (rc, o, e, p_anchors()))
        check("closed: nothing on the personal board still waits on the source", not [1 for v in pitems().values() if v["status"] == "open" and (v["metadata"] or {}).get("wait_anchor") == GM], "")

        # ---- 7. an anchor the member had before is never taken off
        from stackshot.web.tools import anchors as _wt
        _wt._anchors("projects/alpha", [GM], None, None, "member-a")
        rc, o, e = cli(*twin_args(R4)); tw4 = twin_of("shared#a4")
        check("had: the twin of item 4 finds the member's own anchor and says so", rc == 0 and tw4 and pitems()[tw4]["metadata"].get("consent_twin_anchor") == "had", (rc, o, e, pitems().get(tw4)))
        rc, o, e = cli(*stop_args(4))
        check("had: item 4 is stopped on the shared board", rc == 0 and sitem(4)["metadata"]["consent"]["state"] == "stopped", (rc, o, e))
        rc, o, e = cli(*end_args(active_now()))
        check("had: the twin ends and the member's anchor stays", rc == 0 and pitems()[tw4]["status"] == "completed" and GM in p_anchors(), (rc, o, e, p_anchors()))
        check("had: item 3 (state B, no twin) still holds its consent", sitem(3)["metadata"]["consent"]["state"] == "B", sitem(3)["metadata"])
finally:
    sh.__exit__(None, None, None)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
