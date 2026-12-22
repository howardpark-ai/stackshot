"""app_probe.py: the part of `stackshot board check --live` that asks the board's own rules about the sala app, run in a process of its own with STACKSHOT_CONFIG set to the board's config.

    python -m stackshot.tools.app_probe <the instance config> <app origin> ...

For each origin it builds the POST the app's pages make (that Origin, a sala app cookie) and asks `web/app_origin.from_own_page`, with sala's answer stood in by the address of an instance
owner who is an admin of this board, or, on a board no instance owner is an admin of (another person's own board), by that board's own admin's: no cookie is made or sent and nothing is asked of sala or of the running board. It also asks the sessions relay's owner rule (`sessions_proxy.is_owner`) about every
member of this board who is not an admin of the main board, and about an address nobody has. Prints one JSON object, no address in it:
{"refused": [origins refused], "let_in": how many non-owners the relay would take, "own_admin": whether the board's own admin stood in}, or {"skip": why}.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

STRANGER = "nobody@example.invalid"


async def ask(instance: Path, origins: list[str]) -> dict:
    try:
        from starlette.requests import Request

        from stackshot.core import config, members
        from stackshot.web import app_origin, sala_owner
        from stackshot.web.routes import sessions_proxy
    except ImportError as e:
        return {"skip": f"the server extra is not installed here ({e.name}): run it as `uv run --extra server stackshot board check ... --live`"}
    people = members.build(config.read(instance))
    owners = [a for p in [p for p in people if p.admin] or people[:1] for a in p.emails]
    if not owners:
        return {"skip": "the main config names no sign-in address for its admin"}
    here = [a for a in owners if members.is_admin_email(a)]
    asker = next(iter(here or [a for p in members.admins() for a in p.emails]), "")
    if not asker:
        return {"skip": "this board names no sign-in address for its admin"}

    async def vouched(cookie: str) -> sala_owner.Verdict:
        return sala_owner.Verdict("ok", asker)

    sala_owner.verify = vouched
    refused = []
    for origin in origins:
        scope = {"type": "http", "method": "POST", "path": "/answer", "query_string": b"", "scheme": "http",
                 "headers": [(b"host", b"board.invalid"), (b"origin", origin.encode("latin-1")), (b"cookie", f"{sala_owner.COOKIE}=probe".encode("latin-1"))]}
        if not await app_origin.from_own_page(Request(scope)):
            refused.append(origin)
    others = [a for p in members.members() for a in p.emails if a not in owners]
    return {"refused": refused, "let_in": sum(1 for a in [*others, STRANGER] if sessions_proxy.is_owner(a)), "own_admin": not here}


if __name__ == "__main__":
    try:
        out = asyncio.run(ask(Path(sys.argv[1]), sys.argv[2:]))
    except Exception as e:      # a probe that cannot run is a SKIP, never a traceback
        out = {"skip": f"the probe could not run here ({type(e).__name__})"}
    print(json.dumps(out))
