"""Scenario test for the tool text and the rules text of a board of several members (web/tools/text.py, update.py, rules.py and the text/*.md files they fill) — made-up data, a temp folder, no live store, no network.

A board of two members (Alder the first, Birch the second). The static text an agent reads says "the item's member" where it means the member an item is for, and names the first member nowhere else
than in the list of members and the list of marks:

  * every tool's description and parameter texts, the connector's instructions, and the rules text (the Cowork view);
  * "the item's member" and its one-line definition (three cases, no fallback to the first member) are there; the mark example reads `[for <member>]`; "where this text says" is not;
  * a next line "starts with a member's name and a colon" (never "starts `<first member>:`"), and a next that opens with "a member's name: or you:";
  * the rulebook and the sessions are the board's, not the first member's.

A board of one member reads as before: tools/tool_text.py check (the snapshot is rendered from the one-member example) and tests/two_members_model_scenario.py cover it.

    tests/run-suite member_text  → exit 0 / 1"""
import asyncio, logging, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="member-text-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.base_toml(), "Alder")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml += '\n[[members]]\nname = "Birch"\nemails = ["birch@example.org"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text('{"pages": {}}'); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.WARNING)
_STANDING = "standing"
_BOARDS = "the board's"
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.core import members as _members
from stackshot.web import server
from stackshot.web.tools import rules as _rules, text as _text, update as _update

check("the fixture is a board of two members", [p.name for p in _members.members()] == ["Alder", "Birch"], [p.name for p in _members.members()])

# every string a client reads: descriptions, parameter texts, instructions, the rules text
parts = {"instructions": str(server.mcp.instructions or "")}
for t in asyncio.run(server.mcp.list_tools()):
    parts[f"{t.name} description"] = t.description or ""
    for pname, ps in ((t.parameters or {}).get("properties") or {}).items():
        parts[f"{t.name}.{pname}"] = str(ps.get("description") or "")
parts["rules"] = _rules._rules_text("cowork")
for r in asyncio.run(server.mcp.list_resources()):
    parts[f"resource {r.uri}"] = r.description or ""
whole = "\n".join(parts.values())
check("the tool and rules text was read", len(parts) > 40 and len(whole) > 50_000, (len(parts), len(whole)))

# the two lists that name members: the member list and the mark list; blank them, then the first member's name is nowhere
lists = re.compile(r"several members \(Alder, Birch\)|\(\[for Alder\], \[for Birch\]\)|\[for Alder\], \[for Birch\]")
rest = lists.sub("", whole)
where = [k for k, v in parts.items() if lists.sub("", v).find("Alder") >= 0]
check("(a) the first member's name appears only in the member list and the mark list", "Alder" not in rest and "alder" not in rest.lower(), (where, [m.start() for m in re.finditer("Alder", rest)][:3], rest[max(0, rest.find("Alder") - 80):rest.find("Alder") + 80]))
check("(a) the second member's name appears only there too", "Birch" not in rest, rest[max(0, rest.find("Birch") - 80):rest.find("Birch") + 80])
check("(a) the lists are in the text", "several members (Alder, Birch)" in whole and "[for Alder]" in whole and "[for Birch]" in whole)

# (b) the item's member, its definition, the mark example
check("(b) the text says the item's member and its possessive", "the item's member" in whole and "the item's member's" in whole)
d = re.search(r"The item's member is ([^.]*)\.", whole)
check("(b) the definition is one line of three cases", bool(d) and "mover" in d.group(1) and "next" in d.group(1) and "ask" in d.group(1) and "first member" not in d.group(1), d and d.group(1))
check("(b) the example mark reads [for <member>]", "[for <member>]" in whole and "[for <member>]" in parts["message description"], parts["message description"][:400])
check("(b) a next line starts with a member's name and a colon", "starts with a member's name and a colon" in whole and "starts `Alder:`" not in whole)
check("(b) a next that opens with a member's name or you", "a member's name: or you:" in whole and _update._OPEN_LIST == "a member's name: or you:", _update._OPEN_LIST)

# (c) the gloss that made the first member's name stand for the member is gone
check("(c) 'where this text says' is absent", "where this text says" not in whole and "it means the member the item is for" not in whole)
check("(c) no placeholder is left", "{{" not in whole)
check("the rulebook and the sessions are the board's", f"{_BOARDS} {_STANDING} rules" in parts["rules description"] and "the board's Claude sessions" in parts["sessions description"], (parts["rules description"][:80], parts["sessions description"][:80]))
check("the Cowork header names the board, not a member", "Cowork profile of the board's standing rulebook" in parts["rules"] and "a decision the item's member must make" in parts["rules"], parts["rules"][:900])
check("the lead says the rulebook is the board's", "did not load the board's standing rulebook" in whole)
check("the text module's values say the same", _text.VALUES["OWNER"] == "the item's member" and _text.VALUES["FOR_OWNER"] == "[for <member>]" and _text.VALUES["BOARD_WORD"] == "the board", (_text.VALUES["OWNER"], _text.VALUES["FOR_OWNER"]))

print(("ok" if not fails else "FAILED") + f": member text scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
