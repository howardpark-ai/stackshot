"""Scenario test for the consent twin (stage 4b: service/consent_twin.py, `POST /client/consent-twin`, client.py `post consent-twin`) on two real board stores — made-up data, temp folders, no live store.

Two boards, two processes. The SHARED board runs as a child of this file (tests/_twoboards.py: a real uvicorn server on a local port, a real store holding two
items whose consent is state A for member-a). The PERSONAL board is this process (member-a's own board: one member, kind personal), its routes through Starlette's test client. The test reads the shared board's
`GET /client/consents` over HTTP, hands the row to the personal board's `POST /client/consent-twin`, and checks:

  * a first call makes one twin on the personal board: the anchor is on the project's anchors, the item waits on it, carries the mark `consent_twin = "<board>#<item>"`, and holds no text of the shared item;
  * while `[front] back` is set the twin of a project of the board's front agent is made too: the front agent keeps it, the back session moves it;
  * a repeat call answers the same twin and writes nothing; a second shared item makes a second twin (the anchor is already on the project);
  * each refusal (a field outside the nine, a state other than A, another member, another sender, an anchor that is not the member's own, no such project, `enforce_from` unset, a shared board, no token)
    leaves the personal store exactly as it was;
  * nothing the personal board does touches the shared store;
  * `client.py post consent-twin` prints the twin, and the usage names it.

    tests/run-suite consent_twin  → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
import _twoboards as TB
sys.path.insert(0, STACK)
GM, SHARED_SUBJECT = TB.GM, TB.SHARED_SUBJECT

# ---- the parent: the personal board here, the shared board as a child
tmp = _scratch.mkdtemp(prefix="consent-twin-"); T = pathlib.Path(tmp)
PPORT = TB.free_port()
TB.build("personal", tmp, PPORT)
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


tree = TB.tree


def personal_state(): return tree(T / "store") + (T / "store/anchors.json").read_text() + (T / "store/next-id").read_text()


sh = TB.Shared(tmp)
try:
    sh.__enter__()
    import httpx
    shared_h = sh.h()
    rows = sh.rows()
    check("shared board: the child serves and lists the state-A rows of member-a", bool(rows) and len(rows) == 2, rows)
    if not rows:
        raise SystemExit(1)
    SH, PORT = sh.dir, sh.port
    shared_before = tree(SH / "store")
    ROW = rows[0]
    check("shared board: a row names the item, anchor, condition, member and source, no text", set(ROW) == {"item", "anchor", "condition", "member", "source"} and ROW["anchor"] == GM and SHARED_SUBJECT not in json.dumps(rows), ROW)
    BOARD_NAME, ITEM = ROW["item"].split("#") if "#" in ROW["item"] else ("shared-board", ROW["item"])      # the shown id has no board prefix on a one-board instance

    from stackshot.core import config as _cfg
    from stackshot.fleet import client
    TB.wire("personal")
    from stackshot.web import server
    from starlette.testclient import TestClient
    TOK = open(client.mint("box-far")).read().strip()
    H = {"Authorization": "Bearer " + TOK}
    BODY = {"board": BOARD_NAME, "item": ITEM, "anchor": ROW["anchor"], "source": ROW["source"], "condition": ROW["condition"], "member": ROW["member"], "state": "A",
            "project": "projects/alpha", "sender": "agent-a"}

    def items():
        return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}

    with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
        def post(body, headers=H):
            r = c.post("/client/consent-twin", json=body, headers=headers)
            try: return r.status_code, r.json()
            except Exception: return r.status_code, r.text

        check("personal board: it holds no item to begin with", items() == {}, items())

        # ---- the refusals first: each leaves the store as it was
        before = personal_state()
        def refused(name, body, status=400, headers=H, word="Refused"):
            s, d = post(body, headers)
            check(f"refused: {name}", s == status and (word in str(d)) and personal_state() == before, (s, d))
        refused("a field outside the nine", {**BODY, "text": "the mail itself"})
        refused("a state other than A", {**BODY, "state": "B"})
        refused("a state that is missing", {k: v for k, v in BODY.items() if k != "state"})
        refused("another member", {**BODY, "member": "member-z"})
        refused("a sender who is not the member or an agent of the member", {**BODY, "sender": "someone-else"})
        refused("an anchor that is not the member's own account", {**BODY, "anchor": "https://github.com/o/r/pull/1"})
        refused("a project with no page", {**BODY, "project": "projects/nothere"})
        refused("a source that is not one plain line", {**BODY, "source": "two\nlines"})
        refused("a condition over its cap", {**BODY, "condition": "x" * 200})
        refused("no token", BODY, status=401, headers={}, word="")
        _cfg.CFG["consent"] = {}
        refused("enforce_from unset", BODY)
        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "shared"}
        refused("a board that is not personal", BODY)
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "personal"}
        check("refused: nothing was written by any of them", items() == {} and personal_state() == before)

        # ---- the first call: two writes, one twin
        s, d = post(BODY)
        check("twin: a first call makes one", s == 200 and d.get("made") is True and d.get("pointer") == f"{BOARD_NAME}#{ITEM}" and d.get("twin"), (s, d))
        its = items()
        check("twin: it is the one item of the personal store", len(its) == 1, list(its))
        tw = next(iter(its.values())) if its else {"metadata": {}}
        m = tw["metadata"]
        check("twin: marked with the pointer, waits on the member's anchor, in the project", m.get("consent_twin") == f"{BOARD_NAME}#{ITEM}" and m.get("wait_kind") == "anchor" and m.get("wait_anchor") == GM
              and m.get("project") == "projects/alpha" and tw.get("status") == "open", m)
        check("twin: the anchor is on the project's anchors (the first write)", GM in (T / "store/anchors.json").read_text() or GM in json.dumps([p.read_text() for p in (T / "state/anchors").glob("*")]), (T / "store/anchors.json").read_text()[:300])
        check("twin: the subject and the line come from the string table and hold no text of the shared item",
              ROW["source"] in tw["subject"] and ROW["condition"] in tw["subject"] and f"{BOARD_NAME}#{ITEM}" in tw["description"] and SHARED_SUBJECT not in json.dumps(tw), (tw["subject"], tw["description"]))
        check("twin: no consent record on it (it is the personal board's own item, not a consent)", "consent" not in m, m)
        check("twin: the answer shows the id the board shows", re.fullmatch(r"[a-z]\d+", d.get("twin", "")) is not None, d)
        after_one = personal_state()

        # ---- a repeat answers it and writes nothing
        s2, d2 = post(BODY)
        check("repeat: the same twin, made false, nothing written", s2 == 200 and d2.get("made") is False and d2.get("twin") == d.get("twin") and personal_state() == after_one and len(items()) == 1, (s2, d2))

        # ---- the second shared item: a second twin, the anchor already listed
        s3, d3 = post({**BODY, "item": rows[1]["item"].split("#")[-1]})
        check("second item: a second twin, the first stays", s3 == 200 and d3.get("made") is True and d3.get("twin") != d.get("twin") and len(items()) == 2, (s3, d3))
        check("second item: the anchor is listed once", (T / "store/anchors.json").read_text().count(GM) == 1, (T / "store/anchors.json").read_text()[:400])

        # ---- the twin closed: the same shared item gets a new one (the mark is looked for on open items)
        f = next(p for p in (T / "store").glob("*/*.json") if json.loads(p.read_text())["metadata"].get("consent_twin") == d["pointer"])
        j = json.loads(f.read_text()); j["status"] = "completed"; f.write_text(json.dumps(j))
        s4, d4 = post(BODY)
        check("closed: a call after the twin closed makes a new one", s4 == 200 and d4.get("made") is True and d4.get("twin") not in (d.get("twin"), d3.get("twin")), (s4, d4))

        # ---- the project's front agent is the board's one front agent and stands behind its back session (`[front] back`): the twin is made all the same, kept by the front agent and moved by the back session
        def close_twins():
            for p in (T / "store").glob("*/*.json"):
                j = json.loads(p.read_text())
                if j["metadata"].get("consent_twin") == d["pointer"]: j["status"] = "completed"; p.write_text(json.dumps(j))
        def mover_of(answer):
            m_ = next(j["metadata"] for g, j in items().items() if g == re.sub(r"[^0-9]", "", answer.get("twin", "")))
            return sr._session_label(m_["mover"]), sr._session_label(m_["owner"])
        from stackshot.fleet import sessions_registry as sr
        front_was = _cfg.CFG.get("front")
        try:
            for back, mover in (("alpha-build", "alpha-build"), ("", "alpha-main")):
                close_twins(); _cfg.CFG["front"] = {"agent": "alpha-main", **({"back": back} if back else {})}
                s5, d5 = post(BODY)
                check(f"[front] back {back or 'not set'}: the twin is made, kept by the front agent and moved by {mover}", s5 == 200 and d5.get("made") is True and mover_of(d5) == (mover, "alpha-main"), (s5, d5))
        finally:
            if front_was is None: _cfg.CFG.pop("front", None)
            else: _cfg.CFG["front"] = front_was

        # ---- the shared board never changed
        check("shared board: untouched by every call", tree(SH / "store") == shared_before)
        check("shared board: still lists its two rows after the twins", len(httpx.get(f"http://127.0.0.1:{PORT}/client/consents", params={"member": "member-a"}, headers=shared_h, timeout=5).json()["consents"]) == 2)

        # ---- the client script
        import contextlib, io
        def fake_post(what, body, timeout=20.0):
            r = c.post("/client/" + what, json=body, headers=H)
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
        client.post = fake_post
        def cli(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
            return rc, out.getvalue(), err.getvalue()
        args = ["post", "consent-twin", "7", "--shared", BOARD_NAME, "--anchor", GM, "--source", "the mail thread", "--condition", "a reply", "--member", "member-a", "--project", "projects/alpha", "--sender", "agent-a"]
        rc, out, err = cli(*args)
        check("client: prints the twin made, exit 0", rc == 0 and out.strip().endswith(" made"), (rc, out, err))
        rc, out, err = cli(*args)
        check("client: a repeat prints the twin exists, exit 0", rc == 0 and out.strip().endswith(" exists"), (rc, out, err))
        rc, out, err = cli(*args[:-1], "someone-else")
        check("client: a refusal prints its reason on stderr, exit 1", rc == 1 and "Refused" in err, (rc, out, err))
        rc, out, err = cli("post", "consent-twin")
        check("client: no item prints the usage, exit 1", rc == 1 and "consent-twin" in err and "--shared" in err, (rc, out, err))
        check("client: the usage names it", "post consent-twin" in client._usage(), "")
finally:
    sh.__exit__(None, None, None)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
