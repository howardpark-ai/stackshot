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

got = [(r.name, ",".join(r.kinds) or "any") for r in router.RULES]
for name, kinds in got:
    print(f"  {name} ({kinds})")
ok = got == [("close-mention", "board"), ("anchor-builder", "anchor"), ("anchor-ci", "anchor"), ("anchor-work", "any"), ("gate", "any"), ("anchor-item", "anchor"),
             ("repeat", "anchor"), ("repeat", "message"), ("for-agent", "message"), ("audit-owners", "message"), ("message-item", "message"), ("quiet", "any"),
             ("merge-queue-release", "any")]
print(("ok   " if ok else "FAIL ") + "1 the rules after the ones on a notice's own shape run in this order")
sys.exit(0 if ok else 1)
