"""Scenario test for `stackshot standby-copy` (stackshot/tools/standby_copy.py, docs/standby-copy.md): a scratch instance of made-up files, real OS processes, no server, no network.

  1  the command    listed under `stackshot`, its help needs no config
  2  the stream     every file of the three folders and nothing else (each exclusion on its own file), private modes, no user names, the manifest last and true (hashes, next id, the board's head), a received tree verifies;
                    a redirected file is 0600 before the first byte, the journal is refused; nothing a file holds is printed, and the sources are left as they were
  3  --out          the same tree in a directory, made beside it and renamed whole; a directory that holds something, or lies inside a source, is refused
  4  --verify       a changed, missing or extra file or directory, a link in a file's place, a missing, cut or malformed manifest and a path that climbs out all exit 1; what the copy skipped is named; it needs no config
  5  refusals       not the server box (deploy_ssh names another, [server] box = false, no host named and no pages checkout), a read-only standby, the cross-process locks off, a terminal for the stream; a missing or
                    empty folder or runtime directory fails; a time limit that is not a finite number above 0 is a usage error
  6  the locks      every lock the package makes is one the command takes, in the order of core/xlock.py, with the push queues'; each one held by another process fails the run in its time, naming it, with nothing
                    written and the others free; every one is held all through the copy under the locks; a lock file that cannot be opened fails the run; one wait for all after the publish lock, inside the longest
                    hold, the attempts given up measured and a copy that outlasts it tried again; a short hold is waited out; a holder that takes two locks the other way round is let through
  7  concurrency    a writer saves under the locks, hands out item ids and appends to a log all the while: every copy is one moment of it (the control: an unlocked read of the same files is not)
  8  between        what changes between the first copy and the locks is in the copy: lines added to a log, a log rewritten or replaced, a file changed with the same size and time, files added and removed, a folder
                    for a file; a log is cut at its last newline only while it is being written
  9  hosted boards  boards whose folder lies in the settings folder go on writing under the locks: every copy is one moment of them and of the server's own folders, whatever was committed, packed, renamed or
                    moved between its passes; a board's search index, scratch and diagnostic log are left out and never keep the passes going; a burst of saves ends one try, not the run
 10 failure        a write error in the staging directory, in the stream (a full device, a reader that leaves) and in --out; a folder that never settles; a file that goes mid-copy; the longest hold; every signal
                    while a lock is waited for, while the locks are held and while the output is blocked: non-zero, no staging directory, no lock held, nothing partial taken for good; one run at a time; the output's
                    time limit; what a killed run left is removed by a later one, and nothing else is
 11  extra          --extra and [standby_copy] extra_dirs, copied with the locks free, until two scans match; one that never settles, is not there or overlaps a source fails

    tests/run-suite standby_copy        -> exit 0 / 1"""
import ast, contextlib, errno, fcntl, hashlib, io, json, os, pathlib, pty, re, resource, shutil, signal, socket, subprocess, sys, tarfile, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

CHILD = len(sys.argv) > 1 and sys.argv[1] == "child"
T = pathlib.Path(os.environ["COPY_TEST_TMP"] if CHILD else _scratch.mkdtemp(prefix="standbycopytest-"))
STATE, REPO, SECRETS, RUN = T / "state", T / "repo", T / "secrets", T / "run"
STORE = REPO / "board-data"
BOARD = SECRETS / "boards/alpha"      # a hosted board, whose folder lies in the settings folder
QUEUES = ("queue", "queue-msg")      # the push queues, folders of fleet/push.py's own folder in the state dir
LONG_AGO = 3600                      # seconds: a time this far back is nothing a run has just written


# ---------------------------------------------------------------------------- the child processes
def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text, encoding="ascii")


def git(*args, cwd):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}).stdout.strip()


def commit(repo, text):
    """A commit as a board's server makes one: the page is written, then the commit, whose message is the page's text."""
    put(repo / "page.md", text); git("add", "page.md", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", text, cwd=repo)


def hold_then(tag):
    (T / f"held-{tag}").write_text("1")


def child_writer():
    """Saves the way the server does: two items and the For you list in one hold of the item lock, a log line written inside it, new item ids handed out with no item lock, and a file no lock covers."""
    from stackshot.core import store, xlock
    item, foryou = xlock.XLock("item"), xlock.XLock("for-you")
    g = 0
    while not (T / "writer-stop").exists():
        g += 1
        with item:
            store._write_item(STORE / "a/1.json", {"g": g})
            time.sleep(0.002)
            store._write_item(STORE / "a/2.json", {"g": g, "pad": "x" * (g % 700)})
            with foryou:
                tmp = STATE / "for-you.json.tmp"; tmp.write_text(json.dumps({"g": g})); os.replace(tmp, STATE / "for-you.json")
                time.sleep(0.001)
            with open(STATE / "writer.jsonl", "a", encoding="ascii") as f:
                f.write(json.dumps({"g": g, "pad": "y" * 200}) + "\n")
        if g % 3 == 0:
            nid = store._next_id()
            store._write_item(STORE / "a" / f"{nid[1:]}.json", {"new": nid})
        if g % 25 == 0:
            tmp = STATE / "beat.json.tmp"; tmp.write_text(str(g)); os.replace(tmp, STATE / "beat.json")
        (T / "writer-g").write_text(str(g))
        time.sleep(0.006)


def child_boardwriter():
    """A hosted board's server at work: a commit whose branch is packed at once, again and again; `board-n` is the number of the last one done."""
    n = 1
    while not (T / "board-stop").exists():
        n += 1
        commit(BOARD / "pages", str(n)); git("pack-refs", "--all", "--prune", cwd=BOARD / "pages")
        (T / "board-n").write_text(str(n))
        time.sleep(0.6)


def child_inverse():
    """Takes the item lock, then the project record's: the other way round from the command."""
    from stackshot.core import xlock
    from stackshot.projects import projects
    with xlock.XLock("item"):
        hold_then("inverse")
        time.sleep(1.0)
        with projects.locked():
            (T / "inverse-done").write_text("1")


def child_record():
    from stackshot.projects import projects
    with projects.locked():
        hold_then("record")
        time.sleep(60)


def child_queue():
    """Holds the push queue's lock the way fleet/push.py does while it appends."""
    from stackshot.fleet import push
    with push._queue_lock():
        hold_then("queue")
        time.sleep(60)


def child_hooked(hook, argv):
    """`stackshot standby-copy` with one function of the module wrapped, to make an event happen at one exact point."""
    from stackshot.tools import standby_copy as s
    real_copy, real_sync, real_held = s.copy_file, s.sync, s.held_locks
    seen = {"n": 0}

    def lock_free(name):
        return free(STATE / f"{name}.lock")

    if hook == "between":                     # after the first copy, before the locks
        s.LOG_WHOLE_BELOW, s.TAIL = 64, 32

        def held(*a, **k):
            with open(STATE / "big.jsonl", "a", encoding="ascii") as f: f.write('{"late": 1}\n{"half": ')
            with open(STATE / "rewritten.log", "r+", encoding="ascii") as f: f.write("R" * 400 + "\n"); f.truncate()
            new = STATE / "rotated.log.new"; new.write_text("fresh\n"); os.replace(new, STATE / "rotated.log")
            p = STATE / "same.json"; st = p.stat(); p.write_text("BBBB"); os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
            (STATE / "gone.json").unlink(); (STATE / "added.json").write_text("added")
            shutil.rmtree(STATE / "was-dir"); (STATE / "was-dir").write_text("now a file")
            (STATE / "was-file").unlink(); (STATE / "was-file").mkdir(); (STATE / "was-file/in.json").write_text("inside")
            (STORE / "next-id").write_text("77")
            return real_held(*a, **k)
        s.held_locks = held
    elif hook == "smalllog":
        s.LOG_WHOLE_BELOW, s.TAIL = 64, 32
    elif hook == "vanish":                    # a file goes just as the pass under the locks reads it
        def copy(src, dst, **k):
            if k["locked"] and src.endswith("vanishing.json") and os.path.exists(src):
                os.remove(src)
            return real_copy(src, dst, **k)
        s.copy_file = copy

        def held(*a, **k):
            (STATE / "vanishing.json").write_text("changed, so that it is read again under the locks")
            return real_held(*a, **k)
        s.held_locks = held
    elif hook == "unsettled":                 # a new file appears before every pass under the locks
        def sync(tree, **k):
            if k["locked"] and tree.name == "state":
                seen["n"] += 1; (STATE / f"busy-{seen['n']}.json").write_text("n")
            return real_sync(tree, **k)
        s.sync = sync
    elif hook == "boardindex":                # a hosted board writes its search index, its scratch and its diagnostic log before every pass under the locks
        def sync(tree, **k):
            if k["locked"]:
                seen["n"] += 1
                for rel in ("state/search/index.db", "state/tmp/atomic", "state/site/versions.json", f"gbrain/.gbrain/audit/day-{seen['n']}.jsonl"):
                    put(BOARD / rel, "NEVERBOARDEND" * seen["n"])
            return real_sync(tree, **k)
        s.sync = sync
    elif hook in ("rewritten", "torn"):       # the server and a hosted board rewrite the same files before every pass under the locks, as a busy one does
        pair = (STATE / "clients/state.json", BOARD / "state/inbox/leases.json")

        def write():
            seen["n"] += 1
            for path in pair:
                new = path.parent / "new.tmp"; new.write_text(f"{seen['n']:06d}"); os.replace(new, path)

        def sync(tree, **k):
            if k["locked"] and tree.name == "state":
                write()
            return real_sync(tree, **k)

        real_now = s._now

        def now(path):                      # "torn": one more write between the looks at the two files, once
            if path == str(pair[1]) and not seen.get("torn"):
                seen["torn"] = 1; write()
            return real_now(path)
        s.sync = sync
        if hook == "torn":
            s._now = now
    elif hook.startswith("moved-"):          # a file that changes its name around the reads of the changing files before the second pass under the locks
        here, there = STATE / "clients/here.json", STATE / "clients/there.json"
        real_collect, real_now = s.collect, s._now
        away = STATE.parent / "moved-away.json"

        def sync(tree, **k):
            if k["locked"] and tree.name == "state" and not seen["n"]:      # written before the first pass: from then on they are changing files
                seen["n"] = 1
                put(here, "moved")
                if hook not in ("moved-back", "moved-as-read"):
                    put(there, "other")
            got = real_sync(tree, **k)
            if k["locked"] and tree.name == "state" and away.exists():      # back after the one pass whose listing did not have it
                os.rename(away, here)
            return got

        def leaves(path):                       # the file is there for the look and gone for the read that follows it
            got = real_now(path)
            if path == str(here) and got:
                os.rename(here, away)
                s._now = real_now
            return got

        def collect(trees, check):
            seen["reads"] = seen.get("reads", 0) + 1
            second = seen["reads"] == 2
            if second and hook == "moved-back":
                os.rename(here, there)
            elif second and hook == "moved-unseen":
                there.unlink()
                s._now = unseen
            elif second and hook == "moved-as-read":
                put(here, "moved")              # written again, so that it is read
                s._now = leaves
            elif second and hook == "moved-over-before":
                os.replace(here, there)
            moving = real_collect(trees, check)
            s._now = real_now
            if second and hook == "moved-back":
                os.rename(there, here)
            elif second and hook == "moved-over-after":
                os.replace(here, there)
            return moving

        def unseen(path):                       # the file leaves each of its two names just before that name is looked at
            for name, other in ((here, there), (there, here)):
                if path == str(name) and name.exists():
                    os.rename(name, other)
            return real_now(path)
        s.sync, s.collect = sync, collect
    elif hook == "boardburst":                # a hosted board saves a new file before every pass under the locks, until they have been let go once
        def held(*a, **k):
            seen["held"] = seen.get("held", 0) + 1
            return real_held(*a, **k)

        def sync(tree, **k):
            if k["locked"] and seen["held"] == 1:
                seen["n"] += 1; put(BOARD / f"state/beat-{seen['n']}.json", "n")
            return real_sync(tree, **k)
        s.held_locks, s.sync = held, sync
    elif hook == "boardmoves":                # between the first copy and the locks, between two passes, and between two tries: commits, packed refs and objects, a renamed branch, files that change places
        pages, beta = BOARD / "pages", BOARD.parent / "beta"

        def held(*a, **k):
            seen["held"] = seen.get("held", 0) + 1
            if seen["held"] == 1:
                commit(pages, "two"); git("pack-refs", "--all", "--prune", cwd=pages)
                (BOARD / "was-file").unlink(); put(BOARD / "was-file/in.json", "inside")
                shutil.rmtree(BOARD / "was-dir"); put(BOARD / "was-dir", "now a file")
            else:
                commit(pages, "four"); git("branch", "-m", "renamed", cwd=pages); git("pack-refs", "--all", "--prune", cwd=pages)
                os.replace(BOARD / "state/to-server.json", STORE / "to-server.json"); os.replace(SECRETS / "to-board.json", BOARD / "state/to-board.json")
            return real_held(*a, **k)

        def sync(tree, **k):
            if k["locked"] and tree.name == "settings" and seen["n"] < 5:      # five passes: the whole of the first try
                seen["n"] += 1; put(BOARD / f"state/beat-{seen['n']}.json", "n")
                if seen["n"] == 2:
                    commit(pages, "three"); git("gc", "-q", "--prune=now", cwd=pages); os.replace(BOARD / "moving.json", beta / "moving.json")
            return real_sync(tree, **k)
        s.held_locks, s.sync = held, sync
    elif hook == "boardobjects":              # git objects copied before the locks: freshened, removed and added before them
        s.RACY_NS = 0                          # every file of the first copy counts as written long ago
        real_settle, real_stat, pages = s.settle, os.stat, BOARD / "pages"
        old = sorted(str(p) for p in (pages / ".git/objects").glob("??/*"))

        def held(*a, **k):
            os.utime(old[0]); os.remove(os.environ["SPARE_OBJECT"]); commit(pages, "with objects")
            return real_held(*a, **k)

        def stat(path, *args, **k):
            if str(path) in old:
                with open(T / "object-stats", "a", encoding="ascii") as f: f.write(f"{path}\n")
            return real_stat(path, *args, **k)

        def settle(trees, check):
            os.stat = stat
            try:
                return real_settle(trees, check)
            finally:
                os.stat = real_stat
        s.held_locks, s.settle = held, settle
    elif hook == "boardafter":                # once the locks are let go, an entry moves from a board to the server's own store: added there, then taken off the board
        @contextlib.contextmanager
        def held(*a, **k):
            with real_held(*a, **k) as got:
                yield got
            put(STORE / "agent.json", "an agent"); (BOARD / "state/agent.json").unlink()
        s.held_locks = held
    elif hook in ("slowlocked", "signal-locked"):      # a copy under the locks takes long
        def copy(src, dst, **k):
            if k["locked"]:
                hold_then("locked"); time.sleep(30 if hook == "signal-locked" else 0.3)
            return real_copy(src, dst, **k)
        s.copy_file = copy
    elif hook == "signal-finalizer":          # the signal lands inside a finalizer, where Python drops whatever the handler raises
        real_commit = s._commit

        class Dying:
            def __del__(self):
                hold_then("finalizer"); time.sleep(1)

        def dying_commit(*a, **k):
            if not (T / "held-finalizer").exists():
                Dying()                       # dies here: its __del__ runs before the next line
            return real_commit(*a, **k)
        s._commit = dying_commit
    elif hook == "slowonce":                  # one copy under the locks takes longer than the longest hold, once
        def copy(src, dst, **k):
            if k["locked"] and not seen["n"]:
                seen["n"] = 1; time.sleep(2.5)
            return real_copy(src, dst, **k)
        s.copy_file = copy
    elif hook == "slowscan":                  # every stat of a scan under the locks takes long: the hold must end the scan, not wait for its end
        real_settle, real_stat, on = s.settle, os.stat, {"on": False, "n": 0}

        def stat(path, *args, **k):
            if on["on"]:
                on["n"] += 1; (T / "slowscan-stats").write_text(str(on["n"])); time.sleep(0.2)
            return real_stat(path, *args, **k)

        def settle(trees, check):
            on["on"] = True
            try:
                return real_settle(trees, check)
            finally:
                on["on"] = False
        s.settle = settle; os.stat = stat
    elif hook in ("extra-once", "extra-always", "extra-locks"):
        def copy(src, dst, **k):
            got = real_copy(src, dst, **k)
            if os.sep + "extra-src" + os.sep in src:
                seen["n"] += 1
                if hook == "extra-locks":
                    (T / "extra-locks").write_text(json.dumps([n for n in (*s.LOCKS, "publish", "project-record") if not lock_free(n)]))
                elif hook == "extra-always" or seen["n"] == 1:
                    with open(src, "a", encoding="ascii") as f: f.write("+")
            return got
        s.copy_file = copy
    elif hook == "out-full":                  # the disk of --out fills up
        real = shutil.copy2

        def copy2(a, b):
            seen["n"] += 1
            if seen["n"] == 3: raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), b)
            return real(a, b)
        s.shutil.copy2 = copy2
    elif hook == "probe":                     # which locks are free at the start of the passes under the locks, during each copy there, and at their end
        got = {"start": None, "end": None, "during": set(), "copies": 0}
        real_settle = s.settle

        def free_now():
            return [n for n, path in lock_files((*s.LOCKS, "publish", "project-record")).items() if not path.exists() or free(path)]

        def copy(src, dst, **k):
            if k["locked"]:
                got["during"] |= set(free_now()); got["copies"] += 1
            return real_copy(src, dst, **k)

        def settle(trees, check):
            got["start"] = free_now()
            real_settle(trees, check)
            got["end"] = free_now()
            (T / "probe.json").write_text(json.dumps({**got, "during": sorted(got["during"])}))
        s.copy_file, s.settle = copy, settle
    elif hook == "latehold":                  # the passes under the locks start with a long step
        real_settle = s.settle

        def settle(trees, check):
            time.sleep(1.2)
            return real_settle(trees, check)
        s.settle = settle
    elif hook == "grows":                     # a log grows while it is read, and its times then say it was last written long ago
        real_pour = s._pour

        def pour(src, dst, at, end, check):
            done = real_pour(src, dst, at, end, check)
            path = os.readlink(f"/proc/self/fd/{src}")
            if path.endswith(os.sep + "grow.log"):
                st = os.stat(path)
                with open(path, "a", encoding="ascii") as f: f.write("x")
                os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            return done
        s._pour = pour
    elif hook == "journal":                   # the scratch socket stands for one of the journal's
        s.JOURNAL_SOCKETS = str(T / "j") + os.sep
    elif hook == "tar-mode":                  # the mode of the file the stream goes to, before its first byte
        real_tar = s.write_tar

        def write_tar(stage, dirs, files, out):
            (T / "tar-mode").write_text(oct(os.fstat(out.fileno()).st_mode & 0o777))
            return real_tar(stage, dirs, files, out)
        s.write_tar = write_tar
    elif hook in ("out-hang", "out-slow"):    # --out stops after its first file of the settings folder: for good (to be killed), or for longer than the output may take
        real = shutil.copy2

        def copy2(a, b):
            done = real(a, b)
            if os.sep + "settings" + os.sep in b:
                hold_then("out"); time.sleep(60 if hook == "out-hang" else 20)
            return done
        s.shutil.copy2 = copy2
    elif hook == "boom":                      # an error nobody foresaw, whose text quotes a content
        def contents(trees):
            raise ValueError("MARKER-quoted-content")
        s.contents = contents
    else:
        raise SystemExit(f"no such hook {hook}")
    sys.exit(s.main(argv))


def free(path):
    """Is the flock on `path` free now? (a file that is not there is)"""
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def push_dir():
    """The folder fleet/push.py keeps its queues in, from the module itself."""
    from stackshot.fleet import push
    return pathlib.Path(push.A)


def lock_files(names):
    """{the name a failure gives: the lock file}: the named store locks, the publish and record locks, the push queues' and the id counter."""
    out = {n: STATE / f"{n}.lock" for n in names}
    out.update({f"push {q}": push_dir() / q / ".lock" for q in QUEUES})
    out["next-id"] = STORE / "next-id"
    return out


if CHILD:
    kind = sys.argv[2]
    if kind == "writer": child_writer()
    elif kind == "boardwriter": child_boardwriter()
    elif kind == "inverse": child_inverse()
    elif kind == "record": child_record()
    elif kind == "queue": child_queue()
    elif kind == "hooked": child_hooked(sys.argv[3], sys.argv[4:])
    sys.exit(0)

# ---------------------------------------------------------------------------- the scratch instance
fails = []; ran = []
def check(name, ok, got=None):
    ran.append(name)
    if not ok:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def config(name="stackshot.toml", edits=()):
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", str(REPO)), ("store", str(STORE)), ("markdown", str(REPO / "board.md")), ("brain", str(T / "brain")),
                     ("state", str(STATE)), ("secrets", str(SECRETS)), ("project_touch", str(T / "touch")), ("rules", str(REPO / "RULES.md"))):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    for pat, new in edits:
        toml, n = re.subn(pat, new, toml); assert n == 1, pat
    (T / name).write_text(toml, encoding="utf-8")
    return str(T / name)


# what a copy holds, by its path in the output, and what it must not hold; every file left out holds a word of its own, looked for in the whole stream
KEPT = {
    "state/for-you.json": '{"g": 0}', "state/ledger.json": "{}", "state/messages.jsonl": '{"a": 1}\n{"a": 2}\n', "state/inbox/q/m1.json": "one", "state/clients/box.json": "client row",
    "state/sub/site/keep.json": "a site folder below the top", "state/sub/backup-x.tar.gz": "a tarball below the top", "state/relay-data/unbound.log": "line\n", "state/search-notes.json": "not the index",
    "state/linked-file.json": "behind a link",
    "store/a/1.json": '{"g": 0}', "store/a/2.json": '{"g": 0}', "store/a/12.json": '{"id": "12"}', "store/anchors.json": "{}", "store/next-id": "12", "store/project-record.json": '{"schema": 1}',
    "store/projects.json": '{"pages": {}}',
    "settings/oauth.env": "MARKER-oauth-env", "settings/keys.json": "MARKER-keys", "settings/relay-data/env": "MARKER-hub-env", "settings/relay-data/google/t.json": "MARKER-google",
    "settings/client-tokens/far-host": "MARKER-issued-token", "settings/clients.json": "{}", "settings/sub/client.url": "below the top",
}
LEFT_OUT = [
    "state/site/versions.json", "state/tmp/atomic", "state/search/index.db", "state/item.lock", "state/inbox/lock", "state/clients/.lock", "state/x.tmp", "state/sub/.y.json.tmp", "state/half.tmp/inner",
    "state/backup-2026-01-01.tar.gz",
    "store/.git/config", "store/a/.git/HEAD", "store/.synced-at", "store/a/.3.json.tmp",
    "settings/client.token", "settings/client.url", "settings/test-launcher", "settings/clean-text-deny", "settings/keys.lock", "settings/oauth.env.tmp",
]
LINKS_LEFT_OUT = ["settings/stackshot.toml", "settings/plugin.json"]      # client files that are links on a real box
SKIPPED = {"state/link-dir": "a link to a directory", "state/nowhere": "a link that leads nowhere", "state/pipe": "not a regular file"}
ROOTS = {"state": STATE, "store": STORE, "settings": SECRETS}


def source_of(rel):
    head, rest = rel.split("/", 1)
    return ROOTS[head] / rest


def build():
    for p in (STATE, STORE, SECRETS, T / "brain/projects", T / "home", REPO):
        p.mkdir(parents=True, exist_ok=True)
    RUN.mkdir(mode=0o700, exist_ok=True)
    for rel, text in KEPT.items():
        if rel != "state/linked-file.json": put(source_of(rel), text)
    for i, rel in enumerate(LEFT_OUT):
        put(source_of(rel), f"NEVERCOPIED{i}END")
    put(T / "outside/real.json", KEPT["state/linked-file.json"]); put(T / "outside/dir/f", "NEVERFOLLOWEDEND")
    os.symlink(T / "outside/real.json", STATE / "linked-file.json")
    os.symlink(T / "outside/dir", STATE / "link-dir")
    os.symlink(T / "outside/no-such", STATE / "nowhere")
    os.mkfifo(STATE / "pipe")
    for i, rel in enumerate(LINKS_LEFT_OUT):
        put(T / f"outside/own{i}", f"NEVERLINKED{i}END"); os.symlink(T / f"outside/own{i}", source_of(rel))
    (STATE / "empty-dir").mkdir()
    os.chmod(SECRETS / "oauth.env", 0o644); os.chmod(STORE / "a/1.json", 0o664)
    git("init", "-q", cwd=REPO)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "first", cwd=REPO)


os.environ.update(STACKSHOT_CONFIG=config(), STACKSHOT_AUTH="off", HOME=str(T / "home"), XDG_RUNTIME_DIR=str(RUN), XDG_CONFIG_HOME=str(T / "home/.config"),
                  XDG_STATE_HOME=str(T / "home/.state"), GIT_CONFIG_GLOBAL=os.devnull, GIT_CEILING_DIRECTORIES=str(T), COPY_TEST_TMP=str(T))
for k in ("STACKSHOT_URL", "STACKSHOT_READ_ONLY", "BOARD_MCP_CONFIG"):
    os.environ.pop(k, None)
in_state = push_dir().relative_to(STATE).as_posix()
KEPT.update({f"state/{in_state}/{q}/s1.jsonl": f'{{"queue": "{q}"}}\n' for q in QUEUES})
LEFT_OUT += [f"state/{in_state}/{q}/.lock" for q in QUEUES]
build()

PROCS = []


def start(args, env=None, **kw):
    kw.setdefault("stdout", subprocess.PIPE); kw.setdefault("stderr", subprocess.PIPE)
    p = subprocess.Popen(args, cwd=STACK, env={**os.environ, **(env or {})}, **kw)
    PROCS.append(p)
    return p


def standby(*argv, env=None, hook=None, timeout=120, **kw):
    """(exit code, stdout bytes, stderr text) of one `stackshot standby-copy`, through the command line, or through a hooked child."""
    args = [sys.executable, __file__, "child", "hooked", hook, *argv] if hook else [sys.executable, "-m", "stackshot", "standby-copy", *argv]
    p = start(args, env=env, **kw)
    out, err = p.communicate(timeout=timeout)
    return p.returncode, out or b"", (err or b"").decode("utf-8", "replace")


def child(kind):
    return start([sys.executable, __file__, "child", kind], stdout=None, stderr=None)


def wait_for(cond, what, secs=60.0):
    end = time.time() + secs
    while not cond():
        if time.time() > end:
            raise TimeoutError(what)
        time.sleep(0.01)


def reap(p, what, secs=60.0):
    """(stdout, stderr) of `p` once it ends. One that is still running after `secs` is a failed check that says where it stood (its state, what it waits in, the locks held, what it wrote), then killed: a run that hangs fails one check instead of ending the scenario with a bare timeout."""
    try:
        return p.communicate(timeout=secs)
    except subprocess.TimeoutExpired:
        stood = {}
        for name in ("status", "wchan"):
            try:
                text = (pathlib.Path("/proc") / str(p.pid) / name).read_text()
                stood[name] = next((ln for ln in text.splitlines() if ln.startswith("State:")), text.strip()) if name == "status" else text.strip()
            except OSError as e:
                stood[name] = repr(e)
        p.kill()
        out, err = p.communicate()
        check(f"{what}: the command ends within {secs:g} s", False, (stood, locks_held(), staged(), (err or b"")[-2000:]))
        return out, err


def staged():
    return sorted(p.name for p in RUN.iterdir() if p.name.startswith("stackshot-standby-copy-"))


def locks_held():
    from stackshot.tools import standby_copy as s
    return [n for n, path in lock_files((*s.LOCKS, "publish", "project-record")).items() if not free(path)]


def held(path):
    """A descriptor holding the flock on `path`, made when it is not there."""
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def given_up(text):
    """(attempts, ms held in all, ms held at most) as a message says them, or None."""
    m = re.search(r"attempts given up: (\d+), holding locks (\d+) ms in all, (\d+) ms at most", text)
    return m and tuple(int(x) for x in m.groups())


def own_dir(path, mode=0o700, inside=("state",), age=0):
    """A directory as a run leaves one: its mode, what stands at its top, how long ago it was last written."""
    os.mkdir(path); os.chmod(path, mode)
    for name in inside:
        (path / name).mkdir()
    if age:
        os.utime(path, (time.time() - age,) * 2)
    return path


def clean(what):
    check(f"{what}: no staging directory is left", not staged(), staged())
    check(f"{what}: no lock is left held", not locks_held(), locks_held())


def tree_of(root):
    """{path: content, or None for a directory} under root."""
    root = pathlib.Path(root)
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def sources_now():
    """The sources' regular files, the lock files aside (a run makes them)."""
    return {f"{n}/{p.relative_to(r)}": p.read_bytes() for n, r in ROOTS.items() for p in r.rglob("*") if p.is_file() and not p.is_symlink() and not p.name.endswith(".lock")}


def unpack(data, into):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        tar.extractall(into, filter="data")


def manifest_of(d):
    return json.loads((pathlib.Path(d) / "manifest.json").read_text())


def main():
    from stackshot import cli
    from stackshot.core import xlock
    from stackshot.tools import standby_copy as s

    # ------------------------------------------------------------------ 1 the command
    check("the command: `stackshot standby-copy` is listed", cli.PROGRAMS.get("standby-copy", ("",))[0] == "stackshot.tools.standby_copy")
    rc, out, err = standby("-h", env={"STACKSHOT_CONFIG": str(T / "no-such.toml")})
    check("the command: its help names the forms and reads no config", rc == 0 and b"--verify" in out and b"--extra" in out, (rc, out, err))

    # ------------------------------------------------------------------ 2 the stream
    before = sources_now()
    rc, out, err = standby()
    check("stream: a copy of the scratch instance succeeds", rc == 0, err)
    with tarfile.open(fileobj=io.BytesIO(out), mode="r:") as tar:
        members = tar.getmembers()
    files = {m.name for m in members if m.isfile()}
    check("stream: it holds exactly the files that belong, and the manifest", files == set(KEPT) | {"manifest.json"}, (sorted(files - set(KEPT)), sorted(set(KEPT) - files)))
    check("stream: only files and directories", all(m.isfile() or m.isdir() for m in members), [m.name for m in members if not (m.isfile() or m.isdir())])
    check("stream: every mode is private and no user is named", all(m.mode in (0o600, 0o700) and m.uid == 0 and m.gid == 0 and not m.uname and not m.gname for m in members), [(m.name, oct(m.mode), m.uid, m.uname) for m in members])
    check("stream: the manifest is the last member", members[-1].name == "manifest.json", members[-1].name)
    found = [w for w in re.findall(rb"NEVER[A-Z]+\d*END", out)]
    check("stream: no byte of a left-out or unfollowed file is in it", not found, found)
    check("stream: nothing a file holds is printed", "MARKER" not in err and "NEVER" not in err, err)
    unpack(out, T / "got1")
    got = tree_of(T / "got1")
    check("stream: each file arrives as it is", all(got.get(k) == v.encode() for k, v in KEPT.items()), [k for k, v in KEPT.items() if got.get(k) != v.encode()])
    check("stream: an empty directory arrives, and no left-out one", "state/empty-dir" in got and not any(k.split("/")[1:2] in (["site"], ["tmp"], ["search"]) for k in got) and "store/.git" not in got, sorted(got))
    m = manifest_of(T / "got1")
    head = subprocess.run(["git", "-C", STACK, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() or None
    check("manifest: format, time, commits and the next id", m["format"] == 1 and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", m["time"]) and m["code_commit"] == head
          and m["board_head"] == git("rev-parse", "HEAD", cwd=REPO) and m["next_id"] == 12 and isinstance(m["lock_hold_ms"], int), {k: m.get(k) for k in ("format", "time", "code_commit", "board_head", "next_id", "lock_hold_ms")})
    check("manifest: a sha256 and a size for every file", set(m["files"]) == set(KEPT) and all(v == {"sha256": hashlib.sha256(KEPT[k].encode()).hexdigest(), "size": len(KEPT[k])} for k, v in m["files"].items()), m["files"])
    check("manifest: no attempt at the locks was given up", m["lock_attempts_abandoned"] == {"count": 0, "held_ms": 0, "longest_ms": 0}, m.get("lock_attempts_abandoned"))
    check("manifest: what was not copied is listed with why", {x["path"]: x["reason"] for x in m["skipped"]} == SKIPPED, m["skipped"])
    check("manifest: and the command says how many", "3 entries not copied" in err and "locks held" in err, err)
    rc, _, err = standby("--verify", str(T / "got1"))
    check("stream: the received tree verifies", rc == 0 and f"verified: {len(KEPT)} files" in err, (rc, err))
    unnamed = [f"{path}" for path, why in SKIPPED.items() if f"not in the copy ({why}): {path}" not in err]
    check("verify: what the copy left out is named, the linked directory among it", not unnamed, (unnamed, err))
    check("stream: the sources are as they were", sources_now() == before)
    clean("stream")
    with open(T / "stream.tar", "wb") as f:
        os.fchmod(f.fileno(), 0o644)
        rc, _, err = standby(stdout=f, hook="tar-mode")
    check("stream: into a file as well", rc == 0 and tarfile.is_tarfile(T / "stream.tar"), err)
    check("stream: that file is 0600 before the first byte, and after", (T / "tar-mode").read_text() == "0o600" and (T / "stream.tar").stat().st_mode & 0o777 == 0o600,
          ((T / "tar-mode").read_text(), oct((T / "stream.tar").stat().st_mode & 0o777)))
    r, w = os.pipe()
    try:
        st = os.fstat(w)
        p = start([sys.executable, "-m", "stackshot", "standby-copy", "--output-timeout", "5"], stdout=w, env={"JOURNAL_STREAM": f"{st.st_dev}:{st.st_ino}"})
        err = p.communicate(timeout=60)[1].decode()
        os.set_blocking(r, False)
        try:
            sent = os.read(r, 100)
        except BlockingIOError:
            sent = b""
        check("journal: the stream systemd names as the journal's is refused, nothing sent", p.returncode == 3 and "journal" in err and not sent and not staged(), (p.returncode, err, sent))
    finally:
        os.close(r); os.close(w)
    rc, out, err = standby(env={"JOURNAL_STREAM": "1:2"})
    check("journal: a unit whose other stream goes to the journal is not refused", rc == 0 and out, (rc, err))
    (T / "j").mkdir()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(str(T / "j/s")); server.listen(1); client.connect(str(T / "j/s"))
        accepted = server.accept()[0]
        p = start([sys.executable, __file__, "child", "hooked", "journal", "--output-timeout", "5"], stdout=client.fileno())
        err = p.communicate(timeout=60)[1].decode()
        accepted.close()
        check("journal: a socket of the journal's is refused", p.returncode == 3 and "journal" in err and not staged(), (p.returncode, err))
    finally:
        server.close(); client.close()
    near, far = socket.socketpair()
    try:
        p = start([sys.executable, "-m", "stackshot", "standby-copy"], stdout=near.fileno())
        near.close()
        far.settimeout(60)
        got_bytes = b"".join(iter(lambda: far.recv(65536), b""))
        err = p.communicate(timeout=60)[1].decode()
        check("journal: another socket takes the stream (a remote shell's, say)", p.returncode == 0 and tarfile.is_tarfile(io.BytesIO(got_bytes)), (p.returncode, err))
    finally:
        near.close(); far.close()

    # ------------------------------------------------------------------ 3 --out
    dest = T / "outs/one"; dest.parent.mkdir()
    rc, out, err = standby("--out", str(dest))
    check("out: succeeds and prints nothing on standard output", rc == 0 and out == b"", (rc, out, err))
    modes = {str(p.relative_to(dest)): p.stat().st_mode & 0o777 for p in [dest, *dest.rglob("*")]}
    check("out: every mode is private", all(m in (0o600, 0o700) for m in modes.values()), {k: oct(v) for k, v in modes.items() if v not in (0o600, 0o700)})
    check("out: a file keeps its time", (dest / "store/a/1.json").stat().st_mtime_ns == (STORE / "a/1.json").stat().st_mtime_ns)
    check("out: nothing beside it is left", [p.name for p in dest.parent.iterdir()] == ["one"], list(dest.parent.iterdir()))
    check("out: it verifies", standby("--verify", str(dest))[0] == 0)
    (T / "outs/empty").mkdir()
    check("out: into an empty directory", standby("--out", str(T / "outs/empty"))[0] == 0 and (T / "outs/empty/manifest.json").is_file())
    was = tree_of(dest)
    rc, _, err = standby("--out", str(dest))
    check("out: a directory that holds something is refused and left alone", rc == 1 and "not an empty directory" in err and tree_of(dest) == was, (rc, err))
    rc, _, err = standby("--out", str(STATE / "copy"))
    check("out: inside a source is refused", rc == 1 and "lies inside" in err and not (STATE / "copy").exists(), (rc, err))
    clean("out")

    # ------------------------------------------------------------------ 4 --verify
    def tampered(label, change, word):
        d = T / "tampered"
        shutil.rmtree(d, ignore_errors=True); shutil.copytree(dest, d, symlinks=True)
        change(d)
        rc, out, err = standby("--verify", str(d))
        check(f"verify: {label} exits 1 and says so", rc == 1 and word in err and "MARKER" not in err and not out, (rc, err))

    def rewrite_manifest(d, fn):
        m = manifest_of(d); fn(m); (d / "manifest.json").write_text(json.dumps(m))
    tampered("a byte changed, the size kept", lambda d: (d / "settings/oauth.env").write_text("MARKER-oauth-enV"), "changed: settings/oauth.env")
    tampered("a file cut short", lambda d: (d / "state/messages.jsonl").write_text('{"a": 1}\n'), "changed: state/messages.jsonl")
    tampered("a file missing", lambda d: (d / "store/a/2.json").unlink(), "missing: store/a/2.json")
    tampered("a file too many", lambda d: (d / "store/a/99.json").write_text("{}"), "extra: store/a/99.json")
    tampered("a file at the top too many", lambda d: (d / "note").write_text("x"), "extra: note")
    tampered("a directory too many", lambda d: (d / "state/more").mkdir(), "extra directory: state/more")
    tampered("a directory missing", lambda d: (d / "state/empty-dir").rmdir(), "missing directory: state/empty-dir")

    def linked(d):
        (d / "store/next-id").unlink(); os.symlink(STORE / "next-id", d / "store/next-id")
    tampered("a link in a file's place", linked, "neither a file nor a directory: store/next-id")
    tampered("no manifest", lambda d: (d / "manifest.json").unlink(), "cannot be read")
    tampered("a manifest cut short", lambda d: (d / "manifest.json").write_bytes((d / "manifest.json").read_bytes()[:200]), "not a whole manifest")
    tampered("another format", lambda d: rewrite_manifest(d, lambda m: m.update(format=2)), "not a manifest of format")
    tampered("a path that climbs out", lambda d: rewrite_manifest(d, lambda m: m["files"].update({"../outside/real.json": {"sha256": "0", "size": 0}})), "malformed")
    tampered("an absolute directory", lambda d: rewrite_manifest(d, lambda m: m["dirs"].append("/etc")), "malformed")
    tampered("no list of what was skipped", lambda d: rewrite_manifest(d, lambda m: m.pop("skipped")), "malformed")
    rc, _, err = standby("--verify", str(dest), env={"STACKSHOT_CONFIG": str(T / "no-such.toml")})
    check("verify: needs no config of the server", rc == 0, (rc, err))
    cut = T / "cut"
    try:
        unpack((T / "stream.tar").read_bytes()[:6000], cut)
    except (tarfile.TarError, OSError):
        pass
    cut.mkdir(exist_ok=True)
    check("verify: a stream cut short never verifies", standby("--verify", str(cut))[0] == 1)
    check("verify: not a directory fails", standby("--verify", str(T / "no-such"))[0] == 1)
    check("verify: takes no --out", standby("--verify", str(dest), "--out", str(T / "x"))[0] == 2)

    # ------------------------------------------------------------------ 5 refusals
    def refused(label, word, env=None, **kw):
        rc, out, err = standby(env=env, **kw)
        check(f"refusal: {label}: exit 3, a clear line, nothing written", rc == 3 and "refused" in err and word in err and not out, (rc, err, out[:80]))
        check(f"refusal: {label}: no staging directory", not staged(), staged())
    refused("deploy_ssh names another box", "not the server host", env={"STACKSHOT_CONFIG": config("other.toml", [(r'(?m)^deploy_ssh = ""', 'deploy_ssh = "far-host"')])})
    refused("[server] box = false", "not the server host", env={"STACKSHOT_CONFIG": config("nobox.toml", [(r'(?m)^# box = true', 'box = false')])})
    no_pages = [(r'(?m)^brain = "[^"]*"', f'brain = "{T / "no-pages"}"')]
    refused("no host named, [server] box unset and no pages checkout", "no pages checkout", env={"STACKSHOT_CONFIG": config("nopages.toml", no_pages)})
    for label, edits in (("[server] box = true", [(r'(?m)^# box = true', 'box = true')]), ("deploy_ssh naming this box", [(r'(?m)^deploy_ssh = ""', f'deploy_ssh = "{socket.gethostname()}"')])):
        rc, out, err = standby(env={"STACKSHOT_CONFIG": config("server.toml", no_pages + edits)})
        check(f"server box: {label} is enough with no pages checkout", rc == 0 and out, (rc, err))
    refused("a read-only standby", "read-only standby", env={"STACKSHOT_READ_ONLY": "1"})
    refused("the cross-process locks off", "cross_process", env={"STACKSHOT_CONFIG": config("nolocks.toml", [(r'(?m)^cross_process = true', 'cross_process = false')])})
    master, slave = pty.openpty()
    try:
        p = start([sys.executable, "-m", "stackshot", "standby-copy"], stdout=slave)
        err = p.communicate(timeout=60)[1].decode()
        check("refusal: a terminal for the stream", p.returncode == 3 and "terminal" in err and not staged(), (p.returncode, err))
    finally:
        os.close(master); os.close(slave)
    rc, out, err = standby(env={"XDG_RUNTIME_DIR": str(T / "no-run")})
    check("failure: no runtime directory", rc == 1 and "runtime directory" in err and not out, (rc, err))
    rc, out, err = standby(env={"XDG_RUNTIME_DIR": str(STATE / "empty-dir")})
    check("failure: a runtime directory inside a source", rc == 1 and "lies inside" in err and not out, (rc, err))
    os.rename(SECRETS, T / "secrets.away")
    try:
        rc, out, err = standby()
        check("failure: a folder that is not there", rc == 1 and "settings folder" in err and not out, (rc, err))
    finally:
        os.rename(T / "secrets.away", SECRETS)
    rc, out, err = standby(env={"STACKSHOT_CONFIG": config("nohead.toml", [(r'(?m)^repo = "[^"]*"', f'repo = "{T / "outside"}"')])})
    check("failure: the board's head cannot be read", rc == 1 and "head commit" in err and not out, (rc, err))
    put(T / "fakebin/git", "#!/bin/sh\nexec sleep 8\n"); os.chmod(T / "fakebin/git", 0o755)
    began = time.monotonic()
    rc, out, err = standby("--max-hold", "0.5", env={"PATH": f"{T / 'fakebin'}{os.pathsep}{os.environ['PATH']}"})
    check("failure: reading the board's head counts in the longest hold", rc == 1 and "was not read" in err and "within the 0.5 s" in err and not out and time.monotonic() - began < 6, (rc, err, time.monotonic() - began))
    for key, label in (("state", "state"), ("store", "store")):
        (T / f"empty-{key}").mkdir()
        for what, folder, word in (("an empty", T / f"empty-{key}", "holds nothing to copy"), ("a missing", T / f"no-{key}", "is not there")):
            rc, out, err = standby(env={"STACKSHOT_CONFIG": config("hollow.toml", [(rf'(?m)^{key} = "[^"]*"', f'{key} = "{folder}"')])})
            check(f"failure: {what} {label} folder is no copy of a server", rc == 1 and f"the {label} folder" in err and word in err and not out, (rc, err))
    for option in ("--lock-timeout", "--max-hold", "--output-timeout"):
        for value in ("nan", "inf", "0", "-1", "soon"):
            rc, out, err = standby(option, value, timeout=60)
            check(f"usage: {option} {value} exits 2 and starts nothing", rc == 2 and "seconds" in err and not out and not staged(), (rc, err))
    clean("refusals")

    # ------------------------------------------------------------------ 6 the locks
    made = {}
    for path in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        consts = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) for t in n.targets if isinstance(t, ast.Name)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "XLock" and n.args:
                a = n.args[0]
                name = a.value if isinstance(a, ast.Constant) else consts.get(getattr(a, "id", ""))
                if isinstance(a, ast.Call) and getattr(a.func, "id", "") == "str" and isinstance(a.args[0], ast.BinOp) and isinstance(a.args[0].op, ast.Div) and isinstance(a.args[0].right, ast.Constant):
                    name = a.args[0].right.value           # `str(<a board's state folder> / "<name>")`: that board's lock of the same name, at its full path
                if path.name == "standby_copy.py":
                    continue
                made.setdefault(name or f"unread at {path.name}:{n.lineno}", path.name)
    check("locks: every XLock the package makes is one the command takes, or one it says it does not", set(made) == set(s.LOCKS) | set(s.LOCKS_NOT_TAKEN), (sorted(set(made) ^ (set(s.LOCKS) | set(s.LOCKS_NOT_TAKEN))), made))
    ranks = [xlock.ORDER[n] for n in s.LOCKS if n in xlock.ORDER]
    check("locks: in the order of core/xlock.py, the two outside it last", ranks == sorted(ranks) and set(xlock.ORDER) <= set(s.LOCKS) and s.LOCKS[-2:] == ("anchors", "machine-anchors"), s.LOCKS)
    from stackshot.core import store as core_store
    from stackshot.web import publish
    check("locks: the publish lock and the id counter are the files their writers lock", publish.LOCK == STATE / "publish.lock" and core_store.NEXT_ID == STORE / "next-id", (publish.LOCK, core_store.NEXT_ID))
    from stackshot.fleet import push
    check("locks: the push queues are the ones the fleet's push module writes", s.QUEUE_DIRS == QUEUES and push_dir().parent == STATE and pathlib.Path(push.Q) == push_dir() / QUEUES[0], (s.QUEUE_DIRS, push.A, push.Q))
    for name, path in lock_files((*s.LOCKS, "publish")).items():
        fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            rc, out, err = standby("--lock-timeout", "0.4")
            others = [n for n in locks_held() if n != name]
        finally:
            os.close(fd)
        check(f"locks: {name} held elsewhere fails the run in its time, naming it", rc == 1 and f"the {name} lock was not free" in err and not out, (rc, err))
        check(f"locks: {name}: no other lock is kept and no staging directory", not others and not staged(), (others, staged()))
    holder = child("record")
    wait_for((T / "held-record").exists, "the record holder")
    rc, out, err = standby("--lock-timeout", "0.4")
    check("locks: the project record's writer holds the command off", rc == 1 and "the project-record lock was not free" in err and not out, (rc, err))
    holder.kill(); holder.wait()
    fd = os.open(STATE / "item.lock", os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        p = start([sys.executable, "-m", "stackshot", "standby-copy", "--lock-timeout", "60"], stdout=subprocess.DEVNULL)
        wait_for(lambda: not free(publish.LOCK), "the command to take the publish lock")
        wait_for(lambda: free(publish.LOCK), "the command to let go while it cannot have the item lock", 20)
        check("locks: while one lock is not free the others are let go again", p.poll() is None)
    finally:
        os.close(fd)
    err = p.communicate(timeout=60)[1].decode()
    check("locks: a hold that ends is waited out", p.returncode == 0, err)
    holder = child("inverse")
    wait_for((T / "held-inverse").exists, "the inverse holder")
    rc, _, err = standby("--lock-timeout", "30")
    check("locks: a holder that takes two the other way round is let through, and the command follows", rc == 0 and holder.wait(timeout=30) == 0 and (T / "inverse-done").exists(), (rc, err))
    holder = child("queue")
    wait_for((T / "held-queue").exists, "the push queue holder")
    rc, out, err = standby("--lock-timeout", "0.4")
    check("locks: the push queue's writer holds the command off", rc == 1 and "the push queue lock was not free" in err and not out, (rc, err))
    holder.kill(); holder.wait()
    rc, _, err = standby("--out", str(T / "probed"), hook="probe")
    seen_locks = json.loads((T / "probe.json").read_text()) if (T / "probe.json").exists() else {}
    check("locks: every one is held when the passes under the locks start, during each copy there and when they end",
          rc == 0 and seen_locks.get("start") == [] and seen_locks.get("during") == [] and seen_locks.get("end") == [] and seen_locks.get("copies", 0) > 0, (rc, err, seen_locks))
    wake = STATE / "wake.lock"
    wake.unlink(missing_ok=True); wake.mkdir()
    try:
        rc, out, err = standby(env={"STACKSHOT_XLOCK_STRICT": "0"})
        check("locks: a lock file that cannot be opened fails the run, never a hold that keeps nobody out", rc == 1 and "xlock wake: no lock file" in err and not out, (rc, err))
    finally:
        wake.rmdir()

    def late_release(argv, first, after, keep=None, hook=None):
        """A run while `first` is held, let go `after` seconds past the publish lock being taken (and `keep` held throughout) -> (exit code, stderr)."""
        one = held(STATE / f"{first}.lock"); other = held(STATE / f"{keep}.lock") if keep else -1
        try:
            args = [sys.executable, __file__, "child", "hooked", hook] if hook else [sys.executable, "-m", "stackshot", "standby-copy"]
            p = start([*args, *argv], stdout=subprocess.DEVNULL)
            wait_for(lambda: not free(publish.LOCK), "the publish lock to be taken")
            time.sleep(after)
            os.close(one); one = -1
            err = p.communicate(timeout=60)[1].decode()
            return p.returncode, err
        finally:
            for fd in (one, other):
                if fd >= 0: os.close(fd)

    rc, err = late_release(["--lock-timeout", "2.8"], "wake", 1.2, keep="stall")
    took = given_up(err)
    check("hold: the locks after the publish lock share one wait: an attempt holds about 2 s, not 2 s for each", rc == 1 and "the stall lock was not free" in err and took and 1800 <= took[2] <= 2450 and took[1] >= took[2], (rc, err))
    fd = held(STATE / "stall.lock")
    try:
        rc, out, err = standby("--lock-timeout", "2.0", "--max-hold", "0.6")
    finally:
        os.close(fd)
    took = given_up(err)
    check("hold: no attempt waits past the longest hold", rc == 1 and took and took[0] >= 2 and took[2] <= 1300, (rc, err))
    rc, _, err = standby("--max-hold", "1.8", hook="latehold")
    check("hold: (the control: the long step alone fits in 1.8 s)", rc == 0, (rc, err))
    rc, err = late_release(["--max-hold", "1.8"], "wake", 1.0, hook="latehold")
    took = given_up(err)
    check("hold: the longest hold is counted from the publish lock, the wait for the others included", rc == 0 and took and took[0] == 1 and 1800 <= took[2] <= 2450, (rc, err))
    rc, err = late_release(["--out", str(T / "late")], "item", 2.5)
    m = manifest_of(T / "late") if rc == 0 else {}
    gone_by = m.get("lock_attempts_abandoned") or {}
    check("hold: a run that gets the locks at a later try says what the earlier ones held, in the manifest and its line",
          rc == 0 and gone_by.get("count", 0) >= 1 and 1800 <= gone_by.get("longest_ms", 0) <= 2450 and gone_by.get("held_ms", 0) >= gone_by.get("longest_ms", 1) and m["lock_hold_ms"] < 1500 and given_up(err), (rc, err, gone_by, m.get("lock_hold_ms")))
    clean("locks")

    # ------------------------------------------------------------------ 7 concurrency
    writer = child("writer")
    wait_for(lambda: (T / "writer-g").exists() and int((T / "writer-g").read_text() or 0) > 5, "the writer")
    torn = 0
    for _ in range(400):
        a = json.loads((STORE / "a/1.json").read_text())["g"]
        time.sleep(0.003)
        torn += a != json.loads((STORE / "a/2.json").read_text())["g"]
        if torn: break
    check("concurrency: the control: reading the same two files with no lock sees two moments", torn > 0, torn)
    seen = []
    for i in range(8):
        d = T / f"run{i}"
        rc, _, err = standby("--out", str(d), hook="smalllog" if i % 2 else None)      # every other one adds to its first copy of the log
        if rc != 0:
            check(f"concurrency: copy {i} succeeds under the writer", False, err); continue
        g1, g2 = (json.loads((d / f"store/a/{n}.json").read_text())["g"] for n in (1, 2))
        fy = json.loads((d / "state/for-you.json").read_text())["g"]
        raw = (d / "state/writer.jsonl").read_bytes()
        lines = [json.loads(x)["g"] for x in raw.splitlines()]
        counter = int((d / "store/next-id").read_text())
        highest = max(int(p.stem) for p in (d / "store/a").glob("*.json"))
        check(f"concurrency: copy {i} is one moment (both items, the For you list, the log's last line)", g1 == g2 == fy == lines[-1], (g1, g2, fy, lines[-1:]))
        check(f"concurrency: copy {i}: the log is whole lines, none missing", raw.endswith(b"\n") and lines == list(range(1, len(lines) + 1)), (len(lines), raw[-80:]))
        check(f"concurrency: copy {i}: the id counter is behind no item in it", counter >= highest and manifest_of(d)["next_id"] == counter, (counter, highest))
        check(f"concurrency: copy {i} verifies", s.verify(str(d))[1] == [], s.verify(str(d))[1])
        seen.append(g1)
    (T / "writer-stop").write_text("1")
    check("concurrency: the writer ran on all the while and ended well", writer.wait(timeout=30) == 0 and len(set(seen)) == len(seen) == 8 and seen == sorted(seen), seen)
    clean("concurrency")

    # ------------------------------------------------------------------ 8 between the first copy and the locks
    put(STATE / "big.jsonl", "".join(f'{{"n": {i}}}\n' for i in range(500))); put(STATE / "rewritten.log", "o" * 300 + "\n"); put(STATE / "rotated.log", "old\n" * 50)
    put(STATE / "same.json", "AAAA"); put(STATE / "gone.json", "gone"); put(STATE / "was-dir/in.json", "inside"); put(STATE / "was-file", "a file")
    time.sleep(2.2)      # long enough ago that the first copy of an unchanged file would be trusted
    d = T / "between"
    rc, _, err = standby("--out", str(d), hook="between")
    check("between: succeeds", rc == 0, err)
    if rc == 0:
        now = {k[len("state/"):]: v for k, v in sources_now().items() if k.startswith("state/")}
        now["big.jsonl"] = now["big.jsonl"][:now["big.jsonl"].rfind(b"\n") + 1]
        for rel in ("big.jsonl", "rewritten.log", "rotated.log", "same.json", "added.json", "was-dir", "was-file/in.json"):
            got = (d / "state" / rel).read_bytes() if (d / "state" / rel).is_file() else None
            check(f"between: {rel} is as it stood under the locks", got == now.get(rel) and got is not None, (got and got[-60:], now.get(rel, b"")[-60:]))
        check("between: the removed file and folder entry are not in it", not (d / "state/gone.json").exists() and not (d / "state/was-dir/in.json").exists())
        check("between: the id counter is read again", (d / "store/next-id").read_text() == "77" and manifest_of(d)["next_id"] == 77)
        check("between: it verifies", s.verify(str(d))[1] == [], s.verify(str(d))[1])
    (STORE / "next-id").write_text("12")
    clean("between")
    logs = {"quiet.jsonl": ('{"a": 1}\n{"last": 2}', '{"a": 1}\n{"last": 2}', -LONG_AGO), "one.log": ("its only line", "its only line", -LONG_AGO),
            "fresh.log": ("whole\nhalf", "whole\n", 600), "grow.log": ("a\nb\npartial", "a\nb\n", -LONG_AGO)}
    for name, (text, _, when) in logs.items():
        put(STATE / name, text); os.utime(STATE / name, (time.time() + when,) * 2)
    rc, _, err = standby("--out", str(T / "logs"), hook="grows")
    for (name, (_, want, _w)), label in zip(logs.items(), ("quiet, with no last newline, is whole", "of one line with no newline is whole", "just written is cut after its last newline", "that grows while it is read is cut after its last newline")):
        got = (T / "logs/state" / name).read_text() if rc == 0 else None
        check(f"logs: one {label}", got == want, (rc, got, err))
    for name in logs:
        (STATE / name).unlink()

    # ------------------------------------------------------------------ 9 hosted boards
    board_config = config("boards.toml")
    with open(board_config, "a", encoding="utf-8") as f:
        f.write(f'\n[board_create]\nboards_dir = "{SECRETS / "boards"}"\n')
    env = {"STACKSHOT_CONFIG": board_config}
    pages = BOARD / "pages"
    for rel, text in {"stackshot.toml": "board config", "state/ledger.json": "{}", "state/backup-by-hand.tar.gz": "kept", "state/sub/search/note.json": "below the top", "data/board-data/next-id": "40",
                      "gbrain/.gbrain/config.json": "{}", "moving.json": "moves", "was-file": "a file", "was-dir/in.json": "inside", "state/to-server.json": "to the server", "state/agent.json": "an agent"}.items():
        put(BOARD / rel, text)
    put(BOARD.parent / "beta/own.json", "{}"); put(SECRETS / "to-board.json", "to a board")
    (STATE / "big.jsonl").unlink()      # ends in half a line, which a copy cuts: the sources and the copy are compared whole here
    pages.mkdir(); git("init", "-q", cwd=pages); commit(pages, "one")
    board_left = ("settings/boards/alpha/state/search/", "settings/boards/alpha/state/tmp/", "settings/boards/alpha/state/site/", "settings/boards/alpha/gbrain/.gbrain/audit/")

    def differs(d):
        """The paths at which a copy is not the sources as they stand now, what is left out aside."""
        want = {k: v for k, v in sources_now().items() if k not in LEFT_OUT and not k.startswith(board_left)}
        got = {k: v for k, v in tree_of(d).items() if v is not None and k not in ("manifest.json", "state/linked-file.json")}
        return sorted(k for k in want.keys() | got.keys() if want.get(k) != got.get(k))

    def repo_of(d):
        """(what git finds wrong with the board's repository in a copy, the text of the commit at HEAD, whether the work tree is that commit)"""
        repo = d / "settings/boards/alpha/pages"
        r = subprocess.run(["git", "-C", str(repo), "fsck", "--full", "--strict"], capture_output=True, text=True)
        return (r.stdout + r.stderr if r.returncode else ""), git("log", "-1", "--format=%s", cwd=repo), git("status", "--porcelain", cwd=repo) == ""

    d = T / "boards-index"
    rc, _, err = standby("--out", str(d), env=env, hook="boardindex")
    check("boards: a search index, scratch, site and diagnostic log written all through the run do not keep the passes going", rc == 0 and manifest_of(d)["lock_attempts_abandoned"]["count"] == 0, (rc, err))
    if rc == 0:
        check("boards: those are not in the copy, and everything else is", not differs(d) and not [k for k in tree_of(d) if k.startswith(board_left)], differs(d))
        check("boards: it verifies", s.verify(str(d))[1] == [], s.verify(str(d))[1])
    d = T / "boards-burst"
    rc, _, err = standby("--out", str(d), env=env, hook="boardburst")
    check("boards: a burst of saves that outlasts one try's passes ends that try, not the run", rc == 0 and manifest_of(d)["lock_attempts_abandoned"]["count"] == 1 and given_up(err), (rc, err))
    if rc == 0:
        check("boards: the copy of the later try is the folders as they stand", not differs(d), differs(d))
    pair = ("state/clients/state.json", "settings/boards/alpha/state/inbox/leases.json")
    for name, hook in (("rewritten before every pass", "rewritten"), ("rewritten between the reads of them too", "torn")):
        for path in (STATE / "clients/state.json", BOARD / "state/inbox/leases.json"):
            put(path, "000000")
        d = T / f"boards-{hook}"
        rc, _, err = standby("--out", str(d), env=env, hook=hook)
        check(f"boards: files {name} do not fail the run or cost it a try", rc == 0 and manifest_of(d)["lock_attempts_abandoned"]["count"] == 0, (rc, err))
        if rc == 0:
            got = [(d / p).read_text() for p in pair]
            check(f"boards: files {name} are in the copy as they stood at one moment", got[0] == got[1] != "000000", got)
            check(f"boards: files {name}: the copy verifies", s.verify(str(d))[1] == [], s.verify(str(d))[1])
    pair = (STATE / "clients/here.json", STATE / "clients/there.json")
    for hook, name, want in (
            ("moved-back", "moved away before the reads and back after them", [{"here.json": "moved"}]),
            ("moved-unseen", "that no read finds under either of its names", [{"here.json": "moved"}, {"there.json": "moved"}]),
            ("moved-as-read", "that leaves as it is read and is back after one pass", [{"here.json": "moved"}]),
            ("moved-over-before", "moved onto another before the reads", [{"there.json": "moved"}]),
            ("moved-over-after", "moved onto another after the reads", [{"here.json": "moved", "there.json": "other"}])):
        for path in pair:
            path.unlink(missing_ok=True)
        d = T / hook
        rc, _, err = standby("--out", str(d), env=env, hook=hook)
        got = {p.name: (d / "state/clients" / p.name).read_text() for p in pair if (d / "state/clients" / p.name).exists()}
        check(f"changing files: one {name} is in the copy", rc == 0 and got in want, (rc, got, err))
    for path in pair:
        path.unlink(missing_ok=True)
    d = T / "boards-moves"
    rc, _, err = standby("--out", str(d), env=env, hook="boardmoves")
    check("boards: commits, packing and moves between the passes do not fail the run", rc == 0, err)
    if rc == 0:
        check("boards: the copy holds each file where it is now, and none where it was", not differs(d), differs(d))
        check("boards: it verifies after the moves", s.verify(str(d))[1] == [], s.verify(str(d))[1])
        text = (pages / "page.md").read_text()
        check("boards: a branch that was committed to and then packed is at its newest commit in the copy", text != "one" and repo_of(d) == ("", text, True), (text, repo_of(d)))
    put(T / "spare", "an object nothing names")
    blob = git("hash-object", "-w", str(T / "spare"), cwd=pages)
    spare = pages / ".git/objects" / blob[:2] / blob[2:]
    d = T / "boards-objects"
    rc, _, err = standby("--out", str(d), env={**env, "SPARE_OBJECT": str(spare)}, hook="boardobjects")
    looked = (T / "object-stats").read_text().split() if (T / "object-stats").exists() else []
    check("boards: a git object already copied is not looked at again under the locks", rc == 0 and not looked, (rc, len(looked), err))
    if rc == 0:
        check("boards: an object added before the locks is in the copy, a removed one is not, and the repository is whole", not differs(d) and not (d / "settings/boards/alpha/pages/.git/objects" / blob[:2] / blob[2:]).exists() and repo_of(d) == ("", "with objects", True), (differs(d), repo_of(d)))
    d = T / "boards-after"
    rc, _, err = standby("--out", str(d), env=env, hook="boardafter")
    got = [k for k, v in tree_of(d).items() if v == b"an agent"] if rc == 0 else None
    check("boards: an entry that moves from a board to the server once the locks are let go is in the copy, where it was", got == ["settings/boards/alpha/state/agent.json"], (rc, got, err))
    writer = child("boardwriter")
    wait_for(lambda: (T / "board-n").exists(), "the board's writer")
    for i in range(4):
        d, before = T / f"boards-live{i}", int((T / "board-n").read_text())
        rc, _, err = standby("--out", str(d), env=env)
        check(f"boards: copy {i} succeeds while a board commits and packs all the time", rc == 0, err)
        if rc == 0:
            bad, at, _ = repo_of(d)
            page = int((d / "settings/boards/alpha/pages/page.md").read_text() or 0)
            check(f"boards: copy {i}: its branch is whole, not behind the commit there was before the run, and of one moment with its page", not bad and before <= int(at) and page - int(at) in (0, 1), (bad, before, at, page))
    (T / "board-stop").write_text("1")
    check("boards: the writer ran on all the while and ended well", writer.wait(timeout=30) == 0)
    shutil.rmtree(SECRETS / "boards")
    for path in (STORE / "to-server.json", STORE / "agent.json", SECRETS / "to-board.json"):
        path.unlink(missing_ok=True)
    clean("boards")

    # ------------------------------------------------------------------ 10 failure
    put(STATE / "bulk.json", "b" * 3_000_000)
    rc, out, err = standby(preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, 1_000_000)))
    check("failure: a write error in the staging directory", rc == 1 and os.strerror(errno.EFBIG) in err and not out, (rc, err, out[:80]))
    clean("failure: staging write")
    with open("/dev/full", "wb") as full:
        rc, _, err = standby(stdout=full)
    check("failure: the stream's device is full", rc == 1 and os.strerror(errno.ENOSPC) in err, (rc, err))
    clean("failure: full device")
    p = start([sys.executable, "-m", "stackshot", "standby-copy"])
    p.stdout.read(100); p.stdout.close()
    err = p.stderr.read().decode(); p.wait(timeout=60)
    check("failure: the reader of the stream leaves", p.returncode == 1 and os.strerror(errno.EPIPE) in err and "Exception ignored" not in err, (p.returncode, err))
    clean("failure: broken pipe")
    (T / "outfull").mkdir()
    rc, _, err = standby("--out", str(T / "outfull/copy"), hook="out-full")
    check("failure: the disk of --out fills: no directory, nothing beside it", rc == 1 and os.strerror(errno.ENOSPC) in err and not list((T / "outfull").iterdir()), (rc, err, list((T / "outfull").iterdir())))
    clean("failure: --out write")
    rc, out, err = standby(hook="unsettled")
    check("failure: a folder that never settles, named", rc == 1 and "kept changing" in err and "state/busy-" in err and not out, (rc, err))
    clean("failure: unsettled")
    for path in STATE.glob("busy-*.json"):
        path.unlink()
    put(STATE / "vanishing.json", "here")
    d = T / "vanish"
    rc, _, err = standby("--out", str(d), hook="vanish")
    check("failure: a file that goes mid-copy is simply not in a settled picture", rc == 0 and not (d / "state/vanishing.json").exists() and s.verify(str(d))[1] == [], (rc, err))
    d = T / "slow-once"
    rc, _, err = standby("--max-hold", "2", "--out", str(d), hook="slowonce")
    m = manifest_of(d) if rc == 0 else {}
    gone_by = m.get("lock_attempts_abandoned") or {}
    check("hold: a copy that reaches the longest hold lets the locks go and is tried again", rc == 0 and gone_by.get("count") == 1 and 2000 <= gone_by.get("longest_ms", 0) <= 3500 and m["lock_hold_ms"] < 2000 and s.verify(str(d))[1] == [], (rc, err, gone_by))
    rc, out, err = standby("--max-hold", "0.1", hook="slowlocked")
    took = given_up(err)
    check("failure: a copy under the locks that always takes longer than it may fails after every try, each hold its own", rc == 1 and "did not finish within" in err and took and took[0] == s.TRIES and took[2] <= 1000 and not out, (rc, err))
    clean("failure: longest hold")
    rc, out, err = standby("--max-hold", "0.5", hook="slowscan")
    stats = int((T / "slowscan-stats").read_text()) if (T / "slowscan-stats").exists() else 0
    check("failure: a scan under the locks that outlasts the longest hold stops at it, with the locks let go", rc == 1 and "did not finish within 0.5 s of the first lock" in err and not out and stats <= 8 * s.TRIES, (rc, err, stats))
    check("the longest hold defaults to 5 s", s.MAX_HOLD == 5.0, s.MAX_HOLD)
    clean("failure: slow scan")
    rc, out, err = standby(hook="boom")
    check("failure: an unforeseen error names its kind and place, never its text", rc == 1 and "ValueError at" in err and "MARKER" not in err and not out, (rc, err))
    clean("failure: unforeseen")

    for signame in s.SIGNALS:
        num = getattr(signal, signame)
        fd = os.open(STATE / "item.lock", os.O_RDONLY)      # while a lock is waited for
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            p = start([sys.executable, "-m", "stackshot", "standby-copy"])
            wait_for(lambda: staged() and not free(publish.LOCK), "the command to wait for the item lock")
            p.send_signal(num)
            out, err = reap(p, f"signal {signame} while a lock is waited for")
        finally:
            os.close(fd)
        check(f"signal {signame} while a lock is waited for: 128 + n, nothing written", p.returncode == 128 + num and not out and b"stopped by signal" in err, (p.returncode, err))
        clean(f"signal {signame} while waiting")
        (T / "held-finalizer").unlink(missing_ok=True)       # inside a finalizer, with a lock then waited for
        fd = os.open(STATE / "item.lock", os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            p = start([sys.executable, __file__, "child", "hooked", "signal-finalizer", "--lock-timeout", "20"])
            wait_for((T / "held-finalizer").exists, "the finalizer")
            p.send_signal(num)
            out, err = reap(p, f"signal {signame} inside a finalizer")
        finally:
            os.close(fd)
        check(f"signal {signame} inside a finalizer: 128 + n, nothing written", p.returncode == 128 + num and not out and b"stopped by signal" in err, (p.returncode, err))
        clean(f"signal {signame} inside a finalizer")
        (T / "held-locked").unlink(missing_ok=True)          # while the locks are held
        p = start([sys.executable, __file__, "child", "hooked", "signal-locked"])
        wait_for((T / "held-locked").exists, "the copy under the locks")
        check(f"signal {signame}: (the locks are held at that point)", "item" in locks_held(), locks_held())
        p.send_signal(num)
        out, err = reap(p, f"signal {signame} while the locks are held")
        check(f"signal {signame} while the locks are held: 128 + n, nothing written", p.returncode == 128 + num and not out, (p.returncode, err))
        clean(f"signal {signame} with the locks held")
        p = start([sys.executable, "-m", "stackshot", "standby-copy"])      # while the output is blocked: 3 MB into a pipe nobody reads
        first = p.stdout.read(512)
        time.sleep(0.2)
        check(f"output: the locks are let go before the output ({signame})", len(first) == 512 and p.poll() is None and not locks_held(), (p.poll(), locks_held()))
        names = staged()
        check(f"output: the staging directory is private and locked ({signame})", len(names) == 1 and (RUN / names[0]).stat().st_mode & 0o777 == 0o700 and not free(RUN / names[0]), names)
        p.send_signal(num)
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait()
        check(f"signal {signame} while the output is blocked: ends with 128 + n", p.returncode == 128 + num, (p.returncode, p.stderr.read()))
        p.stdout.close(); p.stderr.close()
        clean(f"signal {signame} during the output")
    (STATE / "bulk.json").unlink()

    put(STATE / "bulk.json", "b" * 3_000_000)
    p = start([sys.executable, "-m", "stackshot", "standby-copy"])      # its output is blocked: nobody reads on
    p.stdout.read(512)
    rc, out, err = standby()
    check("one run: while an earlier one is live the next is turned away and stages nothing", rc == 1 and "earlier run is still live" in err and not out and len(staged()) == 1, (rc, err, staged()))
    p.kill(); p.wait(); p.stdout.close(); p.stderr.close()
    rc, _, err = standby()
    check("one run: once it is gone the next runs, and clears what it left", rc == 0 and "removed what an earlier run left" in err, (rc, err))
    clean("one run")
    began = time.monotonic()
    p = start([sys.executable, "-m", "stackshot", "standby-copy", "--output-timeout", "1"])
    p.stdout.read(512)
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill(); p.wait()
    err = p.stderr.read().decode(); p.stdout.close(); p.stderr.close()
    check("time limit: a receiver that stalls ends the run", p.returncode == 1 and "was not written within 1 s" in err and time.monotonic() - began < 20, (p.returncode, err, time.monotonic() - began))
    clean("time limit: the stream")
    (T / "slow").mkdir()
    rc, _, err = standby("--out", str(T / "slow/copy"), "--output-timeout", "1", hook="out-slow", timeout=60)
    check("time limit: --out too, with no directory and nothing beside it", rc == 1 and "was not written within 1 s" in err and not list((T / "slow").iterdir()), (rc, err, list((T / "slow").iterdir())))
    clean("time limit: --out")
    (STATE / "bulk.json").unlink()

    kd = T / "killed"; kd.mkdir()
    (T / "held-out").unlink(missing_ok=True)
    p = start([sys.executable, __file__, "child", "hooked", "out-hang", "--out", str(kd / "copy")])
    wait_for((T / "held-out").exists, "the half-made tree")
    p.kill(); p.wait(); p.stdout.close(); p.stderr.close()
    left = [x.name for x in kd.iterdir()]
    check("leftovers: a killed --out leaves its half-made tree beside the target, a settings file in it, and its staging copy",
          len(left) == 1 and re.fullmatch(r"\.copy\.standby-copy-partial-[a-z0-9_]{8}", left[0]) is not None and any(x.is_file() for x in (kd / left[0] / "settings").rglob("*")) and len(staged()) == 1, (left, staged()))
    mark = ".standby-copy-partial-"
    stays = {"held by a process": own_dir(kd / f".a{mark}aaaaaaaa"), "with something else in it": own_dir(kd / f".b{mark}bbbbbbbb", inside=("state", "notes")),
             "that is not 0700": own_dir(kd / f".c{mark}cccccccc", mode=0o755), "with a longer ending": own_dir(kd / f".e{mark}eeeeeeeee"), "with no leading dot": own_dir(kd / f"f{mark}ffffffff"),
             "of another naming": own_dir(kd / ".copy.partial-gggggggg"), "empty and young": own_dir(kd / f".i{mark}iiiiiiii", inside=())}
    own_dir(T / "elsewhere")
    os.symlink(T / "elsewhere", kd / f".d{mark}dddddddd"); put(kd / f".h{mark}hhhhhhhh", "a file")
    stays.update({"that is a link": kd / f".d{mark}dddddddd", "that is a file": kd / f".h{mark}hhhhhhhh"})
    old_empty = own_dir(kd / f".j{mark}jjjjjjjj", inside=(), age=LONG_AGO)
    fd = os.open(stays["held by a process"], os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        rc, _, err = standby("--out", str(kd / "next"))
    finally:
        os.close(fd)
    check("leftovers: the next --out beside it removes the half-made tree, the staging copy and an old empty one",
          rc == 0 and not (kd / left[0]).exists() and not old_empty.exists() and not staged() and (kd / "next/manifest.json").is_file(), (rc, err, list(kd.iterdir()), staged()))
    for label, path in stays.items():
        check(f"leftovers: a directory entry {label} stays", os.path.lexists(path), list(kd.iterdir()))
    check("leftovers: what a link points to stays whole", (T / "elsewhere/state").is_dir())

    mine = lambda n: RUN / f"stackshot-standby-copy-{n}"      # noqa: E731
    removed = [own_dir(mine("old"), age=LONG_AGO), own_dir(mine("young")), own_dir(mine("old-empty"), inside=(), age=LONG_AGO)]
    kept_ = {"held": own_dir(mine("held"), age=LONG_AGO), "empty and young": own_dir(mine("young-empty"), inside=()), "not 0700": own_dir(mine("open"), mode=0o755, age=LONG_AGO),
             "with something else in it": own_dir(mine("foreign"), inside=("notes",), age=LONG_AGO), "another's name": own_dir(RUN / "someone-else", age=LONG_AGO)}
    fd = os.open(kept_["held"], os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        rc, _, err = standby()
        check("leftovers: staging copies nobody holds are removed, a young one with files too", rc == 0 and not any(x.exists() for x in removed), (rc, err, staged()))
        check("leftovers: a held, a young empty, an open one, one with other things and another's stay", all(x.exists() for x in kept_.values()), (staged(), [k for k, x in kept_.items() if not x.exists()]))
    finally:
        os.close(fd)
        for x in kept_.values():
            shutil.rmtree(x, ignore_errors=True)

    # ------------------------------------------------------------------ 11 extra directories
    x1, x2 = T / "extra-src", T / "extra-two"
    put(x1 / "col/key.json", "k1"); put(x1 / "col/index.lock", "an extra directory is copied whole"); put(x2 / "t.tmp", "t2")
    d = T / "x1"
    rc, _, err = standby("--out", str(d), "--extra", str(x1))
    m = manifest_of(d) if rc == 0 else {}
    check("extra: --extra copies the directory whole, and the manifest names its source", rc == 0 and tree_of(d / "extra/0") == tree_of(x1) and m["extra"] == [{"dir": "extra/0", "source": str(x1)}] and s.verify(str(d))[1] == [], (rc, err))
    with_config = {"STACKSHOT_CONFIG": config("extra.toml", [(r'(?m)^extra_dirs = \[\]', f'extra_dirs = ["{x2}"]')])}
    d = T / "x2"
    rc, _, err = standby("--out", str(d), "--extra", str(x1), "--extra", str(x2), env=with_config)
    m = manifest_of(d) if rc == 0 else {}
    check("extra: [standby_copy] extra_dirs and --extra add up, one copy of a directory named twice", rc == 0 and [e["source"] for e in m["extra"]] == [str(x2), str(x1)] and tree_of(d / "extra/0") == tree_of(x2), (rc, err, m.get("extra")))
    rc, out, err = standby()
    check("extra: without them there is no extra folder", rc == 0 and b"extra/0" not in out, err)
    d = T / "x3"
    rc, _, err = standby("--out", str(d), "--extra", str(x1), hook="extra-locks")
    check("extra: copied with every lock free", rc == 0 and json.loads((T / "extra-locks").read_text()) == [], (rc, err))
    d = T / "x4"
    rc, _, err = standby("--out", str(d), "--extra", str(x1), hook="extra-once")
    check("extra: one written during its copy is copied again, as it then stands", rc == 0 and tree_of(d / "extra/0") == tree_of(x1), (rc, err))
    rc, out, err = standby("--extra", str(x1), hook="extra-always")
    check("extra: one that never settles fails the run", rc == 1 and "did not settle" in err and not out, (rc, err))
    clean("extra: unsettled")
    rc, out, err = standby("--extra", str(T / "no-such"))
    check("extra: one that is not there fails the run", rc == 1 and "is not there" in err and not out, (rc, err))
    for label, p_ in (("a parent of the settings folder", T), ("a folder inside the state dir", STATE / "empty-dir"), ("the settings folder", SECRETS)):
        rc, out, err = standby("--extra", str(p_))
        check(f"extra: {label} is refused, so no left-out file comes in by that door", rc == 1 and "overlaps" in err and not out, (rc, err))
    clean("extra")


try:
    main()
except BaseException as e:      # noqa: BLE001  — said as a failed check, so the processes below are still ended
    import traceback
    traceback.print_exc()
    check("the scenario ran to its end", False, repr(e))
finally:
    (T / "writer-stop").write_text("1")
    for p in PROCS:             # only the processes this suite started, each by its own handle
        if p.poll() is None:
            p.kill()
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass

print(("ok" if not fails else "FAILED") + f": standby copy scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
