#!/usr/bin/env python3
"""tools/release_session.py: give a session that moved to another machine its conversation id and name there. Run ON THE SERVER, under the config of the board that
serves that machine (STACKSHOT_CONFIG); it reads and writes that server's own state and no token or route reaches it.

    python3 tools/release_session.py release <session name> --to <machine>     # one session, to one machine (the name its client token has)
    python3 tools/release_session.py restore <session name>                    # undo: the saved rows come back
    python3 tools/release_session.py list                                      # the releases in force

The server refuses a moved session its id and name while the old machine's record holds them. `release` saves that record and makes its rows of this name the new
machine's (an ownership record of the name, when there is one, follows). Until `restore`, a report of the name or of its conversation ids from any other machine is
not recorded, the old one's heartbeat and hooks included. No machine gets a new right: the target is judged as before, on the records it now holds. Both commands
print the number of waiting lines of the session before and after; neither writes to a line. The fleet tool's sleep mark of a released id is not read either; the new machine's puller says when the session sleeps there.

Exit 0: done. Exit 1: refused, nothing written; or released, and the server still answers the machine NO to a claim, a report or a take. Exit 2: bad arguments."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stackshot.core import access_log as _access, config as _cfg
from stackshot.fleet import clients as _clients, inbox as _inbox, owners as _owners, sessions_registry as _sr
from stackshot.service import member_scope as _scope


def waiting(name: str, ids: list[str]) -> int:
    """How many lines wait for the session, addressed by name, permanent id or a transcript id."""
    refs = {name, *_sr.names_of(name), _sr.resolve(name) or "", *ids}
    low = {r.casefold() for r in refs if r}
    return sum(any(str(line.get(k) or "").casefold() in low for k in ("to", "uuid", "pid")) for line in _inbox._items())


def has_token(machine: str) -> bool:
    """Whether this board holds a client token of that machine."""
    try:
        entry = json.loads(Path(_cfg.secrets("clients.json")).read_text(encoding="utf-8")).get(machine)
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(entry, dict) and bool(entry.get("sha256"))


def verdict(name: str, ids: list[str], machine: str) -> bool:
    """What the server answers that machine now, for each id its record holds. → False when any answer is no."""
    who, every = _scope.MACHINE + machine, True
    for sid in sorted(set(ids) & set(_clients.sessions_on(machine))):
        answers = {"claim": _scope.may_claim(who, sid), "report": _scope.may_report(who, sid, name), "take": _scope.may_take(who, sid, name)}
        print(f"  {sid} on {machine}: " + ", ".join(f"may {k}: {'yes' if v else 'NO'}" for k, v in answers.items()))
        every = every and all(answers.values())
    return every


def _release(args: argparse.Namespace) -> int:
    name = args.name.strip()
    if not has_token(args.to):
        raise ValueError(f"this board holds no client token of the machine {args.to}")
    ids = _sr.transcripts(name)
    ids = sorted({*ids, *(u for u, s in _clients.load()["sessions"].items() if str(s.get("name") or "").casefold() == name.casefold())})
    print(f"waiting lines before: {waiting(name, ids)}")
    _owners.check()      # a record that cannot be read stops the release before anything is written
    pin = _clients.release(name, args.to, ids)
    was = _owners.reassign(pin["name"], args.to)
    if was:
        _clients.note_owner(pin["name"], was)
    _access.event("session_release", detail={"name": pin["name"], "to": args.to, "ids": pin["ids"]})
    print(f"released {pin['name']} to {args.to}: {len(pin['rows'])} row(s) saved and moved" + (f"; the ownership record named {was}" if was else ""))
    taken = verdict(pin["name"], pin["ids"], args.to)
    print(f"waiting lines after: {waiting(name, ids)}")
    print(f"undo: python3 tools/release_session.py restore {pin['name']}")
    if not taken:
        print(f"the release is in force, but {args.to} is still refused (a NO above)", file=sys.stderr)
        return 1
    return 0


def _restore(args: argparse.Namespace) -> int:
    pin = _clients.load().get("released", {}).get(args.name.strip().casefold())
    if pin is None:
        raise ValueError(f"{args.name} is not released")
    print(f"waiting lines before: {waiting(pin['name'], pin['ids'])}")
    pin = _clients.restore(pin["name"])
    if pin.get("owner"):
        _owners.reassign(pin["name"], pin["owner"])
    _access.event("session_restore", detail={"name": pin["name"], "from": pin["to"], "ids": pin["ids"]})
    print(f"restored {pin['name']}: {len(pin['rows'])} row(s) back as they were before the release to {pin['to']}")
    print(f"waiting lines after: {waiting(pin['name'], pin['ids'])}")
    return 0


def _list(args: argparse.Namespace) -> int:
    pins = _clients.load().get("released", {})
    for pin in pins.values():
        print(f"{pin['name']}\tto {pin['to']}\tsince {pin['at']}\t{len(pin['rows'])} saved row(s)")
    if not pins:
        print("no session is released")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="release_session.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("release", help="give one session to one machine")
    r.add_argument("name")
    r.add_argument("--to", required=True, help="the machine, as its client token is named")
    r.set_defaults(run=_release)
    u = sub.add_parser("restore", help="undo a release")
    u.add_argument("name")
    u.set_defaults(run=_restore)
    sub.add_parser("list", help="the releases in force").set_defaults(run=_list)
    args = ap.parse_args(argv)
    if not _clients.STATE.is_file():
        print(f"refused: no client record at {_clients.STATE}: run this on the server, under the board's STACKSHOT_CONFIG", file=sys.stderr)
        return 1
    print(f"client record: {_clients.STATE}")
    try:
        return args.run(args)
    except (ValueError, _owners.Unreadable) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
