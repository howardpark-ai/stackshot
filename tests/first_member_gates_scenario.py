"""Scenario test for the model's gate texts and quote check that name the board's first member (no OWNER constant): made-up data, a temp folder, no live store, no network.

A probe process loads a one-member config and, for a list of members, puts that list where `members.members()` reads it (the cache a changed config rebuilds); the model code then
names the first member of the list at the time of the call.

Covers:
  * one member (Pat): the long-link refusal, the actor note, the command-line check and the quote check give exactly the text and answers they gave when the name was a constant;
  * two members (Pat, Sam): the same, Pat is named and Sam never is;
  * the list put the other way round (Sam, Pat) after the first call: Sam is named, and the quote check follows (a name read once at import would not).

    tests/run-suite first_member_gates       -> exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="first-member-gates-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


BASE = _instance.base_toml()
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"), ("state", f"{tmp}/state"),
                 ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch")):
    BASE, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', BASE); assert n == 1, key
CONFIG = T / "stackshot.toml"
CONFIG.write_text(_instance.set_person(BASE, "Pat"), encoding="utf-8")


def run(code, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_") and k not in ("BOARD_MCP_CONFIG", "BOARD_MCP_AUTH")}
    env.update(STACKSHOT_CONFIG=str(CONFIG), HOME=str(T / "home"), PYTHONDONTWRITEBYTECODE="1", STACKSHOT_PROC_NET=str(T / "procnet-none"))
    r = subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env, cwd=STACK, timeout=120)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1]), r
    except Exception:
        return None, r


PROBE = r"""
import json, sys
from stackshot.core import members
from stackshot.model import decision_gates as dg, field_gates as fg, said

def put(*names):
    members._seen = (members._inputs(None), [members.Person(n, (), (n.lower() + "@example.com",)) for n in names])

def snap():
    return {
        "first": members.first().name,
        "long_link": dg.long_link_refusal("https://example.com/x"),
        "command": [fg._owner_command("Pat: `ls`"), fg._owner_command("Sam: `ls`")],
        "words": [said._owner_words({"description": "Pat: \"ship it\""}), said._owner_words({"description": "Sam: \"ship it\""}), said._owner_words({"description": "Pat, Mon"})],
        "actor": dg._actor_note({"ask": "Decide: do you want it?", "options": []}),
    }

names = sys.argv[1:]
put("Pat")
first_call = snap()
if names != ["Pat"]:
    put(*names)
print(json.dumps({"start": first_call, "now": snap()}))
"""
one, r = run(PROBE, "Pat"); check("the probe runs on one member", one is not None, r.stderr[-600:])
two, r = run(PROBE, "Pat", "Sam"); check("the probe runs on two members", two is not None, r.stderr[-600:])
rev, r = run(PROBE, "Sam", "Pat"); check("the probe runs on the list put the other way round", rev is not None, r.stderr[-600:])
if one and two and rev:
    o = one["now"]
    check("one member: the long-link refusal names the member", o["long_link"].startswith("Refused: the ask links a long page (https://example.com/x), not a decision page. Pat decides from the page the ask links, so "), o["long_link"])
    check("one member: the command line and the quote check answer for the member",
          o["command"] == [True, False] and o["words"] == ["quoted in the text", "", "quoted in the text"], o)
    check("one member: the actor note's example names the member", "Pat" in o["actor"], o["actor"])
    check("two members: the actor note names the first member (an item with no member of its own), the second never", two["now"]["actor"] == one["now"]["actor"] and "Sam" not in two["now"]["actor"], two["now"])
    check("two members: the long-link refusal of no item says the item's member", "the item's member decides from the page the ask links" in two["now"]["long_link"] and "Pat" not in two["now"]["long_link"] and "Sam" not in two["now"]["long_link"], two["now"]["long_link"])
    r2 = rev["now"]
    check("the list put the other way round: the first member of it is named, in the texts, the command line and the quote check",
          r2["first"] == "Sam" and r2["long_link"] == two["now"]["long_link"] and r2["actor"].replace("Sam", "Pat") == o["actor"]
          and r2["command"] == [False, True] and r2["words"] == ["", "quoted in the text", ""], r2)
    check("the first call and the call after the list changed agree for one member", one["start"] == one["now"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
