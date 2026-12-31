"""tools/agent_keys.py — issue, revoke, list and tie to a VM the per-agent keys of the board whose config this process runs with. Run on the box that hosts the board (over ssh from the launcher); stdlib only, Python 3.11+.

  python3 stackshot/tools/agent_keys.py issue AGENT --mark ordinary|vm-held
                                                         prints the new key on stdout, alone, and nothing else there; any earlier key of AGENT stops working
  python3 stackshot/tools/agent_keys.py issue AGENT --mark ordinary --member MEMBER
                                                         the same, and marks the key as MEMBER's own agent: at the front door it also reads and writes pages of this board's personal brain while the members file lists MEMBER, and nobody else, for it
  python3 stackshot/tools/agent_keys.py revoke AGENT     removes AGENT's key (revoking an agent with none is fine)
  python3 stackshot/tools/agent_keys.py tie AGENT --vm MACHINE [--apply]
                                                         records on the VM-held key AGENT already holds that it is held in the VM MACHINE; the key itself stays
  python3 stackshot/tools/agent_keys.py tie AGENT --off [--apply]
                                                         takes that back
  python3 stackshot/tools/agent_keys.py list             the agents that hold a key: name, board, created, issuing machine (never a key or a hash)

Every issue says what the key is, with `--mark` or in the environment variable `STACKSHOT_KEY_MARK` (the two may not differ); without it no key is issued, and nothing is taken from the earlier key. `ordinary` is a key of a session on a host.
`vm-held` is a key held inside a VM: the server lets it read, create an item, send a message as itself, and update or complete an item it moves while no member step or decision is open on it, write again or take down an open decision it raised, add and update canvases of its own that run no script, and nothing else (service/vm_held.py),
and it reaches no personal brain. A mark is changed only by issuing again.

`tie` is a dry run without `--apply`: it says what would change and writes nothing. It writes `tied_vm` and `tied_vm_token` (the VM's token on record now) and no other field, and `--off` removes those two. Only canvas writes read
them: the key then writes canvases as one `vm/keys.py` issued does, and may do nothing else it could not before. Once that token is ended or rotated, or MACHINE is no VM's, canvas writes stop and the key works on. An `issue` drops the tie.
MACHINE is a VM's: named in `[vm_github] machine` on a board that serves its client API at its name, with a token on record. Refused (exit 1): no key, a key not marked vm-held, stopped or of another board, another VM already on the key,
and `--off` on a key `tie` did not tie. Each applied change writes one access-log line (`agent_key_tied`, `agent_key_untied`: who ran it, the agent, the VM; docs/access-log.md) and says the same on stderr.

`--member` is off unless named. It is refused (exit 2) unless the front door's config (the `[frontdoor]` table of this config, else of the home instance's) has a `personal = true` brain with `board = "<this board>"` whose only member in the
members file is MEMBER, written as the file writes it (printable ASCII, no colon). The mark stays on the key until `revoke`: a key issued again without `--member` keeps the member the earlier key recorded (said on stderr). A marked key is also held on this
board to that member's own sessions (service/member_scope.py, which holds no admin of the instance); `vm/keys.py` records the member on the keys of a member's VM, so those are marked keys too. A new key for one of them stays tied to the VM's token: ending the token ends it, and after that none is issued until `revoke`. The front door checks
the members file again at each call, so taking the member off the brain ends the key's reach into it at once. It also wants MEMBER on this board, joined (where the board invited them) and the key newer than any removal; this tool
does not check those, so a key may be marked before MEMBER joins and reaches the brain only from then on. The agent gets the brain's read and page-write tools only: no delete, secret, settings or admin tool.

The launcher puts the permanent id of the session the key is for in the environment variable `STACKSHOT_KEY_SESSION`; without it `issue` asks the sessions registry, which may be behind.

A sign-in names the member to the front door only while the agent is still theirs (service/agent_keys.py `sign_in`).
A key records a member (`--member`, or vm/keys.py) only for an agent that is that member's on this board (`member_scope.owns_agent`), and an agent whose key records one gets a new key only while it is still theirs.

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

from stackshot.core import access_log as _access  # noqa: E402
from stackshot.core import board_addresses as _addresses  # noqa: E402
from stackshot.core import boards as _boards  # noqa: E402
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.core import frontdoor_config as _fc  # noqa: E402
from stackshot.core import frontdoor_files as _files  # noqa: E402
from stackshot.core import frontdoor_identity as _ident  # noqa: E402
from stackshot.service import agent_key_store as _store  # noqa: E402


def _member_fault(member: str) -> str:
    """Why a key of this board cannot be marked as `member`'s own agent; "" when it can: the front door's brain of this board is a personal one that lists that member alone. The rule of which brain that is, is
    the front door's own (`frontdoor_config.agent_backends`). The text names no other member."""
    if not _ident.member_shaped(member):
        return "--member is a member's name or address as the members file writes it: printable ASCII, no colon"
    cfg: dict | None = None
    if _cfg.get("frontdoor") is None:      # a hosted board's config has no [frontdoor]: the home instance's beside the boards folder holds it (core/boards.py `home_beside`)
        home = _boards.boards_dir().parent / "stackshot.toml"
        try:
            cfg = _cfg.read(home) if home.is_file() else None
        except (OSError, ValueError) as e:
            return f"the home instance's config {home} cannot be read ({type(e).__name__})"
    settings, _ = _fc.parse(cfg)
    if not settings.present or not settings.members_file:
        return "no front door with a members file is configured here, so there is no personal brain a key could reach"
    stored = _addresses.stored(settings.members_file)
    by_name = {b.name: b for b in settings.backends}
    board = _store.board_name()
    boards, brains = _fc.agent_backends(settings, board, lambda n: _addresses.resolve(n, by_name[n].address, stored.get(n, "")))
    if not boards or not brains:
        return f"the front door serves no personal brain of the board {board!r} (a brain backend with personal = true and board = \"{board}\")"
    try:
        members = _files.read_members(settings.members_file)
    except _files.FileError as e:
        return f"the members file cannot be read: {e}"
    if not any([m for m, names in members.items() if b.name in names] == [member] for b in brains):
        return f"the personal brain of the board {board!r} does not list {member!r} as its only member"
    return ""


def _tie(agent: str, vm: str | None, apply: bool) -> int:
    """`tie AGENT --vm MACHINE`, or `--off` when `vm` is None -> the exit code. Raises StoreError."""
    if vm is None:
        vm = _store.untie(agent, apply=apply)
        event, would, did = "agent_key_untied", f"untie the key of {agent} from the VM {vm}", f"untied the key of {agent} from the VM {vm}"
    else:
        if not _store.tie(agent, vm, apply=apply):
            print(f"agent_keys: the key of {agent} names the VM {vm} already: nothing to change", file=sys.stderr)
            return 0
        event, would, did = "agent_key_tied", f"tie the key of {agent} to the VM {vm}", f"tied the key of {agent} to the VM {vm}"
    if not apply:
        print(f"agent_keys: dry run, nothing written: would {would}; add --apply", file=sys.stderr)
        return 0
    import pwd      # POSIX only, as the store's lock is
    try:
        user = pwd.getpwuid(_os.getuid()).pw_name
    except KeyError:
        user = f"uid {_os.getuid()}"
    sudo = _os.environ.get("SUDO_USER", "").strip()
    logged = _access.event(event, actor=user, board=_store.board_name(), detail={"agent": agent, "vm": vm, **({"sudo_user": sudo} if sudo else {})})
    print(f"agent_keys: {f'{sudo} (as {user})' if sudo else user} {did}", file=sys.stderr)
    if not logged:
        print("agent_keys: applied, but not written to the access log", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent_keys", description="Issue, revoke, list and tie to a VM the per-agent keys of this board.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    issue = sub.add_parser("issue", help="issue a key (printed once on stdout)")
    issue.add_argument("agent")
    issue.add_argument("--mark", choices=_store.MARKS, help="required (or STACKSHOT_KEY_MARK): vm-held for a key held inside a VM, which never acts for a member (it reads, creates items, sends messages as itself, and changes only its own items with no member step or decision open, and may write again an open decision it raised); ordinary for any other")
    issue.add_argument("--member", help="mark the key as this member's own agent (an agent of theirs on this board): it is held to this member's own sessions and also reaches this board's personal brain, which must list this member alone. A later issue without it keeps the mark; only revoke drops it")
    sub.add_parser("revoke", help="remove an agent's key").add_argument("agent")
    sub.add_parser("list", help="the agents that hold a key")
    tie = sub.add_parser("tie", help="record the VM on a VM-held key already in use (a dry run without --apply)")
    tie.add_argument("agent")
    way = tie.add_mutually_exclusive_group(required=True)
    way.add_argument("--vm", metavar="MACHINE", help="the VM that holds the key: its machine token's name")
    way.add_argument("--off", action="store_true", help="take back what an earlier tie recorded")
    tie.add_argument("--apply", action="store_true", help="write it")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if a.cmd == "issue":
            said = _os.environ.get("STACKSHOT_KEY_MARK", "").strip()
            mark = a.mark or said
            if mark not in _store.MARKS or (a.mark and said and said != a.mark):
                why = "--mark and STACKSHOT_KEY_MARK differ" if a.mark and said else "say which kind of key this is"
                print(f"agent_keys: no key issued: {why}: --mark {' or --mark '.join(_store.MARKS)}", file=sys.stderr)
                return 2
            if a.member is not None and (why := _member_fault(a.member)):
                print(f"agent_keys: no key issued: {why}", file=sys.stderr)
                return 2
            kept = "" if a.member is not None else _store.member_of(a.agent)
            if (member := a.member or kept):      # the new key records this member, so the agent must be theirs
                from stackshot.service import member_scope as _scope
                if not _scope.owns_agent(member, a.agent.strip()):
                    if kept:
                        print(f"agent_keys: the key of {a.agent.strip()} records the member {member}, and the agent is not theirs on this board: no key was issued. List it as theirs again, or revoke the key first (the next one records no member)", file=sys.stderr)
                        return 1
                    print(f"agent_keys: no key issued: {a.agent.strip()} is not an agent of {member}'s on this board: list it as theirs first", file=sys.stderr)
                    return 2
            paired = bool((_store.live_entry(a.agent) or {}).get("side"))
            key = _store.issue(a.agent, session=_os.environ.get("STACKSHOT_KEY_SESSION"), member=a.member, mark=mark)
            print(f"agent_keys: issued a key for {a.agent.strip()}; it replaces any earlier one (and ends its sign-in) and is shown only now; it signs in only with [agent_keys] mode = observe or enforce", file=sys.stderr)
            if mark == _store.VM_HELD:
                print("agent_keys: the key is marked VM-held: it never acts for a member, and reaches no personal brain", file=sys.stderr)
            elif a.member is not None:
                print(f"agent_keys: the key is marked as {a.member}'s own agent: at the front door it also reaches this board's personal brain", file=sys.stderr)
            if a.member is None and kept:
                print("agent_keys: the new key keeps the member the earlier key recorded: it is that member's own agent still (`revoke` drops it)", file=sys.stderr)
            if paired:
                print("agent_keys: the earlier key was a VM's cos front or back; this one is not, so the two no longer write to each other (vm/keys.py issues the pair)", file=sys.stderr)
            print(key)
        elif a.cmd == "revoke":
            print(f"agent_keys: {'revoked the key of' if _store.revoke(a.agent) else 'no key to revoke for'} {a.agent.strip()}", file=sys.stderr)
        elif a.cmd == "tie":
            return _tie(a.agent.strip(), a.vm, a.apply)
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
