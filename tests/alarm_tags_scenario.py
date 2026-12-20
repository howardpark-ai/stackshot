"""Scenario test: every notice tag the server sends to a mover through `green_tick._tell_mover` is a wake tag (`wake_route.WAKE_TAGS`), so a busy or asleep pane is routed by `telling.tell_woken` and never handed the notice as plain input text. No server, no network.

The tags are read from the source, not listed here: every call of `_tell_mover` under stackshot/ is found by its syntax tree and its `tag` argument (the sixth positional or `tag=`) is a string literal or a module constant of the calling file that holds one.
A tag built any other way fails the run with the file and line, so a new call site cannot slip by.

  1  the call sites are found (the scan is not empty and sees the held-PR, green, skipped and next-line senders)
  2  no call site builds its tag dynamically
  3  every tag sent is in WAKE_TAGS

    tests/run-suite alarm_tags        → exit 0 / 1"""
import ast, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)
from stackshot.service import wake_route as _wr
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:1500]}")

SENDER = "_tell_mover"
TAG_POS = 5      # _tell_mover(gid, who, text, line, now, tag, notify=True)

def module_strings(tree):
    """The module-level `NAME = "literal"` constants of a file."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name): out[t.id] = n.value.value
    return out

def sends(root):
    """→ ([(tag, "path:line")], [("path:line", why)]) for every call of the sender under root."""
    found, dynamic = [], []
    for f in sorted((root / "stackshot").rglob("*.py")):
        try: tree = ast.parse(f.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError): continue
        consts = module_strings(tree)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call): continue
            fn = n.func
            if (fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else "") != SENDER: continue
            where = f"{f.relative_to(root)}:{n.lineno}"
            arg = n.args[TAG_POS] if len(n.args) > TAG_POS else next((k.value for k in n.keywords if k.arg == "tag"), None)
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str): found.append((arg.value, where))
            elif isinstance(arg, ast.Name) and arg.id in consts: found.append((consts[arg.id], where))
            else: dynamic.append((where, ast.unparse(arg) if arg is not None else "no tag argument"))
    return found, dynamic

found, dynamic = sends(pathlib.Path(STACK))
tags = sorted({t for t, _ in found})
check("1 the scan finds the call sites of the sender (the held, green, skipped and next-line notices)", len(found) >= 4 and "hold_pr" in tags and "green_pr" in tags, found)
check("2 no call site builds its tag dynamically (a literal, or a module constant of the file that holds one)", not dynamic, "; ".join(f"{w}: tag is `{e}`" for w, e in dynamic))
unrouted = {}
for t, w in found:
    if t not in _wr.WAKE_TAGS: unrouted.setdefault(t, []).append(w)
check("3 every tag sent to a mover is in wake_route.WAKE_TAGS", not unrouted,
      "not routed (sent as plain input text to a busy or asleep pane): " + "; ".join(f"{t} at {', '.join(ws)}" for t, ws in sorted(unrouted.items())) + f" (WAKE_TAGS: {_wr.WAKE_TAGS})")
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
