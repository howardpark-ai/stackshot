"""Scenario test for the router's rule table (router.RULES): the order the rules are tried in, which _code_rule takes as given (the first line wins). No server, no network.

    tests/run-suite router_rules        -> exit 0 / 1"""
import os, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="routerrulestest-")
_env.write(tmp, _instance.apply(_instance.base_toml()))
os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
sys.path.insert(0, STACK)
from stackshot.router import router

def table(rules):
    got = [(r.name, ",".join(r.kinds) or "any") for r in rules]
    for name, kinds in got:
        print(f"  {name} ({kinds})")
    return got


shape = table(router.SHAPE_RULES) == [("auto", "any"), ("page-pass", "message"), ("watch", "anchor"), ("close-words", "board"), ("hand-back", "board"),
                                      ("image", "anchor,message"), ("gate-trivial", "anchor"), ("release-self", "message")]
print(("ok   " if shape else "FAIL ") + "1 the rules on a notice's own shape run first, in this order (the wake rule follows them, in _code_rule)")
rest = table(router.RULES) == [("close-mention", "board"), ("anchor-builder", "anchor"), ("anchor-ci", "anchor"), ("anchor-work", "any"), ("gate", "any"), ("anchor-item", "anchor"),
                               ("repeat", "anchor"), ("repeat", "message"), ("for-agent", "message"), ("audit-owners", "message"), ("message-item", "message"), ("quiet", "any"),
                               ("merge-queue-release", "any")]
print(("ok   " if rest else "FAIL ") + "2 the rules after the wake rule run in this order")

# The steps the rules share. A stand-in Context: two agents of a page, `back-one` and `back-two` in the background.
class Cx:
    reg, index, anchors = {}, {}, {}
    def agents(self, root): return {"front-one": ""}, {"back-one": "", "back-two": ""}
    def agent_of(self, name, root): return name if name in ("front-one", "back-one", "back-two") else ""
    def name_of(self, s): return str(s or "")
    def shown(self, gid): return "#" + gid
    def items_named(self, text, root): return []


def notice(nid, ts, **kw):
    return {"id": nid, "ts": ts, "kind": "anchor", "anchor": "slack:C1", "who": "kim", "text": "hello", "url": "u", **kw}


peers = [notice("p1", 1, ruling="archived"), notice("p2", 2, ruling="passed")]
line = router.anchor_repeat_rule("k", notice("n", 3), "r", Cx(), peers)
twins = line["reason"].startswith("a repeat of notice p1 ") and router._same_anchor_repeat(notice("n", 3), peers)["id"] == "p2"
print(("ok   " if twins else "FAIL ") + "3 the repeat rule names the first earlier twin; the other rules prefer one that reached somebody")
doer = router.item_doer({"gid": "1", "metadata": {"needs": ["decision", "front-one", "back-two", "back-one"]}}, "r", Cx())
print(("ok   " if doer == "back-two" else "FAIL ") + "4 the first background agent an item's needs name does its work")
handed = lambda target: router.hand_back_rule("k", notice("n", 3, kind="board", handback=True, label="hand-back #1", text="handed back", target=target), "r", Cx(), [])
one = handed("for back-one ")
whole = one is not None and one["target"] == "back-one" and handed("for back-one, back-two") is None and handed("project-wide") is None
print(("ok   " if whole else "FAIL ") + "5 a hand-back reads its whole `for` target as one name")
listed = router.target_owners(notice("n", 3, target="for a, b")) == ["a", "b"] and router.target_owners(notice("n", 3, target="project-wide")) == []
print(("ok   " if listed else "FAIL ") + "6 an anchor notice's `for` target is read as a list")
sys.exit(0 if shape and rest and twins and doer == "back-two" and whole and listed else 1)
