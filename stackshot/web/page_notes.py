"""page_notes.py (web): the board's side of a brain write: a page was put, edited, deleted or renamed through the front door, so its file under pages/ is committed with the signed-in person as author.

`note_page_write(slug, person, deleted=False, rename_from="")` is what the front door tells the board after a brain write succeeded (door-internal: no MCP tool, no tool text, nothing a session sees). Under
`publish.pages_lock()` it takes the page's file from gbrain's working tree (`[paths] brain`; a page whose file is not there yet is read with `get_page` and written), puts it at pages/<slug>.md of the store
clone (the same file when `[paths] brain` is that folder), and calls `publish.publish_pages()` for exactly the files the write touched: the slug, and `rename_from`'s file removed. One call, one commit.
`deleted` removes the slug's file. Returns {"committed": True | False} (False: the files are as committed already, or [publish] pages is off, which writes no note), or {"error": text} for a commit that
failed; the note of that write (who, which pages, why) then stays in `<state>/page-notes/` and `retry()` runs it again, from the publisher's next pass (`publish._publish_now`), until it commits.

`note_pages_write(slugs, ...)` is the same for several pages in one commit; `stackshot page-commit` (web/page_commit.py) calls it on the board's host for a page a script wrote straight into the brain's tree.

HTTP: `POST /frontdoor/page-written`, JSON {"slug", "deleted", "rename_from"}, with the front door's signed identity header (`behind_door.check`, the same one the MCP path takes); the identity names the
author. Only on a board whose `[behind_frontdoor]` has `identity_secret_file`; a request without a verified identity is 403. 200 with the result above; 503 with {"error"} for a failed commit."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from stackshot.core import behind_door as _door
from stackshot.core import behind_door_settings as _door_settings
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import members as _members
from stackshot.projects import pages as _pages
from stackshot.web import publish as _pub

PATH = "/frontdoor/page-written"
_SLUG = re.compile(r"[^\x00-\x1f\x7f/\\][^\x00-\x1f\x7f\\]*")        # a slug is a relative path of non-empty parts; publish_pages() refuses the rest again


def _dir() -> Path:
    return _cfg.state("page-notes")


def _file(slug: str) -> str:
    """The text of the page `slug` as gbrain's working tree holds it; else what `get_page` says. CommitFailed when neither has it yet (the note stays, the next pass looks again)."""
    f = Path(_pages.BRAIN) / f"{slug}.md"
    try:
        return f.read_text(encoding="utf-8")
    except OSError:
        from stackshot.projects import rename_page as _rp
        text = _rp.get(slug)[0]
        if text is None:
            raise _pub.CommitFailed(f"page {slug}: no file in the brain's working tree and get_page has none yet")
        return text


def slug_ok(n: str) -> bool:
    """Is `n` a page slug the board will commit: a relative path of non-empty parts, none of them `.` or `..`."""
    return bool(_SLUG.fullmatch(n)) and not any(p in ("", ".", "..") for p in n.split("/"))


def _run(slugs: list[str], person: str, email: str, deleted: bool, rename_from: str) -> dict[str, Any]:
    names = [n for n in (*slugs, rename_from) if n]
    out = _pub.REPO / _pub.PAGES_REL
    try:
        with _pub.pages_lock():
            for n in names:
                gone = deleted or n == rename_from
                if gone:
                    (out / f"{n}.md").unlink(missing_ok=True)
                    continue
                text = _file(n)
                dest = out / f"{n}.md"
                if not (dest.is_file() and dest.read_text(encoding="utf-8") == text):
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(text, encoding="utf-8")
            return {"committed": _pub.publish_pages([f"{n}.md" for n in names], person, email)}
    except (_pub.CommitFailed, OSError) as e:
        return {"error": str(e)}


def note_page_write(slug: str, person: str, deleted: bool = False, rename_from: str = "") -> dict[str, Any]:
    """Commit the page `slug` (and the removal of `rename_from`'s file) as `person`'s write. See the module text."""
    return note_pages_write([slug], person, deleted, rename_from)


def note_pages_write(slugs: list[str], person: str, deleted: bool = False, rename_from: str = "") -> dict[str, Any]:
    """`note_page_write` for several pages: all of `slugs` (and the removal of `rename_from`'s file) in one commit, as `person`'s write; `stackshot page-commit` calls it."""
    slugs = list(slugs)
    if not _pub._pages_on():
        return {"committed": False, "skipped": "[publish] pages is off"}
    if not all(slug_ok(n) for n in (*slugs, rename_from) if n):
        return {"error": f"page slug refused: {[*slugs, rename_from]!r}"}      # nothing to retry, so no note
    who = _members.person_of(person)
    email = who.emails[0] if who and who.emails else ""
    note = _dir() / (hashlib.sha1("\0".join([*slugs, rename_from]).encode()).hexdigest()[:20] + ".json")
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps({"slug": slugs[0] if slugs else "", "slugs": slugs, "person": who.name if who else person, "email": email, "deleted": bool(deleted), "rename_from": rename_from}), encoding="utf-8")
    res = _run(slugs, who.name if who else person, email, bool(deleted), rename_from)
    if "error" in res:
        rec = json.loads(note.read_text(encoding="utf-8")); rec["error"] = res["error"]
        note.write_text(json.dumps(rec), encoding="utf-8")
    else:
        note.unlink(missing_ok=True)
    return res


def retry() -> int:
    """Run every note a failed commit left, once each; the number that committed or were as committed already. The publisher's pass calls it; a note that fails again stays."""
    done = 0
    for note in sorted(_dir().glob("*.json")) if _pub._pages_on() else []:
        try:
            r = json.loads(note.read_text(encoding="utf-8"))
            res = _run(r.get("slugs") or [r["slug"]], r["person"], r.get("email", ""), bool(r.get("deleted")), r.get("rename_from", ""))
        except (OSError, ValueError, KeyError):
            continue
        if "error" not in res:
            note.unlink(missing_ok=True); done += 1
    return done


def make():
    async def page_written(request: Request) -> Response:
        res = _door.check(request.headers.get(_ident.HEADER))
        if not res.who:
            return JSONResponse({"error": res.refusal}, status_code=403)
        try:
            body = await request.json()
            slug, deleted, old = body["slug"], body.get("deleted", False), body.get("rename_from") or ""
            if not isinstance(slug, str) or not isinstance(old, str) or not isinstance(deleted, bool):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return JSONResponse({"error": 'body is JSON {"slug": text, "deleted": bool, "rename_from": text}'}, status_code=400)
        out = await run_in_threadpool(note_page_write, slug, res.who, deleted, old)
        return JSONResponse(out, status_code=503 if "error" in out else 200, headers={"Cache-Control": "no-store"})
    return page_written


def register(mcp: Any) -> None:
    """Add the route on a board that checks the front door's signed identity; otherwise there is none."""
    if _door_settings.settings().identity:
        mcp.custom_route(PATH, methods=["POST"])(make())
