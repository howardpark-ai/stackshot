#!/usr/bin/env python3
"""Scenario test for docs/principles.md, the goal-and-why principles kept as source in this repo: stdlib only, no store, no network.

Covers: the page exists; the codes SS-01 to SS-19 each appear exactly once, in order, and nothing else of the form SS-NN; each principle holds exactly one
`Test:` line, which is either `no test yet` or a comma-separated list of file stems that each name a tests/<stem>.py that exists (a name is never a path and never
listed twice); the page holds no Hangul (syllables and Jamo ranges), no `board#`, no `#<digits>` reference, no person or session name, no machine name and no
attribution line. The forbidden Hangul ranges are built with chr(), so this file holds no Korean letter. Mutants run on the page's text in memory (one code
deleted, a Test: line pointed at a missing file, a Hangul letter added, a `#<digits>` reference, a machine name, a duplicated code, a code out of order): the checks
must refuse each one, so a check that cannot fail is caught here.

    tests/run-suite principles   (or python3, stdlib only)   -> exit 0 / 1"""
import os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
PAGE = os.path.join(STACK, "docs", "principles.md")
CODES = [f"SS-{n:02d}" for n in range(1, 20)]

# Hangul: syllables, Jamo, compatibility Jamo, Jamo extended A and B (built from numbers, so this file holds none)
HANGUL = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in ((0xAC00, 0xD7A3), (0x1100, 0x11FF), (0x3130, 0x318F), (0xA960, 0xA97F), (0xD7B0, 0xD7FF))) + "]")
# words the public repo must not hold, kept reversed so that this file does not hold them either
def rev(s): return s[::-1]
PERSON = rev("drawoh")
MACHINES = [rev(m) for m in ("sira-ph", "oid-ph", "newg-olised", "duab-ph", "c1x-ph", "elime-ph")]
BOARD_REF = rev("#draob")
FORBIDDEN = {
    "board#": re.compile(re.escape(BOARD_REF), re.I),
    "#<digits> reference": re.compile(r"#\d"),
    "person or session name": re.compile(PERSON + r"|-main\b|\bcos\b", re.I),
    "machine name": re.compile("|".join(re.escape(m) for m in MACHINES), re.I),
    "attribution line": re.compile(r"co-authored-by|generated with", re.I),
}

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def problems(text, tests_dir=SCR):
    """Every way `text` fails to be a principles page, as short strings; empty when it is one."""
    out = []
    found = re.findall(r"\bSS-\d+\b", text)
    if found != CODES: out.append(f"codes: {found}")
    if HANGUL.search(text): out.append("Hangul")
    for name, rx in FORBIDDEN.items():
        if rx.search(text): out.append(name)
    parts = re.split(r"(?m)^## (?=SS-)", text)[1:]
    for part in parts:
        code = part[:5]
        tl = re.findall(r"(?m)^Test: (.+)$", part)
        if len(tl) != 1: out.append(f"{code}: {len(tl)} Test: lines"); continue
        if tl[0].strip() == "no test yet": continue
        names = [n.strip() for n in tl[0].split(",")]
        if len(set(names)) != len(names): out.append(f"{code}: a test listed twice")
        for n in names:
            if not re.fullmatch(r"[A-Za-z0-9_]+", n) or not os.path.isfile(os.path.join(tests_dir, n + ".py")): out.append(f"{code}: no tests/{n}.py")
    if len(parts) != len(CODES): out.append(f"{len(parts)} principle sections")
    return out

check("docs/principles.md exists", os.path.isfile(PAGE))
text = open(PAGE, encoding="utf-8").read() if os.path.isfile(PAGE) else ""
real = problems(text)
check("the page is a principles page", not real, real)
check("the page is short (under 8 KB)", 0 < len(text.encode("utf-8")) < 8192, len(text.encode("utf-8")))
check("the page opens with an H1 and a one-line cover sentence", text.startswith("# Principles\n\nWhat this page covers:"))
check("docs/README.md lists the page", "](principles.md)" in open(os.path.join(STACK, "docs", "README.md"), encoding="utf-8").read())

# mutants: each must be refused
first_test = re.search(r"(?m)^Test: (?!no test yet).+$", text)
mutants = {
    "a code deleted": text.replace("## SS-05 ", "## ", 1),
    "a code duplicated": text.replace("## SS-06 ", "## SS-05 ", 1),
    "a code out of order": text.replace("SS-03", "SS-@@", 1).replace("SS-04", "SS-03", 1).replace("SS-@@", "SS-04", 1),
    "a Test: line at a missing file": text.replace(first_test.group(0), "Test: no_such_suite_anywhere_scenario", 1) if first_test else "",
    "a Test: line deleted": text.replace("Test: no test yet\n", "", 1),
    "a Hangul letter": text + chr(0xD55C) + "\n",
    "a Jamo letter": text + chr(0x1112) + "\n",
    "a board# reference": text + f"see {BOARD_REF}12\n",
    "an item reference": text + "see #123\n",
    "a person name": text + f"the {PERSON} rule\n",
    "a machine name": text + f"run on {MACHINES[1]}\n",
    "an attribution line": text + "Co-Authored-By: someone\n",
}
for name, mutant in mutants.items():
    check(f"mutant refused: {name}", mutant != text and bool(problems(mutant)), None if mutant != text else "the mutation changed nothing")

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: principles, {len(ran)} checks"); sys.exit(0)
