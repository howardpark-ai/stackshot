"""tools/project.py — the verbs that write a project's identity (project_verbs.py): the record first, then the page's mirror lines.

    tools/project.py --board NAME|CONFIG ...                                              any verb on another board's record: NAME is a folder of ~/.config/stackshot/boards, CONFIG the path of its stackshot.toml (the same as STACKSHOT_CONFIG; move_item.py's --from-board names a board the same way). A write verb on an ARCHIVED record, or on a key no record holds, is refused with the board it read and the other board whose record holds the key; a sub-page's key is checked against the project above it, never against its own status

    tools/project.py create NAME --scope S [--page KEY|LINK] [--make-page] [--title T]    a new project; with no --page it has no page and none is made
    tools/project.py adopt PAGE [--name N] [--scope S]                                    a project from a page that never had one: reads the page once, writes the entry (how: adopted); the page is a pointer after
    tools/project.py rename PROJECT NEW_NAME [--apply]                                    the name changes, the id stays, the old name goes to former_names: a dry run unless --apply
    tools/project.py move-page PROJECT NEW_KEY [--phase plan|copy|stub ...] [--why W]    runs rename_page.py (copy, then stub), then the record: the pointer is the new key, the old key a former key; refused (403) for a page in a shared brain
    tools/project.py set-page PROJECT --page KEY [--replace]                              points an EXISTING project at a page key (its `page` pointer and id row, nothing else; no page is made, copied or moved, no line written: `mirror` does that after); refused (409) when it has another page unless --replace (the old key goes to former_keys), (400) for an empty key, a link or a key not under the page dirs; an id row for the key whose id has no project entry (an orphan) is dropped and the answer says so; keeps an undo file
    tools/project.py language PROJECT LANG                                                the language the project's items are written in (en | ko; "" takes it off); its sub-pages follow it unless one sets its own
    tools/project.py archive PROJECT [--why W]                                            status archived (by, at, how); the page's status: line follows
    tools/project.py reopen PROJECT                                                       status active again
    tools/project.py agent-add PROJECT NAME (--front | --back) [--surface sala|slack] [--role lead|builder] [--scoped] [--member NAME] --mandate "one line"   the agent on the project's agents map in the record; refused (409) when another board lists the name: retire it there first;
                                                                                          an extra engineer is added with no --role (its role is the part of its name after the project's); --role builder is set only after the current builder is given another role (agent-role), a project has one
    tools/project.py agent-mandate PROJECT NAME --mandate "one line"                      the mandate line of an agent already on the map changed (in the record)
    tools/project.py agent-role PROJECT NAME (front|lead|builder)                         the stored role of an agent already on the map (a front agent holds front, a background agent lead or builder; one lead and one builder a project); the record only
    tools/project.py board-set (front|back|audit_agent|builder) NAME                           the agent the board itself names (its front, the session that runs its audit, the builder the audit's findings go to), stored in the project record and published in the roster; an empty NAME takes it off
    tools/project.py board-set front_agent NAME --mandate-line TEXT [--keeper]            the front's own entry (NAME is the board's front, set first): its mandate line and keeper flag, which stand for its line on the map of the project it serves
    tools/project.py agent-background PROJECT NAME                                        a listed front agent turned background in place: its keeper mark and the project's status stay
    tools/project.py agent-retire PROJECT NAME                                            the agent off the map; then the archive rule: a project left with no agent and no open item is ARCHIVED (the answer says `project KEY archived (its last agent retired)`, the record keeps the reason); a project the board's front agent is laid on is never archived by it; the front agent keeps the mark
    tools/project.py agent-move NAME --from PROJECT --to PROJECT [--from-board B] [--to-board B]   the agent's entry moved to a project of another board (or another project of this one): the same name, front flag, mandate line, role and surface, and none left on the source. The target is written first, then the entry taken off the source (the keeper and sub-page marks follow as a retire moves them; the archive rule is not applied); a failed second step takes the first back, or says the name is listed on both boards and the commands that finish it. --dry-run plans it and writes nothing. On a copy (--store, --brain or --state) a move to another board is only planned: without --dry-run it is refused, since the other board's record is the live one; on a copy a step to finish by hand is named with no command. --from-board is this call's board (the same as --board), --to-board the board that takes the agent (a folder of ~/.config/stackshot/boards or a stackshot.toml path; default: this board). Refused (409) when a board field names the agent: take the field off first
    tools/project.py agent-rename PROJECT OLD NEW                                         the entry renamed in place (the board's front, audit_agent, builder that name it follow)
    tools/project.py keeper PROJECT AGENT [--apply]                                       moves the project's keeper mark to a listed agent: a dry run unless --apply (old mark, new mark, the sessions whose roles move); --apply keeps an undo file
    tools/project.py page-keeper PAGE [PAGE ...] (--agent AGENT | --hand-back) [--apply]  sets the own keeper mark of sub-pages to a listed agent, or hands them back to the keeper above (--hand-back): a dry run unless --apply
                                                                                          (each page's old and new keeper); the pages may sit under different projects; one bad key refuses the whole call; --apply keeps an undo file
    tools/project.py mirror PROJECT [--make-page]                                         writes the page's three mirror lines (display-name:, agents:, status:) from the record again; state "retired" and nothing written when the
                                                                                          page is in a brain marked shared or [pages] copy_project_lines is false (`stackshot projects fields PROJECT` reads the record instead);
                                                                                          --make-page is not tied to that switch: a missing page is made from the template on a brain not marked shared (state "written", no copied lines), never on a shared one
    tools/project.py show PROJECT                                                         the project's entry and what the registry reads of it
    tools/project.py restore --list [--limit N]                                           the last revisions of the record file in the store's history: date and what changed in the project count
    tools/project.py restore (--from-git REV | --before DATE) [PROJECT] [--apply]         the record, or one project of it, put back from a past revision (a dry run unless --apply; an undo file is kept first)
    tools/project.py restore --undo FILE [--apply]                                        takes a restore back through the undo file it kept (a dry run unless --apply)

The keeper is a mark on one agent of the project's map (docs/projects.md). agent-add marks a project's first agent (a later one is never marked, and a project with a mark never gets a second), agent-rename makes
the mark follow the new name, and agent-retire of the marked agent moves the mark to the project's builder, else its -main agent, else clears it (said in the answer, never left naming a retired agent); the board's front agent (board-set front_agent --keeper) is not leaving, so the mark stays on it. `keeper` moves it on purpose:
it refuses (404) an agent the record does not list and (409) a retired project; it moves the one mark and never adds a second. Its --apply writes the record only (the page's mirror lines do not carry the mark), and prints the
`restore --undo FILE --apply` command that takes the change back.
`page-keeper` does the same for sub-pages: a sub-page has no entry of its own, so its mark (`page_keepers`, docs/projects.md) is written on the entry of the project above it, for every page named, in one atomic change of the
record. It refuses (400) a project's own page (`keeper` moves that mark), a page that has a `keeper:` line of its own, and an agent that is not a sala session; (404) a key that is no page under a project and an agent no
project lists; (409) a retired project (archived on this board's record; when another board's record holds it live, the refusal names that board and prints the command: `project.py --board NAME page-keeper ...`). The new record is read back before it is written: a mark the registry would not read (the page of the entry that holds it is not in the registry, say) refuses the whole call (400),
naming the page and what the registry answers instead. A page that already has the mark asked for changes nothing, and a call that changes nothing writes no file. Nothing is written when any key is refused. `--agent` takes a name; an empty one
is refused (exit 2): `--hand-back` is the way to hand pages back.

PROJECT is an id (prj_<8 hex>), a page key, a bare slug, the project's name or a former name. A sub-page is never a project: its key names the top-level project that owns it for rename and the agent
verbs, and is refused (400) by archive, reopen and move-page, which act on the whole project; the id of a sub-page is refused by every verb. Every verb is one atomic change of the record under the record's own lock (safe beside the running
server), then a write of the page's mirror through the instance's page store when the project has a page there (except `keeper`, which writes the record only); a mirror that fails is reported and the record is right already.
A page edit made by hand to one of the three mirrored lines is overwritten by the next mirror write.

restore is the one verb that changes nothing unless `--apply` is given, and it writes no page lines (run `mirror PROJECT` after if the page should follow). A restore that changes a project's status says so on a line of its own ("THIS UN-ARCHIVES IT"). It reads the store's git repository (the server
commits the record there within seconds of each change) with read-only git commands, never a checkout or a pull. REV is any git revision of that repository (a sha, `HEAD~5`, a branch, a tag);
`--before DATE` takes the last revision of the record file from before that date: YYYY-MM-DD, or YYYY-MM-DD HH:MM[:SS], read in the instance's timezone unless it names its own zone ("2026-11-08 12:00", "2026-11-08 12:00 +0900", Z or +09:00, up to +1400; a date alone is its midnight; years 1970 to 2099); anything else is refused. `--list` shows which revisions there are. With PROJECT (an id, a page key, a bare slug, the name or a
former name, looked up in that revision) only the project's entry, its row of the id table (and those of its sub-pages and former keys that are missing) and its mark come back, merged into the current
record; without it the whole file comes back as saved, and the dry run names the projects made since, which would be gone. The record is put back as it was saved: a change made after that revision is not in it.
Refused (exit 1, nothing written): a revision git does not know or one with no record file, a record at that revision that does not read, a PROJECT it does not hold, an entry that would take the page key or the name of a live
project with another id, or a page key (its page, a former key or its id row) that another live id holds, a record that is being written (its lock stays held for 5 seconds), and a store that is not in a git repository. `--apply` keeps the file as it was in `--run-dir` (default
`$XDG_DATA_HOME/stackshot-runs/project-restore/<time>/`, that is ~/.local/share/stackshot-runs/project-restore/) before it writes, and prints the `--undo` command.

    --dry-run             what would be written (the new entry, the page change in lines), and nothing is written to the record or the page
    --by LABEL            who the record names as the actor (default: `cli`)
    --json                the verb's whole answer as JSON
    --store DIR  --brain DIR  --state DIR     read and write those instead of the instance's: a COPY of the store and the pages for a dry run or a rehearsal (--state keeps the lock and
                                              temp files out of the live state dir). move-page does not run rename_page.py under these options, which read the instance's own config.

Every verb, a dry run and `show` included, runs only on the server box: the record lives there, and a copy on another box can be far behind it (a dry run plans from old state, an --apply writes it over the live record). Off the server box
(a box whose config names another server host: [release] deploy_ssh, or [server] box = false) it is refused (exit 1) with the ssh form that runs it there; `--store DIR`, a copy named on purpose, is the one way to run it elsewhere.

Exit 0 done (or nothing to do) · 1 refused or not done, the reason on stderr · 2 wrong arguments. A mirror that failed is exit 0 with the failure on stderr and in the answer: the record is right. The `mirror` verb writes only the page, so its failure is exit 1."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from stackshot.core.text import one_line

HERE = Path(__file__).resolve().parents[2]


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="project.py", description=__doc__.split("\n")[0])
    ap.add_argument("--store", metavar="DIR"); ap.add_argument("--brain", metavar="DIR"); ap.add_argument("--state", metavar="DIR")
    ap.add_argument("--board", metavar="NAME|CONFIG", default="", help="the board whose record is read and written: a folder name of ~/.config/stackshot/boards or the path of its stackshot.toml (default: $STACKSHOT_CONFIG, else the first board)")
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--json", action="store_true"); ap.add_argument("--by", default="cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("name"); c.add_argument("--scope", required=True); c.add_argument("--page", default=""); c.add_argument("--make-page", action="store_true"); c.add_argument("--title", default="")
    ad = sub.add_parser("adopt"); ad.add_argument("page"); ad.add_argument("--name", default=""); ad.add_argument("--scope", default="")
    r = sub.add_parser("rename", description="change the project's name, the id stays (a dry run unless --apply)"); r.add_argument("project"); r.add_argument("new_name")
    r.add_argument("--apply", action="store_true", help="write the change; without it the answer only says what would change")
    m = sub.add_parser("move-page"); m.add_argument("project"); m.add_argument("new_key"); m.add_argument("--phase", action="append", choices=["plan", "copy", "stub"]); m.add_argument("--why", default="")
    m.add_argument("--parent", default=""); m.add_argument("--no-agents-ok", action="store_true")
    sp = sub.add_parser("set-page", description="point an existing project at a page key (the record only; no page is made or moved). An id row for that key whose id has no project entry is dropped, and the answer says so (items stamped with it are repaired by the project-id pass); a row whose id has an entry is a 409"); sp.add_argument("project"); sp.add_argument("--page", required=True, help="the page key, <dir>/<slug>")
    sp.add_argument("--replace", action="store_true", help="also when the project has another page (the old key goes to former_keys)"); sp.add_argument("--run-dir", metavar="DIR", default="", help="where the undo copy is kept (default ~/.local/share/stackshot-runs/project-restore)")
    lg = sub.add_parser("language"); lg.add_argument("project"); lg.add_argument("lang", help="en | ko, or an empty string to take it off")
    a = sub.add_parser("archive"); a.add_argument("project"); a.add_argument("--why", default="")
    o = sub.add_parser("reopen"); o.add_argument("project")
    aa = sub.add_parser("agent-add"); aa.add_argument("project"); aa.add_argument("name"); g = aa.add_mutually_exclusive_group(required=True)
    g.add_argument("--front", action="store_true"); g.add_argument("--back", action="store_true"); aa.add_argument("--mandate", required=True); aa.add_argument("--scoped", action="store_true", help="the agent works its own item(s) only and is never picked as builder or stand-in for another one"); aa.add_argument("--surface", default="", help="where a front agent talks with him: sala (default) or slack"); aa.add_argument("--role", default="", choices=["", "lead", "builder"], help="the stored role of a background agent; leave it out for an extra engineer (its role is the part of its name after the project's), and set builder only after the current builder has another role (a project has one) (a front agent is always front)")
    am = sub.add_parser("agent-mandate"); am.add_argument("project"); am.add_argument("name"); am.add_argument("--mandate", required=True)
    aa.add_argument("--member", default="", help="the board member the agent belongs to (agent-move's own call carries it over); left out, the agent belongs to no member")
    aa.add_argument("--moving-from", metavar="CONFIG", default="", help="the stackshot.toml of the board the agent is being moved off (agent-move's own call): that board's listing of the name is no clash")
    ar = sub.add_parser("agent-retire"); ar.add_argument("project"); ar.add_argument("name"); ar.add_argument("--no-archive", action="store_true", help="skip the archive rule (agent-move's undo of a target it just added)")
    mv = sub.add_parser("agent-move", description="move an agent's entry to a project of another board: the same name, front flag, mandate line and role, none left on the source (the target is written first)"); mv.add_argument("name")
    mv.add_argument("--from", dest="project", required=True, metavar="PROJECT", help="the project that lists the agent now"); mv.add_argument("--to", dest="to_project", required=True, metavar="PROJECT", help="the project that takes it")
    mv.add_argument("--from-board", default="", metavar="NAME|CONFIG", help="the board that lists the agent now (the same as --board)"); mv.add_argument("--to-board", default="", metavar="NAME|CONFIG", help="the board that takes the agent (default: the same board)")
    ao = sub.add_parser("agent-role"); ao.add_argument("project"); ao.add_argument("name"); ao.add_argument("role", choices=["front", "lead", "builder"])
    bs = sub.add_parser("board-set", description="store the agent the board itself names: front, back (the front's own back agent), audit_agent or builder (an empty NAME takes the field off); front_agent stores the front's own entry: NAME is the front, with --mandate-line (required) and --keeper"); bs.add_argument("field", choices=["front", "back", "audit_agent", "builder", "front_agent"]); bs.add_argument("name")
    bs.add_argument("--mandate-line", default="", help="front_agent only: the front's mandate line"); bs.add_argument("--keeper", action="store_true", help="front_agent only: the front is its project's keeper")
    ab = sub.add_parser("agent-background"); ab.add_argument("project"); ab.add_argument("name")
    an = sub.add_parser("agent-rename"); an.add_argument("project"); an.add_argument("old"); an.add_argument("new")
    kp = sub.add_parser("keeper", description="move the project's keeper mark to another listed agent (a dry run unless --apply)"); kp.add_argument("project"); kp.add_argument("agent")
    kp.add_argument("--apply", action="store_true", help="write the record (keeps an undo file); without it the answer only says what would change")
    kp.add_argument("--run-dir", metavar="DIR", default="", help="where --apply keeps its undo copy (default ~/.local/share/stackshot-runs/project-restore)")
    pk = sub.add_parser("page-keeper", description="set the own keeper mark of sub-pages to a listed agent, or hand them back to the keeper above (a dry run unless --apply)"); pk.add_argument("pages", nargs="+", metavar="PAGE", help="sub-page keys, as many as wanted; they may sit under different projects")
    pg = pk.add_mutually_exclusive_group(required=True)
    pg.add_argument("--agent", default=None, help="the agent the pages are marked with (one that some project lists as a sala session)")
    pg.add_argument("--hand-back", action="store_true", help="hand the pages back to the keeper above them (their own mark goes)")
    pk.add_argument("--apply", action="store_true", help="write the record (keeps an undo file); without it the answer only says what would change")
    pk.add_argument("--run-dir", metavar="DIR", default="", help="where --apply keeps its undo copy (default ~/.local/share/stackshot-runs/project-restore)")
    mi = sub.add_parser("mirror"); mi.add_argument("project"); mi.add_argument("--make-page", action="store_true")
    sh = sub.add_parser("show"); sh.add_argument("project")
    global _RESTORE
    _RESTORE = rs = sub.add_parser("restore", description="put the record, or one project, back from a past revision of the store's git history (a dry run unless --apply)")
    rs.add_argument("project", nargs="?", default="", help="a project to restore alone (id, page key, slug or name, as that revision knows it); leave out for the whole record")
    rs.add_argument("--from-git", metavar="REV", default="", help="any git revision of the store's repository: a sha, HEAD~5, a branch or a tag")
    rs.add_argument("--before", metavar="DATE", default="", help="the last revision of the record file from before this date, in place of --from-git: YYYY-MM-DD [HH:MM[:SS]] [+0900], in the instance's timezone unless a zone is given (for example \"2026-11-08 12:00\")")
    rs.add_argument("--list", action="store_true", help="list the last revisions of the record file with date and what changed in the project count")
    rs.add_argument("--limit", type=int, default=20, help="how many revisions --list shows (default %(default)s)")
    rs.add_argument("--apply", action="store_true", help="write it (the default is a dry run that changes nothing)")
    rs.add_argument("--undo", metavar="FILE", default="", help="take back a restore through the undo.json it kept")
    rs.add_argument("--run-dir", metavar="DIR", default="", help="where --apply keeps its undo copy (default ~/.local/share/stackshot-runs/project-restore)")
    return ap


_RESTORE: argparse.ArgumentParser | None = None


def _restore_usage(a: argparse.Namespace) -> str:
    """"" when the restore arguments make sense together, else what is wrong with them."""
    if a.apply and a.dry_run:
        return "--apply and --dry-run contradict each other (restore is a dry run unless --apply)"
    if a.list:
        if a.project or a.before or a.apply or a.undo:
            return "--list takes no PROJECT, --before, --apply or --undo (it may start from --from-git REV)"
        return "" if a.limit >= 1 else "--limit is at least 1"
    if a.undo:
        if a.project or a.from_git or a.before:
            return "--undo FILE takes no PROJECT, --from-git or --before"
        return ""
    if bool(a.from_git) == bool(a.before):
        return "name the revision to restore from with --from-git REV (or --before DATE); --list shows the revisions, --undo FILE takes a restore back"
    return ""


def _copy_runner(args: list[str]) -> tuple[int, str]:
    if args and args[0] == "plan":
        return 0, "plan not run: --store/--brain/--state point at a copy, and rename_page.py reads the instance's own config"
    return 1, "rename_page.py is not run under --store/--brain/--state: it reads the instance's own config, not the copy"


WRITE_VERBS = ("agent-add", "agent-retire", "agent-move", "agent-role", "agent-mandate", "agent-background", "language", "keeper", "page-keeper", "rename", "adopt", "move-page")


def _board_config(board: str) -> str:
    """The stackshot.toml a board named as --board names it (a config path, or a folder of the boards folder); "" when there is none."""
    cand = Path(board).expanduser()
    cand = cand if cand.is_file() else Path("~/.config/stackshot/boards").expanduser() / board / "stackshot.toml"
    return str(cand) if cand.is_file() else ""


def _board_word() -> str:
    """Which board this call reads, in words: its name and the config it came from, and whether STACKSHOT_CONFIG chose it."""
    from stackshot.core import boards as _b, config as _cfg
    own = os.environ.get("STACKSHOT_CONFIG") or os.environ.get("BOARD_MCP_CONFIG")
    name = _b.main_name() or Path(str(_cfg.PATH)).parent.name
    return f"board {name!r} (config {_cfg.PATH}, " + ("chosen by STACKSHOT_CONFIG" if own else "STACKSHOT_CONFIG is not set: this is the default board, which may not be the board you mean") + ")"


def _board_arg(name: str) -> str:
    """The word --board and --to-board take for the board the roster calls `name`: its folder name where _board_config finds that board's config by it, else the config's path."""
    from stackshot.core import boards as _b
    extra = _b.main_state_board()
    for b in [x for x in _b.listing()[0] if not x.main] + ([extra] if extra else []):
        if _b.roster_name_of(b, extra) == name:
            conf = b.config or str(_b.boards_dir().parent / "stackshot.toml")
            found = _board_config(b.name)
            return shlex.quote(b.name if found and os.path.realpath(found) == os.path.realpath(conf) else conf)
    return shlex.quote(name)


def _typed(a: argparse.Namespace, board: bool) -> str:
    """The options given before the verb, each followed by a space, for a printed command: without them a copied dry run writes. --board only when `board` (a message that sets --board itself leaves the given one out)."""
    words = [w for flag, v in (("--store", a.store), ("--brain", a.brain), ("--state", a.state), ("--board", a.board if board else ""), ("--by", "" if a.by == "cli" else a.by)) if v for w in (flag, v)]
    words += [flag for flag, on in (("--dry-run", a.dry_run), ("--json", a.json)) if on]
    return "".join(shlex.quote(w) + " " for w in words)


def _planned(a: argparse.Namespace, to: str) -> str:
    """This agent-move call as a dry run, with full paths, so that it runs from any folder (--dry-run goes before the verb)."""
    from stackshot.core import config as _cfg
    words = ["project.py"] + [w for flag, v in (("--store", a.store), ("--brain", a.brain), ("--state", a.state), ("--board", str(_cfg.PATH))) if v for w in (flag, os.path.abspath(os.path.expanduser(v)))]
    words += (["--by", a.by] if a.by != "cli" else []) + (["--json"] if a.json else [])
    return shlex.join(words + ["--dry-run", "agent-move", a.name, "--from", a.project, "--to", a.to_project, "--to-board", os.path.abspath(to)])


def _elsewhere(key: str, flag: str, a: argparse.Namespace) -> str:
    """" The key is on board X's live record ..." with the command that reaches it, when another configured board holds it; "" else. Read-only, never raises."""
    from stackshot.core import boards as _b
    try:
        mine = _b.main_name()
        held = sorted(b for b, recs in _b.other_records_by_board().items() if b != mine and any(r.get("page") == key and r.get("status") != "archived" for r in recs.values()))
        if not held:
            return ""
        word = _board_arg(held[0])
    except Exception:
        return ""
    if flag == "--to-board":          # agent-move's target: STACKSHOT_CONFIG and --board name the source
        return f" The key is on the live record of board {held[0]!r}: name the target's board at the end of the same command: `project.py {_typed(a, True)}{a.cmd} ... --to-board {word}`."
    drop = ", with no --from-board" if a.cmd == "agent-move" else ""
    return f" The key is on the live record of board {held[0]!r}: run it there as `project.py --board {word} {_typed(a, False)}{a.cmd} ...`{drop} (--board goes before the verb; STACKSHOT_CONFIG set to that board's stackshot.toml does the same)."


def _keys_of(a: argparse.Namespace) -> list[tuple[str, str]]:
    """Each project key the write verb is given, with the flag that names that key's board."""
    from stackshot.projects import project_verbs as pv
    if a.cmd == "page-keeper":
        return [(k, "--board") for k in a.pages]
    keys = [(str(getattr(a, "page" if a.cmd == "adopt" else "project", "") or ""), "--board")]
    if a.cmd == "agent-move" and pv._same_config(_board_config(a.to_board) if a.to_board else "", ""):          # a target on another board is checked by its own agent-add there
        keys.append((a.to_project, "--to-board"))
    return keys


def _written(cmd: str, key: str) -> dict | None:
    """The record of the project the write verb `cmd` changes (or refuses to) when it is given `key`, None when none can be told. A sub-page's key has a registry row of its own, whose status
    says nothing about the project: page-keeper writes the nearest project above it, every other verb answers for the top-level one."""
    from stackshot.projects import project_verbs as pv
    try:
        pid = pv.page_holder(key) if cmd == "page-keeper" else pv.pid_of(key)
        return pv.one(pid or key)
    except Exception:          # a key the verb refuses for itself (a project's own page given to page-keeper, say): its own refusal says why
        return None


def archived_refusal(a: argparse.Namespace) -> str:
    """The refusal text when a write verb would change a project whose record here is ARCHIVED, else "". Reads only."""
    if a.cmd not in WRITE_VERBS:
        return ""
    for k, flag in _keys_of(a):
        rec = _written(a.cmd, k) if k else None
        if rec and rec.get("retired"):
            top = str(rec.get("key") or "")
            named = f"{k} belongs to {top}," if top and top != k.strip().strip("/").removesuffix(".md") and "/" in k else f"{k} is"
            held = _elsewhere(top or k, flag, a)
            why = f"This board's record of it takes no change.{held}" if held else "An archived project takes no change: reopen it, or name the board whose record is live."
            return f"{named} an ARCHIVED project on {_board_word()}, record {rec.get('id') or '?'}; nothing was written. {why}"
    return ""


def run(a: argparse.Namespace) -> dict:
    from stackshot.projects import project_verbs as pv
    from stackshot.service import front_turn
    front_turn.install_door()   # the verbs below refuse the front agent a background place while the board's `back` field is set
    from stackshot.router import page_debt
    io = None
    if a.cmd in ("create", "adopt", "rename", "language", "archive", "reopen", "agent-add", "agent-mandate", "agent-role", "agent-background", "agent-retire", "agent-move", "agent-rename", "keeper", "page-keeper", "mirror", "move-page"):
        io = page_debt.page_io()
    kw = {"by": a.by, "io": io}
    dry = {"dry": a.dry_run}
    if a.cmd == "create":
        return pv.create(a.name, a.scope, a.page, make_page=a.make_page, title=a.title, **kw, **dry)
    if a.cmd == "adopt":
        return pv.adopt(a.page, name=a.name, scope=a.scope, **kw, **dry)
    if a.cmd == "rename":
        a.dry_run = a.dry_run or not a.apply          # the result line and the exit code read it too
        return pv.rename(a.project, a.new_name, dry=a.dry_run, **kw)
    if a.cmd == "language":
        return pv.language(a.project, a.lang, **kw, **dry)
    if a.cmd == "set-page":
        return pv.set_page(a.project, a.page, replace=a.replace, by=a.by, run_dir=a.run_dir or None, **dry)
    if a.cmd == "move-page":
        runner = _copy_runner if (a.store or a.brain or a.state) else None
        return pv.move_page(a.project, a.new_key, phases=tuple(a.phase) if a.phase else ("copy", "stub"), why=a.why, parent=a.parent, no_agents_ok=a.no_agents_ok, runner=runner, **kw, **dry)
    if a.cmd == "archive":
        return pv.archive(a.project, why=a.why, **kw, **dry)
    if a.cmd == "reopen":
        return pv.reopen(a.project, **kw, **dry)
    if a.cmd == "agent-add":
        return pv.agent_add(a.project, a.name, a.front, a.mandate, surface=a.surface, role=a.role, moving_from=a.moving_from, scoped=getattr(a, "scoped", False), member=getattr(a, "member", ""), **kw, **dry)
    if a.cmd == "agent-move":
        to = _board_config(a.to_board) if a.to_board else ""
        on_copy = bool(a.store or a.brain or a.state)
        if on_copy and not a.dry_run and not pv._same_config(to, ""):          # the target is written by its own board's child, which reads that board's config and never the copy
            raise pv.VerbError(400, f"--store/--brain/--state name a copy, and a move to another board writes that board's live record and page: nothing was written. Plan it with `{_planned(a, to)}`, or leave those options out to move on the live records")
        return pv.agent_move(a.project, a.name, a.to_project, to_config=to, on_copy=on_copy, **kw, **dry)
    if a.cmd == "agent-mandate":
        return pv.agent_mandate(a.project, a.name, a.mandate, **kw, **dry)
    if a.cmd == "agent-role":
        return pv.agent_role(a.project, a.name, a.role, **kw, **dry)
    if a.cmd == "board-set":
        return pv.board_set(a.field, a.name, by=a.by, mandate_line=a.mandate_line, keeper=a.keeper, **dry)
    if a.cmd == "agent-background":
        return pv.agent_background(a.project, a.name, **kw, **dry)
    if a.cmd == "agent-retire":
        res = pv.agent_retire(a.project, a.name, **kw, **dry)
        if not a.dry_run and not a.no_archive and res["result"] in ("line removed", "dropped"):
            import datetime as dt
            from stackshot.core import config as _cfg
            from stackshot.projects import project_archive as arc
            from stackshot.projects import projects as prj
            pid = res["project"]
            left = len(prj._pending_all().get(pid, {}))
            today = dt.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")
            res["archive"] = arc.after_retire(io, {"id": pid, "key": res["key"] or pid}, None, today, a.by, left, prj.with_made(prj.registry()))
        return res
    if a.cmd == "agent-rename":
        return pv.agent_rename(a.project, a.old, a.new, **kw, **dry)
    if a.cmd == "keeper":
        return pv.keeper(a.project, a.agent, apply=a.apply and not a.dry_run, run_dir=a.run_dir or None, **kw)
    if a.cmd == "page-keeper":
        return pv.page_keeper(a.pages, "" if a.hand_back else a.agent, apply=a.apply and not a.dry_run, run_dir=a.run_dir or None, **kw)
    if a.cmd == "mirror":
        pid = pv.one(a.project)
        if not pid:
            raise pv.VerbError(404, f"no project {a.project!r}")
        return {"project": pid["id"], "mirror": pv.mirror(pid["id"], io, make_page=a.make_page, dry=a.dry_run)}
    if a.cmd == "restore":
        if a.list:
            return pv.restore_list(a.limit, rev=a.from_git)
        if a.undo:
            return pv.restore_undo(a.undo, apply=a.apply)
        return pv.restore(a.project, rev=a.from_git, before=a.before, apply=a.apply, by=a.by, run_dir=a.run_dir or None)
    if a.cmd == "show":
        from stackshot.projects import project_registry as pr
        pid = pv.pid_of(a.project)
        v = pr.resolve(pid) if pid else None
        rec = pv.one(pid) if pid else None
        if v is None and rec is None:
            raise pv.VerbError(404, f"no project {a.project!r}")
        return {"entry": v, "record": rec}
    raise pv.VerbError(400, f"unknown command {a.cmd}")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ap = _parser()
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if a.cmd in ("rename", "keeper", "page-keeper") and a.apply and a.dry_run:
        print(f"project {a.cmd}: --apply and --dry-run contradict each other ({a.cmd} is a dry run unless --apply)", file=sys.stderr)
        return 2
    if a.cmd == "page-keeper" and not a.hand_back and not one_line(a.agent):
        print("project page-keeper: --agent needs the name of a listed agent, and an empty name is none (to hand the pages back to the keeper above them, use --hand-back)", file=sys.stderr)
        return 2
    if a.cmd == "restore":
        bad = _restore_usage(a)
        if bad:
            _RESTORE.print_usage(sys.stderr)
            print(f"project restore: {bad}", file=sys.stderr)
            return 2
    if a.cmd == "agent-move":
        if a.from_board and a.board and a.from_board != a.board:
            print("project agent-move: --from-board and --board name the board this call reads: give one", file=sys.stderr)
            return 2
        a.board = a.board or a.from_board
        if a.to_board and not _board_config(a.to_board):
            print(f"project agent-move: no board {a.to_board!r}: it is no config file and there is no folder of that name in ~/.config/stackshot/boards", file=sys.stderr)
            return 2
    if a.board and "stackshot.core.config" in sys.modules:
        print("project: --board is read before the config; set STACKSHOT_CONFIG instead when this runs inside another program", file=sys.stderr)
        return 2
    if a.board:                              # a board named as move_item.py names one: the path of its config, or a folder of the boards folder
        cfg = _board_config(a.board)
        if not cfg:
            print(f"project {a.cmd}: no board {a.board!r}: it is no config file and there is no folder of that name in ~/.config/stackshot/boards", file=sys.stderr)
            return 2
        os.environ["STACKSHOT_CONFIG"] = cfg
    from stackshot.core import config as _cfg
    if not a.store:                          # a copy named with --store is a rehearsal on purpose; the instance's own record is read and written only where it lives
        why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/project.py", argv)
        if why:
            print(f"project {a.cmd}: {why}", file=sys.stderr)
            return 1
    for key, val in (("store", a.store), ("brain", a.brain), ("state", a.state)):
        if val:
            _cfg.CFG.setdefault("paths", {})[key] = str(Path(val).expanduser())
    from stackshot.projects import project_verbs as pv
    try:
        why = archived_refusal(a)
        if why:
            print(f"project {a.cmd}: [409] {why}", file=sys.stderr)
            return 1
        res = run(a)
    except pv.VerbError as e:
        more = ""
        if e.status == 404 and str(e.message).startswith("no project"):
            more = f" (read {_board_word()}.{_elsewhere(*next(((k, f) for k, f in _keys_of(a) if k), ('', '--board')), a)})"
        print(f"project {a.cmd}: [{e.status}] {e.message}{more}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"project {a.cmd}: the record cannot be read or written: {e}", file=sys.stderr)
        return 1
    except OSError as e:                      # an undo folder that cannot be made or written (restore --run-dir), a full disk: before the record is written
        print(f"project {a.cmd}: a file could not be read or written: {e}", file=sys.stderr)
        return 1
    m = res.get("mirror") or {}
    if res.get("warning"):
        print(f"project {a.cmd}: {res['warning']}", file=sys.stderr)
    if m.get("state") == "failed":
        print(f"project {a.cmd}: the record is right, but the page was not written: {m.get('note')}", file=sys.stderr)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    elif a.cmd in ("restore", "keeper", "page-keeper", "set-page"):
        print("\n".join(res["lines"]))
    elif a.cmd == "show":
        v, rec = res.get("entry") or {}, res.get("record") or {}
        print(f"{v.get('id') or rec.get('id')}  name {v.get('name') or rec.get('keeper') or '-'}  status {v.get('status') or rec.get('status') or '-'}  scope {v.get('scope') or rec.get('scope') or '-'}")
        print(f"page {v.get('page') or rec.get('key') or '-'}" + (f"  (found by {v['via']})" if v.get("via") else ""))
        from stackshot.projects import project_registry as pr
        for n, ag in (v.get("agents") or rec.get("agents") or {}).items():
            front = pr.agent_is_front(ag) if v.get("agents") else bool(ag.get("front"))      # the record's entry says it by its role; the project record's derived `front` is already the answer
            print(f"  {ag.get('surface') or 'front' if front else 'back '}  {n}: {ag.get('mandate_line', '')}")
    else:
        head = f"{'dry run: ' if res.get('dry') else ''}{a.cmd} {res.get('project') or ''}".strip()
        if "changed" in res:
            head += " — " + ("changed" if res["changed"] else "nothing to change")
        if m:
            head += f"; page {m.get('key') or '-'}: {m.get('state')}" + (f" ({m['note']})" if m.get("note") else "")
        print(head)
        if res.get("anchors"):                # a reopening names the anchors its archiving ended and where their restore calls are (anchor_sweep.page_reopen_note)
            print(res["anchors"])
        arc = res.get("archive") or {}
        if arc.get("archived"):               # agent-retire: the archive rule ran and archived the project; never left to be found in the record
            print(f"project {res.get('key') or res.get('project')} archived (its last agent retired); {arc.get('archive_note')}")
        elif arc.get("archive_note", "").startswith("not archived yet"):
            print(f"project {res.get('key') or res.get('project')}: {arc['archive_note']}")
        if res.get("lines"):                  # agent-add and agent-retire that move the keeper mark say who moves and what each roles.json entry does, as `keeper` does
            print("\n".join(res["lines"]))
    return 1 if a.cmd == "mirror" and m.get("state") == "failed" else 0      # `mirror` writes the page and nothing else


if __name__ == "__main__":
    sys.exit(main())
