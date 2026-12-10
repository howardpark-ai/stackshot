"""Scenario test for move_pages.py (the move of a project's pages from one gbrain brain to another) — two scripted brain stand-ins (one can be a thin client that refuses `call`), no gbrain CLI, no database.

The stand-ins are dicts behind a fake `gb(side, args, stdin)`: `call get_page`, `call list_pages`, `put` (with `--expected-revision`), `call delete_page`.
Covers: the dry run writes nothing (plan and copy); the plan's counts, outside-link report and mirror-URL count; the project record comparison; `--keep`;
copy, with a read-back and a ledger; an idempotent rerun; a changed source (verify and stub refuse, a second copy puts again); a partial failure and its
resume; verify catching a flipped byte; stub only for a verified, unchanged page, and never a delete on the source; `--undo-copy` deleting from the target only;
a different page in the target left alone; batches of 25; a page the brain trimmed of trailing newlines and stamped is accepted while a changed word fails;
a pointer page nobody stubbed is skipped by copy, verify and stub.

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

# The shapes below are the ones gbrain's own operations return (read from its source: list_pages and get_timeline answer with a BARE ARRAY, list_pages rows carry
# source_id, put over an existing page needs the revision just read, delete_page needs expected_revision, a missing page is the code page_not_found).
LIST_ROW = {"slug": "", "source_id": "default", "type": "project", "title": "Dummy", "updated_at": "2026-01-01 00:00:00+00", "updated_at_iso": "2026-01-01T00:00:00.000Z"}
TIMELINE_ROW = {"id": 1, "slug": "", "date": "2026-01-01", "source": "src", "summary": "dummy", "detail": ""}
NOTICE = "\nUPGRADE_AVAILABLE 0.1 0.2\ngbrain 0.1 -> 0.2 available.\n"
class Brain:
    """One scripted brain: slug -> [content, revision]; every call is logged."""
    def __init__(self, name): self.name = name; self.pages = {}; self.log = []; self.n = 0; self.fail_put = set(); self.mangle = None; self.sources = {}; self.calls = []; self.putargs = []; self.tl_extra = {}; self.thin = False; self.no_ids = False; self.named = []; self.stuck = set(); self.other_err = {}; self.too_large = set()
    def rev(self): self.n += 1; return f"{self.name}-r{self.n}"
    def set(self, slug, content): self.pages[slug] = [content, self.rev()]
    def writes(self): return [x for x in self.log if x[0] in ("put", "delete")]

SRC, DST = Brain("src"), Brain("dst")
def err(code): return 1, json.dumps({"error": code, "code": code, "message": code})
def drops_rows(b, s_, new):
    """What gbrain's put does: a put whose text has fewer dated timeline rows than the page holds is refused, nothing written."""
    n = len(mp.DATED.findall(b.pages[s_][0])) if s_ in b.pages else 0
    return n and len(mp.DATED.findall(new)) < n
REFUSED = "Error [timeline_rows_would_be_removed]: This put_page has no Timeline section, so it would delete rows; nothing was written\n"
SHRINK_FLOOR = 256 * 1024
def shrink_refusal(b, s_, new, args):
    """What gbrain's put does with a page over 256 KB: a body under half the stored one is refused unless `--allow-shrink` is given (a slug in `stuck` is refused even then); `other_err` holds a slug's fixed refusal."""
    if s_ in b.other_err: return b.other_err[s_]
    if s_ not in b.pages: return None
    old = len(b.pages[s_][0].encode()); n = len(new.encode())
    if old > SHRINK_FLOOR and n * 2 < old and ("--allow-shrink" not in args or s_ in b.stuck):
        return f"Error [page_shrink_refused]: Refusing to replace {s_} ({old} bytes) with {n} bytes: under 50% of the stored body. Nothing was written.\nFix: pass allow_shrink\n"
    return None
# A thin-client brain (what the main brain is on a client box). Shapes read from the real CLI of such a client: `call <tool>` exits 1 with the error on stderr and nothing on stdout;
# `list ... --json` answers with the bare array of rows (slug, source_id, type, title, updated_at, updated_at_iso), at most 100 a call; `get` answers as the local one; `timeline SLUG --json`
# answers with a bare array of rows (id, page_id, date, source, summary, detail, trust_tier, origin, ...) and `[]` for a page it has not; `get` of a missing page exits 1 with page_not_found.
THIN_REFUSAL = ("Error [requires_local_engine]: `gbrain call` is not routable (thin-client of https://brain.example.invalid/mcp); run it on the brain host.\n"
                "Fix: gbrain call\nWhy: `call` dispatches against a local engine. Use the named CLI command or an authorized MCP tool through your agent, or run `gbrain call` on the host.\n"
                "Docs: https://brain.example.invalid/docs\n")
AUTH_FAIL = "Error [unauthorized]: the client secret was rejected\n"
TL_REAL = {"id": 1, "page_id": 7, "date": "2026-01-01T00:00:00.000Z", "source": "src", "summary": "dummy", "detail": "", "created_at": "2026-01-01T00:00:00.000Z", "origin": "page", "quoted": False, "trust_tier": "user"}
def thin_gb(b, side, args, stdin):
    b.named.append(list(args))
    env, _x, why = mp.side_env(side)
    if args[0] == "call": return 1, THIN_REFUSAL
    if not env.get(mp._brains.SECRET_ENV): return 1, AUTH_FAIL            # the remote needs the client secret on every forwarded command
    flag = lambda n: args[args.index(n) + 1] if n in args else None
    if args[0] == "list":
        keys = sorted(k for k in b.pages if k.startswith(flag("--slug-prefix") or ""))
        rows = [{**LIST_ROW, "slug": k, "source_id": src} for k in keys for src in b.sources.get(k, ["default"])]
        if b.no_ids: rows = [{k: v for k, v in r.items() if k != "source_id"} for r in rows]
        o, l = int(flag("--offset") or 0), min(int(flag("--limit") or 50), 100)
        return 0, json.dumps(rows[o:o + l], indent=2)
    if args[0] == "get":
        if args[1] not in b.pages: return 1, json.dumps({"error": "page_not_found", "code": "page_not_found", "message": "Page not found: " + args[1]}) + "\nError [page_not_found]: Page not found: " + args[1] + "\n"
        content, rev = b.pages[args[1]]
        if args[1] in b.too_large:      # over the connection's cap: the whole read is refused, the plain `get` pages it
            if "--include-content" in args: return err("page_too_large_for_inline")
            return 0, json.dumps({"slug": args[1], "revision": rev, "content": content, "windows": 3})
        return 0, json.dumps({"content": content, "revision": rev})
    if args[0] == "timeline":
        s_ = args[1]; n = len(mp.DATED.findall(b.pages[s_][0])) + b.tl_extra.get(s_, 0) if s_ in b.pages else 0
        return 0, json.dumps([{**TL_REAL, "id": i} for i in range(min(n, int(flag("--limit") or 100)))], indent=2)
    if args[0] == "put":
        s_ = args[1]; b.putargs.append((s_, list(args[2:])))
        if s_ in b.pages and b.pages[s_][1] != flag("--expected-revision"): return 1, "Error [revision_conflict]: stale\n"
        why = shrink_refusal(b, s_, stdin, args)
        if why: return 1, why
        if drops_rows(b, s_, stdin): return 1, REFUSED
        b.log.append(("put", s_)); b.set(s_, stdin); return 0, "{}"
    return 1, "Error [unknown_command]\n"
def fake_gb(side, args, stdin=None):
    b = SRC if side.name == "source" else DST
    if b.thin: return thin_gb(b, side, args, stdin)
    if args[0] == "call":
        tool, prm = args[1], json.loads(args[2]); b.calls.append((tool, prm))
        if tool == "get_page":
            s = prm["slug"]
            if s not in b.pages: return err("page_not_found")
            return 0, json.dumps({"content": b.pages[s][0], "revision": b.pages[s][1]}) + NOTICE
        if tool == "list_pages":
            keys = sorted(k for k in b.pages if k.startswith(prm.get("slug_prefix", "")))
            rows = [{**LIST_ROW, "slug": k, "source_id": src} for k in keys for src in b.sources.get(k, ["default"])]
            if prm.get("sort") != "slug": rows.reverse()       # the default order is updated_desc: a caller that does not sort gets unstable pages
            o, l = prm.get("offset", 0), min(prm.get("limit", 50), 100)
            return 0, json.dumps(rows[o:o + l], indent=2) + NOTICE
        if tool == "get_timeline":
            s = prm["slug"]
            n = len(mp.DATED.findall(b.pages[s][0])) + b.tl_extra.get(s, 0) if s in b.pages else 0
            return 0, json.dumps([{**TIMELINE_ROW, "slug": s, "id": i} for i in range(n)]) + NOTICE
        if tool == "delete_page":
            s = prm["slug"]
            if s not in b.pages: return err("page_not_found")
            if prm.get("expected_revision") is None: return err("revision_required")
            if prm["expected_revision"] != b.pages[s][1]: return err("revision_conflict")
            b.log.append(("delete", s)); b.pages.pop(s); return 0, json.dumps({"status": "deleted", "slug": s})
        return err("unknown_tool")
    if args[0] == "put":
        s = args[1]; b.putargs.append((s, list(args[2:])))
        if s in b.fail_put: return 1, '{"error": "boom"}'
        if s in b.pages:
            if "--expected-revision" not in args: return err("revision_required")
            if b.pages[s][1] != args[args.index("--expected-revision") + 1]: return err("revision_conflict")
        if drops_rows(b, s, stdin): return 1, REFUSED
        why = shrink_refusal(b, s, stdin, args)
        if why: return 1, why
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
    mp.THIN.clear(); SRC.thin = DST.thin = SRC.no_ids = False; SRC.named.clear(); DST.named.clear()
    SRC.pages.clear(); DST.pages.clear(); SRC.log.clear(); DST.log.clear(); SRC.fail_put.clear(); DST.fail_put.clear(); DST.mangle = None; SRC.stuck.clear(); SRC.other_err.clear()
    for b in (SRC, DST): b.calls.clear(); b.putargs.clear(); b.sources.clear(); b.tl_extra.clear()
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

# ---- the real gbrain shapes and rules (findings 1 to 7 of the first verification)
seed()
srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
check("1 list_pages: a bare array of rows is read (not just its first object), sorted by slug with a literal prefix", list(srcs) == sorted(srcs) and len(srcs) == 4 and srcs["projects/demo"] == ["default"]
      and all(c[1].get("sort") == "slug" and c[1].get("slug_prefix") == "projects/demo" for c in SRC.calls if c[0] == "list_pages"), (srcs, SRC.calls[:1]))
for i in range(230): SRC.set(f"projects/demo/bulk{i:03d}", page("B", "x"))
SRC.calls.clear(); srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
check("1 list_pages: paging by limit 100 and offset reaches every page (234 in three calls)", len(srcs) == 234 and [c[1]["offset"] for c in SRC.calls] == [0, 100, 200], (len(srcs), [c[1] for c in SRC.calls]))
seed(); run(*KEEP, "--phase", "copy", "--apply")
check("3 the first copy of new pages sends no revision", len(DST.putargs) == 3 and all(a == [] for s, a in DST.putargs), DST.putargs)
SRC.set("projects/demo/design", SRC.pages["projects/demo/design"][0] + "- **2026-02-01** | src - edit\n")
DST.putargs.clear(); rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("3 a changed source is put again against the target's revision just read (the CLI refuses a put over a page without it)", rc == 0 and len(DST.putargs) == 1 and DST.putargs[0][1][:1] == ["--expected-revision"] and DST.pages["projects/demo/design"][0] == SRC.pages["projects/demo/design"][0], (out, DST.putargs))
DST.calls.clear(); rc, out = run("--undo-copy", "--apply")
dels = [c[1] for c in DST.calls if c[0] == "delete_page"]
check("2 undo-copy sends the revision it just read to delete_page (the CLI refuses a delete without it)", rc == 0 and len(dels) == 3 and all(d.get("expected_revision") for d in dels) and not DST.pages, (out, dels))
TS = mp.Side("target", "/h", "")
check("2 the stand-in itself refuses a delete with no revision", fake_gb(TS, ["call", "delete_page", json.dumps({"slug": "projects/demo/x"})])[0] == 1)
DST.set("projects/demo/x", "---\n---\nx\n")
check("2 ...and a put over an existing page with none (revision_required)", mp._rp.error_code(fake_gb(TS, ["put", "projects/demo/x"], "y")[1]) == "revision_required")
check("2 ...and a delete with none on a page that is there", mp._rp.error_code(fake_gb(TS, ["call", "delete_page", json.dumps({"slug": "projects/demo/x"})])[1]) == "revision_required")
DST.pages.clear()
def read_with(fn):
    mp.gb = fn
    try: return mp.read(mp.Side("source", "/h", ""), "projects/demo/x")
    except mp.Unreadable: return "raised"
    finally: mp.gb = fake_gb
check("4 read: the exact code page_not_found is an absent page", read_with(lambda side, args, stdin=None: err("page_not_found")) is None)
check("4 read: 'host not found', 'command not found' and source_not_found are failures, never an absent page",
      [read_with(lambda side, args, stdin=None, o=o: (rc, o)) for rc, o in ((1, "ssh: could not resolve hostname: host not found"), (127, "bash: gbrain: command not found"),
                                                                            (1, json.dumps({"code": "source_not_found", "error": "source not found"})))] == ["raised"] * 3)
for k in ("GBRAIN_DATABASE_URL", "DATABASE_URL"):
    seed(); os.environ[k] = "postgres://u:neverprintme@h/db"
    try: rc, out = run("--phase", "plan")
    finally: os.environ.pop(k)
    check(f"5 {k} in the environment and no env file on a side: refused, nothing read, the value not printed", rc == 2 and k in out and "neverprintme" not in out and not SRC.calls and not DST.calls, out)
efa, efb = T / "a.env", T / "b.env"; efa.write_text("DATABASE_URL=postgres://u:aaaaaa@h/a\n"); efb.write_text("DATABASE_URL=postgres://u:bbbbbb@h/b\n")
seed(); os.environ["DATABASE_URL"] = "postgres://u:neverprintme@h/db"
try: rc, out = run("--phase", "plan", "--from-env", str(efa), "--to-env", str(efb)); rc1, out1 = run("--phase", "plan", "--from-env", str(efa))
finally: os.environ.pop("DATABASE_URL")
check("5 each side with an env file that sets it: the run goes on; one side without: refused", rc == 0 and "plan projects/demo " in out and rc1 == 2 and "target" in out1, (out, out1))
seed(); run(*KEEP, "--phase", "copy", "--apply")
check("6 server_timeline reads a bare array, and [] for a page the brain does not have", mp.server_timeline(mp.Side("source", "/h", ""), "projects/demo") == 3 and mp.server_timeline(TS, "projects/demo/none") == 0)
DST.tl_extra["projects/demo"] = 2
rc, out = run(*KEEP, "--phase", "verify")
check("6 verify compares the timeline rows the two brains hold", rc == 1 and "timeline rows held by the brains 3 vs 5" in out, out)
seed(); SRC.sources["projects/demo/design"] = ["default", "extra"]
rc, out = run(*KEEP, "--phase", "plan"); rc2, out2 = run(*KEEP, "--phase", "copy", "--apply")
check("7 a slug in more than one source is refused, in plan and in copy, and nothing is put", rc == 1 and rc2 == 1 and "more than one source" in out and "projects/demo/design: default, extra" in out and not DST.writes() and not DST.pages, (out, out2))
seed(); rc, out = run(*KEEP, "--phase", "plan")
check("7 the plan prints the source ids it saw", "source ids seen on the source: default" in out, out)


# ---- a thin-client source (the main brain on a client box): the CLI refuses `call`, the named commands answer, the client secret comes from the brain's secret_file
import stat, subprocess
from pathlib import Path
real = subprocess.run
SECF = T / "thin.secret"; SECF.write_text("thin-secret-value-0123456789\n"); SECF.chmod(0o600)
THIN_BRAIN = mp._brains.Brain(name="main", path=Path(tmp) / "brain", home="/h/src", secret_file=str(SECF))
mp._brains.all_brains = lambda: [THIN_BRAIN]
seed(); SRC.thin = True
rc, out = run(*KEEP, "--phase", "plan")
check("thin source: the plan reads the list, the pages and the timelines through the named commands", rc == 0 and all(f"plan {s} " in out for s in SET) and "3 timeline row(s), 2 facts row(s)" in out and "FAIL" not in out, out)
check("thin source: `call` was tried once (the refusal is the signal), then only named commands", sum(1 for a in SRC.named if a[0] == "call") == 1 and {a[0] for a in SRC.named} == {"call", "list", "get"}, [a[:2] for a in SRC.named][:6])
check("thin source: the list is the named list, a literal prefix sorted by slug, paged by limit 100 and offset", ["list", "--slug-prefix", "projects/demo", "--sort", "slug", "--limit", "100", "--offset", "0", "--json"] in SRC.named, SRC.named[:3])
check("thin source: the source ids are seen and said", "source ids seen on the source: default" in out and "no source id" not in out, out)
check("thin source: nothing written and the secret never printed", not SRC.writes() and not DST.writes() and "thin-secret-value" not in out)
SRC.too_large = {"projects/demo"}; SRC.named.clear()
try: got = mp.read(mp.Side("source", "/h/src", ""), "projects/demo")
except mp.Unreadable as e: got = str(e)
check("thin source: a page too large for one response is read through the paged get", got == mp.Page(*SRC.pages["projects/demo"]) and ["get", "projects/demo", "--json"] in SRC.named, got)
SRC.too_large = set()
for i in range(230): SRC.set(f"projects/demo/bulk{i:03d}", page("B", "x"))
SRC.named.clear(); srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
check("thin source: paging reaches every page (234 pages, three list calls)", len(srcs) == 234 and [a[a.index("--offset") + 1] for a in SRC.named if a[0] == "list"] == ["0", "100", "200"], (len(srcs), SRC.named))
seed(); SRC.thin = True; run(*KEEP, "--phase", "copy", "--apply"); rc, out = run(*KEEP, "--phase", "verify", "--apply")
man = json.loads(MAN.read_text())
check("thin source: copy puts into the local target, verify compares the timeline rows both brains hold (the thin client's rows by `timeline`)", rc == 0 and all(man["pages"][s]["verified"] for s in SET) and any(a[0] == "timeline" for a in SRC.named) and "not available" not in out, out)
rc, out = run(*KEEP, "--phase", "stub", "--apply")
check("thin source: stub puts the pointer through the named put against the revision read", rc == 0 and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect") and not [x for x in SRC.log if x[0] == "delete"], out)
seed(); SRC.thin = True; run(*KEEP, "--phase", "copy", "--apply"); SRC.tl_extra["projects/demo"] = 100
rc, out = run(*KEEP, "--phase", "verify")
check("thin source: a timeline answer that reaches the remote's 100 rows is not trusted as a count: said, the page compared by text", rc == 0 and "not available for 1 page(s)" in out, out)
# the secret: sent from the brain's secret_file, redacted from any output, refused when it cannot be read
seen = {}
class RR:
    returncode = 1; stdout = ""; stderr = "echo of thin-secret-value-0123456789 in an error"
def fake_run2(cmd, **kw): seen["env"] = kw["env"]; seen["cmd"] = cmd; return RR()
mp.gb = REAL_GB; mp.subprocess.run = fake_run2
try: rc, out = mp.gb(mp.Side("source", "/h/src", ""), ["list"])
finally: mp.subprocess.run = real; mp.gb = fake_gb
check("thin source: the client secret from the secret_file reaches the CLI's environment with the brain's home, and is blanked from the output", seen["env"].get(mp._brains.SECRET_ENV) == "thin-secret-value-0123456789" and seen["env"].get("GBRAIN_HOME") == "/h/src" and "thin-secret-value" not in out and "[redacted]" in out, out)
mp._rp.ENV[mp._brains.SECRET_ENV] = "parent-secret-value-xyz"
try: pe = mp.side_env(mp.Side("target", "/h/dst", ""))[0]
finally: mp._rp.ENV.pop(mp._brains.SECRET_ENV)
check("a side that is no thin brain gets none of the parent's client secret", mp._brains.SECRET_ENV not in pe)
SECF.chmod(0o644)
seed(); SRC.thin = True; rc, out = run(*KEEP, "--phase", "plan")
check("thin source: a secret_file others can read is refused, nothing is sent, the value is not printed", rc == 1 and "refused" in out and "thin-secret-value" not in out and not any(a[0] in ("list", "get") for a in SRC.named), out)
SECF.chmod(0o600)
mp._brains.all_brains = lambda: []
seed(); SRC.thin = True; rc, out = run(*KEEP, "--phase", "plan")
check("thin source: a home that is no configured brain has no secret: refused with the reason, no named command runs", rc == 1 and "thin client" in out and "no client secret is readable" in out and not any(a[0] in ("list", "get") for a in SRC.named), out)
mp._brains.all_brains = lambda: [THIN_BRAIN]
# source ids: a thin list that names none
seed(); SRC.thin = True; SRC.no_ids = True
rc, out = run(*KEEP, "--phase", "plan")
check("no source ids: the plan runs and says the guard cannot check, and what --apply needs", rc == 0 and "some pages name none" in out and "--apply is refused without --assume-default-source" in out and "source ids seen on the source: none" in out, out)
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("no source ids: --apply is refused and nothing is put", rc == 1 and "--assume-default-source" in out and not DST.pages and not DST.writes(), out)
rc, out = run(*KEEP, "--phase", "plan", "--assume-default-source")
check("no source ids: the plan line says the flag takes them as the default source", "taken as the default source (--assume-default-source)" in out, out)
rc, out = run(*KEEP, "--phase", "copy", "--apply", "--assume-default-source")
check("no source ids: with --assume-default-source the copy goes on", rc == 0 and sorted(DST.pages) == sorted(SET), out)
seed(); rc, out = run(*KEEP, "--phase", "plan")
check("a local list that names its source ids: no such line, no flag needed", "some pages name none" not in out)
mp._brains.all_brains = lambda: []

# ---- the env file is read into the CLI environment and never printed
envf = T / "db.env"; envf.write_text("# c\nexport DATABASE_URL='postgres://u:secretvalue123@h/db'\nOTHER=plainvalue9\n")
ev = mp.load_env(str(envf))
check("env file: values are read, quotes and export are taken off", ev == {"DATABASE_URL": "postgres://u:secretvalue123@h/db", "OTHER": "plainvalue9"}, ev)
import subprocess
class R:
    returncode = 0; stdout = "connected to postgres://u:secretvalue123@h/db"; stderr = ""
seen = {}
def fake_run(cmd, **kw): seen["env"] = kw["env"]; return R()
mp.gb = REAL_GB; mp.subprocess.run = fake_run
try: rc, out = mp.gb(mp.Side("t", "/h/x", str(envf)), ["x"])
finally: mp.subprocess.run = real; mp.gb = fake_gb
check("env file: the CLI gets GBRAIN_HOME and the settings; the output has the values blanked", seen["env"].get("GBRAIN_HOME") == "/h/x" and seen["env"].get("OTHER") == "plainvalue9" and "secretvalue123" not in out and "***" in out, (seen.get("env", {}).get("GBRAIN_HOME"), out))

# ---- the brain's own normalization is no difference (trailing newlines, its frontmatter stamps); a pointer page nobody stubbed is skipped
NS = "projects/demo/notes"
def brain_norm(s_, c): return c.replace("---\n", "---\ningested_at: 2026-03-01\nsource_kind: page\ningested_via: put\n", 1).rstrip("\n") + "\n"
seed(); SRC.set(NS, SRC.pages[NS][0] + "\n\n"); DST.mangle = brain_norm
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("trailing newlines: copy accepts the read-back of a page the brain trimmed and stamped", rc == 0 and "differs" not in out and DST.pages[NS][0] != SRC.pages[NS][0] and sorted(DST.pages) == sorted(SET), out)
rc, out = run(*KEEP, "--phase", "verify", "--apply")
check("trailing newlines: verify accepts it", rc == 0 and "FAIL" not in out and json.loads(MAN.read_text())["pages"][NS]["verified"], out)
MAN.unlink(); LED.unlink(); DST.log.clear()
rc, out = run(*KEEP, "--phase", "copy", "--apply")
man = json.loads(MAN.read_text())
check("trailing newlines: a rerun with no manifest takes the normalized page in the target as copied, with no put", rc == 0 and not DST.writes() and out.count("already in the target") == len(SET) and man["pages"][NS]["copied"], out)
DST.pages[NS][0] = DST.pages[NS][0].replace("plain", "plaim")
rc, out = run(*KEEP, "--phase", "verify", "--apply")
check("content difference: verify still fails a changed word", rc == 1 and f"FAIL {NS}: body differs" in out, out)
MAN.unlink(); DST.log.clear()
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("content difference: a changed page with no manifest is still refused and not put", rc == 1 and f"{NS}: a different page already stands in the target" in out and not DST.writes(), out)
seed(); DST.mangle = lambda s_, c: brain_norm(s_, c).replace("plain", "plaim")
rc, out = run(*KEEP, "--phase", "copy", "--apply")
check("content difference: a read-back with a changed word still fails besides the stamps", rc == 1 and f"{NS}: read-back differs" in out, out)

PTR = "---\ntype: redirect\ntitle: moved elsewhere\nredirect_to: projects/demo/notes\n---\n\n# moved\n"
seed(); SRC.set(NS, PTR); SRC.log.clear()
rcs = [run(*KEEP, "--phase", ph, "--apply") for ph in ("plan", "copy", "verify", "stub")]
check("pointer page not stubbed by us: skipped in plan, copy, verify and stub, no FAIL", all(rc == 0 and "FAIL" not in out and f"skip {NS}: already a pointer page" in out for rc, out in rcs), rcs)
check("pointer page not stubbed by us: not put, not recorded, not rewritten", NS not in DST.pages and NS not in json.loads(MAN.read_text())["pages"] and SRC.pages[NS][0] == PTR, SRC.log)
seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); run(*KEEP, "--phase", "stub", "--apply")
rcs = [run(*KEEP, "--phase", ph, "--apply") for ph in ("copy", "verify", "stub")]
check("pointer page we stubbed: copy skips it, verify checks the target against the manifest, stub says already stubbed", all(rc == 0 for rc, _ in rcs) and "already a pointer page" in rcs[0][1] and "stubbed; target matches the manifest" in rcs[1][1] and "already stubbed" in rcs[2][1], rcs)
DST.pages[NS][0] = DST.pages[NS][0].replace("plain", "plaim")
rc, out = run(*KEEP, "--phase", "verify", "--apply")
check("pointer page we stubbed: a changed target is still a FAIL in verify", rc == 1 and f"FAIL {NS}: stubbed; target differs from the manifest" in out, out)

# ---- the stub keeps the source page's timeline rows (the brain refuses a put that would drop them) and adds its own row after them
import types
A = types.SimpleNamespace(to_name="the new brain", to_mirror=MIRROR, why="moved")
TODAY = mp.datetime.datetime.now(mp._cfg.tz()).strftime("%Y-%m-%d")
NEWROW = f"- **{TODAY}** | " + str(mp._cfg.get("pages", "timeline_source") or "stackshot") + " - Moved to the new brain: moved\n"
def rows_of(t): return re.findall(r"(?m)^- \*\*\d{4}-\d\d-\d\d\*\*.*$", t)
src_page = page("Stackshot", "body", ["one", "two", "three"])
st = mp.stub_text(src_page, "projects/demo", A)
check("stub text: every source row is kept unchanged and the new row follows them in order", rows_of(st) == rows_of(src_page) + [NEWROW.rstrip("\n")] and st.endswith(NEWROW) and "<!-- timeline -->" in st and st.startswith("---\ntype: redirect\n"), st)
head = src_page.split("<!-- timeline -->")[0] + "<!-- timeline -->\n\n## Timeline\n"
rows = "".join(f"- **2026-02-0{i}** | src - r{i}\n" for i in (1, 2))
st = mp.stub_text(head + rows, "projects/demo", A)
check("stub text: a page with a `## Timeline` heading keeps marker, heading and rows", st.endswith("<!-- timeline -->\n\n## Timeline\n" + rows + NEWROW) and mp.is_redirect(st), st)
st = mp.stub_text(page("Notes", "plain", []), "projects/demo/notes", A)
check("stub text: a page without rows gets the same stub as before", st == "---\ntype: redirect\ntitle: moved to the new brain: projects/demo/notes\nredirect_to: projects/demo/notes\ntags:\n  - t1\n---\n\n# moved to the new brain\n\n"
      "This page moved to the new brain under the same slug `projects/demo/notes`: [Notes](" + MIRROR.replace("{slug}", "projects/demo/notes") + ")\n\n" + NEWROW, st)
st = mp.stub_text("---\ntype: project\nname: Bare\n---\n# Bare\n\nno timeline at all\n", "projects/demo/bare", A)
check("stub text: a page with no timeline section ends with the new row alone", rows_of(st) == [NEWROW.rstrip("\n")] and "<!-- timeline -->" not in st, st)
seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
before = {k: SRC.pages[k][0] for k in SET}
rc, out = run(*KEEP, "--phase", "stub", "--apply")
check("stub: the brain, which refuses a put that drops rows, takes every pointer and the source keeps all its rows", rc == 0 and "timeline_rows_would_be_removed" not in out
      and all(SRC.pages[k][0].startswith("---\ntype: redirect") and rows_of(SRC.pages[k][0])[:-1] == rows_of(before[k]) for k in SET), out)
# ---- a page over 256 KB: the brain refuses a put under half its size unless the shrink override is given; the stub of a verified copy retries once with it
def big_seed():
    seed(); SRC.set("projects/demo", page("Stackshot", "filler line of the huge root page\n" * 9000, ["one", "two"])); SRC.log.clear()
    run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); SRC.putargs.clear()
mp._brains.all_brains = lambda: [THIN_BRAIN]        # the thin source's client secret
for thin in (False, True):
    tag = "thin source: " if thin else ""
    big_seed(); SRC.thin = thin
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    pa = [a for s_, a in SRC.putargs if s_ == "projects/demo"]
    check(tag + "stub: a huge page is stubbed through one retry and reads back as the pointer", rc == 0 and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect") and len(pa) == 2 and "--allow-shrink" not in pa[0] and "--allow-shrink" in pa[1], (out, pa))
    check(tag + "stub: the retry keeps the revision guard and the output says it was forced", pa[1][:2] == pa[0][:2] and pa[0][0] == "--expected-revision" and "--force" not in pa[1] and "stub projects/demo (forced past the shrink guard: verified copy)" in out, (out, pa))
    check(tag + "stub: a small page never takes the retry", all(len(a) == 2 for s_, a in SRC.putargs if s_ != "projects/demo") and len([1 for s_, a in SRC.putargs if s_ == "projects/demo/notes"]) == 1 and "forced" not in out.replace("stub projects/demo (forced", ""), SRC.putargs)
    big_seed(); SRC.thin = thin; SRC.other_err["projects/demo"] = "Error [revision_conflict]: stale\n"
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check(tag + "stub: another error code is not retried and stays a failure", rc == 1 and "FAIL stub projects/demo" in out and "revision_conflict" in out and len([1 for s_, a in SRC.putargs if s_ == "projects/demo"]) == 1 and "forced" not in out, (out, SRC.putargs))
    big_seed(); SRC.thin = thin; SRC.stuck.add("projects/demo")
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check(tag + "stub: a shrink refusal that persists with the override is a failure after one retry", rc == 1 and "FAIL stub projects/demo" in out and "page_shrink_refused" in out and len([1 for s_, a in SRC.putargs if s_ == "projects/demo"]) == 2
          and SRC.pages["projects/demo"][0].startswith("---\ntype: project") and "projects/demo" not in [k for k, v in json.loads(MAN.read_text())["pages"].items() if v.get("stubbed")], (out, SRC.putargs))
# ---- --restub: a stubbed pointer gets the mirror link; dry run by default, one page with --limit 1, idempotent, only stubbed pages
NEWMIR = "https://mirror.example.invalid/acme/brain/blob/main/{slug}.md"
RS = ["--phase", "stub", "--to-mirror", NEWMIR, "--restub"]
def stubbed_seed(only=None):
    seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); run(*KEEP, "--phase", "stub", "--apply", *(["--only", only] if only else []))
    SRC.log.clear(); SRC.putargs.clear()
stubbed_seed(); old = {k: SRC.pages[k][0] for k in SET}; oldm = MAN.read_text()
rc, out = run(*KEEP, *RS)
check("restub dry run: says what it would do, writes nothing (no put, no manifest change, no ledger row)", rc == 0 and out.count("would restub") == 3 and not SRC.writes() and MAN.read_text() == oldm
      and all(SRC.pages[k][0] == old[k] for k in SET) and "restub" not in LED.read_text(), out)
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
man = json.loads(MAN.read_text())["pages"]; done = [k for k in SET if "restubbed" in man[k]]
url0 = NEWMIR.replace("{slug}", "projects/demo")
check("restub --apply --limit 1: one page is rewritten, with the mirror link and its target label; the manifest records the URL", rc == 0 and done == ["projects/demo"] and SRC.writes() == [("put", "projects/demo")]
      and f"[Stackshot]({url0})" in SRC.pages["projects/demo"][0] and man["projects/demo"]["restubbed"] == url0 and man["projects/demo"]["stubbed"], (out, man))
new0 = SRC.pages["projects/demo"][0]
check("restub: only the link line changed, the pointer keeps its frontmatter and its timeline rows", mp.is_redirect(new0) and rows_of(new0) == rows_of(old["projects/demo"])
      and [l for l in new0.split("\n") if l not in old["projects/demo"].split("\n")] == [l for l in new0.split("\n") if url0 in l] and SRC.putargs[0][1][0] == "--expected-revision", new0)
check("restub: the other pages were not touched", all(SRC.pages[k][0] == old[k] for k in SET if k != "projects/demo"))
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1", "--only", "projects/demo")
check("restub: a second run of the same page skips it and writes nothing", rc == 0 and "skip projects/demo: already restubbed" in out and len(SRC.writes()) == 1, out)
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
man = json.loads(MAN.read_text())["pages"]
check("restub --limit 1: the next run skips the done page and advances to the next one", rc == 0 and "restub projects/demo/design" in out and len(SRC.writes()) == 2 and "restubbed" in man["projects/demo/design"] and "restubbed" not in man["projects/demo/notes"], out)
rc, out = run(*KEEP, *RS, "--apply")
man = json.loads(MAN.read_text())["pages"]
check("restub: the full run does the last one and skips the done ones", rc == 0 and out.count("already restubbed") == 2 and len(SRC.writes()) == 3 and all(man[k]["restubbed"] == NEWMIR.replace("{slug}", k) for k in SET), out)
rc, out = run(*KEEP, *RS, "--apply")
check("restub: a third run is a no-op", rc == 0 and out.count("already restubbed") == 3 and len(SRC.writes()) == 3, out)
# the live pointer already carries the link (manifest lost the mark): not put again, the mark is recorded
mm = json.loads(MAN.read_text()); [e.pop("restubbed") for e in mm["pages"].values()]; MAN.write_text(json.dumps(mm))
rc, out = run(*KEEP, *RS, "--apply")
check("restub: a pointer that already carries the link is not put again, the manifest gets the mark", rc == 0 and len(SRC.writes()) == 3 and out.count("already carries the link") == 3 and all("restubbed" in e for e in json.loads(MAN.read_text())["pages"].values()), out)
# --limit counts the pages put or recorded, not the ones listed: batches advance
def restubbed(): return [k for k in SET if "restubbed" in json.loads(MAN.read_text())["pages"][k]]
stubbed_seed(); outs = []
for i in range(4): outs.append(run(*KEEP, *RS, "--apply", "--limit", "1"))
check("restub --limit 1 --apply, run again and again: page 1, then 2, then 3, then nothing", [rc for rc, _ in outs] == [0] * 4 and [len(re.findall(r"(?m)^restub ", o)) for _, o in outs] == [1, 1, 1, 0]
      and "restub projects/demo/design" in outs[1][1] and "restub projects/demo/notes" in outs[2][1] and len(SRC.writes()) == 3 and restubbed() == SET, outs)
# the first slugs are not stubbed: the limit is not used up on them
stubbed_seed(only="projects/demo/notes")
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
check("restub --limit 1: pages at the front that are not stubbed do not use up the limit", rc == 0 and restubbed() == ["projects/demo/notes"] and SRC.writes() == [("put", "projects/demo/notes")], out)
# a dry run names the page an apply would take, and writes nothing
stubbed_seed(); run(*KEEP, *RS, "--apply", "--limit", "1"); SRC.log.clear(); m1 = MAN.read_text(); l1 = LED.read_text()
rc, out = run(*KEEP, *RS, "--limit", "1")
check("restub dry run --limit 1 after page 1 is done: names page 2 only, writes nothing", rc == 0 and out.count("would restub") == 1 and "would restub projects/demo/design" in out and not SRC.writes() and MAN.read_text() == m1 and LED.read_text() == l1, out)
# a failed put: no mark, reported, the next run retries it and the limit goes on to the next page
stubbed_seed(); SRC.fail_put.add("projects/demo")
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
check("restub: a failed put is reported, the page is not marked, and the limit moves on to the next page", rc == 1 and "FAIL restub projects/demo:" in out and "restubbed" not in json.loads(MAN.read_text())["pages"]["projects/demo"]
      and restubbed() == ["projects/demo/design"], out)
SRC.fail_put.clear(); SRC.log.clear()
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
check("restub: the next run retries the failed page", rc == 0 and "restub projects/demo\n" in out + "\n" and restubbed() == ["projects/demo", "projects/demo/design"], out)
# a revision conflict on a put (the page changed after the read) is a failure as well
stubbed_seed(); orig_gb = mp.gb
def conflict_gb(side, args, stdin=None):
    if side.name == "source" and args[:2] == ["put", "projects/demo"]: return 1, "Error [revision_conflict]: stale\n"
    return orig_gb(side, args, stdin)
mp.gb = conflict_gb
try: rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
finally: mp.gb = orig_gb
check("restub: a revision conflict is a failure, no mark, and the next run retries it", rc == 1 and "FAIL restub projects/demo:" in out and "projects/demo" not in restubbed(), out)
rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
check("restub: after the conflict the page is retried and done", rc == 0 and "projects/demo" in restubbed() and "restub projects/demo\n" in out + "\n", out)
# a page that is not stubbed is not touched
stubbed_seed(only="projects/demo"); before_pages = {k: SRC.pages[k][0] for k in SET}
rc, out = run(*KEEP, *RS, "--apply")
man = json.loads(MAN.read_text())["pages"]
check("restub: a page that is not stubbed is left alone (said, no FAIL, no put, no mark)", rc == 0 and "skip projects/demo/design: not stubbed by this tool" in out and "skip projects/demo/notes: not stubbed by this tool" in out
      and all(SRC.pages[k][0] == before_pages[k] for k in SET if k != "projects/demo") and SRC.writes() == [("put", "projects/demo")] and "restubbed" not in man["projects/demo/design"] and "restubbed" in man["projects/demo"], (out, man))
# the flag is valid only with --phase stub and --to-mirror
bad = [run("--phase", "stub", "--restub"), run("--phase", "copy", "--restub", "--to-mirror", NEWMIR), run("--restub", "--undo-copy", "--phase", "stub", "--to-mirror", NEWMIR)]
check("restub: refused (exit 2, nothing read) without --phase stub, without --to-mirror, or with --undo-copy", all(rc == 2 and "--restub needs" in out for rc, out in bad), bad)
# a pointer that is not in our stub shape is not guessed at
stubbed_seed(); SRC.set("projects/demo/notes", SRC.pages["projects/demo/notes"][0].replace("This page moved to", "Gone to")); SRC.log.clear()
rc, out = run(*KEEP, *RS, "--apply", "--only", "projects/demo/notes")
check("restub: a pointer with no stub link line is refused and left alone", rc == 1 and "no 'This page moved to" in out and not SRC.writes(), out)

reset()
mp.stub_text = lambda c, s_, a: "---\ntype: redirect\n---\n\n# moved\n"        # the old stub: no rows at all
seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
rc, out = run(*KEEP, "--phase", "stub", "--apply")
check("stub: the fake brain refuses a rowless pointer (so the checks above fail without the fix)", rc == 1 and "timeline_rows_would_be_removed" in out and SRC.pages["projects/demo"][0].startswith("---\ntype: project"), out)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
