"""page_commit.py: commit page files a script wrote straight into the brain's working tree, as the board's page-written notice does for a write through the front door.

    stackshot page-commit --author NAME [--deleted | --rename-from OLD_SLUG] SLUG [SLUG ...]
    python -m stackshot.web.page_commit ...                                                  the same

Run on the board's own host, as the user that runs the board (over ssh from a script's helper, say), after the script wrote or removed the page files in `[paths] brain`. For each SLUG, in the order
given, it calls `page_notes.note_page_write`, the code `POST /frontdoor/page-written` runs: under `publish.pages_lock()` the SLUG's file is taken from the brain's tree and put at pages/<slug>.md of
the store clone, and `publish.publish_pages()` commits exactly that file (and, with --rename-from, the removal of OLD_SLUG's file): one commit per SLUG. Nothing else is staged: gbrain's untracked
`.gbrain-owner.json` and any other file stay as they are. No call to the front door and no identity secret: it reads the board's config (`STACKSHOT_CONFIG`) and the files of this host.

--author is the name or an alias of a member of this board (`[[members]]`), in any letter case; the commit's author is that member and their first address. A name no member has is refused.
--deleted: the SLUG's file was removed (the commit removes it from pages/). --rename-from OLD_SLUG: that page's file was moved away (the commit removes it too). Each applies to one SLUG only:
with several SLUGs they are refused.

One line per SLUG on stdout: `<slug>: committed`, `<slug>: unchanged` (the file is as committed already), `<slug>: skipped, [publish] pages is off` (nothing is written), or
`<slug>: failed: <reason>`. A failed commit keeps the same retry note as the notice does (`<state>/page-notes/`), so the publisher's next pass commits it; the other SLUGs are still tried.

Exit 0: every SLUG is committed, unchanged or skipped. 1: a SLUG failed. 2: the arguments cannot be used (no slug, a slug that is no page path, an author no member has, --deleted or
--rename-from with several SLUGs): nothing is committed."""
from __future__ import annotations

import argparse
import sys

from stackshot.core import members as _members
from stackshot.web import page_notes as _notes
from stackshot.core.text import one_line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="stackshot page-commit", description="Commit page files a script wrote straight into the brain's working tree, as the board's page-written notice does.")
    ap.add_argument("slugs", nargs="+", metavar="SLUG", help="page slugs (the file is <[paths] brain>/<slug>.md)")
    ap.add_argument("--author", required=True, metavar="NAME", help="the member the commit is made as (a name or an alias)")
    ap.add_argument("--deleted", action="store_true", help="the SLUG's file was removed (one SLUG only)")
    ap.add_argument("--rename-from", default="", metavar="OLD_SLUG", help="the page whose file was moved away: its removal goes in the same commit (one SLUG only)")
    a = ap.parse_args(argv)
    who = _members.person_of(a.author)
    if who is None:
        print(f"page-commit: {a.author!r} is no member of this board: nothing committed", file=sys.stderr)
        return 2
    if len(a.slugs) > 1 and (a.deleted or a.rename_from):
        print("page-commit: --deleted and --rename-from apply to one slug only: nothing committed", file=sys.stderr)
        return 2
    bad = [n for n in (*a.slugs, a.rename_from) if n and not _notes.slug_ok(n)]
    if bad:
        print(f"page-commit: not a page slug: {bad!r}: nothing committed", file=sys.stderr)
        return 2
    failed = 0
    for slug in a.slugs:
        res = _notes.note_page_write(slug, who.name, a.deleted, a.rename_from)
        if "error" in res:
            failed += 1
            print(f"{slug}: failed: {one_line(str(res['error']))}")
        elif res.get("skipped"):
            print(f"{slug}: skipped, {res['skipped']}")
        else:
            print(f"{slug}: {'committed' if res['committed'] else 'unchanged'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
