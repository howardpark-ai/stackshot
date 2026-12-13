"""Scenario test for session names (Sun Dec 13th 2026) — the source of stackshot/ read with the ast module, nothing executed, no server, no network.

A session has one permanent id; its NAME changes (a rename keeps the old one as an alias). Code that finds, compares or keys a session by its name
breaks on the day of a rename. The approved resolvers are the registry (stackshot/fleet/sessions_registry.py: resolve, names_of, same, display_name)
and anchors.canonical / anchors.same_session. This suite reads every stackshot/**/*.py and flags three shapes of a raw name use:

  R1 name-compare   an `==`, `!=`, `in` or `not in` where one side is a session row's name (`X.get("name")`, `X["name"]` or `X.name`) and the other
                    side is a session-ish value (a name or call that mentions session, agent, sender, owner, recipient, who, me, caller, peer or target)
  R2 case-compare   a compare where one side is `.casefold()` or `.lower()` of a value named like session, agent, sender, owner, recipient or who,
                    the other side not a literal or an ALL_CAPS constant (a keyword test such as `who.lower() == LOG_ONLY` is no name compare)
  R3 name-key       a session row's name (as in R1) used as a mapping key: a dict display or comprehension key, a subscript (`d[row["name"]] = x`), or the
                    first argument of setdefault / get / pop, where the statement (or the loop it sits in) speaks of sessions (the R1 words) or the row's variable is named like one (row, sess, session, agent, rec). A key by
                    permanent id survives a rename; a key by name loses the session on the day of it
  A name carried through one plain variable of the same function (`n = row["name"]`, then `n == sender` or `d[n]`) counts as the row's name in R1 and R3.

The registry file and the two resolver functions in anchors.py are exempt: they are the resolvers. Anything else is in ALLOWED_TODAY, keyed by
(file, enclosing function qualname, rule) with the NUMBER of hits it permits, the reason it is safe, or "fix pending" with the pattern and the change that
removes it. More hits than the entry permits fails with the extra hit's line (a second hit inside an allowed function is a new hit); fewer fails as stale
(the list only shrinks). A new hit fails with what to do: resolve through the registry and compare permanent ids, never names.
There are no inline markers: a line cannot excuse itself.
Not seen: a name that reaches the compare through a tuple unpack, a loop variable or a second variable, a name read through a helper call, and a session id built from a format.

    tests/run-suite session_names    → exit 0 / 1"""
import ast, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:1500]}")

RULES = ("R1", "R2", "R3")
EXEMPT_FILES = ("stackshot/fleet/sessions_registry.py",)      # the registry itself
EXEMPT_FUNCS = (("stackshot/anchors/anchors.py", "canonical"), ("stackshot/anchors/anchors.py", "same_session"))      # the anchors resolvers
SESSIONISH = re.compile(r"session|agent|sender|owner|recipient|\bwho\b|\bme\b|caller|peer|target", re.I)
CASEVAR = re.compile(r"session|agent|sender|owner|recipient|\bwho\b", re.I)
HOW = "resolve through the registry (fleet/sessions_registry: resolve, names_of, same, display_name or anchors.canonical / same_session) and compare permanent ids, never names"

def is_name_access(n):
    """X.get("name"), X["name"] or X.name on a variable or attribute chain"""
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
            and isinstance(n.args[0], ast.Constant) and n.args[0].value == "name" and isinstance(n.func.value, (ast.Name, ast.Attribute, ast.Subscript)):
        return True
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "name" and isinstance(n.value, (ast.Name, ast.Attribute)):
        return True
    return isinstance(n, ast.Attribute) and n.attr == "name" and isinstance(n.value, ast.Name)

def sessionish(n):
    return not isinstance(n, ast.Constant) and bool(SESSIONISH.search(ast.unparse(n)))

def case_of_session(n):
    """`.casefold()` or `.lower()` (after any strip/replace chain) of a value named like a session"""
    if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("casefold", "lower")):
        return False
    return not isinstance(n.func.value, ast.JoinedStr) and bool(CASEVAR.search(ast.unparse(n.func.value)))

def fixed(n):
    """a literal or an ALL_CAPS constant: a compare against it is a keyword test, not a session against a session"""
    return isinstance(n, ast.Constant) or (isinstance(n, ast.Name) and n.id.isupper()) or (isinstance(n, ast.Attribute) and n.attr.isupper())

ROWVAR = re.compile(r"^_?(row|sess\w*|session\w*|agent\w*|rec)$")      # a variable named like a session row

def row_base(n):
    """the variable a name access reads: `row` in `row["name"]`, `row.get("name")` and `row.name`"""
    b = n.func.value if isinstance(n, ast.Call) else n.value
    return b.id if isinstance(b, ast.Name) else ""

def key_nodes(ch):
    """the expressions a node uses as a mapping key: a dict display or comprehension key, a subscript, the first argument of setdefault / get / pop"""
    if isinstance(ch, ast.Dict): return [k for k in ch.keys if k is not None]
    if isinstance(ch, ast.DictComp): return [ch.key]
    if isinstance(ch, ast.Subscript): return [ch.slice]
    if isinstance(ch, ast.Call) and isinstance(ch.func, ast.Attribute) and ch.func.attr in ("setdefault", "get", "pop") and ch.args: return [ch.args[0]]
    return []

def carried(body):
    """the names a function (not its inner functions) assigns straight from a session row's name: `n = row["name"]`"""
    out = set(); stack = list(body)
    while stack:
        x = stack.pop()
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)): continue
        if isinstance(x, ast.Assign) and is_name_access(x.value): out.update(t.id for t in x.targets if isinstance(t, ast.Name))
        elif isinstance(x, (ast.AnnAssign, ast.NamedExpr)) and x.value is not None and is_name_access(x.value) and isinstance(x.target, ast.Name): out.add(x.target.id)
        stack.extend(ast.iter_child_nodes(x))
    return out

def hits_of(src, path):
    """[(file, enclosing function qualname, rule, line)] for the raw name compares and name keys in a source"""
    if path in EXEMPT_FILES: return []
    tree = ast.parse(src); out = []
    def walk(node, scope, tainted, ctx):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(ch, scope + [ch.name], tainted if isinstance(ch, ast.ClassDef) else tainted | carried(ch.body), ""); continue
            here = ctx
            if isinstance(ch, ast.For): here = ctx + " " + ast.unparse(ch.iter)       # `for row in sessions:` colors the keys set in its body
            elif isinstance(ch, ast.stmt) and not hasattr(ch, "body"): here = ctx + " " + ast.unparse(ch)
            q = ".".join(scope) or "<module>"
            if (path, q) not in EXEMPT_FUNCS and not any((path, ".".join(scope[:i])) in EXEMPT_FUNCS for i in range(1, len(scope) + 1)):
                named = lambda n: is_name_access(n) or (isinstance(n, ast.Name) and n.id in tainted)
                if isinstance(ch, ast.Compare):
                    sides = [ch.left, *ch.comparators]
                    for op, a, b in zip(ch.ops, sides, sides[1:]):
                        if isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                            if (named(a) and sessionish(b)) or (named(b) and sessionish(a)): out.append((path, q, "R1", ch.lineno))
                            if (case_of_session(a) and not fixed(b)) or (case_of_session(b) and not fixed(a)): out.append((path, q, "R2", ch.lineno))
                for k in key_nodes(ch):      # R3: a session row's name as a mapping key, where the statement (or its loop) speaks of sessions
                    if named(k) and (SESSIONISH.search(here + " " + ast.unparse(ch)) or (is_name_access(k) and ROWVAR.match(row_base(k)))): out.append((path, q, "R3", getattr(k, "lineno", ch.lineno)))
            walk(ch, scope, tainted, here)
    walk(tree, [], carried(tree.body), "")
    return out

# ---- the checker itself: a raw name compare is found, a resolver's use is not
BAD = ("def pick(rows, session):\n    return [r for r in rows if r.get('name') == session]\n"
       "class K:\n    def other(self, sender, row):\n        return sender.lower() == row.name.lower() or row['name'] != sender\n"
       "def lower(owner, x):\n    return owner.casefold() in x\n")
GOOD = ("from stackshot.fleet import sessions_registry as sr\n"
        "def pick(rows, session):\n    return [r for r in rows if sr.same(r.get('name'), session)]\n"
        "def label(row):\n    return row.get('name') == 'main' or row['name'] == 'x'\n")
bad = hits_of(BAD, "stackshot/x.py")
check("the checker flags a name compare against a session value (R1, with a class method's qualname) and a case compare of a session value (R2)",
      {(q, r) for _, q, r, _ in bad} == {("pick", "R1"), ("K.other", "R1"), ("K.other", "R2"), ("lower", "R2")}, bad)
good = hits_of(GOOD, "stackshot/x.py")
check("the checker lets a registry call and a compare of a name against a plain literal be", not good, good)
check("... and the exempt resolver (anchors.canonical) and the registry file are skipped", not hits_of(GOOD, "stackshot/fleet/sessions_registry.py")
      and not hits_of("def canonical(session):\n    return session.lower() == row.name\n", "stackshot/anchors/anchors.py"), "")

KEYED = ("def a(sessions):\n    return {s.name: s for s in sessions}\n"
         "def b(sessions):\n    d = {}\n    for row in sessions:\n        d[row['name']] = row\n    return d\n"
         "def c(sessions, d):\n    return [d[sess.name] for sess in sessions]\n"
         "def e(sessions, d):\n    for row in sessions:\n        d.setdefault(row.get('name'), []).append(row)\n"
         "def f(agents):\n    return {'x': 1, **{a['name']: a for a in agents}}\n"
         "def g(sessions, d):\n    for row in sessions:\n        n = row['name']\n        d[n] = row\n"
         "def h(rows):\n    return {row['name']: 1 for row in rows}\n")
keyed = hits_of(KEYED, "stackshot/x.py")
check("the checker flags a session row's name used as a mapping key (R3): dict comprehension, subscript store and load, setdefault, nested comprehension, a name carried through a variable",
      {(q, r) for _, q, r, _ in keyed} == {(q, "R3") for q in "abcefgh"}, keyed)
KEY_OK = ("def a(boards):\n    return {b.name: b for b in boards}\n"
          "def b(sessions):\n    return {s.id: s.name for s in sessions}\n"
          "def c(sessions, d):\n    return d['name'], [r['name'] for r in sessions]\n")
check("... and a key by permanent id, a name as a value, and a mapping of non-session objects (boards) are let be", not hits_of(KEY_OK, "stackshot/x.py"), hits_of(KEY_OK, "stackshot/x.py"))
check("the resolvers stay exempt from R3 too", not hits_of("def canonical(session):\n    return {session.name: 1}\n", "stackshot/anchors/anchors.py")
      and not hits_of("def f(sessions):\n    return {s.name: s for s in sessions}\n", "stackshot/fleet/sessions_registry.py"), "")
CARRY = ("def a(rows, sender):\n    n = rows['name']\n    return n == sender\n"
         "def b(row, sender):\n    name = row.get('name')\n    if name != sender: return 1\n"
         "def c(row, board):\n    label = row['name']\n    return label == 'main' or label == board\n")
carry = hits_of(CARRY, "stackshot/x.py")
check("a session row's name carried through one variable of the same function is still a name in a compare (R1); a literal or a non-session partner is let be",
      {(q, r) for _, q, r, _ in carry} == {("a", "R1"), ("b", "R1")}, carry)

def against(found, allowed):
    """(new keys, [(key, the extra hit lines)], stale keys) of the found hits {key: [lines]} against the allowed {key: (count, ...)}"""
    new = {k: v for k, v in found.items() if k not in allowed}
    extra = [(k, v[allowed[k][0]:]) for k, v in found.items() if k in allowed and len(v) > allowed[k][0]]
    stale = sorted(k for k, v in allowed.items() if len(found.get(k, [])) < v[0])
    return new, extra, stale
K = ("f.py", "fn", "R1")
check("the count rule: as many hits as the entry permits pass; one more fails with the extra hit's line; one fewer or none is stale; an unlisted key is new",
      against({K: [3]}, {K: (1, "r", "c")})[1] == [] and against({K: [3]}, {K: (1, "r", "c")}) == ({}, [], [])
      and against({K: [3, 9]}, {K: (1, "r", "c")}) == ({}, [(K, [9])], [])
      and against({K: [3]}, {K: (2, "r", "c")}) == ({}, [], [K])
      and against({}, {K: (1, "r", "c")}) == ({}, [], [K])
      and against({K: [3]}, {}) == ({K: [3]}, [], []), "")

# What is in the tree today: (file, enclosing function qualname, rule) → (hits it permits, reason, the change that removes it)
ALLOWED_TODAY = {
    ("stackshot/audit/silence.py", "subagent_running", "R2"): (1, "fix pending: the fallback compares a status's agent name to the mover's name case-folded when no `same` is passed", "every caller passes the registry's `same`, and the fallback goes"),
    ("stackshot/core/board_addresses.py", "one_name_problems", "R1"): (1, "safe: `b.name` is a board's name, not a session's", "none needed"),
    ("stackshot/core/boards.py", "other_board_of", "R2"): (1, "fix pending: a name is matched case-folded against the agent names of the boards' name-keyed role maps", "the boards list agents by permanent id (or `names_of`) and this compares ids"),
    ("stackshot/core/config.py", "personal_owner_ok", "R1"): (1, "safe: `x.name` is a member's key, not a session's", "none needed"),
    ("stackshot/fleet/client.py", "_hook_session", "R2"): (1, "safe: compares transcript ids (`sessionId`), not names", "none needed"),
    ("stackshot/model/cold_call.py", "validate_hidden", "R2"): (1, "safe: matches a model's answer back to the list of names it was offered in the same call", "none needed"),
    ("stackshot/projects/keeper_mark.py", "_decide", "R2"): (1, "fix pending: a page's name line is looked up case-folded in the set of listed agent names", "`taken` holds permanent ids and the name line goes through the registry"),
    ("stackshot/projects/project_verbs.py", "rename_lines", "R2"): (1, "safe: the rename tool rewrites name-keyed page text, so the owner it reads is a name by design", "none needed"),
    ("stackshot/projects/project_verbs.py", "page_keeper.work", "R2"): (2, "fix pending: the `agent` argument is matched case-folded against the listed agent names", "`agent` goes through registry.resolve and is compared as an id"),
    ("stackshot/router/router.py", "board_actor", "R2"): (1, "safe: compares a notice's writer with the instance's own name, not a session", "none needed"),
    ("stackshot/router/router.py", "own_relay", "R2"): (2, "safe: both sides come through `cx.name_of` (anchors.canonical), the audit agent's side is the configured current name", "none needed"),
    ("stackshot/router/router.py", "audit_rule", "R2"): (1, "safe: the writer goes through `cx.name_of` (anchors.canonical) before the compare with the configured audit agent", "none needed"),
    ("stackshot/router/router.py", "for_agent_rule", "R2"): (1, "safe: the writer goes through `cx.name_of` (anchors.canonical) before the compare", "none needed"),
    ("stackshot/router/router.py", "person_place", "R2"): (1, "fix pending: a target is compared case-folded to the notice's raw `who`", "both sides go through `cx.name_of` or `anchors.same_session`"),
    ("stackshot/router/router.py", "_code_rule", "R2"): (2, "safe: both names come through `cx.name_of` (anchors.canonical)", "none needed"),
    ("stackshot/router/router_live.py", "_builder_of.other", "R2"): (1, "fix pending: a builder's name is compared case-folded to the raw sender", "`anchors.same_session(b, sender)`"),
    ("stackshot/router/router_live.py", "_front_reroute", "R2"): (1, "fix pending: the background agent's name is compared case-folded to the raw sender", "`anchors.same_session(back, sender)`"),
    ("stackshot/router/router_live.py", "_front_route", "R2"): (2, "fix pending: the sender is compared case-folded to the target and to the background agent's name", "`anchors.same_session` on both compares"),
    ("stackshot/service/catches.py", "_role_of", "R2"): (1, "fix pending: after the registry-aware `_role_name`, a case-folded name scan of the roles map is the fallback", "the roles map is read by permanent id, so the fallback goes"),
    ("stackshot/service/create.py", "create_item", "R2"): (1, "safe: tests the `agent` argument for the keyword none, not a session", "none needed"),
    ("stackshot/service/messaging.py", "_reachable", "R1"): (1, "fix pending: scans the heartbeat index rows for a row whose name equals `who`", "`registry.resolve(who)` and a lookup by permanent id"),
    ("stackshot/service/messaging.py", "_idset", "R1"): (1, "fix pending: scans the heartbeat index rows for a row whose name equals `who`", "`registry.names_of(who)` gives the spellings"),
    ("stackshot/service/messaging.py", "_builder_named", "R2"): (1, "fix pending: the builder's name (through `_role_name`) is compared case-folded to the raw sender name", "`anchors.same_session(who, sname)`"),
    ("stackshot/service/owner_words.py", "_rebullet_write", "R2"): (1, "low impact: a free-text sender label is checked case-folded against the roster by NAME, so a renamed session's old spelling is not refused; the pass writes as itself and the label only decides a refusal, nothing else reads it", "none needed"),
    ("stackshot/service/recycle.py", "_on_machine.on", "R2"): (1, "fix pending: the owner is case-folded and looked up in the machine's session list by spelling", "the machine's sessions are listed by permanent id and the owner goes through `registry.resolve`"),
    ("stackshot/service/update.py", "update_unlocked", "R2"): (1, "safe: tests the `agent` argument for the keyword none, not a session", "none needed"),
    ("stackshot/service/wait_fixes.py", "_wake_step_found", "R2"): (1, "safe: the registry-aware `ho_same` runs first, the label (`_session_label`) is the registry's current name", "none needed"),
    ("stackshot/web/auth/oauth.py", "_who", "R1"): (1, "safe: `p.name` is a member's key, not a session's", "none needed"),
    ("stackshot/web/routes/door_home.py", "member_of", "R1"): (1, "safe: `p.name` is a member's key, not a session's", "none needed"),
    ("stackshot/web/tools/invite.py", "_admin", "R1"): (1, "safe: `p.name` is a member's key, not a session's", "none needed"),
    ("stackshot/web/tools/sessions.py", "_sessions_listing", "R1"): (1, "display only: `owners` was widened through `registry.names_of` for permanent-id owners only; an owner stored as an old name is not widened, so such a not-running row could be left out of the listing", "widen every owner through `registry.resolve` and `names_of`, whatever spelling it was stored in"),
    ("stackshot/anchors/anchors.py", "_session_roles_body", "R3"): (1, "fix pending: the project page's agents map is read by the listed entry's name", "the page's agents are keyed and read by permanent id"),
    ("stackshot/projects/project_verbs.py", "agent_added", "R3"): (1, "safe: the 200 reply carries the one agent just listed, keyed by its name for the caller to read back", "none needed"),
    ("stackshot/projects/project_verbs.py", "mandate_answer", "R3"): (1, "safe: the 200 reply carries the one agent just updated, keyed by its name for the caller to read back", "none needed"),
    ("stackshot/web/render.py", "Board.__init__", "R3"): (2, "fix pending: one entry is a package name to its owner (safe), the other keeps a machine's session rows as name to url for the board's links", "the url map is keyed by permanent id"),
    ("stackshot/web/ui/render.py", "Board.__init__", "R3"): (2, "fix pending: one entry is a package name to its owner (safe), the other keeps a machine's session rows as name to url for the board's links", "the url map is keyed by permanent id"),
}

# ---- the tree
found = {}; nfiles = 0
for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
    rel = p.relative_to(STACK).as_posix(); nfiles += 1
    for f, q, r, line in hits_of(p.read_text(encoding="utf-8"), rel): found.setdefault((f, q, r), []).append(line)
if "--list" in sys.argv:      # the hits with their lines, then the count of each key, to fill ALLOWED_TODAY
    for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
        rel = p.relative_to(STACK).as_posix(); lines = p.read_text(encoding="utf-8").split("\n")
        for f, q, r, line in hits_of("\n".join(lines), rel): print(f"{f}:{q} {r} {line}: {lines[line - 1].strip()[:170]}")
    print("\ncounts (file, function, rule: hits found / hits the list permits)")
    for k in sorted(set(found) | set(ALLOWED_TODAY)): print(f"{k[0]}:{k[1]} {k[2]}: {len(found.get(k, []))} / {ALLOWED_TODAY[k][0] if k in ALLOWED_TODAY else '-'}")
    sys.exit(0)
check("the scan reads the whole package: over 150 files", nfiles > 150, nfiles)
new, extra, stale = against(found, ALLOWED_TODAY)
check(f"no new raw name use of a session: {HOW}", not new, {f"{k[0]}:{k[1]} {k[2]}": v for k, v in new.items()})
check(f"no more hits in an allowed function than its entry permits (the extra hit's line is shown): {HOW}", not extra, {f"{k[0]}:{k[1]} {k[2]} (permits {ALLOWED_TODAY[k][0]})": v for k, v in extra})
check("ALLOWED_TODAY permits only hits that still exist: an entry with fewer hits than it lists is corrected or deleted (the list only shrinks)", not stale,
      [f"{k[0]}:{k[1]} {k[2]}: lists {ALLOWED_TODAY[k][0]}, found {len(found.get(k, []))}" for k in stale])
bad_entries = [k for k, v in ALLOWED_TODAY.items() if k[2] not in RULES or len(v) != 3 or not (isinstance(v[0], int) and v[0] >= 1) or not all(v[1:])]
check("every ALLOWED_TODAY entry names a known rule, a hit count of 1 or more, a reason and the change that removes it", not bad_entries, bad_entries)

print(("ok" if not fails else "FAILED") + f": session names scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
