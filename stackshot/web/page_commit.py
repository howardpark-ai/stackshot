"""page_commit.py: commit page files a script wrote straight into the brain's working tree, as the board's page-written notice does for a write through the front door.

    stackshot page-commit --author NAME [--deleted] [--rename-from OLD_SLUG] SLUG [SLUG ...]
    python -m stackshot.web.page_commit ...                                                  the same

Run on the board's own host (over ssh from a script's helper, say), after the script wrote or removed the page files in `[paths] brain`. It calls `page_notes.note_pages_write`, the code
`POST /frontdoor/page-written` runs: under `publish.pages_lock()` each SLUG's file is taken from the brain's tree and put at pages/<slug>.md of the store clone, and `publish.publish_pages()`
commits exactly those files (and the removal of OLD_SLUG's file) in one commit. Nothing else is staged: gbrain's untracked `.gbrain-owner.json` and any other file stay as they are.
No call to the front door and no identity secret: it reads the board's config (`STACKSHOT_CONFIG`) and the files of this host.

--author is the name or an alias of a member of this board (`[[members]]`), in any letter case; the commit's author is that member and their first address. A name no member has is refused.
--deleted: the SLUGs' files were removed (the commit removes them from pages/). --rename-from OLD_SLUG: that page's file was moved away (the commit removes it too).

A failed commit keeps the same retry note as the notice does (`<state>/page-notes/`): the publisher's next pass commits it.

Exit 0: committed (the line says `committed`), or the files were as committed already (`already committed`), or `[publish] pages` is off on this board (`skipped`; nothing is written).
1: the commit failed (the error text is printed; the note stays). 2: the arguments cannot be used (no slug, a slug that is no page path, an author no member has)."""
from __future__ import annotations

import argparse
import sys

from stackshot.core import members as _members
from stackshot.web import page_notes as _notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stackshot page-commit", description="Commit page files a script wrote straight into the brain's working tree, as the board's page-written notice does.")
    ap.add_argument("slugs", nargs="+", metavar="SLUG", help="page slugs (the file is <[paths] brain>/<slug>.md)")
    ap.add_argument("--author", required=True, metavar="NAME", help="the member the commit is made as (a name or an alias)")
    ap.add_argument("--deleted", action="store_true", help="the files of the SLUGs were removed")
    ap.add_argument("--rename-from", default="", metavar="OLD_SLUG", help="the page whose file was moved away: its removal goes in the same commit")
    a = ap.parse_args(argv)
    who = _members.person_of(a.author)
    if who is None:
        print(f"page-commit: {a.author!r} is no member of this board: nothing committed", file=sys.stderr)
        return 2
    bad = [n for n in (*a.slugs, a.rename_from) if n and not _notes.slug_ok(n)]
    if bad:
        print(f"page-commit: not a page slug: {bad!r}: nothing committed", file=sys.stderr)
        return 2
    res = _notes.note_pages_write(a.slugs, who.name, a.deleted, a.rename_from)
    if "error" in res:
        print(f"page-commit: commit failed, the board retries it from the publisher's next pass: {res['error']}", file=sys.stderr)
        return 1
    if res.get("skipped"):
        print(f"page-commit: skipped, {res['skipped']}: nothing committed")
    elif res["committed"]:
        print(f"page-commit: committed {', '.join(a.slugs)} as {who.name}")
    else:
        print(f"page-commit: already committed: {', '.join(a.slugs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
