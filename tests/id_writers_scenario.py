"""Scenario test: no code writes an item id for a person in the old fixed form. An id a person or a session reads is written by ghsync.shown() (or
ghsync.id_prefix()), so it carries the board's name once the board has one. A literal id-word + "#{" in an f-string of stackshot/ is a writer that
would keep printing the old form, so this fails on every one outside the KEY list below: the places that build the form only to hand it to
ghsync.norm / _norm_id (which read it under either word), or that store it as a key (a stored key keeps one canonical form, whatever the board's name).

A new match is either a writer (route it through shown) or a key (add its file and count to KEY, with the reason).

    tests/run-suite id_writers     -> exit 0 / 1"""
import os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
WORD = "bo" + "ard"   # built so this file holds no literal of the shape it looks for
NEEDLE = re.compile(re.escape(WORD) + r"#(?:\{|%d)")      # an f-string hole or a %d format
KEY = {   # file (relative to stackshot/) -> how many such lines it may hold; each builds the key form to be read by norm, or stores it
    "model/ids.py": 1,                    # _norm_id of a bare number
    "model/model_guards.py": 1,           # a ref handed to norm
    "anchors/merge_log.py": 3,            # refs are stored in the one canonical form: a later rename must not strand them
    "service/asks.py": 1, "service/update_waits.py": 1, "service/canvas_write.py": 2, "web/tools/get.py": 1,
    "fleet/client.py": 2,                 # a bare number handed to the board as the form every board reads (its norm)
    "service/agent_names.py": 1, "router/router_live.py": 3, "waits/wait_end.py": 1, "waits/wait_loop.py": 1,
}
found = {}
for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
    n = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if NEEDLE.search(ln))
    if n: found[str(p.relative_to(pathlib.Path(STACK, "stackshot")))] = n
fails = []
for f, n in found.items():
    if n > KEY.get(f, 0):
        fails.append(f"{f}: {n} line(s) write the old id form, {KEY.get(f, 0)} allowed: use ghsync.shown(gid) or ghsync.id_prefix()")
for f, n in KEY.items():
    if found.get(f, 0) < n:
        fails.append(f"{f}: the KEY list allows {n}, {found.get(f, 0)} found: lower the count")
for m in fails: print("FAIL " + m)
if fails: sys.exit(1)
print(f"ok: id_writers, {sum(found.values())} key lines in {len(found)} files, no other writer"); sys.exit(0)
