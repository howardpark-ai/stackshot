"""Small wrappers of the server's request handling: the redaction of access-log codes and the refusals for arguments of the wrong shape.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite server_wraps  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_redact():
    """Scenario test for the access-log redaction (server.py `_RedactCodes`) — fixture data, no network.

uvicorn's access log records the request path with its query string; the OAuth routes carry one-time sign-in values in `code`,
`state` and `txn_id`. Covers: the value of each of those three parameters is logged as `[redacted]` on any route (the callbacks,
/authorize, the consent page), the name, the path and the other parameters kept; a URL with none of them, or with one of the
names only inside another name or a value, is unchanged; a record of another shape passes untouched; the filter sits on
uvicorn.access at import and is still there after uvicorn configures its logging, so a line logged the way uvicorn logs it comes
out redacted through uvicorn's own access formatter.

    tests/run-suite server_wraps        → exit 0 / 1"""
    import io, json, logging, os, pathlib, re, sys, tempfile
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="redacttest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_FLEET_DIR", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

    from stackshot.web import server
    FMT = '%s - "%s %s HTTP/%s" %d'                          # uvicorn.protocols.http.*_impl: access_logger.info(FMT, ...)
    def rec(msg, args):
        return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, msg, args, None)
    def run(path):
        r = rec(FMT, ("127.0.0.1:5555", "GET", path, "1.1", 200))
        kept = server._RedactCodes().filter(r)
        return kept, r.getMessage()

    for path, want in (("/auth/callback?state=x&code=4/0Asecret&scope=email", "/auth/callback?state=[redacted]&code=[redacted]&scope=email"),
                       ("/ui/callback?code=abc&state=y", "/ui/callback?code=[redacted]&state=[redacted]"),
                       ("/consent?txn_id=T0pS3cret", "/consent?txn_id=[redacted]"),
                       ("/consent?a=1&txn_id=T0pS3cret&b=2", "/consent?a=1&txn_id=[redacted]&b=2"),
                       ("/authorize?response_type=code&client_id=x&state=S3cret&code_challenge=c&code_challenge_method=S256&redirect_uri=http://h/cb",
                        "/authorize?response_type=code&client_id=x&state=[redacted]&code_challenge=c&code_challenge_method=S256&redirect_uri=http://h/cb"),
                       ("/x?code=a=b&state=", "/x?code=[redacted]&state=[redacted]"),
                       ("/mcp", "/mcp"),
                       ("/client/items?key=home-sparrow-main&ids=g1,g2", "/client/items?key=home-sparrow-main&ids=g1,g2"),
                       ("/authorize?response_type=code&client_id=x", "/authorize?response_type=code&client_id=x"),
                       ("/x?statement=1&mycode=2&txn_ids=3&code_challenge=4", "/x?statement=1&mycode=2&txn_ids=3&code_challenge=4"),
                       ("/x?next=/y?code", "/x?next=/y?code")):
        kept, msg = run(path)
        check(f"{path} → {want}", kept is True and msg == f'127.0.0.1:5555 - "GET {want} HTTP/1.1" 200', msg)
    for secret in ("4/0Asecret", "T0pS3cret", "S3cret"):
        kept, msg = run(f"/x?code={secret}&state={secret}&txn_id={secret}&other=ok")
        check(f"the value {secret} is nowhere in the line, the other parameter is", secret not in msg and "other=ok" in msg, msg)
    TOK = "ab12" * 16                                       # a made-up 64-hex-shaped value, never a real token
    for path, want in ((f"/items/home-sparrow-main/files-up/{TOK}", "/items/home-sparrow-main/files-up/{token}"),
                       (f"/items/home-sparrow-main/files-up/{TOK}?name=a.png", "/items/home-sparrow-main/files-up/{token}?name=a.png"),
                       (f"/items/k/files-up/{TOK}?code=zz&name=a", "/items/k/files-up/{token}?code=[redacted]&name=a"),
                       (f"/items/k/files-up/{TOK}/", "/items/k/files-up/{token}/"),
                       ("/items/k/files-up/", "/items/k/files-up/"),
                       ("/items/k/files?name=a.png", "/items/k/files?name=a.png"),
                       ("/items/k/files-upload/abc", "/items/k/files-upload/abc")):
        kept, msg = run(path)
        check(f"{path} -> {want}", kept is True and msg == f'127.0.0.1:5555 - "GET {want} HTTP/1.1" 200' and TOK not in msg, msg)
    r = rec(FMT + " tail", ("c", "POST", f"/items/k/files-up/{TOK}", "1.1", 200)); server._RedactCodes().filter(r)
    check("a line with trailing text is masked too", TOK not in r.getMessage() and "{token}" in r.getMessage() and r.getMessage().endswith(" tail"), r.getMessage())
    r = rec("plain message with code=abc in it", None); kept = server._RedactCodes().filter(r)
    check("a record of another shape passes untouched", kept is True and r.getMessage() == "plain message with code=abc in it" and r.args is None, r.getMessage())
    r = rec("%s %s", ("a?code=1", "b")); server._RedactCodes().filter(r)
    check("a two-argument record is not taken for an access line", r.getMessage() == "a?code=1 b", r.getMessage())

    acc = logging.getLogger("uvicorn.access")
    check("the filter is installed on uvicorn.access at import", any(isinstance(f, server._RedactCodes) for f in acc.filters), acc.filters)
    import uvicorn, uvicorn.logging
    uvicorn.Config(server.mcp.http_app(), log_level="info")    # what mcp.run() does before serving: uvicorn's dictConfig
    check("…and is still there once uvicorn has configured its logging", any(isinstance(f, server._RedactCodes) for f in acc.filters), acc.filters)
    buf = io.StringIO(); h = logging.StreamHandler(buf); h.setFormatter(uvicorn.logging.AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False))
    acc.addHandler(h)
    acc.info(FMT, "127.0.0.1:5555", "GET", "/auth/callback?state=x&code=4/0Asecret&scope=email", "1.1", 302)
    out = buf.getvalue().strip()
    check("a line logged the way uvicorn logs it comes out redacted through uvicorn's access formatter", out == '127.0.0.1:5555 - "GET /auth/callback?state=[redacted]&code=[redacted]&scope=email HTTP/1.1" 302 Found', out)

    print(("ok" if not fails else "FAILED") + f": redact scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_arg_shape():
    """Scenario test for the refusals of a call whose arguments are the wrong shape (middleware _ArgShape) - fixture data, no live store, no network, no server socket.

A refusal says the shape the tool takes in plain words, not a bare type error. Covers: next sent as an empty list or a list of non-strings (refused), next sent as a list of strings (joined with newlines, the reply says so; create and update), the items of the anchors tool sent as numbers, and a keyword the tool does not
take (get with `answer`): each is refused with the shape named, nothing is written, and the right call goes through.

    tests/run-suite server_wraps        -> exit 0 / 1"""
    import asyncio, io, json, os, re, sys, pathlib, time, logging, contextlib
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="argshape-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        import re as _re
        toml, n = _re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", "secrets"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, desc=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def raw(i): return (T / f"store/a/{i}.json").read_bytes()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.core import retired_inputs as RI; from stackshot.model import states; from stackshot.waits import watchers; from stackshot.fleet import client as _client
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    BACK, OTHER = "team-back", "home-other"
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    OWN = _own_members.first_name()

    from fastmcp import Client
    async def _call(name, args):
        async with Client(server.mcp) as c:
            r = await c.session.call_tool(name, args)
            return bool(r.is_error), "".join(getattr(x, "text", "") for x in r.content)
    def call(name, **args): return asyncio.run(_call(name, args))
    def upd(i, **kw): return call("update", item_id=f"a{i}", sender="home-front", **kw)
    def refused(name, res, *want):
        err, text = res
        check(name, err and "Refused" in text and all(w in text for w in want), text)

    item(1, needs=[BACK], mover=BACK); item(2, needs=[BACK], mover=BACK)

    # ================================================================ refusals
    def shape(name, res, *want):
        err, text = res
        check(name, err and text.startswith("Refused") and all(w in text for w in want) and "validation error" not in text.lower(), text)
    shape("next as an empty list on update", upd(1, next=[]), "next is one string", "newline", "not a list")
    shape("next as a list with a non-string on update", upd(1, next=["home-front: a", 2]), "next is one string", "newline", "not a list")
    shape("next as a list with a non-string on create", call("create", sender="home-front", subject="[home] x", description=DESC, project="projects/alpha", next=[["home-front: a"]]), "next is one string", "newline")
    check("nothing was written by a refused list", mt(1)["next"] == "team-back: do the thing", mt(1))
    NOTE = "next takes one string, one step per line; the list was joined"
    err, text = call("update", item_id="a2", sender="team-back", next=["team-back: a", "team-back: b"])
    check("next as a list of strings on update goes through with the note in the reply", not err and text.count(NOTE) == 1 and text.rstrip().endswith(")"), text)
    check("the list was stored as the joined string", "team-back: a\nteam-back: b" in mt(2)["next"], mt(2)["next"])
    err, text = call("update", item_id="a2", sender="team-back", next="team-back: a\nteam-back: b")
    check("next as one string has no note", NOTE not in text, text)
    err, text = call("create", sender="home-front", subject="[home] x", description="- Goal: A thing is done\n- It lives here\n- Done when done", project="projects/alpha", next=["team-back: a"])
    check("next as a list of strings on create goes through with the note", not err and text.startswith("created") and NOTE in text, text)
    shape("anchors items as numbers", call("anchors", project="projects/alpha", add=["https://example.com/x"], items=[1, 2]), "items must be a list of strings", '"123"')
    shape("anchors items as one number", call("anchors", project="projects/alpha", add=["https://example.com/x"], items=7), "items must be a list of strings")
    shape("get with an unknown keyword", call("get", item_id="a1", answer="yes"), "get takes no 'answer'", "only: item_id")
    shape("update with an unknown keyword names the update parameters", upd(1, bogus="x"), "update takes no 'bogus'", "item_id", "next")
    shape("update: id is a near miss of item_id", call("update", id="a1", sender="team-back", next="team-back: do it"), "update takes no 'id'", "Did you mean: 'id' is 'item_id'")
    shape("update: title is subject", call("update", item_id="a1", title="x"), "update takes no 'title'", "Did you mean: 'title' is 'subject'")
    shape("create: step is next, title is subject, both offered", call("create", sender="home-front", title="[home] x", step="y", description=DESC, project="projects/alpha"), "Did you mean: 'title' is 'subject'; 'step' is 'next'")
    shape("create: title is subject", call("create", sender="home-front", title="[home] x", description=DESC, project="projects/alpha"), "create takes no 'title'", "'title' is 'subject'")
    shape("canvas: canvas_id is number", call("canvas", action="read", canvas_id=3), "canvas takes no 'canvas_id'", "'canvas_id' is 'number'")
    err, text = call("get", item_id="a1", answer="yes")
    check("a name that is no near miss gets no guess", err and "Did you mean" not in text, text[:300])
    err, text = call("get", id="a1")
    check("a near miss only where the tool takes the right name: get takes item_id, so it is offered", err and "'id' is 'item_id'" in text, text[:300])
    err, text = call("complete", step="x", item_id="a1")
    check("a near miss whose right name the tool does not take (complete has no next) is not offered", err and "Did you mean" not in text, text[:300])
    err, text = call("get", item_id="a1")
    check("the right get still goes through", not err, text[:200])
    err, text = call("anchors", project="projects/alpha")
    check("anchors with strings is not refused by the shape check", "items must be" not in text, text[:200])
    check("nothing was written by a refused call", mt(1)["next"] == "team-back: do the thing", mt(1))

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": arg shape scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "server_wraps", [("redact", part_redact, []), ("arg_shape", part_arg_shape, [])])
