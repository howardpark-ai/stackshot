"""Scenario test for the MCP annotations of the board's tools — the server built in-process on a throwaway config and listed the way a client lists it, no store, no network.

A client reads a tool with no annotation as one that writes and may destroy, and asks the person before every call of it. Covers:
  * every tool the server's source registers is in the listing (the one a board has only with [invites] included), so none escapes the checks below;
  * every tool says readOnlyHint and, unless it only reads, destructiveHint (the spec reads a missing one as true);
  * every tool that writes says readOnlyHint false and openWorldHint: false unless the tool's job is to ask an outside service (the set below), since the spec reads a missing one as true;
  * the read-only tools are exactly the set below: a tool that writes for any of its arguments is not one of them;
  * destructiveHint has the spec's meaning: false for a tool that only adds, true for one that may change or remove what is already there (the set below).

    tests/run-suite tool_annotations      -> exit 0 / 1"""
import asyncio, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, os.path.join(STACK, "tools")); sys.path.insert(0, STACK); sys.path.insert(0, SCR)
import _scratch
import tool_text as tt

READ_ONLY = {"autonomy", "brief", "get", "get_file", "rules", "sessions", "start"}
DESTRUCTIVE = {"anchors", "bump_versions", "canvas", "complete", "confirm", "invite", "message", "route", "update"}
OPEN_WORLD = {"bump_versions", "slack_post"}      # asks npm and GitHub releases for the latest versions; posts to Slack
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {got}" if got is not None else ""))

try:
    tt.live_snapshot()              # imports server.py on a throwaway config that has [invites], so that tool is registered too
    for d in tt._SCRATCH:
        _scratch.track(str(d))
    from stackshot.web import server
    from stackshot.tools import rulebook_scan
    tools = {t.name: t.annotations for t in asyncio.run(server.mcp.list_tools())}
    source = set(rulebook_scan.server_tools(pathlib.Path(STACK) / "stackshot" / "web" / "server.py"))
    check("the listing holds every tool the source registers", source == set(tools), sorted(source ^ set(tools)))
    bare = sorted(n for n, a in tools.items() if a is None or a.read_only_hint is None or (not a.read_only_hint and a.destructive_hint is None))
    check("every tool is annotated", not bare, bare)
    opens = sorted(n for n, a in tools.items() if n not in READ_ONLY and (a is None or a.read_only_hint is not False or a.open_world_hint is not (n in OPEN_WORLD)))
    check("every write tool says readOnlyHint false, and openWorldHint true only in the pinned set", not opens, opens)
    reads = {n for n, a in tools.items() if a is not None and a.read_only_hint}
    check("the read-only tools are exactly the pinned set", reads == READ_ONLY, sorted(reads ^ READ_ONLY))
    destroys = {n for n, a in tools.items() if a is not None and not a.read_only_hint and a.destructive_hint}
    check("the destructive tools are exactly the pinned set", destroys == DESTRUCTIVE, sorted(destroys ^ DESTRUCTIVE))
finally:
    tt.cleanup()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
