#!/usr/bin/env python3
"""Scenario test for the example config written in fragments (tools/example_toml_parts.py): stackshot.example.toml.d/NNN-<table>.toml are the source,
stackshot.example.toml is generated from them.

Covers: the file regenerated into a scratch folder is byte for byte the committed file, the fragments joined in file-name order are the file, and `--check` passes;
every fragment has a three-digit number in steps of 10 and a name that is its table's (`010-instance.toml`), the numbers are unique and the file-name order is the
number order, `000-header.toml` exists and holds the comment header only, every fragment is not empty, ends with a newline and parses as TOML on its own; every
top-level table of the file appears in exactly one fragment, and in the fragment named for it (its sub-tables and its rows with it), the fragments hold no table the
file lacks, and the tables are in the order the file reads them; the tool refuses an empty fragment, a fragment with no final newline and a folder with no fragment;
a fragment changed makes `--check` fail and names the file and the command, and so does the file edited by hand and a fragment added; the generator takes a hand edit
out again; a table's fragment numbered between two others (`015-x.toml`) lands between them; text with Korean letters and other non-ASCII characters goes through
unchanged (bytes in, the same bytes out); the tests' base config (tests/example_base.toml) is the generated file. The scratch folder is removed when the suite ends.

    tests/run-suite example_toml_parts   (or python3, stdlib only)   → exit 0 / 1"""
import importlib.util, os, re, subprocess, sys, tomllib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="exampletoml-")
TOOL = os.path.join(STACK, "tools", "example_toml_parts.py")
spec = importlib.util.spec_from_file_location("example_toml_parts", TOOL); etp = importlib.util.module_from_spec(spec); spec.loader.exec_module(etp)
FILE = "stackshot.example.toml"
FRAGS = os.path.join(STACK, FILE + ".d")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def run(*args, cwd=STACK):
    r = subprocess.run([sys.executable, os.path.join(cwd, "tools", "example_toml_parts.py"), *args], cwd=cwd, capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

def read(rel):
    with open(os.path.join(STACK, rel), "rb") as f: return f.read()

# 1. the file is what its fragments make
check("the tool builds this file", etp.TARGET == FILE and etp.PARTS == FILE + ".d", (etp.TARGET, etp.PARTS))
out = os.path.join(tmp, "out"); os.makedirs(out)
rc, o = run("--out", out)
check("the generator writes the file", rc == 0 and os.listdir(out) == [FILE], (rc, o))
committed = read(FILE)
check("the file regenerated is the committed file, byte for byte", open(os.path.join(out, FILE), "rb").read() == committed)
names = sorted(os.listdir(FRAGS))
joined = b"".join(read(f"{FILE}.d/{n}") for n in names)
check("the fragments joined are the file", joined == committed)
check("the folder holds only fragment files", all(n.endswith(".toml") and os.path.isfile(os.path.join(FRAGS, n)) for n in names), names)
rc, o = run("--check")
check("--check passes on the committed tree and says so", rc == 0 and o.startswith("example_toml_parts: ok ("), (rc, o))
check("the tests' base config is the generated file", open(os.path.join(SCR, "example_base.toml"), "rb").read() == committed)

# 2. the fragments: numbered in steps of 10, named for their table, in the file's reading order
nums = []
for n in names:
    m = re.fullmatch(r"(\d{3})-([a-z][a-z0-9_]*|header)\.toml", n)
    check(f"{n}: named NNN-<table>.toml", bool(m), n)
    if m: nums.append(int(m.group(1)))
check("the first fragment is 000-header.toml", names[:1] == ["000-header.toml"], names[:2])
check("the numbers are in steps of 10, none repeated", nums == list(range(0, 10 * len(nums), 10)), nums)
check("the file-name order is the number order", names == sorted(names, key=lambda n: int(n[:3])), names)
head = read(f"{FILE}.d/000-header.toml").decode("utf-8")
hl = head.split("\n")
check("the header is comment lines and a blank line, and no table", hl[0].startswith("# stackshot.example.toml") and all(x.startswith("#") for x in hl[:-2]) and hl[-2:] == ["", ""], hl[:2])
check("the header is the first line of the file (stackshot/cli.py anchors on it)", committed.startswith(head.encode("utf-8")) and len(head.split("\n")) > 3)
whole = tomllib.loads(committed.decode("utf-8"))
seen = {}; order = []
for n in names:
    b = read(f"{FILE}.d/{n}")
    check(f"{n}: not empty, ends with a newline", bool(b.strip()) and b.endswith(b"\n"))
    try: top = list(tomllib.loads(b.decode("utf-8")))
    except Exception as e: top = None; check(f"{n}: parses as TOML on its own", False, e)
    if top is None: continue
    if n == "000-header.toml": check("the header holds no table", top == [], top)
    else:
        check(f"{n}: holds exactly the table its name says", top == [n[4:-5]], top)
        for t in top: seen.setdefault(t, []).append(n); order.append(t)
check("every top-level table of the file is in exactly one fragment", sorted(seen) == sorted(whole) and all(len(v) == 1 for v in seen.values()), {k: v for k, v in seen.items() if len(v) != 1})
check("the tables read in the order of the file", order == list(whole), (order[:5], list(whole)[:5]))
check("every fragment's table is the same as the file's: its sub-tables and rows come with it", all(tomllib.loads(read(f"{FILE}.d/{n}").decode("utf-8")) == {t: whole[t]} for t, (n,) in seen.items()))
check("the file holds the tables a reader expects", {"instance", "members", "github", "runners", "keywords", "machines_panel"} <= set(whole), sorted(whole)[:5])

# 3. the tool refuses what would build a wrong file, and --check sees a change; the real tool in a throwaway copy of the layout
cp = os.path.join(tmp, "cp"); os.makedirs(os.path.join(cp, "tools")); os.makedirs(os.path.join(cp, FILE + ".d"))
with open(os.path.join(cp, "tools", "example_toml_parts.py"), "wb") as f: f.write(open(TOOL, "rb").read())
def frag(name, data): open(os.path.join(cp, FILE + ".d", name), "wb").write(data)
def cfile(): return open(os.path.join(cp, FILE), "rb").read() if os.path.exists(os.path.join(cp, FILE)) else None
rc, o = run(cwd=cp)
check("a folder with no fragment is refused", rc != 0 and "no fragment" in o and cfile() is None, (rc, o))
frag("000-header.toml", b"# T\n\n"); frag("010-a.toml", b"[a]\nx = 1\n\n"); frag("020-c.toml", b"[c]\nz = 3\n")
rc, o = run(cwd=cp)
check("the fragments build the file", rc == 0 and cfile() == b"# T\n\n[a]\nx = 1\n\n[c]\nz = 3\n", (rc, o, cfile()))
check("the copy is current", run("--check", cwd=cp)[0] == 0)
frag("015-b.toml", b"[b]\ny = 2\n\n")
rc, o = run("--check", cwd=cp)
check("a fragment added and the file not regenerated: --check fails, naming the file and the command", rc == 1 and FILE in o and "python3 tools/example_toml_parts.py" in o, (rc, o))
run(cwd=cp)
check("a fragment numbered NNN+5 lands between NNN and NNN+10", cfile() == b"# T\n\n[a]\nx = 1\n\n[b]\ny = 2\n\n[c]\nz = 3\n", cfile())
frag("015-b.toml", b"   \n")
rc, o = run(cwd=cp)
check("an empty fragment is refused", rc != 0 and "empty" in o and "015-b.toml" in o, (rc, o))
rc, o = run("--check", cwd=cp)
check("an empty fragment makes --check fail", rc != 0, (rc, o))
frag("015-b.toml", b"[b]\ny = 2")
rc, o = run(cwd=cp)
check("a fragment with no final newline is refused", rc != 0 and "newline" in o, (rc, o))
frag("015-b.toml", b"[b]\ny = 2\n\n"); run(cwd=cp)
check("the generator brings the file current", run("--check", cwd=cp)[0] == 0)
page = os.path.join(cp, FILE)
with open(page, "ab") as f: f.write(b"# a line by hand\n")
rc, o = run("--check", cwd=cp)
check("the file edited by hand: --check fails", rc == 1 and FILE in o, (rc, o))
run(cwd=cp)
check("the generator takes the hand edit out again", cfile() == b"# T\n\n[a]\nx = 1\n\n[b]\ny = 2\n\n[c]\nz = 3\n", cfile())
orig = open(os.path.join(cp, FILE + ".d", "010-a.toml"), "rb").read()
frag("010-a.toml", orig.replace(b"x = 1", b"x = 9"))
rc, o = run("--check", cwd=cp)
check("a fragment changed and the file not regenerated: --check fails", rc == 1 and FILE in o, (rc, o))
os.remove(page)
check("a file missing: --check fails", run("--check", cwd=cp)[0] == 1)

# 4. Korean letters and other non-ASCII text survive, byte for byte (built with chr(): this file holds no Hangul literal)
ko = "".join(chr(c) for c in (0xAC00, 0xB098, 0xD55C, 0xAE00)); odd = "— é → " + chr(0x1F600) + "   ​"
body = f'[a]\nx = "{ko} {odd}"   # {ko}\n'.encode("utf-8")
frag("010-a.toml", body); run(cwd=cp)
check("Korean letters and other non-ASCII bytes come out as they went in", cfile() == b"# T\n\n" + body + b"[b]\ny = 2\n\n[c]\nz = 3\n" and ko.encode("utf-8") in cfile(), cfile())

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: example_toml_parts, {len(ran)} checks"); sys.exit(0)
