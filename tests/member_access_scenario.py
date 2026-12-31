"""Scenario: a machine token that names a member works only while that member has the board, a member invited again gets none of the earlier access back, and a member's ruling on a notice
names an agent of the board. One throwaway board with `[invites]` and the board's own sign-in, over real HTTP; members are removed and invited with the `invite` tool; the check of a Google token
is a table (no call reaches Google).

    tests/run-suite member_access        -> exit 0 / 1"""
import asyncio, json, os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
from invites_access_scenario import ADMIN, HAND, MEMBER, NEW, build, changed, held, text_of
from members_only_scenario import Board
import _env

LATE, ELSEWHERE = "late@example.com", "elsewhere@example.com"
ITEM_PATH = "/client/items/a1"
# one request of every route of the client API: (method, the path as registered, the path asked, the body)
ROUTES = (("GET", "/client/{what}", "/client/whoami", None), ("GET", "/client/{what}", "/client/brief", None), ("GET", "/client/{what}", "/client/projects", None),
          ("POST", "/client/{what}", "/client/poll", {"sessions": [], "wait": 0}), ("POST", "/client/{what}", "/client/project", {}),
          ("POST", "/client/for-you/seen", "/client/for-you/seen", {}), ("GET", "/client/items/{key}", ITEM_PATH, None),
          ("GET", "/client/canvases/{n}", "/client/canvases/1", None), ("GET", "/client/items/{key}/files/{id}/{name}", ITEM_PATH + "/files/x/y", None),
          ("GET", "/client/colors/combos", "/client/colors/combos", None), ("POST", "/client/colors/combos", "/client/colors/combos", {}),
          ("POST", "/client/colors/combos/delete", "/client/colors/combos/delete", {}),
          ("POST", "/client/vm-github-tokens", "/client/vm-github-tokens", {}), ("POST", "/client/vm-release-autonomy", "/client/vm-release-autonomy", {}),
          ("POST", "/client/release-state", "/client/release-state", {}), ("POST", "/client/vm-release-state", "/client/vm-release-state", {}),
          ("POST", "/client/review-verdict", "/client/review-verdict", {}), ("POST", "/client/review-verdicts", "/client/review-verdicts", {}),
          ("POST", "/client/jobs", "/client/jobs", {}), ("POST", "/client/job-result", "/client/job-result", {}))
JOB_ADDRESS = "192.0.2.10"      # where the board's job VM calls from


def main():
    import httpx
    from frontdoor_board_scenario import Fixture, serve, stop
    T, members, _paths, put = build("direct")
    conf = T / "stackshot.toml"      # the web pages need a sign-in: without this they are open to anyone, and a session would show nothing
    toml, n = re.subn(r"(?m)^\[auth\]\n", "[auth]\nui_open = false\n", re.sub(r"(?m)^ui_open = .*\n", "", conf.read_text(encoding="utf-8"))); assert n == 1
    conf.write_text(toml, encoding="utf-8")
    pages = json.loads((T / "store/projects.json").read_text(encoding="utf-8"))      # two projects, each with an agent a notice can be passed to
    alpha = pages["pages"]["projects/alpha"]
    pages["pages"]["projects/beta"] = {**alpha, "title": "Beta", "name": "Beta", "session": "finch"}
    (T / "store/projects.json").write_text(json.dumps(pages), encoding="utf-8")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n", encoding="utf-8")
    record = {f"prj_{i:08x}": {"page": f"projects/{key}", "status": "active", "agents": {name: {"front": True, "role": "front", "mandate_line": "talks to the member"}}}
              for i, (key, name) in enumerate((("alpha", "sparrow"), ("beta", "finch")), 1)}
    (T / "store/project-record.json").write_text(json.dumps({"projects": record}), encoding="utf-8")
    F = Fixture(); check = F.check
    import logging; logging.disable(logging.WARNING)
    from fastmcp.exceptions import ToolError
    from stackshot.core import invites, members as roster
    from stackshot.fleet import client
    from stackshot.router import routing
    from stackshot.web import server
    from stackshot.web.auth import signin
    from stackshot.web.tools import route as route_tool
    _env.no_publish()
    S = invites.settings()
    assert S.on, invites.notes()
    real_http = signin._ui_http
    google = [""]
    signin._ui_http = lambda *a, **k: (200, {"access_token": google[0]})
    put_client_back = _env.client_id(lambda: "board-client")
    from stackshot.core import config as _cfg
    # on, for a machine no token below belongs to (off, the route is 404 to everyone): a good token is 403, a bad one 401, and GitHub is never asked
    _cfg.CFG["vm_github"] = {"machine": "box-vm", "token_machines": ["box-vm"], "app_dir": str(T / "no-app")}
    _cfg.CFG["vm_jobs"] = {"machine": "job-box", "addresses": [JOB_ADDRESS]}      # the job routes take this machine's token alone, from this address
    app = server.mcp.http_app()
    srv, th, sock, port = serve(app)
    base = f"http://127.0.0.1:{port}"
    B = Board(F, base + "/mcp", server.mcp.instructions[:80])
    bearer = lambda t: {"authorization": "Bearer " + t}
    web = httpx.Client(base_url=base, timeout=60)

    def call(who, tool, args):
        async def run():
            async with B.client(bearer(who), "legacy") as c:
                return await text_of(c, tool, args)
        try:
            return asyncio.run(run())
        except Exception as e:      # noqa: BLE001  (a caller who is not let in is refused at connect)
            return e

    def invite(address, remove=False):
        r = call("token-alice", "invite", {"address": address, **({"remove": True} if remove else {})})
        check(f"the admin's invite of {address} (remove={remove}) is taken", isinstance(r, str) and r.startswith("Removed" if remove else ("Registered", address)), r)
        return r

    def mint(machine, member=""):
        with open(client.mint(machine, member=member), encoding="utf-8") as f:
            return f.read().strip()

    def statuses(token):
        return {f"{method} {path}": web.request(method, path, headers=bearer(token), **({} if body is None else {"json": body})).status_code
                for method, _registered, path, body in ROUTES}

    def opens(label, token):
        got = statuses(token)
        check(f"{label}: every client route takes the token", all(s != 401 and s < 500 for s in got.values()), got)

    def shut(label, token):
        got = statuses(token)
        check(f"{label}: every client route refuses the token", all(s == 401 for s in got.values()), {k: s for k, s in got.items() if s != 401})

    def job_statuses(token):
        """The job routes as asked from the job VM's own address, so that only the token's machine decides."""
        h = {**bearer(token), "x-forwarded-for": JOB_ADDRESS}
        return {path: web.post(path, headers=h, json=body).status_code
                for path, body in (("/client/jobs", {"wait": 0}), ("/client/job-result", {"id": "0" * 32, "ok": False, "error": "failed"}))}

    def web_sign_in(token):
        google[0] = token
        flow = signin._ui_sign(json.dumps({"state": "s1", "verifier": "v" * 50, "next": "/", "exp": signin._ui_now() + 600}))
        web.cookies.clear()
        r = web.get("/ui/callback?code=abc&state=s1", cookies={"stackshot_ui_flow": flow})
        web.cookies.clear()
        return next((v.split(";")[0].split("=", 1)[1].strip('"') for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("stackshot_ui=")), "")

    def web_status(session):
        web.cookies.clear()
        r = web.get("/", cookies={"stackshot_ui": session}, headers={"Sec-Fetch-Mode": "navigate"})
        web.cookies.clear()
        return r.status_code

    def token_record(machine):
        return json.loads((T / "secrets/clients.json").read_text(encoding="utf-8")).get(machine)

    def log_lines():
        return [json.loads(line) for p in sorted((T / "state/access").glob("*.jsonl")) for line in p.read_text(encoding="utf-8").splitlines()]

    def names():
        return [p.name for p in roster.members()]

    def reads_item(who):
        return call(who, "get", {"item_id": "a1"})

    try:
        registered = {r.path for r in app.routes if str(getattr(r, "path", "")).startswith("/client/")}
        check("the requests below cover every route of the client API", registered == {r for _m, r, _p, _b in ROUTES}, registered)

        # ---------------------------------------------------------------- a member of the board, with a role
        invite(NEW)
        check("the invited member reads an item through the connector", isinstance(reads_item("token-new"), str))
        old_session = web_sign_in("token-new")
        check("the invited member has a web session", bool(old_session) and web_status(old_session) == 200 and web_status("") != 200, (web_status(old_session), web_status("")))
        entries = json.loads(members.read_text(encoding="utf-8"))
        first = {**entries.pop(NEW), "admin": True}      # a role is given in the registry: the mark, and the first place (who runs a board that reads its members from a front door)
        put({NEW: first, **entries})
        check("... and now runs the board", [p.name for p in roster.admins()] == [NEW] and roster.is_admin_email(NEW), [p.name for p in roster.admins()])

        theirs = mint("box-new", NEW)
        bobs, alices, free = mint("box-bob", "bob"), mint("box-alice", "alice"), mint("box-free")
        opens("a token naming the member", theirs)
        opens("a token naming a member written by hand", bobs)
        opens("a token naming no member", free)
        shut("a token naming a member the board never had", mint("box-ghost", "ghost"))
        for label, token in (("a member", theirs), ("a member written by hand", bobs), ("an admin", alices), ("no member", free)):
            got = job_statuses(token)
            check(f"a token naming {label}: only the job VM takes and answers jobs", set(got.values()) == {403}, got)
        got = job_statuses(mint("job-box"))
        check("... and the job VM's own token gets past that refusal", got == {"/client/jobs": 200, "/client/job-result": 410}, got)

        # ---------------------------------------------------------------- removed
        before = held(T)
        invite(NEW, remove=True)
        check("removal keeps the items and the pages", not changed(T, before), changed(T, before))
        shut("the token of a removed member", theirs)
        lines = [x for x in log_lines() if x["event"] == "client_token_revoked"]
        check("removal revokes their token and leaves a line that names the member and the machine", token_record("box-new") is None and any(x["account"] == NEW and x["detail"] == {"machine": "box-new"} for x in lines), lines)
        between = mint("box-between", NEW)      # a token that names them while they do not have the board
        shut("a token made for a removed member", between)
        lines = [x for x in log_lines() if x["event"] == "client_token_refused"]
        check("a refused token leaves a line that names the member and the machine", any(x["account"] == NEW and x["actor"] == "machine:box-between" for x in lines), lines)
        check("... and never a token", not any(t in json.dumps(log_lines()) for t in (theirs, between)))
        check("the web session of a removed member has ended", web_status(old_session) == 302, web_status(old_session))
        check("the connector sign-in of a removed member is refused", isinstance(reads_item("token-new"), Exception))
        opens("after another member's removal, a member's token", bobs)
        opens("after another member's removal, an admin's token", alices)
        opens("after another member's removal, a token naming no member", free)

        # ---------------------------------------------------------------- invited again
        before = held(T)
        invite(NEW)
        check("a new invite keeps the items and the pages", not changed(T, before), changed(T, before))
        check("the name comes back", NEW in names(), names())
        shut("a new invite: the earlier token", theirs)
        shut("a new invite: a token made in between", between)
        check("a new invite: no earlier token is left in the token record", token_record("box-new") is None and token_record("box-between") is None, sorted(json.loads((T / "secrets/clients.json").read_text(encoding="utf-8"))))
        check("a new invite: the earlier web session stays ended", web_status(old_session) == 302, web_status(old_session))
        # that an earlier connector sign-in stays refused after a new invite is for invite_again_scenario.py: the stand-in token check here passes over the one a real grant meets
        check("a new invite: the member does not run the board", [p.name for p in roster.admins()] == ["alice"] and not roster.is_admin_email(NEW), [p.name for p in roster.admins()])
        check("a new invite: the member has no admin mark", not any(admin for _n, emails, admin in roster.sign_in_list() if NEW in emails), roster.sign_in_list())
        check("other members' tokens are kept", all(token_record(m) for m in ("box-bob", "box-alice", "box-free")), sorted(json.loads((T / "secrets/clients.json").read_text(encoding="utf-8"))))
        newer = mint("box-new", NEW)
        opens("a token made after the new invite", newer)
        r = invite(NEW)
        check("an invite of a member who is registered changes nothing", "already registered" in r, r)
        opens("... and keeps their token", newer)

        # ---------------------------------------------------------------- a member who never signed in; one who stays on another board; a token older than the registration
        invite(LATE)
        lates = mint("box-late", LATE)
        opens("a token naming an invited member who has not signed in", lates)
        invite(LATE, remove=True)
        shut("its token after removal", lates)
        invite(LATE)
        shut("its token after a new invite", lates)
        invite(ELSEWHERE)
        invites.join(ELSEWHERE, ("barn",), str(members), "alice")
        other = mint("box-elsewhere", ELSEWHERE.upper())
        opens("a token naming the member in other letters", other)
        invite(ELSEWHERE, remove=True)
        shut("the token of a member who is still on another board only", other)
        invite(ELSEWHERE)
        shut("... and after a new invite", other)
        early = mint("box-early", "early@example.com")
        invite("early@example.com")
        shut("a token that named the address before it was invited", early)

        # ---------------------------------------------------------------- the registry cannot be read
        kept = members.read_bytes()
        members.write_text("not json", encoding="utf-8")
        try:
            shut("registry unreadable: a member's token", bobs)
            opens("registry unreadable: a token naming no member", free)
        finally:
            members.write_bytes(kept)
        opens("registry read again: the member's token", bobs)

        # ---------------------------------------------------------------- a ruling on a notice
        put(HAND)

        def bob_registers(name):
            r = web.post("/client/register", headers=bearer(bobs), json={"uuid": "00000000-0000-4000-8000-000000000201", "name": name})
            check(f"bob's machine registers his session as {name}", r.status_code == 200, r.text[:300])

        bob_registers("bob-desk")

        def notice(to="bob-desk", anchor=""):
            return routing.record("projects/alpha", kind="anchor", to=to, label="a notice", text="something arrived", anchor=anchor)

        ruled = lambda nid: (routing.find(nid)[1].get("ruling"), routing.find(nid)[1].get("ruled_to"))
        NO_PASS = "a member passes no notice"
        for ruling, to in (("passed", "sparrow"), ("passed", "finch"), ("passed", "bob-desk"), ("passed", ""), ("archived", "sparrow"), ("dropped", "no-such-agent")):
            nid = notice()
            e = call("token-bob", "route", {"notice": nid, "ruling": ruling, **({"to": to} if to else {})})
            check(f"a member's ruling ({ruling}, to {to or 'nobody'}) is refused", isinstance(e, ToolError) and NO_PASS in str(e), e)
            check(f"... and the notice has no ruling ({ruling}, {to or 'nobody'})", ruled(nid) == (None, None), ruled(nid))
        nid = notice()
        r = call("token-bob", "route", {"notice": nid, "ruling": "dropped"})
        check("a member drops a notice with no target", isinstance(r, str) and ruled(nid)[0] == "dropped", r)
        nid = notice()
        r = call("token-alice", "route", {"notice": nid, "ruling": "passed", "to": "no-such-agent"})
        check("an admin's ruling takes any target, as before", isinstance(r, str) and ruled(nid) == ("passed", "no-such-agent"), r)
        e = call("token-bob", "route", {"notice": "zzzzzz", "ruling": "dropped"})
        check("an unknown notice is still said to be unknown", isinstance(e, ToolError) and "no notice" in str(e), e)

        # ---------------------------------------------------------------- a ruling releases what waits on the notice's anchor, so a member rules their own notices alone
        item = json.loads((T / "store/a/1.json").read_text(encoding="utf-8"))
        (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/example/repo/pull/5", "items": ["a5"]}]}), encoding="utf-8")

        def park():
            held_item = {**item, "id": "5", "status": "open", "metadata": {**item["metadata"], "project": "projects/alpha", "mover": "sparrow", "next": "sparrow: wait for the merge", "hold": True, "state_updated": 1}}
            (T / "store/a/5.json").write_text(json.dumps(held_item), encoding="utf-8")

        def parked():
            return json.loads((T / "store/a/5.json").read_text(encoding="utf-8"))["metadata"].get("hold") is True

        for to, label in (("sparrow", "delivered to another's session"), ("", "with no recipient")):
            for ruling in ("passed", "merged", "dropped"):
                park()
                nid = notice(to=to, anchor="github:example/repo#5")
                e = call("token-bob", "route", {"notice": nid, "ruling": ruling, **({"to": "finch"} if ruling == "passed" else {})})
                why = NO_PASS if ruling == "passed" else "session of yours"
                check(f"a member's ruling ({ruling}) on a notice {label} is refused", isinstance(e, ToolError) and why in str(e) and ruled(nid) == (None, None), (e, ruled(nid)))
                check(f"... and the held item stays held ({ruling}, {label})", parked())
        park()
        nid = notice(to="sparrow", anchor="github:example/repo#5")
        r = call("token-alice", "route", {"notice": nid, "ruling": "passed", "to": "bob-desk"})
        check("an admin's ruling on that notice releases the held item, as before", isinstance(r, str) and not parked(), r)
        r = call("token-bob", "route", {"notice": nid, "ruling": "dropped"})
        check("a member rules on a notice that was passed to their session", isinstance(r, str) and ruled(nid)[0] == "dropped", r)
        bob_registers("bob-desk-two")
        nid = notice()
        r = call("token-bob", "route", {"notice": nid, "ruling": "dropped"})
        check("a member rules on a notice delivered under the name their session had before", isinstance(r, str) and ruled(nid)[0] == "dropped", r)
    finally:
        web.close()
        stop(srv, th, sock)
        signin._ui_http = real_http; put_client_back()
    print(f"member_access: {len(F.ran) - len(F.fails)}/{len(F.ran)} passed")
    return 1 if F.fails else 0


if __name__ == "__main__":
    sys.exit(main())
