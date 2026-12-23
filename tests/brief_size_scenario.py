"""tests/brief_size_scenario.py — the `brief` tool's reply stays well under the 1 MiB an MCP proxy takes in one event.

Checked against a scratch store and config (no port, nothing outside the scratch folder), through an MCP client of the server:

  * the reply is text alone (no structuredContent, which sent the same text twice);
  * a small board is written in full;
  * on a large board the encoded reply stays under three quarters of the limit, every item is still named, parked items are shortened before active ones,
    and a shortened item keeps its title, project and model line.

    tests/run-suite brief_size        → exit 0 / 1"""
import asyncio, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="briefsizetest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n- a rule.\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text('{"pages": {}}')
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

STEP = "home-owner: " + "check the export " + chr(0x00E9) * 20 + " " + chr(0xAC00) * 40 + " and say what it found"      # non-ASCII: the widest to encode
def item(i, parked):
    meta = {"project": "projects/alpha", "next": "\n".join(f"{STEP} {k}" for k in range(25)), **({"hold": True} if parked else {})}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": "- A thing\n- It lives here\n- Done when done",
                                                    "status": "open", "updated": time.time(), "metadata": meta}), encoding="utf-8")

logging.disable(logging.INFO)
from fastmcp import Client
from stackshot.web import server

async def call():
    async with Client(server.mcp) as c:
        return await c.call_tool("brief", {})

def brief():
    r = asyncio.run(call())
    event = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"content": [b.model_dump(mode="json", exclude_none=True) for b in r.content], "structuredContent": r.structured_content}})
    return r, "".join(b.text for b in r.content), len(event)

LIMIT = 1048576
for i in range(1, 6): item(i, i > 3)
r, text, _ = brief()
check("small: text alone", r.structured_content is None, r.structured_content and list(r.structured_content))
check("small: nothing shortened", "shortened" not in text and text.count(chr(0xAC00) * 40) == 5 * 25, text[:300])

ACTIVE, PARKED = 100, 200
for i in range(1, ACTIVE + PARKED + 1): item(i, i > ACTIVE)
r, text, size = brief()
check("large: under three quarters of the limit", size < LIMIT * 3 // 4, size)
full = lambda i: re.search(rf"^\[a{i}\]\([^)]*\) \[open.*?(?=\n\n|\Z)", text, re.S | re.M)
blocks = {i: (full(i).group(0) if full(i) else "") for i in range(1, ACTIVE + PARKED + 1)}
check("large: every item is named", all(blocks.values()), [i for i, b in blocks.items() if not b][:5])
short = {i for i, b in blocks.items() if "shortened for size" in b}
check("large: the head counts the shortened items", f"{len(short)} items below are shortened" in text, (len(short), re.findall(r"\d+ items below", text)))
check("large: parked items are shortened before any active one", short and (all(i in short for i in range(ACTIVE + 1, ACTIVE + PARKED + 1)) or not any(i <= ACTIVE for i in short)), sorted(short)[:5])
one = blocks[max(short)] if short else ""
check("large: a short item keeps its project and model lines", "\nproject: " in one and "\nmodel: " in one and chr(0xAC00) not in one, one)

print("brief_size: " + ("FAIL " + ", ".join(fails) if fails else "ok"))
sys.exit(1 if fails else 0)
