"""tools/agent_keys.py — issue, revoke and list the per-agent keys of the board whose config this process runs with. Run on the box that hosts the board (over ssh from the launcher); stdlib only, Python 3.11+.

  python3 stackshot/tools/agent_keys.py issue AGENT      prints the new key on stdout, alone, and nothing else there; any earlier key of AGENT stops working
  python3 stackshot/tools/agent_keys.py revoke AGENT     removes AGENT's key (revoking an agent with none is fine)
  python3 stackshot/tools/agent_keys.py list             the agents that hold a key: name, board, created, issuing machine (never a key or a hash)

The launcher puts the permanent id of the session the key is for in the environment variable `STACKSHOT_KEY_SESSION`; without it `issue` asks the sessions registry, which may be behind.

An agent whose key records a member (vm/keys.py) gets a new key only while it is still that member's (`member_scope.owns_agent`).

The key is shown once, by `issue`; the store keeps only its hash (service/agent_key_store.py), so a lost key is replaced by a new `issue`. The key signs its agent in on this board (`Authorization: Bearer <key>`) only when `[agent_keys] mode` is `observe` or `enforce`; a new `issue` ends the old key's sign-in at once. Every other line goes to stderr. This is not an MCP tool and no route
reaches it: a session can neither issue nor read a key. Exit 0 · 1 for a store that cannot be read or written · 2 for a bad call."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import sys
import time

from stackshot.service import agent_key_store as _store  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent_keys", description="Issue, revoke and list the per-agent keys of this board.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("issue", help="issue a key (printed once on stdout)").add_argument("agent")
    sub.add_parser("revoke", help="remove an agent's key").add_argument("agent")
    sub.add_parser("list", help="the agents that hold a key")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if a.cmd == "issue":
            if (member := _store.member_of(a.agent)):      # the new key keeps the member, so the agent must still be theirs
                from stackshot.service import member_scope as _scope
                if not _scope.owns_agent(member, a.agent.strip()):
                    print(f"agent_keys: the key of {a.agent.strip()} records the member {member}, and the agent is not theirs on this board: no key was issued. List it as theirs again, or revoke the key first (the next one records no member)", file=sys.stderr)
                    return 1
            key = _store.issue(a.agent, session=_os.environ.get("STACKSHOT_KEY_SESSION"))
            print(f"agent_keys: issued a key for {a.agent.strip()}; it replaces any earlier one (and ends its sign-in) and is shown only now; it signs in only with [agent_keys] mode = observe or enforce", file=sys.stderr)
            print(key)
        elif a.cmd == "revoke":
            print(f"agent_keys: {'revoked the key of' if _store.revoke(a.agent) else 'no key to revoke for'} {a.agent.strip()}", file=sys.stderr)
        else:
            for e in _store.listing():
                when = time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(e["created"])) if isinstance(e.get("created"), (int, float)) else "?"
                print(f"{e['agent']}\t{e['board']}\t{when}\t{e['machine']}")
    except _store.StoreError as e:
        print(f"agent_keys: {e}", file=sys.stderr)
        return 2 if "agent name" in str(e) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
