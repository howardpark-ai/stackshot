"""Scenario test for move_pages.py (the move of a project's pages from one gbrain brain to another) — two scripted brain stand-ins, no gbrain CLI, no database.

The stand-ins are dicts behind a fake `gb(side, args, stdin)`: `call get_page`, `call list_pages`, `put` (with `--expected-revision`), `call delete_page`.
Covers: the dry run writes nothing (plan and copy); the plan's counts, outside-link report and mirror-URL count; the project record comparison; `--keep`;
copy, with a read-back and a ledger; an idempotent rerun; a changed source (verify and stub refuse, a second copy puts again); a partial failure and its
resume; verify catching a flipped byte; stub only for a verified, unchanged page, and never a delete on the source; `--undo-copy` deleting from the target only;
a different page in the target left alone; batches of 25.

    tests/run-suite move_pages        → exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="movepages-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("store", f"{tmp}/store")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "store").mkdir(); (T / "brain").mkdir()
os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:600]}")

from stackshot.projects import move_pages as mp
from stackshot.projects import project_registry as pr

MIRROR = "https://notes.example.invalid/acme/notes/blob/main/{slug}.md"
mp.MIRROR = MIRROR
def page(title, body, timeline=(), facts=False):
    t = "".join(f"- **2026-01-0{i + 1}** | src — {x}\n" for i, x in enumerate(timeline))
    f = "<!-- gbrain:facts:begin -->\n| claim | value |\n|---|---|\n| a | 1 |\n| b | 2 |\n<!-- gbrain:facts:end -->\n" if facts else ""
    return f"---\ntype: project\nname: {title}\ntags:\n  - t1\n---\n# {title}\n\n{body}\n{f}\n<!-- timeline -->\n{t}"

class Brain:
    """One scripted brain: slug -> [content, revision]; every call is logged."""
    def __init__(self, name): self.name = name; self.pages = {}; self.log = []; self.n = 0; self.fail_put = set(); self.mangle = None
    def rev(self): self.n += 1; return f"{self.name}-r{self.n}"
    def set(self, slug, content): self.pages[slug] = [content, self.rev()]
    def writes(self): return [x for x in self.log if x[0] in ("put", "delete")]

SRC, DST = Brain("src"), Brain("dst")
def fake_gb(side, args, stdin=None):
    b = SRC if side.name == "source" else DST
    if args[0] == "call":
        tool, prm = args[1], json.loads(args[2])
        if tool == "get_page":
            s = prm["slug"]
            if s not in b.pages: return 1, json.dumps({"error": {"code": "page_not_found", "message": "no such page"}})
            return 0, json.dumps({"content": b.pages[s][0], "revision": b.pages[s][1]}) + "\nUPGRADE_AVAILABLE x y\n"
        if tool == "list_pages":
            keys = sorted(b.pages); o, l = prm.get("offset", 0), prm["limit"]
            return 0, json.dumps({"pages": [{"slug": k} for k in keys[o:o + l]]})
        if tool == "delete_page":
            b.log.append(("delete", prm["slug"])); b.pages.pop(prm["slug"], None); return 0, "{}"
        return 1, json.dumps({"error": {"code": "unknown_tool"}})
    if args[0] == "put":
        s = args[1]
        if s in b.fail_put: return 1, '{"error": "boom"}'
        if "--expected-revision" in args and b.pages.get(s, [None, None])[1] != args[args.index("--expected-revision") + 1]:
            return 1, '{"error": "revision mismatch"}'
        b.log.append(("put", s)); b.set(s, b.mangle(s, stdin) if b.mangle else stdin); return 0, "{}"
    return 1, "{}"
REAL_GB = mp.gb
mp.gb = fake_gb

def run(*argv, expect=None):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = mp.main(["--from-home", "/h/src", "--to-home", "/h/dst", "--manifest", str(T / "run" / "manifest.json"), "--prefix", "projects/demo", *argv])
    return rc, buf.getvalue()
MAN = T / "run" / "manifest.json"; LED = T / "run" / "manifest.json.ledger.jsonl"
def reset():
    SRC.pages.clear(); DST.pages.clear(); SRC.log.clear(); DST.log.clear(); SRC.fail_put.clear(); DST.fail_put.clear(); DST.mangle = None
    for f in (MAN, LED):
        if f.exists(): f.unlink()
def seed():
    reset()
    SRC.set("projects/demo", page("Stackshot", "See [[projects/demo/design]] and [[projects/other-project]] and [[people/ann|Ann]].\n"
            "Notes: https://notes.example.invalid/acme/notes/blob/main/projects/demo/design.md and https://notes.example.invalid/acme/notes/blob/main/projects/other-project.md", ["one", "two", "three"], facts=True))
    SRC.set("projects/demo/design", page("Design", "Back to [[projects/demo]]; kept page [[projects/demo/private]].", ["a"]))
    SRC.set("projects/demo/private", page("Private", "stays", ["x"]))
    SRC.set("projects/demo/notes", page("Notes", "plain", []))
    SRC.set("projects/demo-labs", page("Labs", "another project that only shares the name prefix", ["l"]))
    SRC.set("projects/other-project", page("Other", "elsewhere", ["o"]))
    SRC.log.clear()
SET = ["projects/demo", "projects/demo/design", "projects/demo/notes"]      # with --keep private
KEEP = ["--keep", "projects/demo/private"]

# ---- plan: reads only
seed(); pr.entries = lambda: {"p1": {"page": "projects/demo"}, "p2": {"page": "projects/demo/design"}, "p3": {"page": "projects/demo/ghost"}, "p4": {"page": "projects/other-project"}}
rc, out = run(*KEEP, "--phase", "plan")
check("plan: exit 0", rc == 0, out)
check("plan: lists the set without the kept page and without the other project", all(f"plan {s} " in out for s in SET) and "demo/private  (" not in out and "demo-labs" not in out and "other-project  (" not in out, out)
check("plan: sizes, timeline rows, facts rows and mirror URLs of the top page", "plan projects/demo  (" in out and "3 timeline row(s), 2 facts row(s), 2 mirror URL(s)" in out, out)
check("plan: the outside links are listed, the inside ones are not", "projects/demo: [[projects/other-project]]" in out and "projects/demo: [[people/ann]]" in out
      and "mirror URL of projects/other-project" in out and "[[projects/demo/design]]" not in out and "mirror URL of projects/demo/design" not in out, out)
check("plan: a link to a kept page counts as outside", "projects/demo/design: [[projects/demo/private]]" in out, out)
check("plan: the record comparison names a page the record lacks and a key with no page", "page the record lacks: projects/demo/private" in out and "page the record lacks: projects/demo/notes" in out
      and "record key with no page: projects/demo/ghost" in out and "other-project" not in out.split("record:")[1].split("links pointing")[0], out)
check("plan: nothing written (no brain write, no manifest, no ledger, no run folder)", not SRC.writes() and not DST.writes() and not MAN.exists() and not LED.exists() and not (T / "run").exists())
check("plan: the source and the target must differ", mp.main(["--from-home", "/h/a", "--to-home", "/h/a", "--prefix", "projects/demo"]) == 2)

# ---- the dry run of copy writes nothing
rc, out = run(*KEEP, "--phase", "copy")
check("copy dry run: says what it would put and writes nothing", rc == 0 and "would be put" in out and not DST.pages and not DST.writes() and not MAN.exists() and not LED.exists(), out)
rc, out = run(*KEEP, "--phase", "copy", "--dry-run")
check("--dry-run is the same", rc == 0 and not DST.pages, out)

# ---- copy, apply
rc, out = run(*KEEP, "--phase", "copy", "--apply")
man = json.loads(MAN.read_text()); led = [json.loads(l) for l in LED.read_text().splitlines()]
check("copy: exit 0 and every page of the set is in the target, byte for byte", rc == 0 and sorted(DST.pages) == sorted(SET) and all(DST.pages[s][0] == SRC.pages[s][0] for s in SET), out)
check("copy: the kept page, the sibling project and the other project stay out", not any(k in DST.pages for k in ("projects/demo/private", "projects/demo-labs", "projects/other-project")))
check("copy: the ledger records every put", [r["slug"] for r in led if r["op"] == "put"] == SET and all(r["target"] == "target" for r in led), led)
check("copy: the manifest holds each page's revision and marks it copied", all(man["pages"][s]["copied"] and man["pages"][s]["rev"] == SRC.pages[s][1] for s in SET), man)
check("copy: the source was not written", not SRC.writes())
n = len(DST.writes())
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("copy rerun: idempotent, no put at all", rc == 0 and len(DST.writes()) == n and out.count("already in the target") == len(SET), out)

# ---- verify
rc, out = run(*KEEP, "--phase", "verify", "--apply")
man = json.loads(MAN.read_text())
check("verify: exit 0, the totals agree, every page is marked verified", rc == 0 and "pages 3" in out and all(man["pages"][s]["verified"] for s in SET), out)
tot = re.search(r"bytes source (\d+) / target (\d+), timeline rows (\d+) / (\d+), facts rows (\d+) / (\d+)", out)
check("verify: the counts are equal on both sides and non-zero", tot and tot.group(1) == tot.group(2) and tot.group(3) == tot.group(4) == "4" and tot.group(5) == tot.group(6) == "2", out)
c = DST.pages["projects/demo/design"][0]; DST.pages["projects/demo/design"][0] = c.replace("Back to", "Back tp", 1)
rc, out = run(*KEEP, "--phase", "verify", "--apply")
man = json.loads(MAN.read_text())
check("verify: a flipped byte in the target fails, names the page and unmarks it", rc == 1 and "FAIL projects/demo/design: body differs" in out and not man["pages"]["projects/demo/design"]["verified"]
      and man["pages"]["projects/demo"]["verified"], out)
rc, out = run(*KEEP, "--phase", "stub", "--apply")
check("stub: refuses a page that is not verified, stubs the verified ones", rc == 1 and "projects/demo/design: not stubbed: the copy is not verified" in out and SRC.pages["projects/demo/design"][0].startswith("---\ntype: project"), out)
SRC_AFTER_FIRST = {s: SRC.pages[s][0] for s in SET}
check("stub: the verified pages became pointers to the new brain; nothing was deleted on the source", SRC.pages["projects/demo"][0].startswith("---\ntype: redirect")
      and "redirect_to: projects/demo" in SRC.pages["projects/demo"][0] and "moved to the new brain" in SRC.pages["projects/demo"][0] and not [x for x in SRC.log if x[0] == "delete"])
check("stub: the pages of other projects and the kept page were not touched", all(SRC.pages[s][0].startswith("---\ntype: project") for s in ("projects/demo/private", "projects/demo-labs", "projects/other-project")))

# ---- a changed source, a changed target page, resume
seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
SRC.set("projects/demo/notes", SRC.pages["projects/demo/notes"][0] + "- **2026-02-01** | src — late edit\n")
rc, out = run(*KEEP, "--phase", "stub", "--apply")
check("stub: a page that changed since the copy is refused and reported; the others are stubbed", rc == 1 and "projects/demo/notes: refused: changed on the source since the copy" in out
      and SRC.pages["projects/demo/notes"][0].startswith("---\ntype: project") and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect"), out)
rc, out = run(*KEEP, "--phase", "verify", "--apply")
check("verify: the changed source is reported", rc == 1 and "projects/demo/notes" in out and "source changed since the copy" in out, out)
w = len(DST.writes())
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("copy: the changed page is put again, the others are skipped", rc == 0 and len(DST.writes()) == w + 1 and DST.writes()[-1] == ("put", "projects/demo/notes") and "put again" in out, out)
check("copy: the stubbed pages are not put (their source is a pointer)", out.count("already a pointer page") == 2, out)
rc, out = run(*KEEP, "--phase", "verify", "--apply"); rc2, out2 = run(*KEEP, "--phase", "stub", "--apply")
check("then verify and stub finish the move", rc == 0 and rc2 == 0 and SRC.pages["projects/demo/notes"][0].startswith("---\ntype: redirect"), out + out2)

seed(); DST.fail_put.add("projects/demo/design")
rc, out = run(*KEEP, "--phase", "copy", "--apply")
man = json.loads(MAN.read_text())
check("partial failure: the run reports it, keeps going and records what is done", rc == 1 and "FAIL put projects/demo/design" in out and sorted(DST.pages) == ["projects/demo", "projects/demo/notes"]
      and not man["pages"].get("projects/demo/design"), out)
DST.fail_put.clear(); DST.log.clear()
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("resume: only the missing page is put", rc == 0 and DST.writes() == [("put", "projects/demo/design")] and out.count("already in the target") == 2, (out, DST.writes()))

seed(); DST.set("projects/demo/notes", "---\ntype: note\n---\nsomeone else's page\n"); DST.log.clear()
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("a different page already in the target is refused and left alone", rc == 1 and "projects/demo/notes: a different page already stands in the target" in out and DST.pages["projects/demo/notes"][0].endswith("someone else's page\n")
      and ("put", "projects/demo/notes") not in DST.writes(), out)
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--undo-copy")
check("undo-copy: deletes only what the ledger lists, from the target, and never touches the source or the foreign page",
      rc == 0 and sorted(DST.pages) == ["projects/demo/notes"] and not SRC.writes() and sorted(x[1] for x in DST.log if x[0] == "delete") == ["projects/demo", "projects/demo/design"], (out, DST.log))
rc, out = run("--undo-copy")
check("undo-copy again: nothing left to delete", rc == 0 and "no page" in out, out)

# ---- undo-copy dry run, a changed target page, a flipped read-back
seed(); run(*KEEP, "--phase", "copy", "--apply"); DST.log.clear()
rc, out = run("--undo-copy")
check("undo-copy dry run: lists and deletes nothing", rc == 0 and out.count("would delete") == 3 and len(DST.pages) == 3 and not DST.writes(), out)
DST.pages["projects/demo/notes"][0] += "edited after the copy\n"
rc, out = run("--undo-copy", "--apply")
check("undo-copy: a target page changed since the put is not deleted", rc == 1 and "projects/demo/notes: the target page changed" in out and "projects/demo/notes" in DST.pages and len(DST.pages) == 1, out)
seed(); DST.mangle = lambda s, c: c.replace("plain", "plaim")
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("copy: a read-back that differs is a failure and the page is not marked copied", rc == 1 and "projects/demo/notes: read-back differs" in out and not json.loads(MAN.read_text())["pages"].get("projects/demo/notes"), out)

# ---- --mirror-dir: the board's page files
import shutil
MD = T / "pages"
def _raised(f):
    try: f()
    except ValueError: return True
    return False
seed()
rc, out = run(*KEEP, "--phase", "copy", "--mirror-dir", str(MD))
check("mirror dir, dry run: lists the files, writes none", rc == 0 and all(f"would write {MD}/{s}.md" in out for s in SET) and not MD.exists(), out)
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
check("mirror dir: each verified page is written to <dir>/<slug>.md with the target's bytes, folders created", rc == 0 and all((MD / f"{s}.md").read_bytes() == DST.pages[s][0].encode() for s in SET)
      and not (MD / "projects/demo/private.md").exists(), out)
before = {s: (MD / f"{s}.md").stat().st_mtime_ns for s in SET}
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
check("mirror dir: a rerun writes the same bytes (files left as they are)", rc == 0 and all((MD / f"{s}.md").read_bytes() == DST.pages[s][0].encode() for s in SET) and before == {s: (MD / f"{s}.md").stat().st_mtime_ns for s in SET}, out)
(MD / "projects/demo/notes.md").unlink()
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
check("mirror dir: a lost file is written back on a rerun, though the page is skipped", rc == 0 and (MD / "projects/demo/notes.md").exists(), out)
rc, out = run(*KEEP, "--phase", "verify", "--mirror-dir", str(MD))
check("mirror dir: verify passes when the files match the target", rc == 0, out)
(MD / "projects/demo/design.md").write_bytes(b"x" + (MD / "projects/demo/design.md").read_bytes()[1:])
(MD / "projects/demo/notes.md").unlink()
rc, out = run(*KEEP, "--phase", "verify", "--mirror-dir", str(MD))
check("mirror dir: verify catches a changed file and a missing file", rc == 1 and "design.md differs from the target" in out and "no file" in out and "notes.md" in out, out)
check("mirror dir: unsafe slugs are refused", all(_raised(lambda x=x: mp.mirror_path(str(MD), x)) for x in ("../x", "projects/../../x", "/abs")))
shutil.rmtree(MD, ignore_errors=True)

# ---- --only, --limit, batches
seed()
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--only", "projects/demo/design")
check("--only: one page is put; its link to the top page still counts as inside", rc == 0 and sorted(DST.pages) == ["projects/demo/design"], out)
rc, out = run(*KEEP, "--phase", "plan", "--only", "projects/demo/design")
check("--only: the plan's outside list is judged against the whole set", "projects/demo/design: [[projects/demo]]" not in out and "[[projects/demo/private]]" in out, out)
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--limit", "1")
check("--limit 1: one page of the set is looked at", rc == 0 and sorted(DST.pages) == ["projects/demo", "projects/demo/design"], (out, sorted(DST.pages)))
seed()
for i in range(30): SRC.set(f"projects/demo/p{i:02d}", page(f"P{i}", "x"))
SRC.log.clear()
rc, out = run("--phase", "copy", "--apply")
check("batches of 25: 34 pages go in two batches, each read back", rc == 0 and "batch 1: 25 of 25" in out and "batch 2: 9 of 9" in out and len(DST.pages) == 34, out)
rc, out = run("--phase", "verify", "--apply")
check("batches: verify of the whole set", rc == 0 and "pages 34" in out, out)

# ---- the env file is read into the CLI environment and never printed
envf = T / "db.env"; envf.write_text("# c\nexport DATABASE_URL='postgres://u:secretvalue123@h/db'\nOTHER=plainvalue9\n")
ev = mp.load_env(str(envf))
check("env file: values are read, quotes and export are taken off", ev == {"DATABASE_URL": "postgres://u:secretvalue123@h/db", "OTHER": "plainvalue9"}, ev)
import subprocess
class R:
    returncode = 0; stdout = "connected to postgres://u:secretvalue123@h/db"; stderr = ""
seen = {}
def fake_run(cmd, **kw): seen["env"] = kw["env"]; return R()
real = subprocess.run; mp.gb = REAL_GB; mp.subprocess.run = fake_run
try: rc, out = mp.gb(mp.Side("t", "/h/x", str(envf)), ["x"])
finally: mp.subprocess.run = real; mp.gb = fake_gb
check("env file: the CLI gets GBRAIN_HOME and the settings; the output has the values blanked", seen["env"].get("GBRAIN_HOME") == "/h/x" and seen["env"].get("OTHER") == "plainvalue9" and "secretvalue123" not in out and "***" in out, (seen.get("env", {}).get("GBRAIN_HOME"), out))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
