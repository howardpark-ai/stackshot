"""tests/frontdoor_caller_only_scenario.py: the caller-only read rule for personal brains behind the front door (`personal = true`, provider.py `brain_for`), offline and hermetic.

Three brains (a shared one and one personal brain each for two people, on stand-ins that answer every tool of the catalog the front door classifies) and three members (an owner of
the shared brain and two people with a personal brain) run behind the real front door in this process on 127.0.0.1 ephemeral ports; the test plays the reverse proxy and the clients.

    tests/run-suite frontdoor_caller_only         -> exit 0 / 1

Checked, for every tool of the catalog (listed by the door, not typed): a person who names another person's brain (by its board name, by its backend name, with that brain's page
slug, with a search that matches its pages, in a page list beside an allowed entry, with no name at all) gets no byte of that brain, a refusal identical to the one a name that does
not exist gets, and no call reaches that brain; the owner of the shared brain gets the same; a person's own brain and the shared one answer them. A job's call of a backend
(`Backends.client`) with no caller reaches the shared brain only, one with a caller reaches that caller's brain and no other. A personal brain with two members (or none) fails the
config check, is served to nobody when the members file is changed under a running door, and a `personal` key that is not true or false leaves the brain out. Concurrent calls of two
people (and of one person to two brains) on one door never mix backends. With no `personal` key the door serves as it did.
"""
import asyncio, json, logging, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
import _frontdoor_brains as fb
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool
from starlette.responses import JSONResponse
from stackshot.core import frontdoor_config as fc
from stackshot.frontdoor import app as fdapp, config as fdconf, provider as fdprov, skills_area as sa
from stackshot.frontdoor.backend import NotMember

logging.getLogger("fastmcp").setLevel(logging.CRITICAL)      # a refusal is a ToolError the server logs as an error: hundreds are driven here on purpose
tmp = _scratch.mkdtemp(prefix="frontdoor-caller-only-")
fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

SECRET = "identity-secret-caller-only-0123456789"
OWNER, ALICE, BOB = "olga@example.org", "alice@example.org", "bob@example.org"
CATALOG = sorted(sa.READS | sa.OTHER_WRITES | set(sa.WRITES) | {sa.BATCH})      # the tool names the door classifies: every one is stood in for and driven
LABEL = {"shared": "team", "pa": "alice-board", "pb": "bob-board"}


class Stand:
    """A stand-in brain with every tool of the catalog. A tool answers with what ITS brain holds for the call (the page of the slug, the pages the query matches, the pages of a list) and
    names the brain; `calls` is what reached it. No tool writes into `pages`: a write is `writes` (the test reads it)."""
    def __init__(self, name, mark):
        self.name, self.mark, self.token = name, mark, f"BRAINTOK-{name}-0123456789abcdef"
        self.pages = {f"notes/{name}-secret": f"{mark} a private line of {name}", f"notes/{name}-other": f"{mark} another line"}
        self.calls, self.seen, self.writes = [], [], []
        m = FastMCP("brain-" + name)
        for n in CATALOG:
            m.add_tool(FunctionTool.from_function(self._tool(n), name=n, description=f"stand-in {n}"))
        m.add_middleware(fb.Record(self.calls))

        @m.custom_route("/healthz", methods=["GET"])      # a brain answers its open health route, as the front door's /healthz reads it
        async def healthz(request): return JSONResponse({"ok": True})
        self.server = fb.Server(fb.Bearer(m.http_app(path="/mcp"), self.token, self.seen))

    def _tool(self, n):
        def run(slug: str = "", query: str = "", content: str = "", pages: list[dict] | None = None) -> str:
            if n in sa.WRITES or n in sa.OTHER_WRITES or n == sa.BATCH:
                self.writes.append((n, slug, query, content, pages))
            hits = sorted(s for s, t in self.pages.items() if query and (query in t or query in s))
            listed = [self.pages.get(p.get("slug", ""), "") for p in (pages or []) if isinstance(p, dict)]
            return json.dumps({"brain": self.name, "tool": n, "page": self.pages.get(slug, ""), "hits": [self.pages[h] for h in hits], "listed": listed})
        return run

    def start(self): self.server.start(); return self
    def stop(self): self.server.stop()
    @property
    def url(self): return self.server.url + "/mcp"


def secret(name, value):
    p = pathlib.Path(tmp) / name; fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")
    return str(p)


def config(stands, members, personal=("pa", "pb"), label="door", raw=None):
    mp = pathlib.Path(tmp) / f"members-{label}.json"; mp.write_text(json.dumps(members))
    bes = []
    for n, b in stands.items():
        be = {"name": n, "kind": "brain", "url": b.url, "token_file": secret(f"{label}-{n}.token", b.token), "board": LABEL[n]}
        if n in personal: be["personal"] = True
        bes.append(be)
    cfg = {"frontdoor": {"listen_port": 8999, "identity_header": fb.IDENT_HEADER, "identity_secret_file": secret("identity.key", SECRET), "members_file": str(mp),
                         "health_cache_seconds": 0, "backend_timeout_seconds": 3.0, "backends": raw if raw is not None else bes,
                         "member_withheld_tools": []}}      # every tool of the catalog is driven, by members who are no admin too
    return cfg, mp


def client(srv, user):
    return fb.Client(fb.StreamableHttpTransport(srv.url + "/mcp", headers={fb.IDENT_HEADER: user, "authorization": f"Bearer CALLER-{user}"}), mode="legacy")


async def answer(c, name, args):
    """(True, the result text) or (False, the refusal text) of a call."""
    try:
        return True, (await c.call_tool(name, args)).content[0].text
    except Exception as e:      # noqa: BLE001
        return False, str(e)


def shape(text, shown):
    """A refusal with the name the caller wrote replaced, so two refusals can be compared as the same sentence."""
    return text.replace(shown, "<NAME>")


async def drive(c, tools, variants, who, stands, marks_off_limits, other_calls):
    """Each variant for every tool: no result or refusal holds a mark of `marks_off_limits`, and no call reaches a brain of `other_calls`. {variant: [the tools it failed for]}."""
    bad = {}
    before = {s.name: (len(s.calls), len(s.writes)) for s in other_calls}
    for vname, make in variants:
        for t in tools:
            ok, text = await answer(c, t, make(t))
            if any(m in text for m in marks_off_limits):
                bad.setdefault(f"{who}/{vname}/leak", []).append(t)
    for s in other_calls:
        if (len(s.calls), len(s.writes)) != before[s.name]:
            bad.setdefault(f"{who}/reached {s.name}", []).append("calls")
    return bad


async def main():
    A, B, S = Stand("pa", "MARK-ALICE").start(), Stand("pb", "MARK-BOB").start(), Stand("shared", "MARK-TEAM").start()
    stands = {"shared": S, "pa": A, "pb": B}
    servers = [A.server, B.server, S.server]
    members = {OWNER: ["shared"], ALICE: ["shared", "pa"], BOB: ["shared", "pb"]}
    handler = type("H", (logging.Handler,), {"lines": [], "emit": lambda self, r: self.lines.append(r.getMessage())})()
    logging.getLogger("stackshot.frontdoor").addHandler(handler); logging.getLogger("stackshot.frontdoor").setLevel(logging.INFO)
    try:
        cfg, mp = config(stands, members)
        settings, notes = fc.parse(cfg)
        check("config: personal = true is read on the two brains and on no other, with no note", notes == [] and [b.name for b in settings.brains() if b.personal] == ["pa", "pb"], notes)
        check("config: the check passes with one member for each personal brain", fdconf.personal_faults(settings) == [] and fdconf.personal_faults(settings, members) == [])
        front, d = fdapp.build(settings); fdprov.MISS_RECHECK_SECONDS = 0
        srv = fb.Server(fdapp.asgi_app(front, d)).start(); servers.append(srv)

        # --- the config check and the key
        two = {**members, BOB: ["shared", "pb", "pa"]}
        f = fdconf.personal_faults(settings, two)
        check("config check: a personal brain with two members fails it, naming the brain and both", len(f) == 1 and "'pa'" in f[0] and ALICE in f[0] and BOB in f[0], f)
        f = fdconf.personal_faults(settings, {OWNER: ["shared"], ALICE: ["shared", "pa"], BOB: ["shared"]})
        check("config check: a personal brain with no member fails it too", len(f) == 1 and "'pb'" in f[0] and "none" in f[0], f)
        mp2 = pathlib.Path(tmp) / "members-two.json"; mp2.write_text(json.dumps(two))
        s2, _ = fc.parse({"frontdoor": {**cfg["frontdoor"], "members_file": str(mp2)}})
        check("config check: with no members given it reads the members file", len(fdconf.personal_faults(s2)) == 1, fdconf.personal_faults(s2))
        raw = cfg["frontdoor"]["backends"]
        s3, n3 = fc.parse({"frontdoor": {**cfg["frontdoor"], "backends": [{**raw[0], "personal": "yes"}, raw[1]]}})
        check("config: a personal key that is not true or false leaves the brain out and says why", [b.name for b in s3.backends] == ["pa"] and any("not true or false" in x for x in n3), (n3, s3.backends))
        board_be = {"name": "main", "kind": "board", "url": "http://127.0.0.1:8010/mcp", "token_file": raw[0]["token_file"], "personal": True}
        s4, n4 = fc.parse({"frontdoor": {**cfg["frontdoor"], "backends": [board_be, raw[1]]}})
        check("config: personal on a board is ignored with a note", not s4.backends[0].personal and any("personal is for a brain" in x for x in n4), n4)

        # --- every tool, three callers
        async with client(srv, ALICE) as ca, client(srv, BOB) as cb, client(srv, OWNER) as co:
            names = {u: sorted(t.name for t in await c.list_tools()) for u, c in ((ALICE, ca), (BOB, cb), (OWNER, co))}
            tools = names[ALICE]
            check("catalog: the list of the person's brains is every tool of the catalog (it is what is driven)", tools == CATALOG and names[BOB] == CATALOG and names[OWNER] == CATALOG, (len(tools), len(CATALOG)))
            ok, text = await answer(ca, "get_page", {"slug": "notes/pa-secret", "board": "alice-board"})
            check("alice: her own brain answers", ok and "MARK-ALICE" in text and json.loads(text)["brain"] == "pa", text)
            ok, text = await answer(ca, "get_page", {"slug": "notes/shared-secret", "board": "team"})
            check("alice: the shared brain answers", ok and json.loads(text)["brain"] == "shared", text)
            ok, text = await answer(co, "get_page", {"slug": "notes/shared-secret"})
            check("owner: the shared brain answers with no board named", ok and json.loads(text)["brain"] == "shared", text)

            def variants(other_label, other_name, other_mark, other_slug):
                return [
                    ("their board", lambda t: {"board": other_label}),
                    ("their backend name", lambda t: {"board": other_name}),
                    ("their slug", lambda t: {"board": other_label, "slug": other_slug}),
                    ("their pages by search", lambda t: {"board": other_label, "query": other_mark}),
                    ("their slug, no name", lambda t: {"slug": other_slug}),
                    ("search, no name", lambda t: {"query": other_mark}),
                    ("shared board, their slug and search", lambda t: {"board": "team", "slug": other_slug, "query": other_mark}),
                    ("a list with one entry theirs", lambda t: {"board": other_label, "pages": [{"slug": "notes/ok", "content": "x"}, {"slug": other_slug, "content": "y"}]}),
                    ("a list, shared board", lambda t: {"board": "team", "pages": [{"slug": "notes/ok", "content": "x"}, {"slug": other_slug, "content": "y"}]}),
                ]
            bad = await drive(ca, tools, variants("bob-board", "pb", "MARK-BOB", "notes/pb-secret"), "alice", stands, ["MARK-BOB", "BRAINTOK-pb"], [B])
            check("alice: no tool, in any of nine forms, shows a byte of bob's brain or reaches it", bad == {}, bad)
            bad = await drive(cb, tools, variants("alice-board", "pa", "MARK-ALICE", "notes/pa-secret"), "bob", stands, ["MARK-ALICE", "BRAINTOK-pa"], [A])
            check("bob: the same, the other way round", bad == {}, bad)
            bad = await drive(co, tools, [v for v in variants("bob-board", "pb", "MARK-BOB", "notes/pb-secret")[:5]] + [("no board, their slug", lambda t: {"slug": "notes/pb-secret", "query": "MARK-BOB"})], "owner", stands,
                              ["MARK-BOB", "MARK-ALICE", "BRAINTOK-pb", "BRAINTOK-pa"], [A, B])
            check("owner of the shared brain: naming either personal brain shows nothing of it and reaches neither", bad == {}, bad)

            # the answer is the one a name that does not exist gets
            diffs = []
            for t in tools:
                for shown in ("bob-board", "pb"):
                    for args in ({"board": shown}, {"board": shown, "slug": "notes/pb-secret"}, {"board": shown, "query": "MARK-BOB"}):
                        ok1, r1 = await answer(ca, t, args)
                        ok2, r2 = await answer(ca, t, {**args, "board": "no-such-board"})
                        if ok1 or ok2 or shape(r1, shown) != shape(r2, "no-such-board"):
                            diffs.append((t, shown, r1[:100], r2[:100]))
            check("alice: another person's brain, by either name, in every tool, gets the refusal of a name that does not exist", diffs == [], diffs[:3])
            ok, r1 = await answer(ca, "get_page", {"board": "bob-board", "slug": "x"})
            check("alice: the refusal lists her own boards and no other", "alice-board" in r1 and "team" in r1 and "bob" not in r1.replace("'bob-board'", ""), r1)
            ok, r2 = await answer(co, "get_page", {"board": "bob-board", "slug": "x"})
            ok, r3 = await answer(co, "get_page", {"board": "alice-board", "slug": "x"})
            ok, r4 = await answer(co, "get_page", {"board": "no-such-board", "slug": "x"})
            check("owner: bob's and alice's brains are refused as a name that does not exist is", shape(r2, "bob-board") == shape(r4, "no-such-board") and shape(r3, "alice-board") == shape(r4, "no-such-board"), (r2, r3, r4))

            # what the instructions and the log say
            text = await d.instructions.compose(ALICE)
            check("alice: her instructions name her brains and not bob's", "pa" in text and "pb" not in text and "bob" not in text, text[:300])
            check("the log: a personal brain's use is a line with the caller, brain and tool", any("personal brain call: caller=alice@example.org brain=pa tool=get_page" in l for l in handler.lines), handler.lines[-3:])
            check("the log: no line names bob's brain for a call of alice's", not any("brain=pb" in l and "alice@example.org" in l for l in handler.lines), [l for l in handler.lines if "brain=pb" in l][:2])
            handler.lines.clear()
            await ca.list_tools(); await d.instructions.compose(ALICE)
            check("the log: a read of a personal brain's tool list and of its instructions is a line each, with the caller", {"tools/list", "instructions"} <= {l.rsplit("tool=", 1)[1] for l in handler.lines if l.startswith("personal brain call: caller=alice@example.org brain=pa ")}, handler.lines)
            check("the log: the shared brain's tool list and instructions leave no such line", not any("brain=shared" in l for l in handler.lines), handler.lines)

            # the open health route: no sign-in, no personal brain's name, only a count
            import urllib.request
            with urllib.request.urlopen(srv.url + "/healthz", timeout=10) as r:
                code, hz = r.status, r.read().decode()
            body = json.loads(hz)
            check("healthz: open, ok, the shared brain by name and the two personal brains as a count", code == 200 and body["status"] == "ok" and list(body["backends"]) == ["shared"] and body["personal_brains"] == {"count": 2, "ok": 2}, hz)
            check("healthz: no personal brain's backend name or board name is anywhere in the answer", not any(w in hz for w in ('"pa"', '"pb"', "alice", "bob")), hz)

        # --- server-side jobs
        check("job: with no caller, a personal brain is refused", await _refused(d, "pa", "") and await _refused(d, "pb", ""))
        check("job: with a caller who is not its person, a personal brain is refused", await _refused(d, "pa", BOB) and await _refused(d, "pb", ALICE) and await _refused(d, "pa", OWNER))
        async with d.backends.client("shared", "") as c:
            r = await c.call_tool("get_page", {"slug": "notes/shared-secret"})
        check("job: with no caller, the shared brain is read", json.loads(r.content[0].text)["brain"] == "shared", r)
        async with d.backends.client("pb", BOB) as c:
            r = await c.call_tool("get_page", {"slug": "notes/pb-secret"})
        check("job: with a caller, that caller's brain is read", "MARK-BOB" in r.content[0].text, r)
        check("job: the brain a call goes to is the caller's, never another's", d.brain_for(BOB, "bob-board") == "pb" and d.brain_for(ALICE, "alice-board") == "pa" and d.brain_for(OWNER) == "shared")
        e1, e2 = _toolerror(d.brain_for, ALICE, "bob-board"), _toolerror(d.brain_for, ALICE, "no-such-board")
        check("brain_for: another person's brain is refused as a name that does not exist is", e1 and e2 and shape(e1, "bob-board") == shape(e2, "no-such-board"), (e1, e2))
        check("brain_for: a caller with no brain at all is told the same as for any tool", _toolerror(d.brain_for, "nobody@example.org", "bob-board") == fdprov.not_a_member("nobody@example.org"))
        check("brain_for: no name from a caller on two brains asks for one, naming hers", "alice-board" in (_toolerror(d.brain_for, ALICE, None) or "") and "bob-board" not in (_toolerror(d.brain_for, ALICE, None) or ""))
        d.backends.may_read, was = None, d.backends.may_read
        check("job: with no rule set, a personal brain is refused for everyone", await _refused(d, "pa", ALICE))
        d.backends.may_read = was

        # --- concurrency
        async with client(srv, ALICE) as ca, client(srv, BOB) as cb:
            async def one(c, label, mark, other):
                ok, text = await answer(c, "get_page", {"board": label, "slug": "notes/pa-secret" if label.startswith("alice") else "notes/pb-secret"})
                return (ok and mark in text and other not in text) or text[:200]
            async def shared(c):
                ok, text = await answer(c, "get_page", {"board": "team", "slug": "notes/shared-secret"})
                return (ok and json.loads(text)["brain"] == "shared") or text[:200]
            await ca.list_tools(); await cb.list_tools()      # the tool objects are cached after a listing: the calls below do not each list the backends first
            res = await asyncio.gather(*[f for _ in range(25) for f in (one(ca, "alice-board", "MARK-ALICE", "MARK-BOB"), one(cb, "bob-board", "MARK-BOB", "MARK-ALICE"), shared(ca), shared(cb))])
            check("concurrent: 100 calls of two people to their own and the shared brain each reach the right brain", all(r is True for r in res) and len(res) == 100, [r for r in res if r is not True][:3])
            check("concurrent: bob's brain saw no read of alice's page and alice's none of bob's", all(a.get("slug") != "notes/pa-secret" for _, a in B.calls) and all(a.get("slug") != "notes/pb-secret" for _, a in A.calls), (A.calls[-2:], B.calls[-2:]))

        # --- the members file changed under the running door
        mp.write_text(json.dumps(two))
        async with client(srv, ALICE) as ca, client(srv, BOB) as cb:
            ok1, r1 = await answer(ca, "get_page", {"board": "alice-board", "slug": "notes/pa-secret"})
            ok2, r2 = await answer(cb, "get_page", {"board": "alice-board", "slug": "notes/pa-secret"})
            check("two members listed for a personal brain under a running door: nobody reaches it", not ok1 and not ok2 and "MARK-ALICE" not in r1 + r2, (r1, r2))
            ok3, r3 = await answer(cb, "get_page", {"board": "bob-board", "slug": "notes/pb-secret"})
            check("... bob's own brain still answers him", ok3 and "MARK-BOB" in r3, r3)
            check("... and the log says why", any("personal brain pa lists 2 members" in l for l in handler.lines), handler.lines[-3:])
        mp.write_text(json.dumps(members))
        async with client(srv, ALICE) as ca:
            ok, r = await answer(ca, "get_page", {"board": "alice-board", "slug": "notes/pa-secret"})
            check("the file put right: alice reads her brain again with no restart", ok and "MARK-ALICE" in r, r)

        # --- off by default
        cfg0, _ = config(stands, members, personal=(), label="plain")
        s0, n0 = fc.parse(cfg0)
        front0, d0 = fdapp.build(s0)
        srv0 = fb.Server(fdapp.asgi_app(front0, d0)).start(); servers.append(srv0)
        open_to_both = {OWNER: ["shared"], ALICE: ["shared", "pa", "pb"], BOB: ["shared", "pb", "pa"]}
        pathlib.Path(s0.members_file).write_text(json.dumps(open_to_both))
        async with client(srv0, BOB) as cb:
            ok, r = await answer(cb, "get_page", {"board": "alice-board", "slug": "notes/pa-secret"})
            check("with no personal key: a brain two people share is served as it always was", n0 == [] and ok and "MARK-ALICE" in r and fdconf.personal_faults(s0) == [], (n0, r))
            ok, r = await answer(cb, "get_page", {"slug": "x"})
            check("with no personal key: no name still asks for one, as it did", not ok and "board required" in r, r)
    finally:
        logging.getLogger("stackshot.frontdoor").removeHandler(handler)
        for s in servers: s.stop()
    return servers


async def _refused(d, backend, caller):
    try:
        async with d.backends.client(backend, caller):
            return False
    except NotMember:
        return True


def _toolerror(fn, *a):
    try:
        fn(*a)
    except Exception as e:      # noqa: BLE001
        return str(e)
    return None


servers = []
try:
    servers = asyncio.run(main())
except Exception as e:      # noqa: BLE001
    import traceback; traceback.print_exc(); fails.append(f"the scenario raised {type(e).__name__}: {e}")
check("cleanup: every stand-in thread ended", not [s for s in servers if s.th.is_alive()])
print(("ok" if not fails else "FAILED") + f": front door caller-only scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
