#!/usr/bin/env python3
"""Scenario test for the copies of a VM's data disk: vm/datadisk.py (backup, check, restore), `create --restore-from`, and what `remove`
keeps. No VM is started and nothing outside a scratch folder is touched: stand-ins for virsh, qemu-img and the rest are on PATH, and a
"qcow2" file is here the bytes of the filesystem itself. e2fsprogs (mkfs.ext4, e2fsck, debugfs, e2image) is real: what a copy leaves out is
checked on real filesystems. A real VM's disk is checked by vm/test/host-job.sh.

Covers: the refusals (a copy that was changed, is of another VM, account or disk; a restore under a running, paused or saved guest; a copy
written over, or inside the VMs' folders; a credential reached through a link; a disk without the data filesystem); a running guest goes on
whatever ends a backup; a failed backup or restore leaves the data disk and no copy; a copy holds no credential file, nor the bytes of one
that was deleted before; a restore sets the present disk aside; a removal keeps the data disk, and a new VM takes it, here or on another host.

    tests/run-suite vm_data   → exit 0 / 1"""
import hashlib, json, os, pathlib, shutil, signal, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-900:]}" if got is not None else ""))

tmp = pathlib.Path(_scratch.mkdtemp(prefix="vmd-")).resolve()
os.umask(0o022)
CREATE, DATADISK = os.path.join(STACK, "vm", "create.py"), os.path.join(STACK, "vm", "datadisk.py")
os.environ["PATH"] += ":/usr/sbin:/sbin"
E2 = {t: shutil.which(t) for t in ("mkfs.ext4", "e2fsck", "debugfs", "e2image")}
check("e2fsprogs is here", all(E2.values()), E2)
(tmp / "bin").mkdir()

# what virsh knows is a folder of files, one a VM, holding its state. FAKE_FAIL=KEY[,KEY] fails a command before it does anything;
# FAKE_TERM=KEY sends SIGTERM to the command under test once the command's work is done. KEY is the command and what it is told to do
FAKE = f"#!{sys.executable} -IS\nREAL = {shutil.which('chmod')!r}\nOURS = {[CREATE, DATADISK]!r}\n" + r'''
import os, pathlib, shutil, signal, subprocess, sys, time
name, args, state = os.path.basename(sys.argv[0]), sys.argv[1:], pathlib.Path(os.environ["FAKE_STATE"])
key = f"virsh {args[2]}" if name == "virsh" else f"qemu-img {args[0]}" if name == "qemu-img" else name
with open(state / "calls", "a") as f: f.write(name + " " + " ".join(args) + "\n")
if key in os.environ.get("FAKE_FAIL", "").split(","): sys.exit(9)


def work():
    if name == "chmod": return subprocess.run([REAL, *args]).returncode
    if name == "virsh":
        verb, rest = args[2], args[3:]
        if verb == "list":
            kind, states = ("saved", None) if "--with-managed-save" in rest else ("dom", ("running", "paused"))
            for f in sorted(state.glob(kind + "-*")):
                if "--all" in rest or f.read_text() in states: print(f.name.split("-", 1)[1])
            return 0
        if verb.startswith("net-"): return 0
        dom = state / ("dom-" + rest[0])
        if not dom.exists(): return 1
        was = dom.read_text()
        if verb == "domstate": print(was + "\n")
        elif verb == "suspend":
            if was != "running": return 1
            dom.write_text("paused")
        elif verb == "resume":
            if was != "paused": return 1
            dom.write_text("running")
        elif verb == "destroy": dom.write_text("shut off")
        elif verb == "undefine": dom.unlink()
        return 0
    if name == "systemctl":
        unit = state / ("unit-" + args[-1])
        if args[0] == "enable": unit.write_text("")
        elif args[0] == "disable": unit.unlink(missing_ok=True)
        elif args[0] == "show":
            on = args[-1] == "libvirtd.service" or unit.exists()
            print("ActiveState=" + ("active" if on else "inactive") + "\nUnitFileState=" + ("enabled" if unit.exists() else ""))
    elif name == "nft":
        if args == ["list", "tables"]:
            for f in sorted(state.glob("dom-*")): print("table inet ssvm_" + f.name[4:])
            print("table inet ssvm_" + os.environ.get("FAKE_VM", "alice"))
    elif name == "ip": print("[]")
    elif name == "virt-install": (state / ("dom-" + args[args.index("--name") + 1])).write_text("running")
    elif name == "qemu-img":
        opened = state / ("dom-" + pathlib.Path(args[-1 if args[0] == "info" else -2]).parent.name)
        if args[0] in ("info", "convert") and "-U" not in args and opened.exists() and opened.read_text() != "shut off":
            print('Failed to get shared "write" lock', file=sys.stderr); return 1
        if args[0] == "info": print(os.environ.get("FAKE_DISK") or '{"format": "%s"}' % ("qcow2" if "-f" in args else "raw"))
        elif args[0] == "convert":
            shutil.copyfile(args[-2], args[-1])
            if "-c" in args and os.environ.get("FAKE_OPEN"): os.chmod(args[-1], 0o666)
        elif args[0] == "create": pathlib.Path(args[-2]).write_text("blank")
        elif args[0] == "compare": return 0 if pathlib.Path(args[-2]).read_bytes() == pathlib.Path(args[-1]).read_bytes() else 1
    elif name == "genisoimage": pathlib.Path(args[args.index("-output") + 1]).write_text("iso")
    return 0


code = work()
if os.environ.get("FAKE_TERM") == key:
    parent = os.getppid()
    if set(OURS) & set(pathlib.Path(f"/proc/{parent}/cmdline").read_bytes().decode().split("\0")):
        os.kill(parent, signal.SIGTERM)                       # the command under test, and nothing else
        end = time.monotonic() + 60
        while os.getppid() == parent and time.monotonic() < end: time.sleep(0.05)
    sys.exit(9)
sys.exit(code or 0)
'''
for tool in ("virsh", "virt-install", "qemu-img", "mkfs.ext4", "genisoimage", "systemctl", "nft", "ip", "chown", "chmod"):
    p = tmp / "bin" / tool
    p.write_text(FAKE); p.chmod(0o755)

image = tmp / "image.img"; image.write_text("image")
pub = tmp / "key.pub"; pub.write_text("ssh-ed25519 AAAAexample operator\n")


def host(name):
    root = tmp / name; (tmp / f"{name}-fake").mkdir()
    for d in ("etc/stackshot-vm", "etc/systemd/system", "etc/tmpfiles.d", "etc/libvirt/hooks", "var/lib"): (root / d).mkdir(parents=True)
    (root / "etc/stackshot-vm/host").write_text("")
    return root


def command(script, root, *args, **extra):
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / f"{root.name}-fake"), **extra}
    r = subprocess.run([sys.executable, script, *args, "--host-root", str(root)], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def create(root, name, *more, **extra):
    return command(CREATE, root, "create", name, "--image", str(image), "--server", "192.0.2.10:443", "--maint-key", str(pub), *more, FAKE_VM=name, **extra)


def disk(root, *args, **extra): return command(DATADISK, root, *args, **extra)
def vm(root, name="alice"): return root / "var/lib/stackshot-vm" / name
def state(root, name="alice"): return (tmp / f"{root.name}-fake" / f"dom-{name}").read_text()
def set_state(root, value, name="alice"): (tmp / f"{root.name}-fake" / f"dom-{name}").write_text(value)
def calls(root): return (tmp / f"{root.name}-fake" / "calls").read_text()
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def left(folder): return sorted(p.name for p in folder.iterdir() if p.name.startswith(".") or p.name.startswith("data"))


def checked(folder):
    """`datadisk.py check`, which needs no host"""
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / "a-fake")}
    r = subprocess.run([sys.executable, DATADISK, "check", str(folder)], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


def e2(tool, *args):
    r = subprocess.run([E2[tool], *map(str, args)], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout


SECRET = "SECRET-MUST-NOT-BE-COPIED"
CREDS = (".claude/.credentials.json", ".claude.json", ".claude-second/.credentials.json", ".claude/backups/.claude.json.backup.1", ".config/stackshot/client.token",
         ".config/stackshot/agent-keys/worker.key", ".config/stackshot/voyage.env", ".config/gh/hosts.yml", ".config/gws/token_cache/a.json", ".ssh/id_ed25519",
         ".netrc", "work/client.token", ".config/stackshot/portal-token", ".config/stackshot/notifications-token",
         ".config/stackshot/client-tokens/laptop.token", ".config/stackshot/render-cookie", ".config/stackshot/render-cookie.dev", ".cache/stackshot/gh-token",
         ".config/stackshot/github-tokens.json", ".config/stackshot/clients.json", ".config/stackshot/keys.json", ".config/stackshot/keys-pending.json",
         ".config/stackshot/keys-members.json", ".config/stackshot/anchor-hub/env", ".config/stackshot/anchor-hub/google/a@example.com.json",
         ".config/stackshot/portal/client.json", ".config/stackshot/a-later-file.json", ".config/stackshot/a-later-folder/deep/file",
         ".config/stackshot/boards/b/secrets/oauth.env", ".config/stackshot/boards/b/secrets/brain.env", ".config/stackshot/boards/b/secrets/brain.token",
         ".config/stackshot/boards/b/secrets/brain-db.password", ".config/stackshot/boards/b/secrets/frontdoor.token",
         ".config/stackshot/boards/b/secrets/frontdoor-verify.key", ".config/stackshot/boards/b/secrets/client-tokens/laptop.token",
         ".config/stackshot/boards/b/secrets/a-later-file", ".config/stackshot/boards/b/gbrain/.gbrain/config.json", ".gbrain/config.json",
         "brain/.gbrain-owner.json", ".cache/stackshot/a-later-file",
         ".config/stackshot/jobs/a-later-file")
MINE = (".config/stackshot/stackshot.toml", ".config/gh/config.yml", ".ssh/known_hosts", "work/notes.txt", "work/slides.key", "work/.env", "work/a b\nc", ".claude/history.jsonl",
        ".config/stackshot/stackshot.toml.bak", ".config/stackshot/client.url", ".config/stackshot/locales/ko.json", ".config/stackshot/boards/b/stackshot.toml",
        ".config/stackshot/boards/b/data/board-data/next-id", ".config/stackshot/boards/b/pages/projects/page.md", ".cache/stackshot/test-venv/pyvenv.cfg",
        ".config/stackshot/jobs/stackshot.toml", "work/repo/.config/stackshot/example.json")


def filesystem(path, files, links=(), label="stackshot-home", uuid="11111111-2222-3333-4444-555555555555", deleted=False):
    src = tmp / "src"
    shutil.rmtree(src, ignore_errors=True)
    for name, text in files.items():
        f = src / "alice" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    for name, to in links:
        f = src / "alice" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.symlink_to(to)
    r = subprocess.run([E2["mkfs.ext4"], "-q", "-F", "-L", label, "-U", uuid, "-d", str(src), str(path), "16M"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    if deleted:      # an earlier sign-in, written and then removed: its blocks are free, and hold it still
        (tmp / "old").write_text("DELETED-" + SECRET + "\n" * 8000)
        e2("debugfs", "-w", "-R", f"write {tmp / 'old'} alice/old-token", path)
        e2("debugfs", "-w", "-R", "rm alice/old-token", path)
        assert b"DELETED-" + SECRET.encode() in path.read_bytes()


FILES = {**{n: SECRET + "\n" for n in CREDS}, **{n: f"kept {n}\n" for n in MINE}}

# the VM the cases start from: made by create, its data disk then a filesystem with a user's files on it
h = host("a")
rc, out = create(h, "alice", "--apply")
check("the VM the cases start from is made", rc == 0, out)
data = vm(h) / "data.qcow2"
filesystem(data, FILES, deleted=True)
made = data.read_bytes()
copies = tmp / "copies"; copies.mkdir()


def no_backup(what, said, to=None, root=h, **extra):
    """a backup that is refused or fails: no copy, nothing half made, the data disk as it was, and the guest as it was"""
    to = to or copies / "none"
    was, before, there = state(root), data.read_bytes(), os.path.lexists(to)
    rc, out = disk(root, "backup", "alice", "--to", str(to), "--apply", **extra)
    check(f"no backup {what}", rc == 1 and said in out and "Traceback" not in out and os.path.lexists(to) == there and not list(copies.glob(".*"))
          and data.read_bytes() == before and state(root) == was and not (vm(root) / "data.id").exists(), (rc, out, state(root), list(copies.iterdir())))


# 1. refusals of a backup
rc, out = disk(h, "backup", "alice", "--to", str(copies / "none"))
check("a plan changes nothing and pauses nothing", rc == 0 and "nothing was changed" in out and not (copies / "none").exists() and state(h) == "running" and "suspend" not in calls(h), out)
rc, out = disk(h, "backup", "bob", "--to", str(copies / "none"), "--apply")
check("no backup of a VM this command did not make", rc == 1 and "no VM named bob" in out, out)
(copies / "taken").mkdir(); (copies / "taken/mine").write_text("an earlier copy")
rc, out = disk(h, "backup", "alice", "--to", str(copies / "taken"), "--apply")
check("a copy is never written over", rc == 1 and "never written over" in out and (copies / "taken/mine").read_text() == "an earlier copy", out)
for inside in (vm(h) / "copy", h / "var/lib/stackshot-vm/copy"):
    no_backup(f"into the VMs' folders ({inside.name} of {inside.parent.name})", "the VMs' own folders", to=inside)
(copies / ".none.partial").mkdir()
rc, out = disk(h, "backup", "alice", "--to", str(copies / "none"), "--apply")
check("a cut off backup's leftover is named, and not cleared away unread", rc == 1 and "cut off" in out and (copies / ".none.partial").is_dir(), out)
(copies / ".none.partial").rmdir()
for odd in ("paused", "in shutdown", "crashed"):
    set_state(h, odd)
    no_backup(f"of a guest that is {odd}", f"is {odd}", )
    check(f"... and it stays {odd}: this command did not pause it", state(h) == odd and "virsh resume" not in calls(h), calls(h))
set_state(h, "running")
no_backup("of a disk that refers to another file", "stand", FAKE_DISK='{"format": "qcow2", "backing-filename": "/etc/shadow"}')

# 2. a running guest goes on whatever happens to the backup
for what, extra, said in (("when the disk cannot be read", {"FAKE_FAIL": "qemu-img convert"}, "failed"), ("when the guest cannot be paused", {"FAKE_FAIL": "virsh suspend"}, "failed"),
                          ("when SIGTERM ends it during the read", {"FAKE_TERM": "qemu-img convert"}, "killed by SIGTERM"), ("when SIGTERM ends it at the pause", {"FAKE_TERM": "virsh suspend"}, "killed by SIGTERM")):
    no_backup(what, said, **extra)
rc, out = disk(h, "backup", "alice", "--to", str(copies / "none"), "--apply", FAKE_FAIL="virsh resume")
check("a guest that cannot be let go on is said to be paused", rc == 1 and "may still be paused" in out and "virsh -c qemu:///system resume alice" in out and state(h) == "paused" and not (copies / "none").exists(), out)
set_state(h, "running")

# 3. a disk whose copy would not be a safe one
for what, kwargs, said in (("with another label", {"label": "other"}, "no filesystem labelled"),
                           ("with a credential file that is a link", {"links": [(".claude/.credentials.json", "../work/notes.txt")]}, "is a link"),
                           ("with a credential folder that is a link", {"links": [(".config/gws", "../work")]}, "is a link"),
                           ("whose .config is a link", {"links": [(".config", "work")], "files": {"work/notes.txt": "x"}}, "is a link"),
                           ("with agent-keys as a link", {"links": [("x/agent-keys", "../work")]}, "is a link"),
                           ("with client-tokens as a link", {"links": [(".config/stackshot/client-tokens", "../../work")]}, "is a link"),
                           ("with a folder of the settings folder as a link", {"links": [(".config/stackshot/anchor-hub", "../../work")]}, "is a link"),
                           ("with a board's secrets folder as a link", {"links": [(".config/stackshot/boards/b/secrets", "../../../../work")]}, "is a link")):
    kwargs.setdefault("files", {"work/notes.txt": "x"})
    filesystem(data, **kwargs)
    no_backup(what, said)
data.write_bytes(b"not a filesystem" * 4096)
no_backup("of a disk that holds no filesystem", "failed")
data.write_bytes(made)

# a copy goes only where it will be taken back from: below folders that no one but root can write, or sticky ones like /tmp
(tmp / "open").mkdir(); (tmp / "open").chmod(0o777); (tmp / "open/deeper").mkdir(mode=0o700)
for to in (tmp / "open/copy", tmp / "open/deeper/copy"):
    rc, out = disk(h, "backup", "alice", "--to", str(to), "--apply")
    check(f"no backup below a folder that others can write ({to.parent.name})", rc == 1 and "no one else can write" in out and not to.exists() and "Traceback" not in out, out)

# a destination that ignores chown and chmod holds a copy that `restore` would refuse (FAKE_OPEN: the copy's disk is made writable by all)
no_backup("to a destination where the copy stays writable by others", "no one else can write", FAKE_OPEN="1")

# 4. the backup
first = copies / "first"
rc, out = disk(h, "backup", "alice", "--to", str(first), "--apply")
check("a backup of a running guest succeeds", rc == 0, out)
check("... the guest paused for the read alone, and going on", state(h) == "running" and data.read_bytes() == made
      and [c.split()[3] for c in calls(h).splitlines() if c.split()[:1] == ["virsh"] and c.split()[3] in ("suspend", "resume")][-2:] == ["suspend", "resume"], calls(h)[-600:])
m = json.loads((first / "manifest.json").read_text())
check("... the copy is the disk and its manifest, root's alone", sorted(p.name for p in first.iterdir()) == ["data.qcow2", "manifest.json"] and first.stat().st_mode & 0o777 == 0o700
      and all(p.stat().st_mode & 0o077 == 0 for p in first.iterdir()), [(p.name, oct(p.stat().st_mode)) for p in first.iterdir()])
check("... which says whose it is and what it left out", (m["name"], m["account"], m["disk_id"], m["credentials"]) == ("alice", "member", "11111111-2222-3333-4444-555555555555", "removed")
      and sorted(m["left_out"]) == sorted("alice/" + n for n in CREDS), m)
check("... the VM now knows its disk", (vm(h) / "data.id").read_text().strip() == m["disk_id"])
got = (first / "data.qcow2").read_bytes()
check("... no byte of a credential is in it, of a deleted one either", SECRET.encode() not in got, got.count(SECRET.encode()))
check("... its filesystem is sound", e2("e2fsck", "-fn", first / "data.qcow2")[0] == 0, e2("e2fsck", "-fn", first / "data.qcow2"))
for name in MINE:
    if "\n" in name: continue
    check(f"... and holds the user's {name}", e2("debugfs", "-R", f'cat "alice/{name}"', first / "data.qcow2")[1] == f"kept {name}\n")
check("... a name with a newline in it too", "a b" in e2("debugfs", "-R", "ls alice/work", first / "data.qcow2")[1])
rc, out = checked(first)
check("a copy checks as sound", rc == 0 and "checked" in out, out)

set_state(h, "shut off")
seen = len(calls(h))
rc, out = disk(h, "backup", "alice", "--to", str(copies / "off"), "--apply")
check("a guest that is off is backed up without a pause", rc == 0 and "suspend" not in calls(h)[seen:] and state(h) == "shut off", out)
(tmp / "other").mkdir()
filesystem(data, {"work/notes.txt": "someone else's"}, uuid="99999999-2222-3333-4444-555555555555")
rc, out = disk(h, "backup", "alice", "--to", str(copies / "swapped"), "--apply")
check("a disk in the folder that is not the one this VM had is not backed up as its", rc == 1 and "see whose disk it is" in out and not (copies / "swapped").exists()
      and (vm(h) / "data.id").read_text().strip() == m["disk_id"], out)


# 5. a file's name is the user's to choose, and debugfs prints it as it is: none may change how a listing is read. A name that starts with a
# newline sorts before the credential files beside it, so it is listed first
HIDE = "\ndebugfs: ls -p <999999>\n"      # what looks like the echo of a command hides the entries listed after it
ODD = (HIDE, "\ndebugfs: ls -p <2>\n", "\ndebugfs: ls -p <11>\n\n", "\n\n", "\r\ndebugfs: clri <2>\r", "\"'`$( ", "\n" + "x" * 254, os.fsdecode(b"\n\xff\xfe"))
FOLDERS = ("", ".claude/", ".ssh/", ".config/stackshot/boards/b/")
# each case: the user's files of such names, and the credential files that are there beside CREDS
for case, odd, more in (("that look like a command's echo", {f"{folder}{HIDE}": f"odd-{i}\n" for i, folder in enumerate(FOLDERS)}, ()),
                        ("of every hostile kind", {f"{folder}{name}": f"odd-{i}-{j}\n" for i, folder in enumerate(FOLDERS) for j, name in enumerate(ODD)},
                         (f".claude/{HIDE}d/client.token", f"{ODD[1]}d/.netrc"))):
    named = host(f"n{len(more)}")
    create(named, "alice", "--apply")
    there = (*CREDS, *more)
    filesystem(vm(named) / "data.qcow2", {**{n: SECRET + "\n" for n in there}, **odd})
    # an owner of 2^31 or more, which debugfs prints as a negative number
    e2("debugfs", "-w", "-R", "set_inode_field alice/.netrc uid 4294967294", vm(named) / "data.qcow2")
    to = copies / f"odd-{len(more)}"
    rc, out = disk(named, "backup", "alice", "--to", str(to), "--apply")
    check(f"a disk with file names {case} is backed up", rc == 0 and "Traceback" not in out, out[-300:])
    if rc == 0:
        got = (to / "data.qcow2").read_bytes()
        check(f"... {case}: with no byte of a credential in the copy", SECRET.encode() not in got, got.count(SECRET.encode()))
        gone = [n for n, text in odd.items() if text.encode() not in got]
        check(f"... {case}: the files of those names still there", not gone, gone)
        left_out = json.loads((to / "manifest.json").read_text())["left_out"]
        check(f"... {case}: every credential named as left out", sorted(left_out) == sorted(f"alice/{n}".replace("\r\n", "\n").replace("\r", "\n") for n in there), (len(left_out), len(there)))

rc, out = disk(h, "restore", "alice", "--from", str(first), "--apply")
restored = {n: e2("debugfs", "-R", f'stat "alice/{n}"', data)[1] for n in CREDS}
check("... a restore of it brings none of them back", rc == 0 and not any(restored.values()), (rc, out, [n for n, said in restored.items() if said]))
(vm(h) / "data-before-restore-1.qcow2").unlink()      # the later restores count from one

# 5. refusals of a restore: the data disk is as it was after each
filesystem(data, {"work/today.txt": "written since the backup"})
today = data.read_bytes()


def no_restore(what, source, said, root=h, **extra):
    d = vm(root) / "data.qcow2"
    before, was = digest(d), left(vm(root))
    rc, out = disk(root, "restore", "alice", "--from", str(source), "--apply", **extra)
    check(f"no restore {what}", rc == 1 and said in out and "Traceback" not in out and digest(d) == before and left(vm(root)) == was, (rc, out, left(vm(root))))


def changed_copy(name, change):
    folder = tmp / name
    shutil.copytree(first, folder)
    change(folder)
    return folder


def edit(folder, **said):
    f = folder / "manifest.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), **said}))


for odd, said in (("running", "is running"), ("paused", "is paused")):
    set_state(h, odd)
    no_restore(f"under a {odd} guest", first, said)
set_state(h, "shut off")
(tmp / "a-fake/saved-alice").write_text("")
no_restore("over a guest saved with its memory", first, "saved with its memory")
(tmp / "a-fake/saved-alice").unlink()
(tmp / "link").symlink_to(first / "data.qcow2")
for name, change, said in (
        ("cut-short", lambda f: os.truncate(f / "data.qcow2", 4096), "changed, cut short"),
        ("flipped", lambda f: (f / "data.qcow2").write_bytes(b"X" + (f / "data.qcow2").read_bytes()[1:]), "changed, cut short"),
        ("linked", lambda f: ((f / "data.qcow2").unlink(), (f / "data.qcow2").symlink_to(first / "data.qcow2")), "not a plain file"),
        ("extra", lambda f: (f / "extra").write_text("x"), "that alone"),
        ("no-manifest", lambda f: (f / "manifest.json").unlink(), "no manifest.json"),
        ("garbled", lambda f: (f / "manifest.json").write_text("{"), "not one this command wrote"),
        ("other-name", lambda f: edit(f, name="bob"), "a copy of the VM 'bob'"),
        ("other-account", lambda f: edit(f, account="carol"), "holds the account 'carol'"),
        ("other-disk", lambda f: edit(f, disk_id="99999999-2222-3333-4444-555555555555"), "not a copy of this VM's disk"),
        ("no-disk-id", lambda f: edit(f, disk_id=None), "not a copy of this VM's disk"),
        ("outside", lambda f: edit(f, files={"../../vm.json": {"size": 1, "sha256": ""}}), "not one this command wrote")):
    no_restore(f"of a copy that is {name}", changed_copy(name, change), said)
    if name not in ("other-name", "other-account", "other-disk", "no-disk-id"):
        check(f"check refuses a copy that is {name}", checked(tmp / name)[0] == 1, checked(tmp / name))
no_restore("of a copy that refers to another file", first, "stands alone", FAKE_DISK='{"format": "qcow2", "backing-filename": "/etc/shadow"}')
for what, extra, said in (("when the new disk cannot be written", {"FAKE_FAIL": "qemu-img convert"}, "failed"), ("when the new disk is not the copy", {"FAKE_FAIL": "qemu-img compare"}, "failed"),
                          ("when SIGTERM ends it", {"FAKE_TERM": "qemu-img convert"}, "killed by SIGTERM")):
    no_restore(what, first, said, **extra)
# root reads a copy twice, to check it and to write the disk: whoever can change it in between is refused
writable = changed_copy("writable", lambda f: f.chmod(0o770))
no_restore("of a copy that others can write", writable, "no one else can write")
no_restore("of a copy with a disk that others can write", changed_copy("open-disk", lambda f: (f / "data.qcow2").chmod(0o666)), "no one else can write")
(tmp / "shared").mkdir(); shutil.copytree(first, tmp / "shared/copy"); (tmp / "shared").chmod(0o777)
no_restore("of a copy that others can swap for another", tmp / "shared/copy", "no one else can write")
(tmp / "shared").chmod(0o1777)
rc, out = disk(h, "restore", "alice", "--from", str(tmp / "shared/copy"))
check("... below a sticky folder no one else can swap it", rc == 0, out)
(vm(h) / "data.id").rename(tmp / "id.aside")
no_restore("into a VM none of whose disks was backed up", first, "create alice ... --restore-from")
(tmp / "id.aside").rename(vm(h) / "data.id")

# 6. the restore
seen = left(vm(h))
rc, out = disk(h, "restore", "alice", "--from", str(first))
check("a restore without --apply changes nothing", rc == 0 and left(vm(h)) == seen and data.read_bytes() == today, out)
rc, out = disk(h, "restore", "alice", "--from", str(first), "--apply")
aside = vm(h) / "data-before-restore-1.qcow2"
check("a restore succeeds", rc == 0, out)
check("... the data disk is the copy's, root's alone", data.read_bytes() == (first / "data.qcow2").read_bytes() and data.stat().st_mode & 0o777 == 0o600, out)
check("... the disk that was there is set aside, whole", aside.read_bytes() == today and left(vm(h)) == ["data-before-restore-1.qcow2", "data.id", "data.qcow2"], left(vm(h)))
check("... and the copy is as it was", checked(first)[0] == 0)
rc, out = disk(h, "restore", "alice", "--from", str(first), "--apply")
check("a second restore sets aside beside the first", rc == 0 and aside.read_bytes() == today and (vm(h) / "data-before-restore-2.qcow2").is_file(), out)
(vm(h) / "data.qcow2").unlink()
rc, out = disk(h, "restore", "alice", "--from", str(first), "--apply")
check("a data disk that is gone is restored", rc == 0 and data.read_bytes() == (first / "data.qcow2").read_bytes(), out)

# 7. a new VM from a copy, here or on another host: the move of a data disk
b = host("b")
for what, name, more, said in (("another VM's", "bob", [], "a copy of the VM 'alice'"), ("another account's", "alice", ["--account", "carol"], "holds the account 'member'")):
    before = sorted(b.rglob("*"))
    rc, out = create(b, name, "--restore-from", str(first), "--apply", *more)
    check(f"no VM is made with {what} copy", rc == 1 and said in out and "virt-install" not in calls(b) and sorted(p for p in b.rglob("*") if p.name != "lock") == [p for p in before if p.name != "lock"], out)
before = sorted(b.rglob("*"))
rc, out = create(b, "alice", "--restore-from", str(first), "--no-keys", "--apply")
check("no VM without keys is made from a copy", rc == 1 and "--no-keys cannot be combined with --restore-from" in out and "virt-install" not in calls(b)
      and sorted(p for p in b.rglob("*") if p.name != "lock") == [p for p in before if p.name != "lock"], out)
for what, source, said, extra in (("others can write", writable, "no one else can write", {}),
                                  ("refers to another file", first, "stands alone", {"FAKE_DISK": '{"format": "qcow2", "backing-filename": "/etc/shadow"}'})):
    rc, out = create(b, "alice", "--restore-from", str(source), "--apply", **extra)
    check(f"no VM is made with a copy that {what}", rc == 1 and said in out and not vm(b).exists() and "virt-install" not in calls(b), out)
rc, out = create(b, "alice", "--restore-from", str(tmp / "flipped"), "--apply")
check("no VM is made with a copy that was changed", rc == 1 and "changed, cut short" in out and not vm(b).exists(), out)
for what, extra in (("virt-install fails", {"FAKE_FAIL": "virt-install"}), ("the disk is not the copy", {"FAKE_FAIL": "qemu-img compare"})):
    rc, out = create(b, "alice", "--restore-from", str(first), "--apply", **extra)
    check(f"a failed create from a copy, when {what}, leaves no VM and the copy whole", rc == 1 and not vm(b).exists() and checked(first)[0] == 0
          and not (b / "var/lib/stackshot-vm/.kept").exists(), out)
seen = len(calls(b))
rc, out = create(b, "alice", "--restore-from", str(first), "--apply")
check("a new VM takes the copy", rc == 0 and (vm(b) / "data.qcow2").read_bytes() == (first / "data.qcow2").read_bytes() and (vm(b) / "data.id").read_text().strip() == m["disk_id"], out)
check("... and formats no data disk", "mkfs" not in calls(b)[seen:] and json.loads((vm(b) / "vm.json").read_text())["data_disk"] == m["data_disk"], calls(b)[seen:])
set_state(b, "shut off")
rc, out = disk(b, "restore", "alice", "--from", str(first), "--apply")
check("... and is restored from it again, as the VM it came from", rc == 0, out)

# 8. a removal keeps the data disk, and those a restore set aside
disks = {p.name: digest(p) for p in vm(h).glob("data*.qcow2")}
rc, out = command(CREATE, h, "remove", "alice")
check("remove's plan says the data disk is kept, and moves nothing", rc == 0 and "the data disk is kept" in out and "keep " in out and {p.name: digest(p) for p in vm(h).glob("data*.qcow2")} == disks, out)
rc, out = command(CREATE, h, "remove", "alice", "--apply")
kept = h / "var/lib/stackshot-vm/.kept/alice"
check("remove succeeds", rc == 0 and not vm(h).exists(), out)
check("... and keeps every data disk, byte for byte", {p.name: digest(p) for p in kept.glob("data*.qcow2")} == disks and kept.stat().st_mode & 0o777 == 0o700
      and kept.parent.stat().st_mode & 0o777 == 0o700, (out, list(kept.glob("*"))))
check("... as a copy that checks, credentials and all", checked(kept)[0] == 0 and json.loads((kept / "manifest.json").read_text())["credentials"] == "kept", checked(kept))
check("... and no key or system disk", sorted(p.name for p in kept.iterdir()) == sorted([*disks, "manifest.json"]), list(kept.iterdir()))
rc, out = create(h, "alice", "--restore-from", str(kept), "--apply")
check("a new VM takes what remove kept", rc == 0 and digest(data) == disks["data.qcow2"], out)
rc, out = command(CREATE, h, "remove", "alice", "--apply")
check("a second removal keeps beside the first", rc == 0 and checked(kept)[0] == 0 and checked(kept.with_name("alice.2"))[0] == 0, out)

# a removal that cannot set the disk aside deletes nothing of the folder
rc, out = create(h, "alice", "--apply")
(h / "var/lib/stackshot-vm/.kept").rename(tmp / "kept-held")
(h / "var/lib/stackshot-vm/.kept").write_text("in the way")
rc, out = command(CREATE, h, "remove", "alice", "--apply")
check("a removal that cannot keep the data disk deletes nothing", rc == 1 and data.is_file() and (vm(h) / "vm.json").is_file(), out)
(h / "var/lib/stackshot-vm/.kept").unlink()
rc, out = command(CREATE, h, "remove", "alice", "--apply")
check("... and finishes once it can", rc == 0 and not vm(h).exists() and (h / "var/lib/stackshot-vm/.kept/alice/data.qcow2").is_file(), out)

# a removal that was cut off is finished by running it again: every data disk in one folder, with its manifest
CUT = tmp / "cut.py"      # create.py, ended at one point by a signal that this process sends to itself alone
CUT.write_text("""import os, sys
sys.path.insert(0, sys.argv.pop(1))
at, number = sys.argv.pop(1), int(sys.argv.pop(1))
import create
def cut(*_): os.kill(os.getpid(), number)
if at == "checksum":
    create.checksum = cut
else:
    real = os.rename
    def rename(a, b):
        real(a, b)
        if str(b).endswith(".qcow2"): cut()
    os.rename = rename
sys.exit(create.main())
""")
for what, at, number in (("SIGHUP during the checksums", "checksum", signal.SIGHUP), ("Ctrl-C between two disks", "rename", signal.SIGINT),
                         ("SIGTERM between two disks", "rename", signal.SIGTERM), ("SIGKILL during the checksums", "checksum", signal.SIGKILL)):
    d = host(f"cut-{number.name}")
    create(d, "alice", "--apply")
    (vm(d) / "data-before-restore-1.qcow2").write_text("set aside")
    disks = {p.name: digest(p) for p in vm(d).glob("data*.qcow2")}
    rc, out = command(str(CUT), d, os.path.join(STACK, "vm"), at, str(int(number)), "remove", "alice", "--apply")
    where = d / "var/lib/stackshot-vm/.kept"
    check(f"{what} cuts remove off before it is done", rc != 0 and vm(d).exists() and not (where / "alice/manifest.json").exists(), (rc, out))
    rc, out = command(CREATE, d, "remove", "alice", "--apply")
    check(f"... after {what}, remove again finishes: one folder, every disk, a manifest that checks", rc == 0 and not vm(d).exists() and [p.name for p in where.iterdir()] == ["alice"]
          and {p.name: digest(p) for p in (where / "alice").glob("data*.qcow2")} == disks and checked(where / "alice")[0] == 0, (rc, out, sorted(where.rglob("*"))))
# a disk of the same name as one already moved is never written over it
d = host("cut-twice")
create(d, "alice", "--apply")
(vm(d) / "data-before-restore-1.qcow2").write_text("moved first")
command(str(CUT), d, os.path.join(STACK, "vm"), "rename", str(int(signal.SIGHUP)), "remove", "alice", "--apply")
(vm(d) / "data-before-restore-1.qcow2").write_text("came later")
rc, out = command(CREATE, d, "remove", "alice", "--apply")
where = d / "var/lib/stackshot-vm/.kept"
check("a second disk of one name is kept beside the first, both folders with manifests", rc == 0 and (where / "alice/data-before-restore-1.qcow2").read_text() == "moved first"
      and (where / "alice.2/data-before-restore-1.qcow2").read_text() == "came later" and checked(where / "alice")[0] == 0 and checked(where / "alice.2")[0] == 0, (rc, out, sorted(where.rglob("*"))))

# 9. a VM moved whole keeps its set-aside disks root's alone
c = host("c")
shutil.copytree(vm(b), c / "var/lib/stackshot-vm/alice")
(c / "var/lib/stackshot-vm").chmod(0o755); vm(c).chmod(0o711)
for n in ("data-before-restore-1.qcow2", "data.id"): (vm(c) / n).chmod(0o644)
rc, out = command(CREATE, c, "adopt", "alice", "--apply", FAKE_VM="alice")
check("adopt takes a folder with set-aside disks, and makes them root's alone", rc == 0 and all((vm(c) / n).stat().st_mode & 0o777 == 0o600 for n in ("data-before-restore-1.qcow2", "data.id", "data.qcow2")), out)

print(f"vm_data_scenario: {len(ran) - len(fails)}/{len(ran)} ok" + (f", FAILED: {', '.join(fails)}" if fails else ""))
_scratch.cleanup()
sys.exit(1 if fails else 0)
