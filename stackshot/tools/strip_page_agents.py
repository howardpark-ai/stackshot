"""tools/strip_page_agents.py — take the `agents:` block out of the project pages' front matter, once the project record holds the agents; dry run unless --apply.

A project page used to carry a copy of the project's agents (an `agents:` map, with a `background:` sub-map). The project record is the one store now, and the board's roster is built from it,
so the page's copy is dead weight and a second place that can disagree. This removes just that block from each page and leaves every other byte of the page as it was: the other front matter
lines, the body and the timeline are never touched.

  tools/strip_page_agents.py                     every board (this one and the other boards of [board_create] boards_dir): per page what would be removed, then the counts; changes nothing
  tools/strip_page_agents.py --board NAME        one board only (`main` is this machine's own config; any other name is a folder of the boards folder); pages of the other boards are never read
  tools/strip_page_agents.py --apply             write: one put per page with the revision read, then the page is read back and must have no `agents:` block and every other line and the body as before
  tools/strip_page_agents.py --seed              with --apply, first list in the record the agents the page names and the record's entry lacks (the record's own agent_add, which writes no page)
  tools/strip_page_agents.py --json              the result as one JSON object
  tools/strip_page_agents.py KEY ...             only these pages (full keys, e.g. projects/foo)
  tools/strip_page_agents.py --drop-unlisted KEY ...   strip a page whose block names only agents the record does not list at all (old session names), without listing them in the record; the pages must be named

A page is stripped only when the record already lists every agent its map names (by name, case aside). A page whose project has no record entry, or whose entry lists fewer agents, is skipped and
named, with the missing agents; `--seed` adds them to the record first. `--seed` does it only for a project that has its own page: the agents of a sub-page are never added to the project above, so a
sub-page that names an agent the project's record lacks is skipped whatever the flags. `--drop-unlisted` is for a page whose block holds only old or renamed names while the record, the truth, holds the new ones: such a page is stripped and the dead names are not seeded (it cannot be used with --seed,
and it needs the pages named). Every name of the block must be one the record's project lacks, and none may be a live session (`sala sessions --json`), an alias of a session that is not an agent of the page's own
project, listed as an agent of another project of the record, or held on another board; one such name skips the page with the name and the reason, and so does a sala that cannot be read. A block that has even one name
the record lists is skipped as without the flag. A dry run prints the names it would drop, never the mandate text. A page in a brain marked shared is skipped (stackshot writes nothing there). A page with no `agents:` block is left alone
and only counted. A page changed by someone else between the read and the put is refused by the page store's revision check and reported as failed: nothing is overwritten.

Idempotent: a second run finds no block and changes nothing.

Each board is a process of its own on that board's config (the page store and the record are the config's), so one board's pages are never mixed with another's. The record lives on the server box: off it the
tool is refused (exit 1) with the line that runs it there. Stdlib plus the repo's modules, Python 3.11+. Exit 0; 1 when a page failed or a board could not be run; 2 for a bad argument."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import re
import sys
from typing import Any

from stackshot.core import boards as _boards  # noqa: E402
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.core import proc as _proc  # noqa: E402
from stackshot.projects import brains as _brains  # noqa: E402
from stackshot.projects import pages as _pages  # noqa: E402
from stackshot.projects import project_registry as _pr  # noqa: E402
from stackshot.projects import project_verbs as _pv  # noqa: E402
from stackshot.projects import projects as _prj  # noqa: E402
from stackshot.router import page_debt as _page_debt  # noqa: E402

BY = "strip_page_agents"
STRIP, STRIPPED, SKIPPED, FAILED = "strip", "stripped", "skipped", "failed"      # a page's state: would be stripped (dry run) / stripped and read back / left alone, with the reason / not done, with the reason
_HEAD = re.compile(r"^agents:(\s|$)")


def block_of(content: str) -> tuple[list[str], int, int, int] | str:
    """(the page's lines, the end of its front matter, the first and the one-past-last line of its `agents:` block) or, when there is none, "" ; else why the block cannot be told (a string that starts with "!")."""
    lines = str(content).split("\n")
    if not lines or lines[0].strip() != "---":
        return ""
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return "!the page's front matter is not closed"
    heads = [i for i in range(1, end) if _HEAD.match(lines[i])]
    if not heads:
        return ""
    if len(heads) > 1:
        return "!the page has more than one agents: key"
    a = heads[0]
    b = a + 1
    while b < end and (not lines[b].strip() or lines[b][:1] in (" ", "\t")):
        b += 1
    while b > a + 1 and not lines[b - 1].strip():
        b -= 1                                      # blank lines after the block belong to what follows it
    return lines, end, a, b


def strip_text(content: str) -> tuple[str | None, str]:
    """The page's text without its `agents:` block and with every other byte as it was → (new_text, "") ; (content, "none") when it has no block ; (None, why) when the block cannot be taken out in place.
    The edited page must read back with no `agents` key and every other front matter key as before: a shape this does not understand is never guessed at."""
    got = block_of(content)
    if got == "":
        return content, "none"
    if isinstance(got, str):
        return None, got[1:]
    lines, _end, a, b = got
    out = "\n".join(lines[:a] + lines[b:])
    fm0, fm1 = _pages.frontmatter_text(content), _pages.frontmatter_text(out)
    if "agents" in fm1:
        return None, "the page's agents block has a shape this cannot take out in place: edit the page by hand"
    if {k: v for k, v in fm0.items() if k != "agents"} != fm1:
        return None, "the edited page's other front matter lines would change: edit the page by hand"
    return out, ""


def _body(content: str) -> str:
    lines = str(content).split("\n")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None) if lines and lines[0].strip() == "---" else None
    return "\n".join(lines[end + 1:] if end is not None else lines).rstrip()


def read_back_problem(before: str, after: str | None) -> str:
    """"" when the page as the store now gives it has no agents block, every other front matter line it had and the same body (the store may stamp keys of its own and trim trailing blank lines), else why not."""
    if after is None:
        return "the page could not be read back"
    fm0, fm1 = _pages.frontmatter_text(before), _pages.frontmatter_text(after)
    if "agents" in fm1:
        return "the agents block is still on the page"
    if {k: v for k, v in fm0.items() if k != "agents"} != {k: v for k, v in fm1.items() if k in fm0}:
        return "another front matter line is not as it was"
    if _body(before) != _body(after):
        return "the page's body is not as it was"
    return ""


def page_names(content: str) -> tuple[list[str], dict[str, str], set[str]]:
    """(the names in the page's map in order, name → mandate, the background ones)."""
    flat, back = _pages.split_agents(_pages.frontmatter_text(content).get("agents"))
    return list(flat), flat, set(back)


def record_names(key: str) -> tuple[set[str], str]:
    """(the casefolded names the record lists for the project of page `key`, how the record reaches it: "page" its own entry, "sub_page" the project above, "" none)."""
    v = _pr.resolve(key)
    if v is None:
        return set(), ""
    return {str(n).casefold() for n in (v.get("agents") or {})}, str(v.get("via") or "")


class DropGuard:
    """What --drop-unlisted checks a dead name against: `rows` = the rows of `sala sessions --json` (None when sala cannot be read: then nothing is known and every name is refused),
    `elsewhere` = the casefolded names another board's roles file holds. `refusals(key, names)` → one line per name that must not be dropped, [] when all may go."""
    def __init__(self, rows: list[dict[str, Any]] | None, elsewhere: set[str]):
        self.rows, self.elsewhere = rows, {str(n).casefold() for n in elsewhere}

    def refusals(self, key: str, names: list[str]) -> list[str]:
        if self.rows is None:
            return ["sala cannot be read, so a live session cannot be ruled out"]
        own = {str(n).casefold() for n in ((_pr.resolve(key) or {}).get("agents") or {})}
        listed = {str(n).casefold() for e in _pr.entries().values() for n in (e.get("agents") or {})}
        live = {str(r["name"]).casefold() for r in self.rows if isinstance(r, dict) and r.get("name")}
        alias_of = {str(a).casefold(): str(r["name"]) for r in self.rows if isinstance(r, dict) and r.get("name") for a in (r.get("aliases") or []) if isinstance(a, str)}
        out = []
        for n in names:
            c = n.casefold()
            if c in live:
                out.append(f"{n} is a live session")
            elif c in alias_of and alias_of[c].casefold() not in own:
                out.append(f"{n} is an alias of {alias_of[c]}, which is not an agent of this project")
            elif c in listed:
                out.append(f"{n} is listed in the record of another project")
            elif c in self.elsewhere:
                out.append(f"{n} is held on another board")
        return out


def drop_guard() -> DropGuard:
    from stackshot.anchors import anchors as _anc
    try:
        elsewhere = set(_boards.other_roles()[0])
    except Exception:  # noqa: BLE001 — a board that cannot be read adds nothing; the others' names still count
        elsewhere = set()
    return DropGuard(_anc.sala_rows(), elsewhere)


def work_page(io: Any, key: str, content: str, rev: str, reg: dict, apply: bool, seed: bool, drop: DropGuard | None = None) -> dict[str, Any]:
    """One page that has an agents block → its result {key, state, detail, agents, missing, seeded}. `drop` (--drop-unlisted): a page whose every name the record lacks is stripped without listing them, if the guard allows."""
    names, mand, back = page_names(content)
    res: dict[str, Any] = {"key": key, "state": STRIP, "detail": "", "agents": names, "missing": [], "seeded": []}
    fm = _pages.frontmatter_text(content)
    note = "; the page has a keeper: line, which is read against the project's agents" if str(fm.get("keeper") or "").strip() else ""
    why = _brains.shared_refusal(key)
    if why:
        return {**res, "state": SKIPPED, "detail": "its brain is marked shared: stackshot writes nothing there"}
    check = getattr(io, "cannot_write", None)      # asked before --seed writes the record; the gbrain store has no such answer and says so at the put
    if check and (why := check(key)):
        return {**res, "state": FAILED, "detail": f"this page cannot be written: {why}"}
    new, bad = strip_text(content)
    if new is None:
        return {**res, "state": FAILED, "detail": bad}
    have, via = record_names(key)
    res["missing"] = [n for n in names if n.casefold() not in have]
    if res["missing"] and drop is not None and len(res["missing"]) == len(names):
        bad = drop.refusals(key, names)
        if bad:
            return {**res, "state": SKIPPED, "detail": "not dropped: " + "; ".join(bad) + note}
        res["detail"] = f"drops names the record does not list (no live session, no other project's): {', '.join(names)}"
        res["missing"] = []
    elif res["missing"]:
        own = via == "page"
        sub = via == "sub_page" or (not via and _prj.is_sub_page(key, reg))
        if not seed or sub:
            where = ("it has no record entry" if not via else f"its project's record entry lists {len(names) - len(res['missing'])} of its {len(names)} agents")
            return {**res, "state": SKIPPED, "detail": f"{where}; missing from the record: {', '.join(res['missing'])}" + ("; a sub-page's agents are never added to the project above, list them there by hand" if sub and seed else ("; --seed lists them" if not seed else "")) + note}
        if not apply:
            res["detail"] = f"would list in the record first: {', '.join(res['missing'])}" + ("" if own else " (the record has no entry yet: the first one makes it from the page)")
        else:
            for n in list(res["missing"]):
                try:
                    _pv.agent_add(key, n, n not in back, mand.get(n, ""), by=BY, io=io, mirror_now=False)
                except _pv.VerbError as e:
                    return {**res, "state": FAILED, "detail": f"could not list {n} in the record: {str(e)[:160]}"}
                except Exception as e:  # noqa: BLE001 — the class only: the message may hold a path
                    return {**res, "state": FAILED, "detail": f"could not list {n} in the record ({type(e).__name__})"}
                res["seeded"].append(n)
            have, _via = record_names(key)
            res["missing"] = [n for n in names if n.casefold() not in have]
            if res["missing"]:
                return {**res, "state": FAILED, "detail": f"the record still lacks {', '.join(res['missing'])} after listing them"}
    if not apply:
        res["detail"] = (res["detail"] or "the record lists every agent") + note
        return res
    st, put_note = _page_debt.put_state(io.put(key, new, rev))
    after, _rev = io.get(key)
    if st != "ok" and not (st == "unknown" and after is not None and read_back_problem(content, after) == "" and after != content):
        return {**res, "state": FAILED, "detail": ("the page changed since it was read (or the store refused it): nothing was written; " if st == "refused" else "the put did not finish: ") + put_note[:120]}
    problem = read_back_problem(content, after)
    if problem:
        return {**res, "state": FAILED, "detail": f"written, but the read-back says: {problem}"}
    return {**res, "state": STRIPPED, "detail": ("listed in the record first: " + ", ".join(res["seeded"]) if res["seeded"] else res["detail"] or "the record lists every agent") + note}


def run_here(apply: bool, seed: bool, only: list[str], drop: bool = False) -> dict[str, Any]:
    """The pages of this process's own board (its config's page store and record) → {board, apply, pages: [result], counts}."""
    if seed:
        from stackshot.service import front_turn
        front_turn.install_door()   # agent_add refuses the front agent a background place while the board's `back` field is set
    guard = drop_guard() if drop else None
    io = _page_debt.page_io()
    reg_raw = _prj.registry_raw()
    fms = _pages.read_pages()[0]     # the pages themselves: no registry row holds a page's block
    keys = sorted(k for k, fm in fms.items() if k in reg_raw and _pages.split_agents(fm.get("agents"))[0] and (not only or k in only))
    out: list[dict[str, Any]] = []
    no_block = unread = 0
    for k in keys:
        content, rev = io.get(k)
        if content is None or not rev:
            unread += 1
            out.append({"key": k, "state": FAILED, "detail": "the page store did not give the page", "agents": [], "missing": [], "seeded": []})
            continue
        if block_of(content) == "":
            no_block += 1
            continue
        out.append(work_page(io, k, content, rev, reg_raw, apply, seed, guard))
    counts = {s: sum(1 for r in out if r["state"] == s) for s in (STRIP, STRIPPED, SKIPPED, FAILED)}
    counts["no_block"] = no_block
    return {"board": "", "apply": apply, "pages": out, "counts": counts}


def lines_of(res: dict[str, Any]) -> list[str]:
    out = []
    for r in res["pages"]:
        word = {STRIP: "strip   ", STRIPPED: "stripped", SKIPPED: "skip    ", FAILED: "FAILED  "}[r["state"]]
        names = f"  agents: {', '.join(r['agents'])}" if r["agents"] else ""
        out.append(f"{word} {r['key']}{names}" + (f"  → {r['detail']}" if r["detail"] else ""))
    c = res["counts"]
    out.append(f"{c[STRIPPED] if res['apply'] else c[STRIP]} {'stripped' if res['apply'] else 'to strip'}, {c[SKIPPED]} skipped, {c[FAILED]} failed, {c['no_block']} without an agents block" + ("" if res["apply"] else "  (dry run: --apply writes)"))
    return out


def run_board(b: _boards.Board, apply: bool, seed: bool, only: list[str], drop: bool = False) -> dict[str, Any]:
    """One board in a child process on its own config (the page store, the record and the brains are the config's)."""
    argv = [sys.executable, _os.path.abspath(__file__), "--here", "--json"] + (["--apply"] if apply else []) + (["--seed"] if seed else []) + (["--drop-unlisted"] if drop else []) + only
    env = {**_os.environ, **({"STACKSHOT_CONFIG": b.config} if b.config else {})}
    r = _proc.run(argv, text=True, env=env, timeout=3600)
    try:
        res = json.loads(r.stdout)
        res["board"] = b.name
        return res
    except ValueError:
        tail = (r.stderr.strip().splitlines() or [""])[-1][:300]
        return {"board": b.name, "apply": apply, "pages": [], "counts": {STRIP: 0, STRIPPED: 0, SKIPPED: 0, FAILED: 0, "no_block": 0}, "error": f"exit {r.returncode}: {tail}"}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("keys", nargs="*", help="only these pages (full keys)")
    ap.add_argument("--board", default="", metavar="NAME", help="one board only (`main` is this config's own; another name is a folder of the boards folder); default: every board")
    ap.add_argument("--apply", action="store_true", help="write (default: list only)")
    ap.add_argument("--seed", action="store_true", help="first list in the record the agents it lacks (only with --apply writes; a dry run says what it would list)")
    ap.add_argument("--drop-unlisted", action="store_true", help="strip a named page whose block names only agents the record does not list (old session names), without listing them; refused for a live session, an alias, a name another project or board holds")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--here", action="store_true", help="the board of this process's own config only (what each board's child process runs)")
    a = ap.parse_args(argv)
    if a.drop_unlisted and a.seed:
        ap.error("--drop-unlisted and --seed cannot go together: --seed lists the page's names in the record, --drop-unlisted is for names that must not be listed")
    if a.drop_unlisted and not a.keys:
        ap.error("--drop-unlisted needs the pages to strip named (full keys, e.g. projects/foo)")
    if a.here:
        why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/strip_page_agents.py", argv)      # the record lives on the server box: a copy elsewhere may be far behind it
        if why:
            print(f"strip_page_agents: {why}", file=sys.stderr)
            return 1
        res = run_here(a.apply, a.seed, a.keys, a.drop_unlisted)
        if a.json:
            print(json.dumps(res))
        else:
            print("\n".join(lines_of(res)))
        return 1 if res["counts"][FAILED] else 0
    listed, unreadable = _boards.listing()
    boards = [b for b in listed if not a.board or b.name.casefold() == a.board.casefold()]
    if a.board and not boards:
        print(f"strip_page_agents: no board {a.board!r}; the boards are: {', '.join(b.name for b in listed)}", file=sys.stderr)
        return 2
    for name, why in unreadable:
        if not a.board or name.casefold() == a.board.casefold():
            print(f"strip_page_agents: board {name} cannot be read ({why})", file=sys.stderr)
    results = [run_board(b, a.apply, a.seed, a.keys, a.drop_unlisted) for b in boards]
    totals = {k: sum(r["counts"][k] for r in results) for k in (STRIP, STRIPPED, SKIPPED, FAILED, "no_block")}
    broken = [r["board"] for r in results if r.get("error")]
    if a.json:
        print(json.dumps({"boards": results, "totals": totals}, indent=1))
    else:
        for r in results:
            print(f"== board {r['board']} ==")
            print(r["error"] if r.get("error") else "\n".join(lines_of(r)))
        print(f"all boards: {totals[STRIPPED] if a.apply else totals[STRIP]} {'stripped' if a.apply else 'to strip'}, {totals[SKIPPED]} skipped, {totals[FAILED]} failed, {totals['no_block']} without an agents block"
              + (f"; {len(broken)} board(s) could not be run: {', '.join(broken)}" if broken else ""))
    return 1 if totals[FAILED] or broken else 0


if __name__ == "__main__":
    sys.exit(main())
