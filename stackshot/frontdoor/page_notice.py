"""page_notice.py: the front door tells a board that a brain write changed a page's file (the caller side of the board's `POST /frontdoor/page-written`, web/page_notes.py).

After a brain tool call that changes a page's file succeeded, `DoorTool.run` starts `notify(...)` as a background task and returns the brain's reply at once. The task POSTs
{"slug", "deleted", "rename_from"} to the board the brain belongs to (the backend named like the brain's `board` label), with the board's credential and the caller's signed identity,
and gives up after `backend_timeout_seconds`. A refusal, an error or no answer is a log line and nothing else: the board keeps its own note of a write it could not commit, and its
publisher's next pass retries that (a write the board never heard of is committed by the publisher's page pass as before). With `[publish] pages` off the board's route does nothing.

`WRITES` is the table of the brain's tools that change a page's file; every other tool (reads, searches, uploads in progress) calls nothing. gbrain has no rename tool (a page is
moved by a put at the new slug and a stub at the old one), so `rename_from` is passed only when the call itself names one.
"""
from __future__ import annotations

import asyncio
import urllib.parse
from typing import Any

from stackshot.core import local_socket as _local
from stackshot.core.frontdoor_config import Backend
from stackshot.frontdoor.backend import Backends, log

PATH = "/frontdoor/page-written"      # web/page_notes.PATH (the front door does not import the board's modules)

# tool -> True when the call removes the page's file. A page's slug is the call's `slug`; `put_pages` carries a list of them.
WRITES: dict[str, bool] = {"put_page": False, "edit_page": False, "append_page": False, "add_timeline_entry": False, "restore_page": False, "delete_page": True}
BATCH = "put_pages"


def written(tool: str, args: dict[str, Any]) -> list[dict[str, Any]]:
    """The bodies to send for a successful call of `tool` with `args`: one per page the call changed; [] for a tool that changes no page file."""
    if tool == BATCH:
        slugs = [p.get("slug") for p in (args.get("pages") or []) if isinstance(p, dict)] if isinstance(args.get("pages"), list) else []
        return [{"slug": s, "deleted": False, "rename_from": ""} for s in slugs if isinstance(s, str) and s]
    slug = args.get("slug")
    if tool not in WRITES or not isinstance(slug, str) or not slug:
        return []
    old = args.get("rename_from")
    return [{"slug": slug, "deleted": WRITES[tool], "rename_from": old if isinstance(old, str) else ""}]


def board_of(backends: Backends, brain: str) -> Backend | None:
    """The board backend the brain `brain` belongs to (its `board` label names it), or None when the config has no such board."""
    b = backends.by_name.get(brain)
    t = backends.by_name.get(b.label) if b else None
    return t if t is not None and t.kind == "board" else None


async def notify(backends: Backends, brain: str, caller: str, bodies: list[dict[str, Any]]) -> None:
    """Send each body to the board of `brain` as `caller`; never raises (a failure is a log line)."""
    try:
        board = board_of(backends, brain)
        if board is None or not caller or not backends.settings.identity_secret_file or not bodies:
            return
        import httpx2 as httpx      # installed with the `server` extra, as the front door itself needs it
        u = urllib.parse.urlsplit(board.url)
        url = f"{u.scheme}://{u.netloc}{PATH}"
        limit = backends.settings.backend_timeout_seconds
        hdr, auth = backends._headers(board, caller)

        async def post() -> None:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(limit), headers=hdr, auth=auth, mounts=_local.mounts([url])) as c:
                for body in bodies:
                    r = await c.post(url, json=body)
                    if r.status_code != 200:
                        log.warning("page-written %s board=%s: status %s; the board's publisher retries from its own note", body["slug"], board.name, r.status_code)
        await asyncio.wait_for(post(), limit)
    except asyncio.TimeoutError:
        log.warning("page-written board of %s: no answer in time; the board's publisher retries from its own note", brain)
    except Exception as e:      # noqa: BLE001  (nothing here may reach the brain call's reply)
        log.warning("page-written board of %s: %s: %s; the board's publisher retries from its own note", brain, type(e).__name__, str(e)[:120])
