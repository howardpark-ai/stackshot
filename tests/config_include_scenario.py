"""Scenario test: a config file may start with `include = "<path>"`, a base of the settings that must be the same on every board (stackshot/core/config.py read, load,
signature, reload, base_of; boards.name_exempt; the reload unit's text in install.sh). Fixture files in a scratch folder (invented boards), no server, no network.

  1  inherit      a board file that holds only `include` and `[board] kind` gets the base's `[board] name_exempt`: boards.name_exempt() answers the base's list (a main without the
                  include reads the line as nothing and answers none); a board's own value wins; the stored key `include` is not in the loaded config
  2  merge        a scalar the board sets wins; a table in both merges key by key at every depth; a list and an array of tables are replaced whole, never joined; a key only the base has stays
  3  refuse       a missing base, a base that is no TOML, a non-string or empty include, and an include inside the base are refused with a line that names the file; reload() keeps the
                  running config and answers None for each; importing the module with such a file stops, as a broken file does
  4  signature    an edit of the base alone changes signature() and makes reload() take the new value; a file with no include has the signature it always had (five items); a base that
                  appears later changes it; base_of() answers the base or None
  5  removed      refused() runs on the merged result: a removed mode the base holds stops the load of every board that includes it
  6  relative     a relative include is taken from the folder of the including file, not the working folder; ~ is expanded
  7  cli          `config.py files` prints the board file and then the base; `config.py file` still prints one line; `config.py get` reads through the base
  8  unit         install.sh writes the second PathChanged line of stackshot-reload.path for a config with an include and leaves the unit as it was for one without

    tests/run-suite config_include          → exit 0 / 1"""
import logging, os, pathlib, re, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="cfginclude-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")                      # the file this process starts on: a whole valid config
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store", "state", "brain", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import config as C, boards as B

BASE = T / "base.toml"
BASE_TEXT = toml                                          # a full config is the base: what the boards share
BASE_TEXT, n = re.subn(r"(?m)^name_exempt = \[\]", 'name_exempt = ["shared-front", "Infra-Cos"]', BASE_TEXT); assert n == 1
BASE.write_text(BASE_TEXT, encoding="utf-8")
BOARD = T / "board.toml"
def board(text, name="board.toml"):
    p = T / name; p.write_text(text, encoding="utf-8"); return p
def quiet(fn, *a):
    import contextlib, io
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        return fn(*a)
def python(cfg, code, **env):
    e = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH",)}; e.update(STACKSHOT_CONFIG=str(cfg), **env)
    return subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {STACK!r})\n" + code], capture_output=True, text=True, env=e, timeout=120, cwd=tmp)

# ---- 1 inherit
b = board(f'include = "{BASE}"\n\n[board]\nkind = "shared"\n')
r = python(b, "from stackshot.core import boards; print(sorted(boards.name_exempt()))")
check("1 a board file with only include and kind gets the base's name_exempt through boards.name_exempt()", r.returncode == 0 and r.stdout.strip() == "['infra-cos', 'shared-front']", (r.returncode, r.stdout, r.stderr[-400:]))
got = C.load(b)
check("1 the base's list is in the loaded config and the board's own kind is kept", got.get("board", {}).get("name_exempt") == ["shared-front", "Infra-Cos"] and got["board"].get("kind") == "shared", got.get("board"))
check("1 the stored key include is not in the loaded config", "include" not in got, list(got)[:5])
b = board(f'include = "{BASE}"\n\n[board]\nname_exempt = ["only-here"]\n')
check("1 the board's own name_exempt wins over the base's", C.load(b)["board"]["name_exempt"] == ["only-here"], C.load(b).get("board"))
r = python(b, "from stackshot.core import boards; print(sorted(boards.name_exempt()))")
check("1 ...and boards.name_exempt() answers it", r.returncode == 0 and r.stdout.strip() == "['only-here']", (r.stdout, r.stderr[-300:]))

# ---- 2 merge (small files: only the merge is looked at)
small = T / "small-base.toml"
small.write_text('top = "base"\n[a]\nx = 1\ny = 2\n[a.deep]\np = 1\nq = 2\n[l]\nitems = [1, 2, 3]\nkeep = "b"\n[[m]]\nn = "one"\n[[m]]\nn = "two"\n', encoding="utf-8")
p = board(f'include = "{small}"\ntop = "board"\n[a]\ny = 20\n[a.deep]\nq = 20\n[l]\nitems = [9]\n[[m]]\nn = "mine"\n', "merge.toml")
src = C.read(p) if hasattr(C, "read") else {}
check("2 a scalar the board sets wins and a key only the base has stays", src.get("top") == "board" and src.get("a", {}).get("x") == 1 and src.get("l", {}).get("keep") == "b", src)
check("2 a table in both merges key by key, at every depth", src.get("a", {}).get("y") == 20 and src["a"].get("deep") == {"p": 1, "q": 20}, src.get("a"))
check("2 a list is replaced whole, never joined", src.get("l", {}).get("items") == [9], src.get("l"))
check("2 an array of tables is replaced whole", src.get("m") == [{"n": "mine"}], src.get("m"))

# ---- 3 refuse
def refused_text(p):
    try: C.read(p) if hasattr(C, "read") else C.load(p)
    except Exception as e: return type(e).__name__, str(e)
    return None
miss = board(f'include = "{T}/nope.toml"\n', "miss.toml")
res = refused_text(miss)
check("3 a missing base is refused and the line names the path", res is not None and "nope.toml" in res[1], res)
check("3 ...and it is a ValueError, so a reader that catches TOML errors catches it", res is not None and res[0] != "FileNotFoundError", res)
bad = T / "bad-base.toml"; bad.write_text("this is = = not toml\n", encoding="utf-8")
res = refused_text(board(f'include = "{bad}"\n', "badb.toml"))
check("3 a base that is no TOML is refused and the line names it", res is not None and "bad-base.toml" in res[1], res)
for label, line in (("a number", "include = 3"), ("an empty string", 'include = ""'), ("a list", 'include = ["a"]')):
    res = refused_text(board(line + "\n", "badv.toml"))
    check(f"3 an include that is {label} is refused", res is not None and "include" in res[1], res)
nest_base = T / "nest-base.toml"; nest_base.write_text(f'include = "{small}"\n[a]\nx = 1\n', encoding="utf-8")
res = refused_text(board(f'include = "{nest_base}"\n', "nest.toml"))
check("3 an include inside the base is refused (one level only)", res is not None and "nest-base.toml" in res[1], res)
for name, p in (("missing", miss), ("nested", T / "nest.toml")):
    base_sig, base_cfg = C.SIG, C.CFG; was = C.PATH
    try:
        C.PATH = b; C.CFG = C.load(b); keep = C.CFG
        C.PATH = p; out = quiet(C.reload)
        check(f"3 reload() of a file with a {name} include answers None and keeps the running config", out is None and C.CFG is keep, out)
    finally:
        C.PATH = was; C.CFG = base_cfg; C.SIG = base_sig
r = python(miss, "from stackshot.core import config")
check("3 importing the module with a missing base stops, naming it", r.returncode != 0 and "nope.toml" in r.stderr, (r.returncode, r.stderr[-300:]))

# ---- 4 signature and reload follow the base
plain = board(toml, "plain.toml")                           # a whole config with no include line
check("4 a file with no include has the signature it always had (five items)", C.signature(plain) is not None and len(C.signature(plain)) == 5, C.signature(plain))
live_base = T / "live-base.toml"; live_base.write_text(BASE_TEXT, encoding="utf-8")
live = board(f'include = "{live_base}"\n\n[board]\nkind = "shared"\n', "live.toml")
s0 = C.signature(live)
check("4 a file with an include carries the base's own signature as a sixth item", s0 is not None and len(s0) == 6 and s0[5] is not None, s0)
check("4 base_of() answers the base, and None for a file with none", getattr(C, "base_of", lambda p: None)(live) == live_base and getattr(C, "base_of", lambda p: None)(plain) is None)
was = (C.PATH, C.CFG, C.SIG)
try:
    C.PATH = live; C.CFG = C.load(live); C.SIG = C.signature()
    live_base.write_text(BASE_TEXT.replace('"shared-front", "Infra-Cos"', '"shared-front", "Infra-Cos", "late-add"'), encoding="utf-8")
    os.utime(live_base, ns=(1_800_000_000_000_000_000, 1_800_000_000_000_000_000))
    check("4 an edit of the base alone changes signature()", C.signature() != C.SIG, (C.signature(), C.SIG))
    changed = quiet(C.reload)
    check("4 ...and reload() takes the base's new value", changed is not None and "board.name_exempt" in changed and "late-add" in C.get("board", "name_exempt"), (changed, C.get("board", "name_exempt")))
    check("4 ...and the signature then matches again", C.signature() == C.SIG, (C.signature(), C.SIG))
    check("4 boards.name_exempt() follows the base's edit", "late-add" in B.name_exempt(), B.name_exempt())
    later = board(f'include = "{T}/later.toml"\n', "later-file.toml")
    s_missing = C.signature(later)
    (T / "later.toml").write_text("x = 1\n", encoding="utf-8")
    check("4 a base that appears later changes the signature (None while missing)", s_missing is not None and len(s_missing) == 6 and s_missing[5] is None and C.signature(later) != s_missing, (s_missing, C.signature(later)))
finally:
    C.PATH, C.CFG, C.SIG = was

# ---- 5 refused() and REMOVED on the merged result
rem_base = T / "removed-base.toml"; rem_base.write_text('[units]\nscope = "system"\n', encoding="utf-8")
rb = board(f'include = "{rem_base}"\n', "removed.toml")
r = C.refused(C.load(rb)) if hasattr(C, "read") else []
check("5 a removed mode that only the base holds is refused on the merged config", any("[units] scope" in x for x in r), r)
r = python(rb, "from stackshot.core import config")
check("5 ...and importing the module with such a board file stops", r.returncode != 0 and "scope" in r.stderr, (r.returncode, r.stderr[-300:]))

# ---- 6 relative and ~
sub = T / "sub"; sub.mkdir(exist_ok=True); (sub / "base.toml").write_text('[board]\nname_exempt = ["from-sub"]\n', encoding="utf-8")
rel = sub / "board.toml"; rel.write_text('include = "base.toml"\n', encoding="utf-8")
here = os.getcwd(); os.chdir(tmp)
try: got = C.load(rel)
finally: os.chdir(here)
check("6 a relative include is taken from the including file's folder, not the working folder", got.get("board", {}).get("name_exempt") == ["from-sub"], got.get("board"))
home_was = os.environ.get("HOME"); os.environ["HOME"] = str(sub)
try:
    got = C.load(board('include = "~/base.toml"\n', "tilde.toml"))
finally:
    if home_was is None: os.environ.pop("HOME", None)
    else: os.environ["HOME"] = home_was
check("6 ~ in the include is expanded", got.get("board", {}).get("name_exempt") == ["from-sub"], got.get("board"))

# ---- 7 command line
r = python(live, "import runpy, sys; sys.argv = ['config.py', 'files']; runpy.run_path(%r, run_name='__main__')" % f"{STACK}/stackshot/core/config.py")
check("7 `config.py files` prints the board file, then the base", r.returncode == 0 and r.stdout.splitlines() == [str(live), str(live_base)], (r.returncode, r.stdout, r.stderr[-300:]))
r = subprocess.run([sys.executable, "-I", f"{STACK}/stackshot/core/config.py", "file"], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(live)}, timeout=120, cwd=tmp)
check("7 `config.py file` still prints one line, the board file", r.returncode == 0 and r.stdout.splitlines() == [str(live)], (r.returncode, r.stdout, r.stderr[-300:]))
r = subprocess.run([sys.executable, "-I", f"{STACK}/stackshot/core/config.py", "get", "board.name_exempt"], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(live)}, timeout=120, cwd=tmp)
check("7 `config.py get` reads a key only the base holds", r.returncode == 0 and "late-add" in r.stdout, (r.returncode, r.stdout, r.stderr[-300:]))

# ---- 8 the reload unit's text (install.sh renders units/stackshot-reload.path.in)
def render(cfg):
    sh = pathlib.Path(STACK, "install.sh").read_text(encoding="utf-8")
    code = re.search(r"<<'PY'\n(.*?)\nPY\n", sh, re.S).group(1)
    argv = ["x", f"{STACK}/units/stackshot-reload.path.in", STACK, str(cfg), tmp, "uv", "8080", "UTC", "unit", "03:00", "", "", ""]
    e = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}; e.pop("BOARD_NAME", None)
    return subprocess.run([sys.executable, "-I", "-c", code] + argv[1:], capture_output=True, text=True, env=e, timeout=120, cwd=tmp)
r1, r0 = render(live), render(plain)
check("8 a config with an include gets a second PathChanged line for the base", r1.returncode == 0 and f"PathChanged={live}\nPathChanged={os.path.realpath(live_base)}\n" in r1.stdout, (r1.returncode, r1.stdout[-500:], r1.stderr[-300:]))
check("8 a config with none keeps exactly one PathChanged line and no blank where the second would be", r0.returncode == 0 and r0.stdout.count("PathChanged=") == 1 and f"PathChanged={plain}\nUnit=stackshot-reload.service\n" in r0.stdout, (r0.returncode, r0.stdout[-500:], r0.stderr[-300:]))

if fails:
    print(f"\n{len(fails)} failures in {len(ran)} checks"); sys.exit(1)
print(f"ok: config include scenario, {len(ran)} checks")
