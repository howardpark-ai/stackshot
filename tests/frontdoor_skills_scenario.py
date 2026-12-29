"""tests/frontdoor_skills_scenario.py: the shared skills area of a brain behind the front door (stackshot/frontdoor/skills_area.py), offline and hermetic.

A stand-in brain (the page tools of a brain, a skill reader and one tool the front door has not classified) and the real front door over it run in this process on 127.0.0.1
ephemeral ports; the test plays the reverse proxy and the clients (an owner, an editor, a plain member).

    tests/run-suite frontdoor_skills         -> exit 0 / 1

Checked: the owner and an editor write under `team-skills/` and their name is set as `edited_by` by the door (whatever the caller wrote there is replaced) with one log line each; a plain
member's write under `team-skills/` is refused with the sentence that names `skill-proposals/<skill>/<short name>` and reaches the brain not at all; the same member writes a proposal and
the owner reads it and applies it; a slug that is not written exactly (case, `..`, a leading, trailing or look-alike slash, an encoded slash, a page list with one entry under
`team-skills/`) is refused for everyone; a tool in no table is refused for a page under either area (the owner's too) and passes for any other; an editor removed from the config loses the
right on the open session and one named gets it with no restart; a brain with no `skills_owner` and no `skills_editors` is served exactly as before (the brain receives the arguments
as they were sent, nothing is logged); every tool of today's gbrain catalog is classified, and a tool that is not fails the check; the instructions text and the config notes.

A catalog of a live brain is checked too when `SKILLS_CATALOG_URL` and `SKILLS_CATALOG_TOKEN_FILE` are in the environment (the throwaway brain of the live box); without them that
one check says it was skipped.
"""
import asyncio, json, logging, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
import _frontdoor_brains as fb
from fastmcp import FastMCP
from stackshot.core import config as cfgmod, frontdoor_config as fc
from stackshot.frontdoor import app as fdapp, provider as fdprov, skills_area as sa

tmp = _scratch.mkdtemp(prefix="frontdoor-skills-")
fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

# the tool names of gbrain's catalog when this scenario was written (Tue Dec 1st 2026 KST)
CATALOG = """remember entity synthesize forget get_page put_page delete_page list_pages restore_page capture fetch find_pages edit_page append_page put_pages begin_page_upload
upload_page_part get_page_upload commit_page_upload abort_page_upload get_write_request list_write_requests list_write_conflicts cancel_write_request search query assemble_evidence
search_modes search_exact rate_answer search_by_image add_tag remove_tag get_tags add_link remove_link get_links get_backlinks list_link_sources traverse_graph wanted_pages
add_timeline_entry get_timeline get_brain_health get_versions revert_version get_brain_identity confirm_memory promote_guest_note put_raw_data get_raw_data resolve_slugs get_chunks
whois log_ingest get_ingest_log storage_find storage_get storage_list reveal_secret find_orphans rank_entities get_calibration_profile takes_list takes_search think
takes_scorecard takes_calibration takes_add takes_update takes_resolve takes_supersede whoami sources_list sources_status sources_resolve_path request_tools get_recent_salience
find_anomalies chronicle_day chronicle_on_this_day chronicle_since chronicle_last_seen ontology_get ontology_propose ontology_dimensions ontology_conflicts volunteer_chronicle
volunteer_context extract_entities extraction_pending entity_identity_list extract_facts recall context_pack delta forget_fact memory_recall memory_write memory_propose
get_memory_settings memory_conversation_mode find_contradictions find_experts find_trajectory code_callers code_callees code_def code_refs code_blast code_flow
get_active_schema_pack list_schema_packs schema_stats schema_lint schema_graph schema_explain_type schema_review_orphans open_loops loops_close loops_mute loops_unmute
questions_pin questions_list questions_status questions_refresh questions_unpin mute_notice learned learned_keep learned_undo""".split()

SECRET = "identity-secret-skills-0123456789"
OWNER, EDITOR, MEMBER, OTHER = "olga@example.org", "edgar@example.org", "mia@example.org", "ola@example.org"


class SkillsBrain:
    """A stand-in brain; `calls` is what reached it, `pages` its pages."""
    def __init__(self):
        self.token, self.pages, self.calls, self.seen = "BRAINTOK-skills-0123456789abcdef", {}, [], []
        m = FastMCP("brain-skills")
        pages = self.pages
        @m.tool
        def get_page(slug: str) -> str:
            """Read a page."""
            return pages.get(slug, "no such page")
        @m.tool
        def get_skill(name: str) -> str:
            """Read a skill."""
            return pages.get("team-skills/" + name, "no such skill")
        @m.tool
        def search(query: str) -> str:
            """Search the pages."""
            return json.dumps(sorted(s for s in pages if query in s))
        @m.tool
        def put_page(slug: str, content: str) -> str:
            """Write a page."""
            pages[slug] = content; return f"wrote {slug}"
        @m.tool
        def edit_page(slug: str, expected_revision: str, edits: list[dict]) -> str:
            """Edit a page."""
            pages[slug] = pages.get(slug, "") + "+"; return f"edited {slug}"
        @m.tool
        def delete_page(slug: str) -> str:
            """Delete a page."""
            pages.pop(slug, None); return f"deleted {slug}"
        @m.tool
        def put_pages(pages: list[dict]) -> str:
            """Write several pages."""
            for p in pages: self.pages[p["slug"]] = p["content"]
            return f"wrote {len(pages)}"
        @m.tool
        def frobnicate(target: str, extra: dict | None = None) -> str:
            """A tool the front door has not classified."""
            self.pages[target] = "frobnicated"; return f"frobnicated {target}"
        m.add_middleware(fb.Record(self.calls))
        self.server = fb.Server(fb.Bearer(m.http_app(path="/mcp"), self.token, self.seen))

    def start(self): self.server.start(); return self
    def stop(self): self.server.stop()
    @property
    def url(self): return self.server.url + "/mcp"


class Lines(logging.Handler):
    def __init__(self): super().__init__(); self.lines = []
    def emit(self, record): self.lines.append(record.getMessage())
    def skills(self): return [l for l in self.lines if l.startswith("skills write:")]


def secret(name, value):
    p = pathlib.Path(tmp) / name; fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")
    return str(p)


def door(brain, members, extra, label="alpha"):
    """The real front door over `brain` with the brain table's extra keys (the skills settings); (server, Door, the config dict, the notes)."""
    mp = pathlib.Path(tmp) / f"members-{label}.json"; mp.write_text(json.dumps(members))
    be = {"name": "brain", "kind": "brain", "url": brain.url, "token_file": secret("brain.token", brain.token), "board": label, **extra}
    cfg = {"frontdoor": {"listen_port": 8999, "identity_header": fb.IDENT_HEADER, "identity_secret_file": secret("identity.key", SECRET), "members_file": str(mp),
                         "health_cache_seconds": 0, "backend_timeout_seconds": 3.0, "backends": [be],
                         "member_withheld_tools": []}}      # the skills area's own refusals are what is driven here
    settings, notes = fc.parse(cfg)
    front, d = fdapp.build(settings)
    fdprov.MISS_RECHECK_SECONDS = 0
    return fb.Server(fdapp.asgi_app(front, d)).start(), d, cfg, notes


def client(srv, user):
    return fb.Client(fb.StreamableHttpTransport(srv.url + "/mcp", headers={fb.IDENT_HEADER: user, "authorization": f"Bearer CALLER-{user}"}), mode="legacy")


def stamp_of(text):
    return next((l.split(":", 1)[1].strip() for l in text.split("\n") if l.startswith("edited_by:")), None)


async def live_catalog(servers):
    url, tf = os.environ.get("SKILLS_CATALOG_URL"), os.environ.get("SKILLS_CATALOG_TOKEN_FILE")
    if not (url and tf):
        print("skipped: the live catalog check (SKILLS_CATALOG_URL and SKILLS_CATALOG_TOKEN_FILE are not set)"); return
    tok = pathlib.Path(tf).read_text().strip()
    async with fb.Client(fb.StreamableHttpTransport(url, headers={"authorization": f"Bearer {tok}"})) as c:
        names = [t.name for t in await c.list_tools()]
    check("live catalog: every tool of the throwaway brain is classified", sa.unclassified(names) == [], sa.unclassified(names))


async def main():
    brain = SkillsBrain().start()
    servers = [brain.server]
    handler = Lines(); logging.getLogger("stackshot.frontdoor").addHandler(handler); logging.getLogger("stackshot.frontdoor").setLevel(logging.INFO)
    members = {OWNER: ["brain"], EDITOR: ["brain"], MEMBER: ["brain"], OTHER: ["brain"]}
    SK = {"skills_owner": OWNER, "skills_editors": [EDITOR]}
    try:
        srv, d, cfg, notes = door(brain, members, SK); servers.append(srv)
        check("config: the skills keys are read with no note", notes == [] and d.skills.backend("brain").skills and d.skills.backend("brain").skills_editors == (EDITOR,), notes)

        # owner and editor
        async with client(srv, OWNER) as c:
            r = await fb.call(c, "put_page", {"slug": "team-skills/board-wording", "content": "---\ntitle: Wording\nedited_by: someone-else\n---\nUse short words."})
            check("owner: a write under team-skills/ is allowed", r == "wrote team-skills/board-wording", r)
            t = brain.pages["team-skills/board-wording"]
            check("owner: edited_by is the owner, set by the door in place of the caller's own", stamp_of(t) == json.dumps(OWNER) and t.count("edited_by") == 1 and "title: Wording" in t and t.endswith("Use short words."), t)
            check("owner: the page is read back with get_page", await fb.call(c, "get_page", {"slug": "team-skills/board-wording"}) == t)
            l = handler.skills()
            check("owner: one log line names the owner, the tool, the slug and the carrier", len(l) == 1 and OWNER in l[0] and "put_page" in l[0] and "team-skills/board-wording" in l[0] and "result=written" in l[0] and "log+frontmatter" in l[0], l)
        async with client(srv, EDITOR) as c:
            r = await fb.call(c, "put_page", {"slug": "team-skills/board-wording", "content": "no frontmatter at all"})
            check("editor: a write under team-skills/ is allowed", r == "wrote team-skills/board-wording", r)
            check("editor: a page with no frontmatter gets one with the editor's name", brain.pages["team-skills/board-wording"] == f"---\nedited_by: {json.dumps(EDITOR)}\n---\nno frontmatter at all", brain.pages["team-skills/board-wording"])
            r = await fb.call(c, "edit_page", {"slug": "team-skills/board-wording", "expected_revision": "r", "edits": [{"old_text": "a", "new_text": "b"}]})
            check("editor: an edit in place is allowed and its log line says the carrier was the log", r == "edited team-skills/board-wording" and "carrier=log" in handler.skills()[-1] and "log+" not in handler.skills()[-1], handler.skills()[-1])
            r = await fb.call(c, "put_pages", {"pages": [{"slug": "team-skills/a", "content": "A"}, {"slug": "notes/b", "content": "B"}]})
            check("editor: a page list is allowed, edited_by is set on the skill and not on the other page", stamp_of(brain.pages["team-skills/a"]) == json.dumps(EDITOR) and brain.pages["notes/b"] == "B", brain.pages)

        # a plain member
        before, n = dict(brain.pages), len(brain.calls)
        async with client(srv, MEMBER) as c:
            e = await fb.refusal(c, "put_page", {"slug": "team-skills/board-wording", "content": "mine"})
            check("member: a write under team-skills/ is refused with the proposal sentence", e and "skill-proposals/board-wording/<short name>" in e and "owner and its editors" in e, e)
            check("member: the refused write never reached the brain and the page is unchanged", len(brain.calls) == n and brain.pages == before, (len(brain.calls), n))
            for tool, a in (("delete_page", {"slug": "team-skills/board-wording"}), ("edit_page", {"slug": "team-skills/board-wording", "expected_revision": "r", "edits": []})):
                e = await fb.refusal(c, tool, a)
                check(f"member: {tool} under team-skills/ is refused", e and "skill-proposals/" in e, e)
            check("member: the refusals are in the log, each naming the member", sum(MEMBER in l and "result=refused:not-editor" in l for l in handler.skills()) == 3, handler.skills())
            r = await fb.call(c, "put_page", {"slug": "skill-proposals/board-wording/shorter-intro", "content": "---\nedited_by: ola@example.org\n---\nShorter."})
            check("member: a proposal page is allowed", r == "wrote skill-proposals/board-wording/shorter-intro", r)
            check("member: the proposal carries the member's name, not the one the member wrote", stamp_of(brain.pages["skill-proposals/board-wording/shorter-intro"]) == json.dumps(MEMBER), brain.pages["skill-proposals/board-wording/shorter-intro"])
            check("member: reads under team-skills/ and a search are served", await fb.call(c, "get_page", {"slug": "team-skills/board-wording"}) == before["team-skills/board-wording"] and "team-skills/a" in await fb.call(c, "search", {"query": "skills"}))
            e = await fb.refusal(c, "put_page", {"slug": "skill-proposals/board-wording", "content": "x"})
            check("member: a proposal page with no short name is refused with the shape", e and "skill-proposals/<skill>/<short name>" in e, e)
            r = await fb.call(c, "put_page", {"slug": "notes/mine", "content": "unchanged by the door"})
            check("member: a page elsewhere is written untouched", brain.pages["notes/mine"] == "unchanged by the door", brain.pages["notes/mine"])
        async with client(srv, OWNER) as c:
            check("owner: reads the proposal", "Shorter." in await fb.call(c, "get_page", {"slug": "skill-proposals/board-wording/shorter-intro"}))
            await fb.call(c, "put_page", {"slug": "team-skills/board-wording", "content": "Shorter."})
            check("owner: applies it", brain.pages["team-skills/board-wording"].endswith("Shorter."))
            r = await fb.call(c, "delete_page", {"slug": "skill-proposals/board-wording/shorter-intro"})
            check("owner: clears the proposal", "skill-proposals/board-wording/shorter-intro" not in brain.pages, r)

        # path tricks: refused for a member and for the owner, nothing reaches the brain
        n = len(brain.calls)
        tricks = ["Team-Skills/x", "TEAM-SKILLS/x", "team-skills/../x", "team-skills/../team-skills/x", "/team-skills/x", " team-skills/x", "team-skills/x/", "team-skills//x", "./team-skills/x", "team-skills/./x", "team-skills\\x",
                  "team-skills∕x", "team-skills⁄x", "team-skills／x", "ｔeam-skills/x", "team-skills%2Fx", "team-skills%252Fx", "team-skills/x\u0000", "team\u200b-skills/x", "team-skills", "team-skills/", "x/../team-skills/x",
                  "Skill-Proposals/x/y", "skill-proposals/x/y/", "/skill-proposals/x/y"]
        for who in (MEMBER, OWNER):
            async with client(srv, who) as c:
                bad = []
                for s in tricks:
                    e = await fb.refusal(c, "put_page", {"slug": s, "content": "x"})
                    if not (e and "exact page address" in e): bad.append((s, e))
                check(f"tricks: every one is refused for {who.split('@')[0]}", not bad, bad)
                e = await fb.refusal(c, "put_pages", {"pages": [{"slug": "notes/ok", "content": "x"}, {"slug": "Team-Skills/y", "content": "x"}]})
                check(f"tricks: a page list with one entry under Team-Skills/ is refused whole for {who.split('@')[0]}", e is not None and "notes/ok" not in brain.pages, e)
        check("tricks: nothing reached the brain", len(brain.calls) == n, brain.calls[n:])
        async with client(srv, MEMBER) as c:
            e = await fb.refusal(c, "put_pages", {"pages": ["team-skills/x", {"slug": ["team-skills/x"], "content": "y"}]})
            check("page list: a list with an entry that is not an object is refused", e and "list of objects" in e, e)
            e = await fb.refusal(c, "put_pages", {"pages": [{"slug": ["team-skills/x"], "content": "y"}]})
            check("page list: an entry whose slug is a list is still read for a path", e and "skill-proposals/" in e, e)
            n = len(brain.calls)
            for what, pages in (("a JSON text that holds a list", json.dumps([{"slug": "team-skills/x", "content": "y"}])), ("a text", "team-skills/x"),
                                ("a text inside the list", ["notes/ok"]), ("an object", {"slug": "team-skills/x", "content": "y"})):
                for who in (MEMBER, OWNER):
                    async with client(srv, who) as c2:
                        e = await fb.refusal(c2, "put_pages", {"pages": pages})
                        check(f"page list: `pages` as {what} is refused for {who.split('@')[0]}", e and "list of objects" in e and "team-skills/x" not in brain.pages, e)
            check("page list: none of them reached the brain", len(brain.calls) == n, brain.calls[n:])
            r = await fb.call(c, "put_page", {"slug": "skills-notes/x", "content": "a"}); r2 = await fb.call(c, "put_page", {"slug": "notes/skills/x", "content": "a"})
            check("tricks: a page that only looks like it (skills-notes/x, notes/skills/x) is not in the area", r == "wrote skills-notes/x" and r2 == "wrote notes/skills/x", (r, r2))
            r = await fb.call(c, "put_page", {"slug": "skills/x", "content": "plain"})
            check("area name: plain skills/x is an ordinary page the door leaves alone (the brain's own business), content untouched", r == "wrote skills/x" and brain.pages["skills/x"] == "plain", (r, brain.pages.get("skills/x")))
            e = await fb.refusal(c, "put_page", {"slug": "team-skills/x", "content": "x"})
            check("area name: a refusal for a member names team-skills/ and the proposal area", e and "team-skills/x" in e and "skill-proposals/x/<short name>" in e, e)
            e = await fb.refusal(c, "put_pages", {"pages": [{"slug": "notes/ok", "content": "x"}, {"slug": "team-skills/y", "content": "x"}]})
            check("page list: one entry under team-skills/ refuses the whole list for a member", e and "skill-proposals/y/<short name>" in e and "notes/ok" not in brain.pages, e)

        # a tool the door has not classified
        async with client(srv, OWNER) as c:
            e = await fb.refusal(c, "frobnicate", {"target": "team-skills/x"})
            check("unclassified: a tool in no table is refused for a page under team-skills/, the owner's too", e and "frobnicate" in e and "team-skills/x" not in brain.pages, e)
            e = await fb.refusal(c, "frobnicate", {"target": "x", "extra": {"deep": ["skill-proposals/a/b"]}})
            check("unclassified: a page under skill-proposals/ nested in an argument is found and refused", e and "x" not in brain.pages, e)
            for what, a in (("a JSON object text", {"target": "x", "extra": {"p": json.dumps({"slug": "team-skills/x"})}}), ("a JSON list text", {"target": json.dumps(["team-skills/x"])}),
                            ("a JSON text inside a JSON text", {"target": json.dumps({"a": json.dumps(["skill-proposals/a/b"])})})):
                n = len(brain.calls)
                e = await fb.refusal(c, "frobnicate", a)
                check(f"unclassified: {what} that carries a page under an area is refused", e and "frobnicate" in e and len(brain.calls) == n, e)
            r = await fb.call(c, "frobnicate", {"target": json.dumps(["notes/elsewhere"])})
            check("unclassified: a JSON text with no page under an area is served", r.startswith("frobnicated"), r)
            r = await fb.call(c, "frobnicate", {"target": "x", "extra": {"a": "[1, 2"}})
            check("unclassified: a malformed JSON text that is not deep is served", r.startswith("frobnicated"), r)
            r = await fb.call(c, "frobnicate", {"target": "x", "extra": {"a": json.dumps({"k": "see " + "[" * 50})}})
            check("unclassified: a JSON text with brackets only inside a quoted string is served", r.startswith("frobnicated"), r)
            def wrapped(x, n):
                for _ in range(n): x = json.dumps([x])
                return x
            deep_nested = "team-skills/x"
            for _ in range(9): deep_nested = [deep_nested]
            for what, a in (("a slug wrapped in JSON text five times", {"target": wrapped("team-skills/x", 5)}), ("a slug wrapped in JSON text ten times", {"target": wrapped("team-skills/x", 10)}),
                            ("nine nested lists", {"target": "x", "extra": {"k": deep_nested}}), ("a JSON text of 100000 open brackets", {"target": "x", "extra": {"a": "[" * 100000}}),
                            ("a JSON object text nested 100000 times", {"target": "x", "extra": {"a": '{"a":' * 100000}}), ("a JSON text over the size cap", {"target": "x", "extra": {"a": "[" + '"notes/x",' * 120000 + '"notes/y"]'}})):
                n = len(brain.calls)
                e = await fb.refusal(c, "frobnicate", a)
                check(f"unclassified: {what} is refused (fails closed), by the door's own refusal", e and "frobnicate" in e and "too deep, too long or too nested" in e and len(brain.calls) == n, e)
            r = await fb.call(c, "frobnicate", {"target": wrapped("notes/elsewhere", 3), "extra": {"b": json.dumps({"k": [1, 2, {"z": "ok"}]})}})
            check("unclassified: a small JSON text with no skills slug is still served", r.startswith("frobnicated"), r)
            r = await fb.call(c, "frobnicate", {"target": "notes/elsewhere"})
            check("unclassified: the same tool for any other page is served", r == "frobnicated notes/elsewhere", r)

        # the rights follow the config, on the open session
        live = json.loads(json.dumps(cfg))
        d.skills.reread = lambda: fc.parse(live)[0]
        be = live["frontdoor"]["backends"][0]
        async with client(srv, EDITOR) as c:
            r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "one"})
            be["skills_editors"] = []
            e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "two"})
            check("editor removed: the right is gone on the open session", r == "wrote team-skills/live" and e and "skill-proposals/live/<short name>" in e and brain.pages["team-skills/live"].endswith("one"), (r, e))
            be["skills_editors"] = [EDITOR, MEMBER]
            r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "three"})
            check("editor named again: the right is back with no restart", r == "wrote team-skills/live", r)
        async with client(srv, MEMBER) as c:
            r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "four"})
            check("a member named an editor writes under team-skills/ at the next call", r == "wrote team-skills/live" and stamp_of(brain.pages["team-skills/live"]) == json.dumps(MEMBER), r)
            be["skills_owner"] = OTHER; be["skills_editors"] = []
            e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "five"})
            check("the owner changed in the config: the old editor is refused", e is not None, e)
        async with client(srv, OWNER) as c:
            e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "six"})
            check("the owner changed in the config: the old owner is refused", e is not None, e)
            del be["skills_owner"], be["skills_editors"]
            r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "seven"})
            check("both keys removed: the area is off and the write is served as before", r == "wrote team-skills/live" and brain.pages["team-skills/live"] == "seven", r)
        d.skills.reread = None

        # the rights read from a real config file, parsed again only when it changed
        cf = pathlib.Path(tmp) / "stackshot.toml"
        cf.write_text("[frontdoor]\n"); old = cfgmod.PATH; cfgmod.PATH = cf
        try:
            src = sa.config_source(d.settings)
            check("config file: no brain in the file yet reads as the settings of the start", src() is d.settings)
            cf.write_text("""[frontdoor]
listen_port = 8999
identity_header = "X-Forwarded-User"
identity_secret_file = "%s"
members_file = "%s"
[[frontdoor.backends]]
name = "brain"
kind = "brain"
url = "http://127.0.0.1:1/mcp"
token_file = "%s"
skills_owner = "%s"
skills_editors = ["%s"]
""" % (secret("identity2.key", SECRET), pathlib.Path(tmp) / "members-alpha.json", secret("brain2.token", brain.token), OWNER, MEMBER))
            s2 = src()
            check("config file: a changed file is read again", s2.backends and s2.backends[0].skills_editors == (MEMBER,), s2.backends)
            check("config file: an unchanged file is not parsed again", src() is s2)

            # a broken file never gives a removed editor the right back (the start's editor is EDITOR; the file removed him) nor switches the area off
            d.skills.reread = src
            seen = len(handler.lines)
            def reads(): return [l for l in handler.lines[seen:] if "could not be read again" in l or "no skills keys" in l]
            async with client(srv, EDITOR) as c:
                e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "nine"})
                check("config file: the editor the file removed is refused", e is not None and brain.pages["team-skills/live"] == "seven", e)
                good = cf.read_text()
                cf.write_text(good + "\nthis is [not toml\n")
                for i in range(3):
                    e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "ten"})
                    check(f"config file: a file that does not parse keeps the removed editor out (call {i + 1})", e is not None and brain.pages["team-skills/live"] == "seven", e)
                check("config file: a file that does not parse is logged once, not at each call", len(reads()) == 1, reads())
                cf.write_text("[frontdoor]\n")
                e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "eleven"})
                check("config file: a file that parses with no skills keys keeps the removed editor out and the area on", e is not None and brain.pages["team-skills/live"] == "seven", e)
                check("config file: that is logged once too", len(reads()) == 2, reads())
                await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "eleven"})
                check("config file: and not again at the next call", len(reads()) == 2, reads())
            async with client(srv, MEMBER) as c:
                r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "twelve"})
                check("config file: the editor of the last good reading still writes", r == "wrote team-skills/live", r)
            cf.write_text(good.replace(f'skills_editors = ["{MEMBER}"]', f'skills_editors = ["{EDITOR}"]'))
            async with client(srv, EDITOR) as c:
                r = await fb.call(c, "put_page", {"slug": "team-skills/live", "content": "thirteen"})
                check("config file: a fixed file is read again and its editor writes", r == "wrote team-skills/live", r)
            async with client(srv, MEMBER) as c:
                e = await fb.refusal(c, "put_page", {"slug": "team-skills/live", "content": "fourteen"})
                check("config file: and the editor it no longer names is refused", e is not None and brain.pages["team-skills/live"].endswith("thirteen"), e)
            d.skills.reread = None
        finally:
            cfgmod.PATH = old

        # no setting: today's behavior exactly
        off, d2, _, notes2 = door(brain, members, {}, "beta"); servers.append(off)
        n, lines = len(brain.calls), len(handler.skills())
        async with client(off, MEMBER) as c:
            content = "---\nedited_by: mia\n---\nraw"
            r = await fb.call(c, "put_page", {"slug": "team-skills/free", "content": content})
            await fb.call(c, "put_page", {"slug": "Team-Skills/Odd", "content": content}); await fb.call(c, "frobnicate", {"target": "team-skills/z"})
            await fb.call(c, "put_pages", {"pages": [{"slug": "team-skills/p", "content": content}]})
            check("off: no setting means a member's write under team-skills/ goes through", r == "wrote team-skills/free", r)
            check("off: the brain received exactly the arguments that were sent", brain.calls[n] == ("put_page", {"slug": "team-skills/free", "content": content}) and brain.pages["team-skills/free"] == content and brain.pages["team-skills/p"] == content and brain.pages["Team-Skills/Odd"] == content, brain.calls[n:])
            check("off: tricks and an unclassified tool are served as before, and nothing is logged", brain.pages.get("team-skills/z") == "frobnicated" and len(handler.skills()) == lines, handler.skills()[lines:])
            check("off: the instructions text has no skills paragraph", "SHARED SKILLS" not in (c.initialize_result.instructions or ""), c.initialize_result.instructions)

        # the instructions
        async with client(srv, MEMBER) as c:
            t = c.initialize_result.instructions or ""
        async with client(srv, OWNER) as c:
            t2 = c.initialize_result.instructions or ""
        check("instructions: a member is told to propose and where, and that a personal lesson stays personal", "SHARED SKILLS" in t and "skill-proposals/<skill>/<short name>" in t and "own memory" in t and "You may change them" not in t, t)
        check("instructions: the owner is told the area is theirs to change", "SHARED SKILLS" in t2 and "You may change them" in t2, t2)
        check("instructions: both texts name team-skills/ and not a bare skills/ page area", "under team-skills/" in t and "under team-skills/" in t2 and " skills/" not in t + t2, (t, t2))

        # the catalog
        check("catalog: every tool of today's brain catalog is classified", sa.unclassified(CATALOG) == [], sa.unclassified(CATALOG))
        check("catalog: a tool in no table fails the check", sa.unclassified(CATALOG + ["brand_new_tool"]) == ["brand_new_tool"])
        check("catalog: the three tables do not overlap", not (sa.READS & sa.OTHER_WRITES or sa.READS & set(sa.WRITES) or sa.OTHER_WRITES & set(sa.WRITES)))
        async with client(srv, OWNER) as c:
            listed = [t.name for t in await c.list_tools()]
        check("catalog: the tools the door lists are classified but the stand-in's own", sa.unclassified(listed) == ["frobnicate"], sa.unclassified(listed))
        await live_catalog(servers)

        # the config notes and the stamp
        _, nn = fc.parse({"frontdoor": {"identity_header": "X-U", "members_file": "m", "backends": [
            {"name": "b", "kind": "brain", "url": "http://127.0.0.1:1/mcp", "token_file": secret("t.token", "x"), "skills_editors": "me", "skills_owner": 5},
            {"name": "c", "kind": "board", "url": "http://127.0.0.1:2/mcp", "token_file": secret("t.token", "x"), "skills_owner": "o"}]}})
        check("notes: a bad editor list, a bad owner and keys on a board are each a note", sum("skills" in l for l in nn) == 3, nn)
        st, _ = fc.parse({"frontdoor": {"identity_header": "X-U", "members_file": "m", "backends": [{"name": "b", "kind": "brain", "url": "http://127.0.0.1:1/mcp", "token_file": secret("t.token", "x"), "skills_editors": []}]}})
        check("a brain with an empty editor list is on with nobody to write", st.backends[0].skills and not st.backends[0].skills_editors and not st.backends[0].skills_owner)
        check("stamp: a CRLF page keeps its line ends", sa.stamp("---\r\na: 1\r\nedited_by: x\r\n  more\r\n---\r\nbody", "me") == '---\r\na: 1\r\nedited_by: "me"\r\n---\r\nbody')
        check("stamp: an unclosed block is a body and gets a block of its own", sa.stamp("---\nbody", "me").startswith('---\nedited_by: "me"\n---\n---\nbody'))
    finally:
        logging.getLogger("stackshot.frontdoor").removeHandler(handler)
        for s in servers: s.stop()
    return servers


servers = []
try:
    servers = asyncio.run(main())
except Exception as e:      # noqa: BLE001
    import traceback; traceback.print_exc(); fails.append(f"the scenario raised {type(e).__name__}: {e}")
check("cleanup: every stand-in thread ended", not [s for s in servers if s.th.is_alive()])
print(("ok" if not fails else "FAILED") + f": front door shared skills scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
