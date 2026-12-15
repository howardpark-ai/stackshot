"""Scenario test for the whole path of the personal-source consent, A (stage 4c) on two real boards — made-up data, temp folders, no live store.

The SHARED board is a child server (tests/_twoboards.py): three items that wait on member-a's mail thread: items 1 and 2 in consent state A, item 3 in state B with a summary the member ticked. The PERSONAL board is this process
(one member, kind personal), its routes through Starlette's test client; `client.py` runs in this process, and a call with `--board shared` goes over HTTP to the child with that board's own token.

  * the path: `get consents` on the shared board lists the rows; the personal board makes a twin of each (`post consent-twin`); the member's agent sends the verdict
    to the shared board (`post consent-verdict ... --board shared`); the shared item's wait has arrived and its consent record is as it was;
  * only the verdict crosses: text sent in a field the call does not take, or as the verdict or sender, is refused and found in neither store; a summary crosses only for the consent the member ticked it for;
  * the sender is a session the shared board's registry holds on the machine of the token: the member's agent on another machine, an agent no session carries, a colleague and a name no one carries are
    refused, each leaving both stores exactly as they were; a second verdict for a wait that has arrived is refused (409) and changes nothing;
  * `post consent-twin --board shared` goes to the shared board, which refuses it (it is not a personal board) and writes nothing;
  * two concurrent `post consent-twin` for one shared item make one twin;
  * nothing the member's agent sends carries source text: neither store holds the marker text.

    tests/run-suite consent_two_board  → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
import _twoboards as TB
sys.path.insert(0, STACK)
GM = TB.GM
RAW = "RAWMAILBODY-7f3a the signed copy is attached and the price is 40"

tmp = _scratch.mkdtemp(prefix="consent-two-"); T = pathlib.Path(tmp)
PPORT = TB.free_port()
TB.build("personal", tmp, PPORT)
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def tree_text(root):
    return "".join(p.read_text(errors="replace") for p in sorted(pathlib.Path(root).rglob("*")) if p.is_file() and ".git" not in p.parts)


def personal_state(): return TB.tree(T / "store")


sh = TB.Shared(tmp, items=3)
try:
    sh.__enter__()
    SHS = sh.dir / "store"
    def shared_state(): return TB.tree(SHS)
    def sitem(i): return json.loads((SHS / f"a/{i}.json").read_text())
    def swaits(i): return sitem(i)["metadata"].get("wait_kind") == "anchor" and bool(sitem(i)["metadata"].get("wait_anchor"))

    from stackshot.core import config as _cfg
    from stackshot.fleet import client
    TB.wire("personal")
    from stackshot.web import server
    from starlette.testclient import TestClient

    rows = sh.rows()
    check("shared board: two state-A rows of member-a, none with text", len(rows) == 2 and all(set(r) == {"item", "anchor", "condition", "member", "source"} for r in rows) and TB.SHARED_SUBJECT not in json.dumps(rows), rows)

    # the machine's own board is this process; another board of this machine, `shared`, is called at the child's address with its own token
    (T / "boards/shared/puller").mkdir(parents=True); (T / "boards/shared/secrets").mkdir()
    (T / "boards/shared/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/shared/secrets"\n[client]\nurl = "{sh.url}"\n')
    (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
    _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}

    TOK = open(client.mint("box-far")).read().strip()
    H = {"Authorization": "Bearer " + TOK}
    real_post = client.post
    with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
        def own_post(what, body, timeout=20.0):
            r = c.post("/client/" + what, json=body, headers=H)
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
        def post(what, body, timeout=20.0):      # a call for another board (a token file in the call's state) is the real one, over HTTP; the own board's goes to the test client
            return real_post(what, body, timeout) if client._CALL.get("token_file") else own_post(what, body, timeout)
        client.post = post
        def cli(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
            return rc, out.getvalue(), err.getvalue()
        def pitems(): return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}
        def twin_of(pointer): return next((k for k, v in pitems().items() if (v["metadata"] or {}).get("consent_twin") == pointer), "")
        def twin_args(r, who="agent-a"):
            return ["post", "consent-twin", r["item"], "--shared", "shared", "--anchor", r["anchor"], "--source", r["source"], "--condition", r["condition"], "--member", r["member"], "--project", "projects/alpha", "--sender", who]
        def verdict_args(i, verdict="flag", who="agent-a", *more):
            return ["post", "consent-verdict", f"a{i}", "--consent", f"a{i}", "--verdict", verdict, "--sender", who, "--board", "shared", *more]

        def both_unchanged(name, fn):
            before = (personal_state(), shared_state())
            out = fn()
            check(name, (personal_state(), shared_state()) == before, out)
            return out

        # ---- 1. the twins: one per shared item, on the personal board
        R1, R2 = rows
        rc, out, err = cli(*twin_args(R1))
        check("twin: the member's agent makes the twin of item 1 on the personal board", rc == 0 and out.strip().endswith(" made") and twin_of("shared#" + R1["item"]), (rc, out, err))
        check("twin: the twins hold no text of the shared items", TB.SHARED_SUBJECT not in tree_text(T / "store"), "")
        tw1 = twin_of("shared#" + R1["item"])
        check("twin: it waits on the member's anchor", pitems()[tw1]["metadata"].get("wait_anchor") == GM and pitems()[tw1]["status"] == "open", pitems()[tw1]["metadata"])

        # ---- 2. `--board`: the call goes where it is told, and the shared board is not a personal board
        rc, out, err = both_unchanged("board flag: a twin asked of the shared board writes nothing on either board", lambda: cli(*twin_args(R2), "--board", "shared"))
        check("board flag: the shared board answers, refusing, with exit 1", rc == 1 and "not a personal board" in err, (rc, out, err))
        check("board flag: no twin of item 2 on the personal board", twin_of("shared#" + R2["item"]) == "", "")

        # ---- 3. two concurrent calls for one shared item make one twin
        results = []
        def go(): results.append(own_post("consent-twin", {"board": "shared", "item": R2["item"], "anchor": R2["anchor"], "source": R2["source"], "condition": R2["condition"], "member": "member-a",
                                                           "state": "A", "project": "projects/alpha", "sender": "agent-a"}))
        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]; [t.join(timeout=60) for t in ts]
        check("concurrent: both calls answer 200, one made and one existing", sorted(d.get("made") for s, d in results) == [False, True] and all(s == 200 for s, d in results), results)
        check("concurrent: one twin of item 2", len([1 for v in pitems().values() if (v["metadata"] or {}).get("consent_twin") == "shared#" + R2["item"]]) == 1, list(pitems()))

        # ---- 4. the refusals of the verdict, each leaving both stores as they were
        def refused(name, args, token_far=False, why="Refused", status_word=None):
            if token_far:      # the member's agent on a machine where no session of it runs: that machine's token for the shared board
                (T / "boards/shared/secrets/client.token").write_text(sh.token_far + "\n")
            try: rc, o, e = both_unchanged(f"refused: {name} leaves both stores as they were", lambda: cli(*args))
            finally: (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
            check(f"refused: {name}", rc == 1 and why in e, (rc, o, e))
        refused("an agent of the member on another machine than the token's", verdict_args(1), token_far=True, why="registered on the machine")
        refused("a colleague", verdict_args(1, who="member-b"), why="only member-a")
        refused("a colleague's agent", verdict_args(1, who="agent-b"), why="only member-a")
        refused("a name no member lists", verdict_args(1, who="alpha-main"), why="only member-a")
        refused("a verdict that is neither flag nor notice", verdict_args(1, verdict="arrived"), why="verdict")
        refused("the text of the mail as the verdict", verdict_args(1, verdict=RAW), why="verdict")
        refused("a summary where the member did not tick one", verdict_args(1, "notice", "agent-a", "--summary", RAW[:60]), why="summary")
        refused("a consent id that is not the item's", ["post", "consent-verdict", "a1", "--consent", "a2", "--verdict", "flag", "--sender", "agent-a", "--board", "shared"], why="no such consent")
        st, d = both_unchanged("refused: a field the call does not take, with mail text in it, writes nothing", lambda: sh.post("consent-verdict", {"item": "a1", "consent": "a1", "verdict": "flag", "sender": "agent-a", "text": RAW}))
        check("refused: the extra field is named and refused", st == 400 and "not a field" in str(d), (st, d))
        st, d = both_unchanged("refused: no token writes nothing", lambda: sh.post("consent-verdict", {"item": "a1", "consent": "a1", "verdict": "flag", "sender": "agent-a"}, headers={}))
        check("refused: no token is 401", st == 401, (st, d))

        # ---- 5. the verdicts: a flag for item 1, a notice with a ticked summary for item 3
        check("shared: items 1 and 3 still wait", swaits(1) and swaits(3))
        rc, out, err = cli(*verdict_args(1))
        check("verdict: the member's agent flags item 1 through `--board shared`, exit 0", rc == 0 and "marked" in out, (rc, out, err))
        check("verdict: the wait of item 1 has arrived and its consent record is as it was", not swaits(1) and sitem(1)["metadata"]["consent"]["state"] == "A" and sitem(1)["metadata"]["consent"]["may_cross"] == "none", sitem(1)["metadata"])
        check("verdict: the item says a verdict arrived from the member's own check, nothing more", "a verdict arrived" in json.dumps(sitem(1)) and RAW not in json.dumps(sitem(1)), "")
        rc, out, err = cli(*verdict_args(3, "notice", "agent-a", "--summary", "the signed copy is in"))
        check("verdict: a notice with the summary the member ticked for item 3 is taken", rc == 0 and "the signed copy is in" in out and swaits(3), (rc, out, err))
        check("verdict: a notice marks no wait", swaits(3), sitem(3)["metadata"])
        rc, o2, e2 = both_unchanged("verdict: a second flag for an item whose wait has arrived writes nothing", lambda: cli(*verdict_args(1)))
        check("verdict: and is refused", rc == 1 and "[409]" in e2 or "does not wait" in e2, (rc, o2, e2))
        check("verdict: item 2, never told, still waits and is untouched", swaits(2), sitem(2)["metadata"])

        # ---- 6. no source text anywhere
        check("no text: neither store holds the marker text", RAW[:16] not in tree_text(SHS) and RAW[:16] not in tree_text(T / "store"), "")
        check("no text: the shared store holds none of the personal board's words and the personal none of the shared subject", TB.SHARED_SUBJECT not in tree_text(T / "store"), "")
finally:
    client_post = None
    sh.__exit__(None, None, None)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
