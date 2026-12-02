"""Scenario test for the pinned copy of sala's composer code (shared/attach.js, shared/attach.css), its record (shared/sala-composer.lock.json) and the sync tool
(tools/sync_sala_composer.py). Stdlib only, no network, no sala checkout (the sync checks run against a small git repository made in a temp folder).

Covers:
  * the repository itself: the copy matches the record (each file's sha256, and its text minus the record's own blocks is sala's recorded text); the record names both files, each with
    its pin-note block, sala's commit and path, and lists stackshot's own composer parts (so a whole file is never skipped);
  * the check fails when it should, on a temp copy of the files (never the repo's): a changed copy (names the file and both hashes), a missing pinned file, a copy whose hash was re-recorded
    but whose text outside the own blocks is no longer sala's, an own block the copy no longer holds, an unreadable or empty record;
  * the sync tool on a made-up sala: a dry run reports a match and changes nothing; after sala changes it reports the difference (exit 1) and still changes nothing; --apply is refused for a changed
    tracked file and for a HEAD off the main line (exit 2, nothing written) but not for an untracked file; --allow-dirty copies anyway; --apply rewrites the copy and the record, and the check then passes;
    an own block whose sala text sala has changed is reported, not skipped.

    tests/run-suite sala_composer        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, shutil, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, os.path.join(STACK, "tools"))
import sync_sala_composer as sc
import _scratch

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

REPO = pathlib.Path(STACK)
lock = json.loads((REPO / sc.LOCK).read_text(encoding="utf-8"))

# ---- the repository itself
check("the repo's copy matches its record", sc.verify(REPO) == [], sc.verify(REPO))
by = {f["copy"]: f for f in lock["files"]}
check("the record pins shared/attach.js and shared/attach.css, from sala's web static folder, each with its pin note", sorted(by) == ["shared/attach.css", "shared/attach.js"]
      and all(f["sala"].startswith("web/src/sala_web/static/") and "pin-note" in [b["name"] for b in f["own"]] for f in by.values()), sorted(by))
check("the record holds sala's commit (40 hex) for the set and each file, and a sha256 of sala's text and of the copy", len(lock["sala_commit"]) == 40 and all(
      len(f["sala_commit"]) == 40 and len(f["sala_sha256"]) == 64 and len(f["copy_sha256"]) == 64 for f in lock["files"]))
check("the record lists stackshot's own composer parts, so they are named and not silently skipped", len(lock["stackshot_own"]) >= 2 and all(o["where"] and o["what"] for o in lock["stackshot_own"]))
check("every own block is named and the pinned copy is not the whole of sala's file under another name (the copy differs from sala only in them)",
      all(b["name"] and b["kind"] in ("prepend", "replace") for f in lock["files"] for b in f["own"]) and all(f["copy_sha256"] != f["sala_sha256"] for f in lock["files"]))

# ---- the check, on a temp copy
T = pathlib.Path(_scratch.mkdtemp(prefix="salacomposer-"))
def stage(name):
    d = T / name; (d / "shared").mkdir(parents=True)
    for p in ("shared/attach.js", "shared/attach.css", sc.LOCK): shutil.copy(REPO / p, d / p)
    return d

d = stage("clean"); check("the staged copy of the repo's files passes", sc.verify(d) == [])

d = stage("edited"); js = d / "shared/attach.js"; js.write_text(js.read_text(encoding="utf-8") + "// local edit\n", encoding="utf-8")
got = sc.verify(d); f = by["shared/attach.js"]
check("a changed copy fails, naming the file, the recorded hash and the file's", len(got) == 1 and "shared/attach.js" in got[0] and f["copy_sha256"] in got[0] and sc.sha(js.read_text(encoding="utf-8")) in got[0], got)

d = stage("missing"); (d / "shared/attach.css").unlink(); got = sc.verify(d)
check("a missing pinned file fails, naming it", len(got) == 1 and "shared/attach.css" in got[0] and "missing" in got[0], got)

d = stage("rerecorded"); js = d / "shared/attach.js"; text = js.read_text(encoding="utf-8").replace('"use strict";', '"use strict"; /* mine */', 1); js.write_text(text, encoding="utf-8")
lk = json.loads((d / sc.LOCK).read_text(encoding="utf-8")); lk["files"][0]["copy_sha256"] = sc.sha(text); (d / sc.LOCK).write_text(json.dumps(lk), encoding="utf-8"); got = sc.verify(d)
check("an edit outside the own blocks fails even when its hash was re-recorded, naming the file and both sala hashes", len(got) == 1 and "shared/attach.js" in got[0] and lk["files"][0]["sala_sha256"] in got[0] and "not sala's text" in got[0], got)

d = stage("noblock"); js = d / "shared/attach.js"; text = js.read_text(encoding="utf-8").replace("(a debug log on the window records it)", "(it)", 1); js.write_text(text, encoding="utf-8")
lk = json.loads((d / sc.LOCK).read_text(encoding="utf-8")); lk["files"][0]["copy_sha256"] = sc.sha(text); (d / sc.LOCK).write_text(json.dumps(lk), encoding="utf-8"); got = sc.verify(d)
check("an own block the copy no longer holds as recorded fails, naming the block", len(got) == 1 and "paste-log-comment" in got[0], got)

d = stage("badrecord"); (d / sc.LOCK).write_text("{not json", encoding="utf-8"); check("an unreadable record fails", len(sc.verify(d)) == 1 and sc.LOCK in sc.verify(d)[0], sc.verify(d))
(d / sc.LOCK).write_text('{"files": []}', encoding="utf-8"); check("a record that lists no file fails", len(sc.verify(d)) == 1, sc.verify(d))
d = stage("nolock"); (d / sc.LOCK).unlink(); check("a missing record fails", len(sc.verify(d)) == 1 and sc.LOCK in sc.verify(d)[0], sc.verify(d))

# ---- the sync tool, against a made-up sala
ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
def git(cwd, *a):
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=ENV); assert r.returncode == 0, (a, r.stderr); return r.stdout.strip()
def run(root, sala, *a):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = sc.main(["--root", str(root), "--sala", str(sala), *a])
    return rc, out.getvalue(), err.getvalue()

SALA = T / "sala"; ST = SALA / "web/src/sala_web/static"; ST.mkdir(parents=True)
JS0 = '"use strict";\n// the paste (`window.__salaPasteLog` records it)\nvar a = 1;\n'; CSS0 = ".attach-btn{color:red}\n"
(ST / "attach.js").write_text(JS0, encoding="utf-8"); (ST / "attach.css").write_text(CSS0, encoding="utf-8")
git(SALA, "init", "-q", "-b", "main"); git(SALA, "add", "-A"); git(SALA, "commit", "-q", "-m", "one")
MINE = T / "mine"; (MINE / "shared").mkdir(parents=True)
own_js = [b for b in by["shared/attach.js"]["own"]]; own_css = [b for b in by["shared/attach.css"]["own"]]
for name, sala_text, own in (("attach.js", JS0, own_js), ("attach.css", CSS0, own_css)):
    (MINE / "shared" / name).write_text(sc.apply_own(sala_text, own), encoding="utf-8")
lk = {"files": [{"copy": "shared/attach.js", "sala": "web/src/sala_web/static/attach.js", "own": own_js}, {"copy": "shared/attach.css", "sala": "web/src/sala_web/static/attach.css", "own": own_css}], "stackshot_own": []}
(MINE / sc.LOCK).write_text(json.dumps(lk), encoding="utf-8")
def snap(): return {p.name: p.read_bytes() for p in (MINE / "shared").iterdir()}

before = snap(); rc, out, _ = run(MINE, SALA)
check("a dry run on a matching sala reports a match for each file, exit 0, and writes nothing", rc == 0 and out.count("matches sala (") == 2 and snap() == before, out)

(ST / "attach.js").write_text(JS0 + "var b = 2;\n", encoding="utf-8"); rc, out, _ = run(MINE, SALA)
check("a dry run on a sala that changed reports the differing file, exit 1, and writes nothing", rc == 1 and "shared/attach.js: DIFFERS" in out and "shared/attach.css: matches" in out and snap() == before, out)

rc, out, err = run(MINE, SALA, "--apply")
check("--apply is refused while a tracked file of sala is changed (exit 2, nothing written)", rc == 2 and "changed tracked files" in err and snap() == before, (rc, err))
rc, out, err = run(MINE, SALA, "--apply", "--allow-dirty")
check("--apply --allow-dirty copies anyway: the copy holds sala's new line and the record and copy agree", rc == 0 and "var b = 2;" in (MINE / "shared/attach.js").read_text(encoding="utf-8") and sc.verify(MINE) == [], (rc, out, err, sc.verify(MINE)))
git(SALA, "add", "-A"); git(SALA, "commit", "-q", "-m", "two"); head2 = git(SALA, "rev-parse", "HEAD")
(SALA / "scratch.txt").write_text("untracked", encoding="utf-8")
(ST / "attach.css").write_text(CSS0 + ".x{}\n", encoding="utf-8"); git(SALA, "add", "-A"); git(SALA, "commit", "-q", "-m", "three"); head3 = git(SALA, "rev-parse", "HEAD")
rc, out, err = run(MINE, SALA, "--apply")
rec = json.loads((MINE / sc.LOCK).read_text(encoding="utf-8"))
check("--apply on a clean tree (an untracked file is no change) rewrites the copy and the record with sala's HEAD and hashes, and the check passes",
      rc == 0 and rec["sala_commit"] == head3 and rec["files"][1]["sala_sha256"] == sc.sha(CSS0 + ".x{}\n") and rec["files"][1]["copy_sha256"] == sc.sha((MINE / "shared/attach.css").read_text(encoding="utf-8")) and sc.verify(MINE) == [], (rc, out, err))
check("the rewritten record keeps the own blocks", [b["name"] for b in rec["files"][0]["own"]] == [b["name"] for b in own_js])

git(SALA, "checkout", "-q", "-b", "side"); (ST / "attach.css").write_text(CSS0 + ".y{}\n", encoding="utf-8"); git(SALA, "commit", "-q", "-a", "-m", "side"); before = snap()
rc, out, err = run(MINE, SALA, "--apply")
check("--apply is refused for a HEAD off sala's main line (exit 2, nothing written)", rc == 2 and "main line" in err and snap() == before, (rc, err))
git(SALA, "checkout", "-q", "main")

(ST / "attach.js").write_text(JS0.replace("(`window.__salaPasteLog` records it)", "(`window.x` records it)"), encoding="utf-8"); git(SALA, "commit", "-q", "-a", "-m", "four"); before = snap()
rc, out, err = run(MINE, SALA)
check("an own block whose sala text sala changed is reported, not skipped (exit 1)", rc == 1 and "paste-log-comment" in out and "DIFFERS" in out, out)

shutil.rmtree(T, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": sala composer scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
