#!/usr/bin/env python3
"""Scenario test: docs/board-kinds.md says what the code does about a board's kind.

Covers: the page names the kind words the code holds (`BOARD_KINDS` in core/config.py) and the setting (`[board] kind`); the example config's own default is the
word the page names as the default, and `board-create` defaults to it; the page carries one table of four cases (no kind, personal with one member, personal with two,
shared with two), and each row's result is what `board_kind` gives for that board's settings and members, called as the code calls it; the table has exactly those
four rows; the page says plainly that a personal board's agent writing to a shared board is a written rule only; the configuration page links the page and the docs
index lists it, and the page links resolve.

    tests/run-suite board_kinds_doc   -> exit 0 / 1"""
import os, pathlib, re, sys, tomllib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _docs

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import config as cfg

PAGE = _docs.page("board-kinds")
MEMBERS = {1: [{"name": "Ann", "emails": ["ann@example.com"]}], 2: [{"name": "Ann", "emails": ["ann@example.com"]}, {"name": "Bo", "emails": ["bo@example.com"]}]}


def table(text):
    """The rows of the page's case table: (kind cell, member count, result) with the backticks taken off."""
    rows = []
    for ln in text.split("\n"):
        cells = [c.strip().strip("`") for c in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and len(cells) == 3 and cells[1].isdigit():
            rows.append((cells[0], int(cells[1]), cells[2]))
    return rows


def code_result(kind_cell, n, cfgdict=None):
    """What board_kind says for a board with this `[board] kind` cell and n members."""
    board = {} if kind_cell == "none" else {"kind": kind_cell}
    return cfg.board_kind({"board": board, "members": MEMBERS[n]})


# the words and the setting
check("the code's kinds are personal and shared", tuple(cfg.BOARD_KINDS) == ("personal", "shared"), cfg.BOARD_KINDS)
for w in cfg.BOARD_KINDS: check(f"the page names the kind word {w}", f"`{w}`" in PAGE)
check("the page names the setting [board] kind", "`kind`" in PAGE and "`[board]`" in PAGE and "stackshot.toml" in PAGE)
check("the page names the function that decides", "`board_kind`" in PAGE and "stackshot/core/config.py" in PAGE and callable(cfg.board_kind))

# the default
example = tomllib.loads((pathlib.Path(STACK) / "stackshot.example.toml").read_text(encoding="utf-8"))["board"]["kind"]
check("the example config's kind is the word the code gives for no kind", example == cfg.kind_of(None) == "shared", example)
check("the page names that default", re.search(r"default is `%s`" % example, PAGE) is not None)
cli = (pathlib.Path(STACK) / "stackshot" / "cli.py").read_text(encoding="utf-8")
check("board-create defaults to the same word", re.search(r'--kind", choices=\("shared", "personal"\), default="%s"' % example, cli) is not None)
check("the page says a bad word or no kind counts as shared", "neither word, counts as shared" in PAGE and cfg.kind_of("family") == "shared" and cfg.kind_of(None) == "shared")

# the four cases
rows = table(PAGE)
check("the table has the four cases, in this order", [(k, n) for k, n, _ in rows] == [("none", 1), ("personal", 1), ("personal", 2), ("shared", 2)], rows)
for k, n, want in rows:
    got = code_result(k, n)
    check(f"table: kind {k}, {n} member(s) counts as {want}, and the code says {got}", got == want, (k, n, want, got))
check("the table's results are only the code's kind words", all(r in cfg.BOARD_KINDS for _, _, r in rows), rows)

# what is only written
check("the page says plainly that a personal board's agent writing to a shared board is a written rule only", "a personal board's agent writing to a shared board is a written rule only" in PAGE)
check("the page keeps its enforced list and its written-only list", "Enforced by code today:" in PAGE and "Only a written rule, with no check in code:" in PAGE)

# the links
check("the configuration page links the page", "(board-kinds.md)" in _docs.page("configuration"))
check("the docs index lists the page", "(board-kinds.md)" in _docs.page("README"))
for target in re.findall(r"\]\(([^)#]+\.md)(?:#[^)]*)?\)", PAGE):
    check(f"the page's link to {target} resolves", (_docs.DOCS / target).is_file(), target)
for target, anchor in re.findall(r"\]\(([^)#]+\.md)#([^)]+)\)", PAGE):
    heads = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-") for h in re.findall(r"(?m)^#{1,6} (.+)$", _docs.page(target[:-3]))}
    check(f"the page's link {target}#{anchor} names a heading", anchor in heads, anchor)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
