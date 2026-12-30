"""The board database trial (stackshot/tools/board_trial.py, docs/design/010-board-database.md) on an invented board in a THROWAWAY Postgres cluster: a unix socket in the trial's own
work folder, no TCP, stopped and removed when the suite ends. No other cluster is ever connected to and no real board is read.

Covers: the importer and compare of every kind that moves with items, with no difference on a sound copy and a difference found for a changed row of each kind; a record names its item by
uid; the report holds no item text; the copy is left byte for byte as it was; a live path, a folder outside the work folder, a link that leads out and a borrowed git repository are
refused; the shape holds numbers only; a small load run prints every page from the files and from the database, makes each kind of write on both, alone and beside readers, and finds no write lost
or half done; `clean` removes everything.

    tests/run-suite board_database      -> exit 0 / 1

Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, time, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
from stackshot.tools import board_trial_synth as synth
from stackshot.tools import board_trial_work as work_

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name)
        said = f"FAIL {name}" + (f": {str(got)[-1500:]}" if got is not None else "")
        print(said, flush=True)
        if os.environ.get("GITHUB_ACTIONS"):      # a CI log needs a sign-in, an annotation does not; all of it is of an invented board
            print("::error::" + said.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"), flush=True)


if not (work_.pg_bin("initdb") and work_.pg_bin("pg_ctl")):
    print("skipped: the board database scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the board database scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

T = pathlib.Path(_scratch.mkdtemp(prefix="bd-", short=True))      # locked while it runs, removed when the run ends (pass or fail)
(T / "home").mkdir()
W = T / "w"
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith(("STACKSHOT_", "BOARD_MCP_"))}, "HOME": str(T / "home"), "PYTHONPATH": STACK}


def tool(*args, env=None):
    r = subprocess.run([sys.executable, "-m", "stackshot.tools.board_trial", *args], cwd=T, env=env or ENV, capture_output=True, text=True, timeout=900)
    return r.returncode, r.stdout, r.stderr


def digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def numbers_only(value):
    if isinstance(value, dict):
        return all(numbers_only(v) for v in value.values())
    if isinstance(value, list):
        return all(numbers_only(v) for v in value)
    return type(value) in (int, float)


def small_shape():
    shape = synth.today(items=30, commits=40)
    shape["counts"].update(completed=15, decision=4)
    shape["history"]["versions_per_item"] = {"n": 30, "mean": 3, "at": [1, 1, 2, 3, 4, 5, 6, 6]}
    shape["translations"]["files"] = 12
    shape["canvases"]["records"] = 3
    shape["records"] = {"landed": 5, "for_you": 4, "pending_answer": 2, "page_debt": 2, "held_line": 2, "recheck": 3}
    shape["map"] = {"issues": 10, "aliases": 5}
    shape["projects"] = 4
    shape["pages"]["files"] = 5
    return shape


try:
    # ---------------------------------------------------------------- the work folder and what is refused
    code, out, err = tool("init", "--work", str(W))
    check("init makes a work folder closed to others", code == 0 and (W / "copy").is_dir() and W.stat().st_mode & 0o077 == 0, (code, err))
    live = T / "home/.local/state/stackshot/trial"
    code, out, err = tool("init", "--work", str(live))
    check("a work folder inside a live state folder is refused and not made", code == 2 and not live.exists(), (code, err))
    (T / "live.toml").write_text(f'[paths]\nstore = "{T}/live-store"\n', encoding="utf-8")
    code, out, err = tool("init", "--work", str(T / "live-store/w"), env={**ENV, "STACKSHOT_CONFIG": str(T / "live.toml")})
    check("a work folder inside a path the running config names is refused", code == 2 and not (T / "live-store").exists(), (code, err))
    (T / "unmarked").mkdir()
    (T / "unmarked/keep").write_text("x", encoding="utf-8")
    code, out, err = tool("clean", "--work", str(T / "unmarked"))
    check("clean removes no folder that init did not make", code == 2 and (T / "unmarked/keep").exists(), (code, err))

    # ---------------------------------------------------------------- an invented board, its shape
    (T / "shape.json").write_text(json.dumps(small_shape()), encoding="utf-8")
    code, out, err = tool("synth", "--work", str(W), "--shape", str(T / "shape.json"), "--scale", "1", "--scale", "5")
    check("synth makes a board at one and five times the shape", code == 0 and (W / "synth-5x/data/board-data/s/150.json").is_file(), (code, out, err))
    shutil.copytree(W / "synth-1x", W / "copy", dirs_exist_ok=True)
    code, out, err = tool("check", "--work", str(W), "--board", str(T / "unmarked"))
    check("a board outside the work folder is refused", code == 2, (code, err))
    (W / "copy/state/outside").symlink_to(T / "unmarked")
    code, out, err = tool("check", "--work", str(W))
    check("a link that leads out of the copy is refused", code == 2 and "leads outside" in err, (code, err))
    (W / "copy/state/outside").unlink()
    (W / "copy/pages/.git").rename(W / "pages.git")
    (W / "copy/pages/.git").write_text(f"gitdir: {W}/pages.git\n", encoding="utf-8")
    code, out, err = tool("check", "--work", str(W))
    check("a git repository that lies elsewhere is refused", code == 2, (code, err))
    (W / "copy/pages/.git").unlink()
    (W / "pages.git").rename(W / "copy/pages/.git")

    subjects = [json.loads(p.read_text(encoding="utf-8"))["subject"] for p in (W / "copy/data/board-data/s").glob("*.json")]
    long_subjects = [s for s in subjects if len(s) > 20]
    code, out, err = tool("shape", "--work", str(W))
    shape = json.loads(out) if code == 0 else {}
    check("shape prints numbers only", code == 0 and numbers_only(shape) and shape["counts"]["items"] == 30 and not any(s in out for s in long_subjects), (code, out[:500], err))

    # ---------------------------------------------------------------- import and compare
    before = digest(W / "copy")
    code, out, err = tool("check", "--work", str(W))
    check("a sound copy imports with no difference", code == 0 and "result: no difference" in out and "items: 30 in the files, 30 in the database, 0 differ" in out, (code, out, err))
    check("the report holds no item text", long_subjects and not any(s in out + err for s in long_subjects), out)
    check("the copy is byte for byte as it was", digest(W / "copy") == before, sorted(set(digest(W / "copy").items()) ^ set(before.items()))[:5])
    check("the cluster is stopped when the command ends", not (W / "pg/postmaster.pid").exists())

    # ---------------------------------------------------------------- a changed row of each kind is found
    env = work_.scratch_instance(T / "cmp", T / "cmp/repo", T / "cmp/repo/board-data", T / "cmp/state", T / "cmp/brain")
    os.environ.update({k: v for k, v in env.items() if k != "PATH"})
    import psycopg
    from stackshot.tools import board_trial_db as db
    with work_.opened(W) as held, work_.cluster(held) as sock:
        board = work_.board_at(held, held / "copy")
        files = db.Files(board, time.time())
        with db.connect(sock, "trial_copy") as conn:
            keys = conn.execute("SELECT r.key, r.doc ->> 'key', i.gid FROM records r LEFT JOIN items i ON i.uid = split_part(r.key, ':', 1)::bigint "
                                "WHERE r.kind = 'landed' AND r.key NOT LIKE '%%:rest'").fetchall()
            check("a record about an item holds the item's uid in its key", keys and all(name == gid for _k, name, gid in keys), keys)
            changes = {
                "items": "UPDATE items SET status = 'other' WHERE gid = 's1'",
                "versions": "DELETE FROM item_versions WHERE seq = (SELECT max(seq) FROM item_versions)",
                "translations": "DELETE FROM item_text WHERE uid = (SELECT min(uid) FROM item_text)",
                "for_you": "DELETE FROM records WHERE kind = 'for_you' AND key NOT LIKE '%%:rest'",
                "landed": """UPDATE records SET doc = '{"path": "closes", "key": "s999", "value": {}}' WHERE kind = 'landed' AND key LIKE '%%:00000000'""",
                "pending_answer": "DELETE FROM records WHERE kind = 'pending_answer'",
                "page_debt": "DELETE FROM records WHERE kind = 'page_debt' AND key NOT LIKE '%%:rest'",
                "held_line": "DELETE FROM records WHERE kind = 'held_line' AND key NOT LIKE '%%:rest'",
                "recheck": "DELETE FROM records WHERE kind = 'recheck' AND key NOT LIKE '%%:rest'",
                "recheck_queue": "DELETE FROM records WHERE kind = 'recheck_queue'",
                "next id": "UPDATE board SET next_id = next_id + 1",
                "issue map": "DELETE FROM item_alias",
                "canvases": "UPDATE canvases SET decision = '[]' WHERE number = 1",
                "page dates": "DELETE FROM page_times",
            }
            lines, bad = db.compare(conn, files)
            check("the compare of the untouched database finds nothing", not bad, lines)
            for kind, sql in changes.items():
                with conn.transaction():
                    conn.execute(sql, ())
                    lines, bad = db.compare(conn, files)
                    line = next((ln for ln in lines if ln.startswith(f"{kind}: ")), "")
                    check(f"a changed {kind} row is found", bad and line and not line.endswith(" 0 differ"), lines)
                    check(f"... and reported with no text ({kind})", not any(s in "\n".join(lines) for s in long_subjects), lines)
                    raise psycopg.Rollback()

    # ---------------------------------------------------------------- the load run
    code, out, err = tool("speed", "--work", str(W), "--board", str(W / "synth-1x"), "--runs", "2", "--items", "2", "--writes", "1", "--clients", "1,2", "--seconds", "3")
    refused = (W / "refusals.txt").read_text(encoding="utf-8") if (W / "refusals.txt").is_file() else ""      # an invented board's words
    rows = [ln for ln in out.splitlines() if ln.startswith("| synth-1x |")]
    check("the load run prints each page from the files and from the database", code == 0 and all(any(f"| {path} | {page} |" in r for r in rows)
          for path in ("today", "database") for page in ("board page", "item page", "front page")), (code, out, err))
    check("... with the database reads alone, the import time and the size", "one item with its versions" in out and "database size:" in out, out)
    check("... and no run folder or server left", not (W / "run").exists(), list(W.iterdir()) if W.exists() else None)
    results = W / "results-synth-1x.json"
    measured = json.loads(results.read_text(encoding="utf-8")) if results.is_file() else {}
    alone = [(w["path"], r["op"], r["ok"]) for w in measured.get("writes alone", []) for r in w["writes"]]
    check("each operation is made once on the files and once on the database", sorted(alone) == sorted((path, op, True) for path in ("today", "database")
          for op in ("update", "create", "complete", "answer")), (alone, refused, out))
    check("no write is lost or half done, on either path", sorted((c["path"], c["lost"], c["half done"]) for c in measured.get("checks", [])) == [("database", 0, 0), ("today", 0, 0)],
          (measured.get("checks"), refused, out))
    under = measured.get("under load", [])
    check("readers and writers ran at once at each level, and pages were answered", len(under) == 6 and all(any(r["answered"] for r in level["reads"]) and level["writes"] for level in under),
          (refused, out))
    check("... and the summary sets the two paths side by side", "| board | load | page or operation | today | database |" in out, out)

    code, out, err = tool("clean", "--work", str(W))
    check("clean removes the work folder", code == 0 and not W.exists(), (code, err))
except Exception:  # noqa: BLE001
    check("the suite runs to its end", False, traceback.format_exc())
finally:
    if W.exists():
        tool("clean", "--work", str(W))

print(("ok" if not fails else "FAILED") + f": board database scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
sys.exit(1 if fails else 0)
