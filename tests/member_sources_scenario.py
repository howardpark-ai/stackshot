"""tests/member_sources_scenario.py: what a member who is no admin may name on a shared board (service/member_sources.py).

The server reads outside sources with its own sign-ins, so such a member's write, and one of an agent listed as theirs, names only what the board already has. Fixture data in a scratch
folder (tests/_create_env.py), the tools called through the server's own middleware, the signed caller set by the test, no network.

    tests/run-suite member_sources  -> exit 0 / 1"""
from _create_env import ask_of, attempt, check, finish, item, nfiles, server
import asyncio
import json

from fastmcp import Client
from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.service import checks as _checks
from stackshot.web.auth import oauth as _oauth

OWNER, MEMBER = "oliver@example.com", "pat@example.com"
_cfg.CFG["members"] = [{"name": "Oliver", "emails": [OWNER]}, {"name": "Pat", "emails": [MEMBER], "agents": ["team-back"]}]
READ: list[str] = []
_checks.pr_merged = lambda ref, *a, **k: (READ.append(ref), (False, ""))[1]
WHO = [OWNER]
GOAL = "- Goal: a decision on the home-brain work\n- Done when decided"
_oauth._who = lambda: WHO[0]


def call(who, tool, **args):
    """(reply, refusal) of one tool call by `who`."""
    WHO[0] = who

    async def go():
        async with Client(server.mcp) as c:
            return (await c.call_tool(tool, args)).content[0].text
    return attempt(lambda: asyncio.run(go()))


def add(who, url):
    return call(who, "anchors", project="projects/alpha", add=[url])


def urls():
    return [e["url"] for es in _anc.load().values() for e in es]


def new(who, **kw):
    return call(who, "create", **{"subject": "[home] decide the home-brain work", "description": GOAL, "project": "projects/alpha", "owner": "home-front",
                                  "next": "Oliver: answer the ask", "needs": ["decision"], "ask": ask_of("ship the fix"), **kw})


def refused(name, got, url=None):
    out, why = got
    check(name, "not on this board" in why and (url is None or url not in urls()), got)


PR = "https://github.com/acme/{}/pull/{}".format
PAGE = "https://www.notion.so/acme/Plan-0123456789abcdef0123456789abcdef"
THREAD = "https://acme.slack.com/archives/C0123ABCDE/p1700000000000000"
CSE = "cse_e1"

out, why = add(OWNER, PR("widgets", 1))
check("the owner anchors a repository", not why and PR("widgets", 1) in urls(), (out, why))
out, why = add(MEMBER, PR("widgets", 2))
check("a member adds another pull request of that repository", not why and PR("widgets", 2) in urls(), (out, why))

for what, url in (("pull request", PR("secret", 3)), ("releases page", "https://github.com/acme/secret/releases"), ("raw id", "github:acme/secret#3"),
                  ("Notion page", PAGE), ("Notion raw id", "notion:0123456789abcdef0123456789abcdef"), ("Slack thread", THREAD)):
    refused(f"a member adds no new {what}", add(MEMBER, url), url)
refused("nor does an agent listed as the member's", add("agent:team-back", PR("secret", 3)), PR("secret", 3))

files = nfiles()
for what, kw in (("a check", {"check": "pr_merged acme/secret#3"}), ("an event wait", {"wait_event": "pr_merged acme/secret#3"}),
                 ("a step's words", {"next": f"team-back: read {PR('secret', 3)}\nOliver: answer the ask"}), ("a short reference in a step", {"next": "team-back: wait for acme/secret#3\nOliver: answer the ask"}),
                 ("a list of waits sent as JSON text", {"waits": '[{"kind": "event", "event": "pr_merged https:\\/\\/github.com\\/acme\\/secret\\/pull\\/3"}, {"kind": "time", "until": "2099-01-01"}]'}),
                 ("a cloud session as the mover", {"mover": CSE})):
    refused(f"a member's create names no new source in {what}", new(MEMBER, **kw))
item(5, next="team-back: read the plan\nOliver: answer the ask")
for what, kw in (("a step proof", {"step_proof": [{"step": 1, "proof": "pr_merged acme/secret#3"}]}), ("a reworded step", {"reword": {"1": f"team-back: see {PR('secret', 3)}"}})):
    refused(f"a member's update names no new source in {what}", call(MEMBER, "update", item_id="a5", sender="team-back", **kw))
refused("nor does an agent listed as the member's send as a new cloud session", new("agent:team-back", sender=CSE))
refused("nor does its close name one as the sender", call("agent:team-back", "complete", item_id="a5", outcome="done", reason="the plan was read", outcome_text="The plan was read.", sender=CSE))
check("nothing was filed and nothing was read", nfiles() == files + 1 and not READ, (nfiles(), files, READ))

out, why = new(MEMBER, sender=CSE)      # a member's own write goes on under the member's label (agent_keys.sign_member), so the sender the call gave is dropped before this rule reads it
stored = json.dumps(_anc.items(), default=str)
check("a member's sender is replaced by the member's label, so a cloud session named there is not recorded", out.startswith("created ") and "non-owner board-member Pat" in stored and CSE not in stored, (out, why))

out, why = new(MEMBER, description=f"- Goal: the plan is read\n- The plan is at {PAGE}\n- The thread is {THREAD}\n- Done when decided")
check("a member's description may link a page the board only shows", out.startswith("created ") and PAGE not in urls(), (out, why))

_cfg.CFG["green_pr"] = {"repos": ["acme/listed"]}
out, why = add(MEMBER, PR("listed", 1))
check("a member may name a repository listed in [green_pr] repos", not why and PR("listed", 1) in urls(), (out, why))
del _cfg.CFG["green_pr"]

_anc.save({**_anc.load(), "projects/beta":[{"url": PR("legacy", 1), "items": None, "added": 1, "by": MEMBER}]})
refused("an anchor a member added gives the member no repository", add(MEMBER, PR("legacy", 2)), PR("legacy", 2))

for who, label in ((OWNER, "the owner"), ("agent:home-front", "an agent of the board"), ("", "a caller with sign-in off")):
    out, why = add(who, PR("secret", 3))
    check(f"{label} adds as before", not why and PR("secret", 3) in urls(), (out, why))
    _anc.save({k: [e for e in v if e["url"] != PR("secret", 3)] for k, v in _anc.load().items()})
out, why = new(OWNER, check="pr_merged acme/secret#3")
check("the owner's check names any repository", "not on this board" not in why, (out, why))

out, why = add(OWNER, PAGE)
check("the owner anchors a Notion page", not why and PAGE in urls(), (out, why))
out, why = add(MEMBER, PAGE)
check("and then a member may name that page", not why, (out, why))
item(6, mover=CSE)
out, why = new(MEMBER, mover=CSE)
check("a cloud session an item already holds may be named", "not on this board" not in why, (out, why))

finish("member sources")
