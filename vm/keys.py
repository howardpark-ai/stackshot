"""vm/keys.py: the sign-ins of one user VM, made and ended on the box that hosts the member's board. It runs with that board's config (`STACKSHOT_CONFIG`).

  python3 vm/keys.py issue --machine VM --member NAME --front A --back B --url URL --bundle DIR
      refuses, before anything is made, unless both agents are NAME's own on this board (`member_scope.owns_agent`), and otherwise
      makes DIR (which must not exist; folder 0700, files 0600) holding what the guest needs and nothing else:
        client.token, client.url      the VM's machine token, recorded with the member (`client mint --member`), and the address the guest calls
        agent-keys/<agent>.key        one key per agent (`stackshot/tools/agent_keys.py issue`), recorded with the member: it reaches that member's own sessions alone (service/member_scope.py)
                                      and says whether it is the member's cos front or cos back: by their keys, the two write to each other (`member_scope.vm_pair`)
      VM is the VM's name. Carry DIR to the VM's host as the secret it is: `vm/create.py create|rebuild VM --signins DIR` puts it into the guest and deletes it there.
      This box then holds hashes only; delete any copy of DIR left here.
  python3 vm/keys.py revoke --machine VM
      ends the machine token and both keys. It works from the server's records, so it needs no bundle. The keys also stop working when the token leaves the record any other way.

No token or key is printed. Exit 0, 1 for a refusal or a failure (nothing issued is left signed in), 2 for a bad call."""
from __future__ import annotations
import os as _os, sys as _sys
_sys.path[:] = [_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _os.path.dirname(_os.path.abspath(__file__))]

import argparse
import json
import shutil
import socket
import sys
from pathlib import Path

from stackshot.fleet import client as _client
from stackshot.service import agent_key_store as _store
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import member_scope as _scope


class Refused(Exception):
    pass


def _refuse_before(machine: str, member: str, agents: list[str]) -> None:
    """Everything that would replace a live sign-in, or issue one that does not work or is not the member's."""
    if machine == socket.gethostname():
        raise Refused(f"{machine} is this box: its token is the server's own")
    if machine in _client._clients():
        raise Refused(f"{machine} already holds a token: revoke it first")
    if not _scope.has_board(member):
        raise Refused(f"{member!r} is no member of this board")
    if _agent_keys.mode() == _agent_keys.OFF:
        raise Refused("[agent_keys] mode is off here: a key would sign nothing in")
    low = [a.casefold() for a in agents]
    if len(set(low)) != 2:
        raise Refused("two different agents are needed")
    held = {str(e.get("agent") or "").casefold() for e in _store.listing()}
    for a in agents:
        if not a or a[0] in "-." or not all(c.isalnum() or c in "-_." for c in a):      # it names a file of the bundle
            raise Refused(f"{a!r} is no agent name (letters, digits, - _ . ; it does not start with `-` or `.`)")
        if a.casefold() in held:
            raise Refused(f"{a} already holds a key: revoke it first")
        if _scope.foreign(a):
            raise Refused(f"{a} is a session of another board")
        if not _scope.owns_agent(member, a):
            raise Refused(f"{a} is not an agent of {member}'s on this board: list it as theirs first")


def issue(machine: str, member: str, front: str, back: str, url: str, bundle: Path) -> None:
    with _client.RECORD_LOCK:
        agents = [front, back]
        _refuse_before(machine, member, agents)
        bundle.mkdir(mode=0o700)
        minted = False
        try:
            try:
                token_copy = _client.mint(machine, member)
            except _client.FormerName:
                _client._log_command_mint(machine, "former_name")
                raise
            minted = True
            _client._log_command_mint(machine)
            records = _client._clients()      # the agents go on the token's record before their keys exist, so `revoke` finds every one
            records[machine]["agents"] = agents
            _client._write_private(_client.CLIENTS, json.dumps(records, indent=1) + "\n")
            shutil.move(token_copy, bundle / "client.token")      # the server's readable copy of the token leaves with the bundle
            if not _scope.restricted(_scope.MACHINE + machine):
                raise Refused(f"{member!r} runs this instance: the token would reach every board")
            _client._write_private(str(bundle / "client.url"), url.rstrip("/") + "\n")
            for side, a in zip(_store.SIDES, agents, strict=True):
                _client._write_private(str(bundle / "agent-keys" / f"{a}.key"), _store.issue(a, machine=machine, member=member, side=side, mark=_store.VM_HELD, vm_token=records[machine]["sha256"]) + "\n")
        except BaseException:
            shutil.rmtree(bundle, ignore_errors=True)
            if minted:
                revoke(machine)
            raise


def revoke(machine: str) -> list[str] | None:
    """The agents whose keys ended with `machine`'s token; None when nothing made here names `machine`. The keys say which VM they were made for, so a `client mint --rotate` or `revoke`
    by hand, which drops the token's record of them, loses none. The keys go first: a failure leaves what names them."""
    with _client.RECORD_LOCK:
        try: record, unread = _client._clients().get(machine) or {}, None
        except _client.Unreadable as e: record, unread = {}, e      # the keys on file still name their VM
        agents = list(record.get("agents") or [])
        agents += [str(k["agent"]) for k in _store.listing() if k.get("member") and k.get("machine") == machine and k["agent"] not in agents]
        if not agents:
            if unread:
                raise unread
            return None
        for a in agents:
            _store.revoke(a)
        try:      # a record that is gone reads as an empty one, and then nothing was revoked
            _client.command_revoke(machine)
            json.loads(Path(_client.CLIENTS).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Refused(f"the keys of {', '.join(agents)} are ended, but the token of {machine} is not confirmed ended. Fix this, then run again: {type(e).__name__}: {e}") from e
        return agents


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vm/keys.py", description="Issue and revoke the sign-ins of one user VM.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("issue", help="make the VM's token and its two agents' keys, into a new private folder")
    i.add_argument("--member", required=True)
    i.add_argument("--front", required=True, help="the member's cos front agent")
    i.add_argument("--back", required=True, help="the member's cos back agent")
    i.add_argument("--url", required=True, help="the board's address as the guest reaches it")
    i.add_argument("--bundle", required=True, type=Path)
    r = sub.add_parser("revoke", help="end them all")
    for p in (i, r):
        p.add_argument("--machine", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "issue":
            issue(a.machine, a.member, a.front, a.back, a.url, a.bundle)
            print(f"issued the token of {a.machine} and the keys of {a.front}, {a.back} into {a.bundle} (not shown)")
            return 0
        ended = revoke(a.machine)
        if ended is None:
            print(f"{a.machine} holds no token made by this command: nothing was revoked", file=sys.stderr)
            return 1
        print(f"revoked the token of {a.machine} and the keys of {', '.join(ended)}")
        return 0
    except (Refused, ValueError, OSError, _store.StoreError) as e:
        print(f"vm/keys: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
