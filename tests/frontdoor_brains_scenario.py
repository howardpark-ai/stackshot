"""tests/frontdoor_brains_scenario.py: a front door that serves several brains, offline and hermetic.

Two stand-in brains (each with its own token and page store) and the real front door over them run in this process on 127.0.0.1 ephemeral ports; the test
plays the reverse proxy and the client. Nothing leaves the machine.

    tests/run-suite frontdoor_brains        -> exit 0 / 1

Checked: the config (two brains, each its own board; the same board twice is refused); the list for a member of one brain, of both and of neither (a brain
tool takes an optional `board`, every other part of its schema is the brain's own); routing (a call without `board` reaches the only brain, one on both brains
is told to name one, `board` picks the brain, a board the caller is not on is refused with the existing text, and nothing is written for a refused call);
that a page written through one board is found through that board and not through the other; that `board` is not passed on to the brain and each brain is
called with its own token and never the caller's; a brain tool with a `board` property of its own is not offered when several brains are configured; a
brain that is down; and the one-brain door, whose brain tools take the optional `board` as well (its own board's name is accepted and not passed on, any
other is refused; a brain tool with a `board` property of its own stays listed and takes it as the brain's argument).
"""
import asyncio, json, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
import _frontdoor_brains as fb
from stackshot.core import frontdoor_config as fc, frontdoor_identity as ident
from stackshot.frontdoor import provider as fdprov

tmp = _scratch.mkdtemp(prefix="frontdoor-brains-")
fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

MEMBERS = {"ann": ["brain-a"], "bea": ["brain-a", "brain-b"], "cy": ["brain-b"], "dee": []}
A, B = fb.Brain("a"), fb.Brain("b")
doors = []


async def main():
    A.start(); B.start()
    two = fb.Door(tmp, {"brain-a": (A, "alpha"), "brain-b": (B, "beta")}, MEMBERS, "two"); doors.append(two)
    check("config: two brains, each with a board of its own, are served and the config has no note", two.notes == [] and [b.label for b in two.settings.brains()] == ["alpha", "beta"], two.notes)
    one = fb.Door(tmp, {"brain-a": (A, "")}, MEMBERS, "one"); doors.append(one)
    check("config: one brain with no `board` is labelled by its name and has no note", one.notes == [] and [b.label for b in one.settings.brains()] == ["brain-a"], one.notes)
    _, notes = fc.parse({"frontdoor": {"identity_header": "X-U", "members_file": "m", "backends": [
        {"name": "x", "kind": "brain", "url": "http://127.0.0.1:1/mcp", "token_file": "t", "board": "same"},
        {"name": "y", "kind": "brain", "url": "http://127.0.0.1:1/mcp", "token_file": "t", "board": "same"}]}})
    check("config: a second brain of the same board is left out and the note says why", any("already serves" in n and "'y'" in n for n in notes), notes)

    # ---- the wall between two boards' brains, both ways: a member of one board's brain, then an agent signed in by its board's key
    A.pages["only-alpha"], B.pages["only-beta"] = "secret-alpha", "secret-beta"
    for who, mine, other, brain, slug in (("ann", "alpha", "beta", B, "only-beta"), ("cy", "beta", "alpha", A, "only-alpha")):
        before = (len(brain.calls), dict(brain.pages))
        async with two.client(who) as c:
            for tool, args in (("get_page", {"slug": slug}), ("search", {"query": "secret"}), ("put_page", {"slug": slug, "content": "x"})):
                e = await fb.refusal(c, tool, {**args, "board": other})
                check(f"wall: {who} ({mine}) is refused {tool} on {other}'s brain", e == fdprov.not_your_board(other, [mine]), e)
        check(f"wall: nothing {who} was refused reached {other}'s brain", (len(brain.calls), brain.pages) == before, (brain.calls[before[0]:], brain.pages))

    alpha, beta = fb.Board("alpha"), fb.Board("beta")
    alpha.start(); beta.start()
    walled = fb.Door(tmp, {"brain-a": (A, "alpha"), "brain-b": (B, "beta")}, MEMBERS, "walled", boards={"alpha": alpha, "beta": beta}); doors.append(walled)
    try:
        for mine, other in (("alpha", "beta"), ("beta", "alpha")):
            who = ident.agent(mine, f"{mine}-builder", "1700000000123")
            before = (len(A.seen), len(B.seen), dict(A.pages), dict(B.pages))
            async with walled.client(who) as c:
                listed = sorted(t.name for t in await c.list_tools())
                check(f"wall: an agent of {mine} is offered its board's tools and no brain tool", listed == ["brief"], listed)
                for board in (other, mine, None):
                    for tool, args in (("get_page", {"slug": f"only-{other}"}), ("put_page", {"slug": f"only-{other}", "content": "x"})):
                        e = await fb.refusal(c, tool, {**args, **({"board": board} if board else {})})
                        check(f"wall: an agent of {mine} is refused {tool} with board={board}", e == fdprov.not_offered(tool), e)
            check(f"wall: no request of the {mine} agent reached a brain", (len(A.seen), len(B.seen), A.pages, B.pages) == before, (before, len(A.seen), len(B.seen)))
    finally:
        alpha.stop(); beta.stop()
    del A.pages["only-alpha"], B.pages["only-beta"]

    # ---- the list
    async with fb.Client(fb.StreamableHttpTransport(A.url, headers={"authorization": "Bearer " + A.token}), mode="legacy") as c:
        direct = {t.name: t for t in await c.list_tools()}
    def listing(door, user):
        async def go():
            async with door.client(user) as c: return {t.name: t for t in await c.list_tools()}
        return go()
    for who in ("ann", "bea", "cy"):
        tl = await listing(two, who)
        check(f"list: {who} sees the brain's tools, and not `tag` (it has a `board` of its own)", set(tl) == {"get_page", "put_page", "search"}, sorted(tl))
        check(f"list: {who}: every tool has an optional string `board`, and the brain's own properties are as it gave them",
              all((tl[n].inputSchema["properties"].get("board") or {}).get("type") == "string" and "board" not in (tl[n].inputSchema.get("required") or [])
                  and {k: v for k, v in tl[n].inputSchema["properties"].items() if k != "board"} == direct[n].inputSchema["properties"]
                  and tl[n].inputSchema.get("required") == direct[n].inputSchema.get("required") and tl[n].description == direct[n].description for n in tl),
              {n: tl[n].inputSchema for n in tl})
    async with two.client("dee") as c:
        e = await fb.refusal(c, "search", {"query": "x"})
        try: await c.list_tools(); le = None
        except Exception as ex: le = str(ex)
    check("list: dee, on neither brain, is told she is not a member", le == fdprov.not_a_member("dee"), le)

    # ---- routing
    async with two.client("ann") as c:
        check("routing: ann (one brain, no `board`) writes to her brain", await fb.call(c, "put_page", {"slug": "ann-1", "content": "pear"}) == "wrote ann-1" and "ann-1" in A.pages and "ann-1" not in B.pages, (A.pages, B.pages))
        check("routing: ann names her board and reaches it", await fb.call(c, "get_page", {"slug": "ann-1", "board": "alpha"}) == "pear")
        for board in ("beta", "nope"):
            e = await fb.refusal(c, "put_page", {"slug": "ann-2", "content": "x", "board": board})
            check(f"refusal: ann naming `{board}` gets the not-your-board text, and nothing is written", e == fdprov.not_your_board(board, ["alpha"]) and "ann-2" not in A.pages | B.pages, e)
    async with two.client("cy") as c:
        check("routing: cy (the other brain only, no `board`) reaches beta", await fb.call(c, "put_page", {"slug": "cy-1", "content": "plum"}) == "wrote cy-1" and "cy-1" in B.pages and "cy-1" not in A.pages)
        e = await fb.refusal(c, "get_page", {"slug": "ann-1", "board": "alpha"})
        check("refusal: cy naming alpha is refused with the not-your-board text and reads nothing", e == fdprov.not_your_board("alpha", ["beta"]), e)
    async with two.client("bea") as c:
        before = (dict(A.pages), dict(B.pages))
        e = await fb.refusal(c, "put_page", {"slug": "bea-0", "content": "fig"})
        check("refusal: bea (both brains) with no `board` is told to name one, and nothing is written", e == fdprov.board_required(["alpha", "beta"]) and (A.pages, B.pages) == before, e)
        await fb.call(c, "put_page", {"slug": "bea-1", "content": "kiwi-only-in-alpha", "board": "alpha"})
        check("routing: a page written with board=alpha is in alpha's store and not beta's", "bea-1" in A.pages and "bea-1" not in B.pages, (A.pages, B.pages))
        check("routing: it is found by a search with board=alpha", "bea-1" in json.loads(await fb.call(c, "search", {"query": "kiwi", "board": "alpha"})))
        check("routing: and not by the same search with board=beta", json.loads(await fb.call(c, "search", {"query": "kiwi", "board": "beta"})) == [])
        await fb.call(c, "put_page", {"slug": "bea-2", "content": "lime-only-in-beta", "board": "beta"})
        check("routing: board=beta writes beta's store only", "bea-2" in B.pages and "bea-2" not in A.pages)
        e = await fb.refusal(c, "search", {"query": "x", "board": ""})
        check("refusal: an empty `board` is the same as none", e == fdprov.board_required(["alpha", "beta"]), e)
        e = await fb.refusal(c, "search", {"query": "x", "board": 5})
        check("refusal: a `board` that is not text is refused with the not-your-board text", e == fdprov.not_your_board("5", ["alpha", "beta"]), e)
    async with two.client("dee") as c:
        before = (dict(A.pages), dict(B.pages))
        for board in (None, "alpha", "beta"):
            e = await fb.refusal(c, "put_page", {"slug": "dee-1", "content": "x", **({"board": board} if board else {})})
            check(f"refusal: dee (on neither) calling with board={board} gets the not-a-member text and nothing is written", e is not None and fdprov.NOT_A_MEMBER in e and (A.pages, B.pages) == before, e)
    check("routing: `board` never reached a brain, and each brain saw only the calls meant for it",
          all("board" not in a for _, a in A.calls + B.calls) and [a["slug"] for n, a in A.calls if n == "put_page"] == ["ann-1", "bea-1"]
          and [a["slug"] for n, a in B.calls if n == "put_page"] == ["cy-1", "bea-2"], (A.calls, B.calls))
    check("credentials: each brain was called with its own token only, never a caller's", set(A.seen) == {"Bearer " + A.token} and set(B.seen) == {"Bearer " + B.token}, (set(A.seen), set(B.seen)))

    # ---- the one-brain door: `board` is there too, because a caller passes it on every call
    for who in ("ann", "bea"):
        tl = await listing(one, who)
        check(f"one brain: {who} sees every tool of the brain, `tag` too", set(tl) == set(direct), sorted(tl))
        check(f"one brain: {who}: every other tool has an optional string `board`, and the brain's own properties are as it gave them",
              all((tl[n].inputSchema["properties"].get("board") or {}).get("type") == "string" and "board" not in (tl[n].inputSchema.get("required") or [])
                  and {k: v for k, v in tl[n].inputSchema["properties"].items() if k != "board"} == direct[n].inputSchema["properties"]
                  and tl[n].inputSchema.get("required") == direct[n].inputSchema.get("required") and tl[n].description == direct[n].description for n in tl if n != "tag"),
              {n: tl[n].inputSchema for n in tl})
        check(f"one brain: {who}: `tag`, which has a `board` of its own, is listed as the brain gives it", "tag" in tl and tl["tag"].inputSchema == direct["tag"].inputSchema)
    async with one.client("ann") as c:
        check("one brain: a call without `board` reaches the brain", await fb.call(c, "put_page", {"slug": "one-1", "content": "x"}) == "wrote one-1" and "one-1" in A.pages)
        e = await fb.refusal(c, "put_page", {"slug": "one-2", "content": "fig", "board": "brain-a"})
        check("one brain: a write that names the brain's board is accepted", e is None and A.pages.get("one-2") == "fig", e)
        check("one brain: and the brain receives no `board`", A.calls[-1] == ("put_page", {"slug": "one-2", "content": "fig"}), A.calls[-1])
        n_calls = len(A.calls)
        e = await fb.refusal(c, "get_page", {"slug": "one-2", "board": "beta"})
        check("one brain: a read that names another board is refused with the not-your-board text", e == fdprov.not_your_board("beta", ["brain-a"]), e)
        e = await fb.refusal(c, "put_page", {"slug": "one-3", "content": "x", "board": "beta"})
        check("one brain: so is a write, and nothing reaches the brain", e == fdprov.not_your_board("beta", ["brain-a"]) and len(A.calls) == n_calls, (e, A.calls[n_calls:]))
        check("one brain: an empty `board` is the same as none", await fb.call(c, "get_page", {"slug": "one-2", "board": ""}) == "fig")
        check("one brain: a tool with a `board` of its own takes it as the brain's own argument", await fb.call(c, "tag", {"slug": "s", "board": "whatever"}) == "tagged s for whatever")
    async with one.client("cy") as c:
        e = await fb.refusal(c, "search", {"query": "x"})
        check("one brain: a member of a brain the door does not have is told the brain is not offered", e is not None, e)
    async with one.client("dee") as c:
        e = await fb.refusal(c, "search", {"query": "x"})
        check("one brain: a non-member gets the not-a-member text", e is not None and fdprov.NOT_A_MEMBER in e, e)

    # ---- a brain that is down
    B.stop()
    async with two.client("bea") as c:
        names = [t.name for t in await c.list_tools()]
        check("down: bea still lists the tools while one brain is down", set(names) == {"get_page", "put_page", "search"}, names)
        check("down: a call to the brain that is up goes through", await fb.call(c, "get_page", {"slug": "bea-1", "board": "alpha"}) == "kiwi-only-in-alpha")
        e = await fb.refusal(c, "get_page", {"slug": "bea-2", "board": "beta"})
        check("down: a call to the brain that is down says that brain did not answer, and the other is unaffected", e is not None and "brain 'brain-b' did not answer" in e, e)
    async with two.client("cy") as c:
        try: await c.list_tools(); le = None
        except Exception as ex: le = str(ex)
        check("down: cy, on the one brain that is down, gets the none-answered text", le == fdprov.none_answered(["brain-b"]), le)


try:
    asyncio.run(main())
except Exception as e:      # noqa: BLE001
    import traceback; traceback.print_exc(); fails.append(f"the scenario raised {type(e).__name__}: {e}")
finally:
    for d in doors: d.stop()
    A.stop(); B.stop()
check("cleanup: every stand-in thread ended", not [s for s in [A.server, B.server, *[d.server for d in doors]] if s.th.is_alive()])
print(("ok" if not fails else "FAILED") + f": front door several brains scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
