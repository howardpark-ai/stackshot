#!/usr/bin/env python3
"""Scenario test for vm/create.py, the command that makes, rebuilds and removes a user's virtual machine. No VM is started and nothing
outside a scratch folder is touched: the command runs against a scratch host root, with stand-ins for virsh, virt-install, qemu-img,
genisoimage, systemctl, nft and ip on PATH. Booting the machine and what its guest can reach are checked by vm/test/host-job.sh.

Covers: the printed plan against tests/vm_plan.golden (UPDATE_GOLDEN=1 rewrites it) and that printing changes nothing; the refusals
(a host not marked, a name in use, a rebuild without the data disk, a VM this command did not make); create then remove leaves the host
root as it was; a create that fails half way leaves nothing; only create formats the data disk, on the host, and the guest is told to format nothing; a rebuild replaces the system disk only; a folder copied to another host is adopted there; the seed files, which
`cloud-init schema` reads too where cloud-init is installed; the disks' and keys' file modes; a rebuild shuts the guest down or refuses; one changing
command at a time; a record that names another folder, and unreadable host networks, are refused; every command that is started fails, hangs or is
missing, one at a time and from each point of a run on (section 8); no guest is started without the rules' unit active and their table loaded; a command that gets
SIGTERM or SIGHUP, at each command it starts, undoes what a failed one would; the test-VM scripts refuse on a question that got no answer;
a VM's sign-ins are a member's own, reach the guest and no printed line, and it is neither removed nor rebuilt while the server takes the old ones (section 9).

    tests/run-suite vm   → exit 0 / 1"""
import concurrent.futures, fcntl, hashlib, http.server, ipaddress, itertools, json, os, pathlib, re, secrets, shutil, signal, subprocess, sys, tarfile, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-900:]}" if got is not None else ""))

tmp = pathlib.Path(_scratch.mkdtemp(prefix="vm-")).resolve()
os.umask(0o022)      # a root shell's usual mask: what the command makes private it has to make so itself
CREATE = os.path.join(STACK, "vm", "create.py")
(tmp / "bin").mkdir()

# one stand-in for every command vm/create.py starts: what virsh and systemctl know is a folder of marker files, and each call is logged.
# FAKE_FAULT=MODE:WHERE breaks some of them. WHERE is a command ("virsh"), one with its subcommand ("virsh undefine --nvram"), "=N" (the Nth call
# alone) or "@N" (the Nth and every later one). MODE is fail, hang, or either with "late-" before it: the command does its work first.
# MODE term or hup: it does its work, sends that signal to vm/create.py and waits to be ended by it. FAKE_AGAIN=WHERE sends SIGHUP and goes
# on; FAKE_PAUSE=WHERE waits for the test before it does anything
REAL = {t: shutil.which(t) for t in ("openssl", "chmod")}      # these do their real work
FAKE = f"#!{sys.executable} -IS\nREAL = {REAL!r}\nCREATE = {CREATE!r}\n" + r'''
import fcntl, os, pathlib, signal, sys, time
name, args, state = os.path.basename(sys.argv[0]), sys.argv[1:], pathlib.Path(os.environ["FAKE_STATE"])
with open(state / "calls", "a") as f: f.write(name + " " + " ".join(args) + "\n")
sub = args[2:3] + [a for a in args[3:] if a[:2] == "--"] if name == "virsh" else args[:1] if name in ("systemctl", "qemu-img") else []
key, nth = " ".join([name, *sub]), (state / "calls").read_text().count("\n")
with open(state / "keys", "a") as f: f.write(key + "\n")
lock = pathlib.Path(os.environ["FAKE_ROOT"]) / "etc/stackshot-vm/lock"
if os.environ.get("FAKE_PROBE_LOCK"):     # could another command take the host's lock now?
    with open(lock, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with open(state / "unlocked", "a") as said: said.write(key + "\n")
        except BlockingIOError: pass
mode, _, where = os.environ.get("FAKE_FAULT", "").partition(":")
hit = where in (name, key, f"={nth}") or where[:1] == "@" and nth >= int(where[1:]) or os.environ.get("FAKE_FAILS") == name


def fault():
    end, parent = time.monotonic() + 60, os.getppid()
    while mode.endswith("hang") and os.getppid() == parent and time.monotonic() < end: time.sleep(0.05)     # never outlives its caller
    sys.exit(9)


def listed(kind, active):
    for f in sorted(state.glob(kind + "-*")):
        if "--all" in args or f.read_text() == active: print(f.name.split("-", 1)[1])
    print()


def virsh(verb, *rest):
    if verb == "list": return listed("saved" if "--with-managed-save" in args else "dom", "running")
    if verb == "net-list": return listed("net", "active")
    if verb == "net-define": return (state / ("net-" + pathlib.Path(rest[0]).read_text().split("<name>")[1].split("<")[0])).write_text("inactive") * 0
    f = state / (("net-" if verb.startswith("net-") else "dom-") + rest[0])
    if not f.exists(): return 1
    was, on, saved = f.read_text(), "active" if verb.startswith("net-") else "running", state / ("saved-" + rest[0])
    if verb in ("start", "net-start"):
        f.write_text(on)
        if verb == "start": saved.unlink(missing_ok=True)
    elif verb in ("destroy", "net-destroy"):
        if was != on: return 1
        f.write_text("shut off" if on == "running" else "inactive")
    elif verb == "shutdown" and not os.environ.get("FAKE_DEAF"):
        f.write_text("shut off")
        if os.environ.get("FAKE_SAVED"): saved.write_text("")
        if os.environ.get("FAKE_UNIT_STOPS"):
            for unit in state.glob("unit-*"): unit.write_text("stopped")
        if os.environ.get("FAKE_FLUSHED"):
            for table in state.glob("table-*"): table.unlink()
    elif verb in ("undefine", "net-undefine") and was != on:      # what is running stays, as libvirt keeps it
        if verb == "undefine" and saved.exists():
            if "--managed-save" not in rest: return 1
            saved.unlink()
        f.unlink()


def systemctl(verb, *rest):
    units, unit = pathlib.Path(os.environ["FAKE_ROOT"]) / "etc/systemd/system", rest[-1] if rest else ""
    on = state / ("unit-" + unit)
    if verb == "daemon-reload": (state / "required").write_text(" ".join(sorted({f.stem for f in units.glob("*.service.d/*.conf")})))
    elif verb == "show":      # a unit marked "stopped" is enabled and not active, as `systemctl stop nftables.service` leaves it
        active = unit == "libvirtd.service" or on.exists() and on.read_text() != "stopped"      # libvirt runs: virsh has just asked it something
        print("ActiveState=" + ("active" if active else "inactive") + "\nUnitFileState=" + ("enabled" if on.exists() else ""))
    elif verb == "enable":
        if not (units / unit).is_file(): return 1
        on.write_text("stopped" if os.environ.get("FAKE_NOT_ACTIVE") else "on")
        if not os.environ.get("FAKE_NO_RULES"): table_of(unit).write_text("")
    elif verb == "disable":
        if not (units / unit).is_file(): return 1
        # libvirt stops with a unit it requires, by what systemd read last
        if unit.removesuffix(".service") in (state / "required").read_text().split(): (state / "libvirt-stopped").write_text("")
        on.unlink(missing_ok=True)
        table_of(unit).unlink(missing_ok=True)


def table_of(unit):
    return state / ("table-ssvm_" + unit.removeprefix("stackshot-vm-").removesuffix("-firewall.service").replace("-", "_"))


def nft(*args):
    if args == ("list", "tables"):
        for f in sorted(state.glob("table-*")): print("table inet " + f.name.split("-", 1)[1])


def work():
    if name in REAL:
        import subprocess
        return subprocess.run([REAL[name], *args]).returncode
    if name == "virsh": return virsh(*args[2:])
    if name == "systemctl": return systemctl(*args)
    if name == "nft": return nft(*args)
    if name == "ip": print(os.environ.get("FAKE_ROUTES", "[]"))
    elif name == "mkfs.ext4": (state / "rawmode").write_text(oct(os.stat(args[-1]).st_mode & 0o777))
    elif name == "virt-install": (state / ("dom-" + args[args.index("--name") + 1])).write_text("running")
    elif name == "qemu-img" and args[0] == "info":
        kind = "qcow2" if "-f" in args else "raw"
        print(os.environ.get("FAKE_DISK_" + pathlib.Path(args[-1]).name.split(".")[0].upper()) or '{"format": "%s"}' % kind)
    elif name == "qemu-img" and args[0] != "resize": pathlib.Path(args[-1] if args[0] == "convert" else args[-2]).write_text("disk")
    elif name == "genisoimage": pathlib.Path(args[args.index("-output") + 1]).write_text("iso")


SIGNALS = {"term": signal.SIGTERM, "hup": signal.SIGHUP}


def send(sig):
    """to the command under test, and to nothing else"""
    parent = os.getppid()
    if CREATE.encode() in pathlib.Path(f"/proc/{parent}/cmdline").read_bytes().split(b"\0"): os.kill(parent, sig)


if os.environ.get("FAKE_PAUSE") == key:
    (state / "paused").write_text("")
    end = time.monotonic() + 60
    while not (state / "go").exists() and time.monotonic() < end: time.sleep(0.05)
if hit and mode in ("fail", "hang"): fault()
code = work()
if os.environ.get("FAKE_AGAIN") == key:
    send(signal.SIGHUP)
    time.sleep(0.2)
if hit and mode in SIGNALS:
    parent, end = os.getppid(), time.monotonic() + 60
    send(SIGNALS[mode])
    while os.getppid() == parent and time.monotonic() < end: time.sleep(0.05)     # the command ends this one, or has ended itself
    sys.exit(9)
if hit: fault()
sys.exit(code or 0)
'''
TOOLS = ("virsh", "virt-install", "qemu-img", "mkfs.ext4", "genisoimage", "systemctl", "nft", "ip", "chown", *REAL)      # chown needs root: it is only logged
for tool in TOOLS:
    p = tmp / "bin" / tool
    p.write_text(FAKE); p.chmod(0o755)

image = tmp / "image.img"; image.write_text("image")
pub = tmp / "key.pub"; pub.write_text("ssh-ed25519 AAAAexample operator\n")


def host(name, mark=True):
    root = tmp / name; (tmp / f"{name}-fake").mkdir()
    # what every Linux host with libvirt has, and the mark's folder
    for d in ("etc/stackshot-vm", "etc/systemd/system", "etc/tmpfiles.d", "etc/libvirt/hooks", "var/lib"): (root / d).mkdir(parents=True)
    if mark: (root / "etc/stackshot-vm/host").write_text("")
    return root


def run(root, *args, limit=120, **extra):
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / f"{root.name}-fake"), "FAKE_ROOT": str(root), **extra}
    try:
        r = subprocess.run([sys.executable, CREATE, *args, "--host-root", str(root)], env=env, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return "hung", f"still running after {limit} s"
    return r.returncode, r.stdout + r.stderr


def in_kept(root, p):
    """what `remove` leaves on purpose: the data disks it set aside (vm_data_scenario.py reads them), and the folders that hold them.
    A state folder the command did not make is never one of those: it was there before"""
    state = root / "var/lib/stackshot-vm"
    aside = state / ".kept"
    if aside == p or aside in p.parents:
        return True
    return p == state and aside.is_dir() and list(state.iterdir()) == [aside] and "user.stackshot-vm.made" in os.listxattr(state)


def tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p != root / "etc/stackshot-vm/lock" and not in_kept(root, p))     # the command's lock file stays


def known(root):
    """what libvirt and systemd hold: the VMs, the networks and the units that are on"""
    return {f.name: f.read_text() for f in (tmp / f"{root.name}-fake").iterdir() if f.name.split("-")[0] in ("dom", "saved", "net", "unit", "table")}


def mode(path):
    return path.stat().st_mode & 0o777


def calls(root):
    f = tmp / f"{root.name}-fake" / "calls"
    return f.read_text() if f.is_file() else ""


def formats(root):
    """the host's mkfs calls so far: the one thing in this command that formats"""
    return [c for c in calls(root).splitlines() if c.split()[0].startswith("mk")]


def create(name, *more):
    return ["create", name, "--image", str(image), "--server", "192.0.2.10:443", "--server-name", "board.example",
            "--maint-key", str(pub), *more]


# the commands that only ask; every other one changes the host
QUESTIONS = ("virsh list", "virsh net-list", "systemctl show", "ip", "nft")

# 1. the plan
h = host("plan")
before = tree(h)
rc, out = run(h, *create("alice"))
check("plan mode exits 0", rc == 0, out)
check("plan mode changes nothing on the host", tree(h) == before, tree(h))
check("plan mode runs no changing command", not known(h) and not [k for k in (tmp / "plan-fake/keys").read_text().splitlines() if not k.startswith(QUESTIONS)], calls(h))
got = out.replace(str(h), "<root>").replace(str(tmp), "<tmp>")
# the blocked set comes from the standard library, which differs between Python versions: the golden copy holds a placeholder, and
# what the set must cover is checked here
blocked = [ipaddress.ip_network(n) for n in re.search(r"elements = \{ (.*) \}", got)[1].split(", ")]
check("private, shared, loopback and link-local addresses are all blocked",
      all(any(ipaddress.ip_address(a) in n for n in blocked) for a in ("10.1.2.3", "100.64.1.1", "127.0.0.1", "169.254.1.1", "172.20.1.1", "192.168.77.10")), blocked)
check("a public address is not blocked", not any(ipaddress.ip_address("1.1.1.1") in n for n in blocked), blocked)
got = re.sub(r"elements = \{ .* \}", "elements = { <blocked ranges> }", got)
golden = pathlib.Path(SCR) / "vm_plan.golden"
if os.environ.get("UPDATE_GOLDEN"): golden.write_text(got)
want = golden.read_text() if golden.is_file() else ""
check("the plan is the golden copy (UPDATE_GOLDEN=1 rewrites it)", got == want,
      next((f"line {i + 1}: {a!r} != {b!r}" for i, (a, b) in enumerate(zip(got.splitlines(), want.splitlines(), strict=False)) if a != b), "lengths differ"))

# 1b. `firewall`: a new server address and peers, and the way back
fw = host("fw")
VM_NET = "10.231"      # create.py's VM_RANGE
for name in ("alice", "bob", "carol"):
    rc, out = run(fw, *create(name), "--apply")
    check(f"firewall: {name} is made", rc == 0, out)
rules_of = lambda name: (fw / f"var/lib/stackshot-vm/{name}/firewall.nft").read_text()
record_at = lambda name: json.loads((fw / f"var/lib/stackshot-vm/{name}/vm.json").read_text())
before = rules_of("alice"), record_at("alice")
old = f"{before[1]['server']}:{before[1]['port']}"
rc, out = run(fw, "firewall", "alice", "--server", "203.0.113.9:8743", "--calls", "bob")
check("firewall without --apply changes nothing", rc == 0 and (rules_of("alice"), record_at("alice")) == before, out)
rc, out = run(fw, "firewall", "alice", "--server", "203.0.113.9:8743", "--calls", "bob", "--apply")
rc2, out2 = run(fw, "firewall", "bob", "--called-by", "alice", "--apply")
a, b = rules_of("alice"), rules_of("bob")
# a guest's address follows its index in the VM's record
guest_of = lambda name: f"{VM_NET}.{record_at(name)['index']}.2"
call = f"ip daddr {{ {guest_of('bob')} }} tcp dport 22 accept"
let_in = f"ip saddr {{ {guest_of('alice')} }} ip daddr {guest_of('bob')} tcp dport 22 accept"
check("the caller may call the other guest's ssh, ahead of the block on private addresses",
      rc == 0 and 0 < a.find(call) < a.find("ip daddr @blocked4 drop"), (out, a))
check("the called guest lets that one guest in", rc2 == 0 and let_in in b, (out2, b))
check("port 22 is all a peer rule opens, and a VM nobody names has no rule",
      a.count("dport 22 ") == 1 and b.count("dport 22 ") == 1 and "dport 22" not in rules_of("carol") and guest_of("carol") not in a + b, (a, b))
check("the server address is replaced everywhere", "203.0.113.9 tcp dport 8743" in a and "ip saddr 203.0.113.9 " in a and before[1]["server"] not in a, a)
rc, out = run(fw, "remove", "bob", "--apply")
check("a VM another one names as a peer is not removed", rc == 1 and "as a peer" in out, out)
rc, out = run(fw, "firewall", "alice", "--calls", "alice", "--apply")
check("a VM is not its own peer", rc == 1 and "own peer" in out, out)
rc, out = run(fw, "firewall", "alice", "--server", old, "--no-peers", "--apply")
check("the way back gives the rules and the record it had", rc == 0 and (rules_of("alice"), record_at("alice")) == before, out)

# 2. refusals
rc, out = run(host("unmarked", mark=False), *create("alice"), "--apply")
check("a host not marked as a VM host is refused", rc == 1 and "not marked as a VM host" in out, out)
h = host("used"); (h / "var/lib/stackshot-vm/alice").mkdir(parents=True)
rc, out = run(h, *create("alice"))
check("a name with a folder here is in use", rc == 1 and "in use" in out, out)
h = host("domain"); (tmp / "domain-fake" / "dom-alice").write_text("running")
rc, out = run(h, *create("alice"))
check("a name libvirt already has is in use", rc == 1 and "in use" in out, out)
for verb in (["remove", "alice"], ["rebuild", "alice", "--image", str(image)]):
    rc, out = run(h, *verb, "--apply")
    check(f"{verb[0]} of a domain this command did not make is refused", rc == 1 and "no VM named alice was made" in out, out)
check("... and leaves it running", (tmp / "domain-fake" / "dom-alice").read_text() == "running")
for bad, extra in (("Bad Name", []), ("alice", ["--index", "0"])):
    rc, out = run(host(f"bad{len(ran)}"), *create(bad, *extra))
    check(f"refused: {bad} {extra}", rc == 1 and "refused" in out, out)
rc, out = run(host("overlap"), *create("alice"), FAKE_ROUTES='[{"dst": "10.231.0.0/16", "dev": "eth0"}]')
check("a host already on the guest's subnet is refused", rc == 1 and "overlaps" in out, out)

# 3. create, rebuild, remove
h = host("life")
before = tree(h)
rc, out = run(h, *create("alice"), "--apply", FAKE_ROUTES='[{"dst": "11.77.0.0/24", "dev": "eth0"}]')
check("create --apply succeeds", rc == 0, out)
vm = h / "var/lib/stackshot-vm/alice"
check("two disks, a seed, a certificate and a relay key", all((vm / f).is_file() for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.crt", "relay.key")), tree(h))
check("the secrets are the host user's alone", all((vm / f).stat().st_mode & 0o077 == 0 for f in ("tls.key", "relay.key", "user-data", "seed.iso", "vm.json")))
check("the printed plan holds no key", (vm / "relay.key").read_text().strip() not in out and "PRIVATE KEY" not in out)
rules = (vm / "firewall.nft").read_text()
check("a network the host is on is blocked too", "11.77.0.0/24" in rules, rules)
dropin = h / "etc/systemd/system/libvirtd.service.d/stackshot-vm-alice-firewall.conf"
said_to = dropin.read_text().splitlines()
check("libvirt is ordered after the rules' unit and does not require it, so one VM's failed rules stop no other",
      "After=stackshot-vm-alice-firewall.service" in said_to and "Wants=stackshot-vm-alice-firewall.service" in said_to
      and not any(line.startswith(("Requires=", "BindsTo=", "Requisite=")) for line in said_to), said_to)

check("both disks are the host user's alone", [mode(vm / f) for f in ("os.qcow2", "data.qcow2")] == [0o600, 0o600], [oct(mode(vm / f)) for f in ("os.qcow2", "data.qcow2")])
check("... and so is the raw data disk while it is formatted", (tmp / "life-fake/rawmode").read_text() == "0o600", (tmp / "life-fake/rawmode").read_text())
check("the state folder and the VM's keep the modes the hypervisor walks", (mode(vm.parent), mode(vm)) == (0o755, 0o711))

# 4. the seed
ud = (vm / "user-data").read_text()
data = json.loads(ud.split("\n", 1)[1])
users = {u["name"]: u for u in data["users"]}
check("user-data is cloud-config", ud.startswith("#cloud-config\n"))
# cloud-init calls a string uid deprecated, and then ends the boot "degraded done", exit 2
check("each uid is a number", [(u["name"], u["uid"], type(u["uid"])) for u in data["users"]] == [("member", 2000, int), ("maint", 2001, int)], data["users"])
check("the member has no sudo and no SSH key; the maintenance account has both",
      not {"sudo", "ssh_authorized_keys"} & set(users["member"]) and users["maint"]["ssh_authorized_keys"] == ["ssh-ed25519 AAAAexample operator"])
# cloud-init runs fs_setup again on every new system disk, and there it can format over a filesystem even with overwrite false
check("the guest is told to format nothing", not {"fs_setup", "disk_setup"} & set(data) and "mkfs" not in ud, ud)
check("/home is the data disk, and a disk without that filesystem fails the boot", data["mounts"] == [["LABEL=stackshot-home", "/home", "ext4", "defaults", "0", "2"]])
# the same, asked of cloud-init itself where it is installed: its disk module reads this user-data over a disk that holds the user's
# filesystem, with every command it would run recorded instead of run
PROBE = r'''
import json, sys
from cloudinit import subp
from cloudinit.config import cc_disk_setup
ran = []
def fake(cmd, *a, **k):
    ran.append([str(c) for c in cmd])
    if cmd[0] == "lsblk": return 'NAME="vdb" TYPE="disk" FSTYPE="ext4" LABEL="stackshot-home"\n', ""
    if cmd[0] == "blkid": return '/dev/vdb: LABEL="stackshot-home" UUID="u" TYPE="ext4"\n', ""
    return "", ""
subp.subp, subp.which = fake, lambda name: "/usr/sbin/" + name
cc_disk_setup.assert_and_settle_device = lambda device: None
class Cloud:
    device_name_to_device = staticmethod(lambda name: None)
cc_disk_setup.handle("disk_setup", json.loads(open(sys.argv[1]).read().split("\n", 1)[1]), Cloud(), [])
print(json.dumps([c for c in ran if c[0].rsplit("/", 1)[-1].startswith(("mk", "wipefs", "sfdisk", "sgdisk"))]))
'''
SYSTEM_PYTHON = "/usr/bin/python3"
if os.path.exists(SYSTEM_PYTHON) and subprocess.run([SYSTEM_PYTHON, "-c", "import cloudinit.config.cc_disk_setup"], capture_output=True, timeout=120).returncode == 0:
    r = subprocess.run([SYSTEM_PYTHON, "-c", PROBE, str(vm / "user-data")], capture_output=True, text=True, timeout=120)
    check("cloud-init formats nothing on a data disk that has a filesystem", r.returncode == 0 and r.stdout.strip() == "[]", r.stdout + r.stderr)
else:
    print("note: cloud-init is not installed here, so its disk module was not run")

# the one format: on the host, by create, of a blank file it has just made
made = formats(h)
check("create formats the data disk once, with the label the guest mounts",
      made == [f"mkfs.ext4 -q -F -L stackshot-home -E root_owner=0:0 {vm / 'data.raw'}"] and not (vm / "data.raw").exists(), made)
if shutil.which("mkfs.ext4") and shutil.which("blkid") and made:
    blank = tmp / "blank.raw"
    with open(blank, "wb") as f: f.truncate(64 << 20)
    r = subprocess.run(["mkfs.ext4", *made[0].split()[1:-1], str(blank)], capture_output=True, text=True, timeout=120)
    seen = subprocess.run(["blkid", "-p", "-o", "export", str(blank)], capture_output=True, text=True, timeout=120).stdout
    check("those mkfs arguments make the filesystem on a blank disk", r.returncode == 0 and {"LABEL=stackshot-home", "TYPE=ext4"} <= set(seen.split()), r.stderr + seen)
if shutil.which("cloud-init"):
    for name, kind in (("user-data", "cloud-config"), ("network-config", "network-config")):
        r = subprocess.run(["cloud-init", "schema", "-t", kind, "-c", str(vm / name)], capture_output=True, text=True, timeout=120)
        check(f"cloud-init schema accepts {name}, with nothing deprecated", r.returncode == 0 and "deprecat" not in (r.stdout + r.stderr).lower(), r.stdout + r.stderr)
else:
    print("note: cloud-init is not installed here, so its schema check did not run")

rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
(vm / "data.qcow2").write_text("the user's files")
old_cert = (vm / "tls.crt").read_text()
(vm / "os.qcow2").write_text("used")
for f in ("os.qcow2", "data.qcow2"): (vm / f).chmod(0o644)
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("rebuild succeeds", rc == 0, out)
check("rebuild shuts the guest down and never destroys it", "shutdown alice" in calls(h)[seen:] and "destroy alice" not in calls(h)[seen:], calls(h)[seen:])
check("rebuild leaves both disks the host user's alone", (mode(vm / "os.qcow2"), mode(vm / "data.qcow2")) == (0o600, 0o600))
(vm / "os.qcow2").write_text("used")
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--shutdown-wait", "1", "--apply", FAKE_DEAF="1")
check("a guest that does not stop is not rebuilt", rc == 1 and "did not stop" in out and (vm / "os.qcow2").read_text() == "used"
      and (tmp / "life-fake/dom-alice").read_text() == "running" and "destroy alice" not in calls(h)[seen:], out)
(tmp / "life-fake/dom-alice").write_text("shut off")
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply", FAKE_DEAF="1")
check("a guest already off is rebuilt without a shutdown", rc == 0 and "shutdown alice" not in calls(h)[seen:], out)
check("rebuild formats nothing", formats(h) == made, formats(h))
check("rebuild makes a new system disk and keeps the data disk and the certificate",
      (vm / "os.qcow2").read_text() == "disk" and (vm / "data.qcow2").read_text() == "the user's files" and (vm / "tls.crt").read_text() == old_cert)
(vm / "data.qcow2").rename(vm / "data.aside")
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("rebuild without the data disk is refused", rc == 1 and "data disk is missing" in out and (tmp / "life-fake/dom-alice").read_text() == "running", out)
(vm / "data.aside").rename(vm / "data.qcow2")

# the guest's resolvers: a record with the former default gets the third at its next rebuild, another list stays as it is
record = h / "var/lib/stackshot-vm/alice/vm.json"
kept = record.read_text()
resolvers = lambda: json.loads((vm / "network-config").read_text())["ethernets"]["lan"]["nameservers"]["addresses"]
for had, gets in ((["1.1.1.1", "9.9.9.9"], ["1.1.1.1", "9.9.9.9", "8.8.8.8"]), (["192.0.2.53"], ["192.0.2.53"])):
    record.write_text(json.dumps({**json.loads(kept), "dns": had}))
    rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
    check(f"a rebuild of a VM recorded with {had} gives it {gets}", rc == 0 and resolvers() == gets, (rc, out))
record.write_text(kept)

with open(h / "etc/stackshot-vm/lock", "a") as lock:     # another command is changing this host
    fcntl.flock(lock, fcntl.LOCK_EX)
    held = tree(h)
    for args in (create("bob"), ["remove", "alice"]):
        rc, out = run(h, *args, "--apply")
        check(f"{args[0]} while another command runs here is refused", rc == 1 and "another" in out and tree(h) == held, out)
    rc, out = run(h, *create("bob"))
    check("a plan needs no lock", rc == 0, out)

rc, out = run(h, "remove", "alice")
check("remove without --apply removes nothing", rc == 0 and vm.is_dir(), out)
rc, out = run(h, "remove", "alice", "--apply")
check("remove succeeds", rc == 0, out)
check("remove leaves the host as before", tree(h) == before and not known(h), (tree(h), known(h)))

# a VM made with --no-keys gets no key or certificate, on the host or in its seed, through create, rebuild and adopt
h = host("keyless")
rc, out = run(h, *create("alice"), "--no-keys", "--apply")
vm = h / "var/lib/stackshot-vm/alice"


def keyless(when):
    there = sorted(p.name for p in vm.iterdir() if p.name in ("tls.crt", "tls.key", "relay.key"))
    given = [f["path"] for f in json.loads((vm / "user-data").read_text().split("\n", 1)[1])["write_files"]]
    check(f"--no-keys, after {when}: no key file in the VM's folder and none written into the guest",
          not there and not [p for p in given if p.startswith("/etc/stackshot-vm/")], (there, given))


check("create --no-keys succeeds and makes no key with openssl", rc == 0 and not [c for c in calls(h) if c.startswith("openssl")], out)
keyless("create")
check("... and records it", json.loads((vm / "vm.json").read_text())["keys"] is False)
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("--no-keys: rebuild succeeds", rc == 0, out)
keyless("rebuild")
moved = host("keyless-moved")
shutil.copytree(vm, moved / "var/lib/stackshot-vm/alice")
(moved / "var/lib/stackshot-vm").chmod(0o755); (moved / "var/lib/stackshot-vm/alice").chmod(0o711)
rc, out = run(moved, "adopt", "alice", "--apply")
check("--no-keys: a folder with no key files is adopted", rc == 0, out)
h = host("keyed")
rc, out = run(h, *create("alice"), "--apply")
vm = h / "var/lib/stackshot-vm/alice"
given = [f["path"] for f in json.loads((vm / "user-data").read_text().split("\n", 1)[1])["write_files"]]
check("without --no-keys the guest gets its certificate and both keys, and the record is as it always was",
      rc == 0 and given[:3] == [f"/etc/stackshot-vm/{f}" for f in ("tls.crt", "tls.key", "relay.key")] and "keys" not in json.loads((vm / "vm.json").read_text()), (out, given))

# the folders that hold several VMs' files, and the state folder, go only if this command made them
theirs = host("theirs")
for d in ("var/lib/stackshot-vm", "etc/libvirt/hooks/qemu.d", "etc/systemd/system/libvirtd.service.d", "etc/systemd/system/virtqemud.service.d"):
    (theirs / d).mkdir(parents=True)
had = tree(theirs)
rc, out = run(theirs, *create("alice"), "--apply")
rc2, out2 = run(theirs, "remove", "alice", "--apply")
check("remove leaves the empty folders it did not make", (rc, rc2) == (0, 0) and tree(theirs) == had, (out, out2, tree(theirs)))
shared = host("shared")
had = tree(shared)
done = [run(shared, *args, "--apply")[0] for args in (create("alice"), create("bob"), ["remove", "alice"], ["remove", "bob"])]
check("a folder made for one VM and used by another goes with the last", done == [0] * 4 and tree(shared) == had, (done, tree(shared)))

# a folder that cannot be marked does not stay: MARK names the folder, HOW says whether the mark is refused or the command killed there
MARK_PROBE = r'''
import os, runpy, signal, sys
mark = os.setxattr
def marked(path, *rest):
    if os.path.basename(path) == os.environ["MARK"]:
        if os.environ["HOW"] == "refused": raise OSError(95, "no attributes here")
        os.kill(os.getpid(), signal.SIGTERM)
    mark(path, *rest)
os.setxattr = marked
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
'''
for folder, how, says in (("stackshot-vm", "refused", "no attributes here"), ("qemu.d", "refused", "no attributes here"), ("qemu.d", "killed", "killed by SIGTERM")):
    h = host(f"unmarkable-{folder}-{how}")
    had = tree(h)
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / f"{h.name}-fake"), "FAKE_ROOT": str(h),
           "MARK": folder, "HOW": how}
    r = subprocess.run([sys.executable, "-c", MARK_PROBE, CREATE, *create("alice"), "--apply", "--host-root", str(h)], env=env, capture_output=True, text=True, timeout=120)
    check(f"a create whose mark on {folder} is {how} leaves the host as before", r.returncode == 1 and says in r.stdout + r.stderr and tree(h) == had and not known(h),
          (r.returncode, r.stdout + r.stderr, tree(h)))

# a power cut leaves each file the command writes whole, or not there: an empty rules file loads without an error and filters nothing.
# The command runs with its syncs, renames and started commands logged, in order; FAIL_SYNC names a file whose sync fails
SYNC_PROBE = r'''
import os, runpy, subprocess, sys
log, fsync, replace, fchmod, start = open(os.environ["SYNC_LOG"], "a"), os.fsync, os.replace, os.fchmod, subprocess.Popen
def say(*words): print(*words, sep="\t", file=log, flush=True)
def synced(fd):
    path = os.readlink(f"/proc/self/fd/{fd}")
    if os.environ.get("FAIL_SYNC", "/") in os.path.basename(path): raise OSError(5, "no sync")
    say("sync", path, os.fstat(fd).st_size)
    fsync(fd)
def renamed(a, b):
    say("rename", a, b)
    replace(a, b)
def moded(fd, mode):
    say("mode", os.readlink(f"/proc/self/fd/{fd}"), os.fstat(fd).st_size, oct(os.fstat(fd).st_mode & 0o777), oct(mode))
    fchmod(fd, mode)
class started(start):
    def __init__(self, argv, **how):
        say("run", argv[0], *argv[1:])
        super().__init__(argv, **how)
os.fsync, os.replace, os.fchmod, subprocess.Popen = synced, renamed, moded, started
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


def logged(root, *args, **extra):
    log = tmp / f"{root.name}-sync"
    log.unlink(missing_ok=True)
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / f"{root.name}-fake"), "FAKE_ROOT": str(root),
           "SYNC_LOG": str(log), **extra}
    r = subprocess.run([sys.executable, "-c", SYNC_PROBE, CREATE, *args, "--apply", "--host-root", str(root)], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr, [line.split("\t") for line in log.read_text().splitlines()] if log.is_file() else []


h = host("synced")
rc, out, events = logged(h, *create("alice"))
guest_at = next((i for i, e in enumerate(events) if e[:2] == ["run", "virt-install"]), 0)
folders = lambda since: [e[1] for e in events[since:guest_at] if e[0] == "sync"]
vm = h / "var/lib/stackshot-vm/alice"
units = h / "etc/systemd/system"
hook, boot_rule = h / "etc/libvirt/hooks/qemu.d/stackshot-vm-alice", h / "etc/tmpfiles.d/stackshot-vm-alice.conf"
for path in (vm / "vm.json", vm / "firewall.nft", units / "stackshot-vm-alice-firewall.service", hook, boot_rule,
             *(units / f"{d}.service.d/stackshot-vm-alice-firewall.conf" for d in ("libvirtd", "virtqemud"))):
    at = next((i for i, e in enumerate(events) if e[0] == "rename" and e[2] == str(path)), None)
    whole = at is not None and ["sync", events[at][1], str(path.stat().st_size)] in events[:at] and os.path.dirname(events[at][1]) == str(path.parent)
    check(f"{path.relative_to(h)} is synced, renamed into place and its folder synced before the guest is defined",
          rc == 0 and at is not None and at < guest_at and whole and str(path.parent) in folders(at), (rc, out, events))
at = {what: next((i for i, e in enumerate(events) if e[:1] == [what[0]] and what[1] in e), None) for what in (("rename", str(hook)), ("run", "try-reload-or-restart"))}
check("libvirt is told of the hook once it is there, and before the guest is started", None not in at.values() and list(at.values()) == sorted(at.values())
      and ["run", "systemctl", "try-reload-or-restart", "libvirtd.service"] in events[:guest_at] and "virtqemud.service" not in calls(h).split("try-reload-or-restart", 1)[1].split("\n")[0], events)
# libvirt runs every file of that folder that may be run, whatever its name
check("a hook may be run only once all of it is written", mode(hook) == 0o755 and ["mode", f"{hook.parent}/.{hook.name}.new", str(hook.stat().st_size), "0o600", "0o755"] in events, events)
for folder in (vm, vm.parent, units / "libvirtd.service.d", hook.parent):
    check(f"the new folder {folder.relative_to(h)} is synced into its parent before the guest is defined", str(folder.parent) in folders(0), events)
(vm / "meta-data").write_text("as it was")
rc, out, events = logged(h, "rebuild", "alice", "--image", str(image), FAIL_SYNC="meta-data")
left = sorted(p.name for p in vm.iterdir() if "meta-data" in p.name)
check("a file that cannot be synced leaves the old one, and nothing beside it", rc == 1 and (vm / "meta-data").read_text() == "as it was" and left == ["meta-data"], (rc, left, out))

# the account that runs everything: `member`, or --account, kept for a rebuild and a move; no name the system has
def guest_users(folder):
    data = json.loads((folder / "user-data").read_text().split("\n", 1)[1])
    return [(u["name"], u["uid"]) for u in data["users"]], {f["owner"] for f in data["write_files"] if "owner" in f}


h = host("account"); vm = h / "var/lib/stackshot-vm/alice"
rc, out = run(h, *create("alice", "--account", "tester"))
check("the plan of --account tester names tester, and no `member`", rc == 0 and '"name": "tester"' in out and '"owner": "root:tester"' in out and "member" not in out, out)
rc, out = run(h, *create("alice", "--account", "tester"), "--apply")
check("--account tester is the guest's account, with the fixed uid, and is recorded",
      rc == 0 and guest_users(vm) == ([("tester", 2000), ("maint", 2001)], {"root:tester"}) and json.loads((vm / "vm.json").read_text())["account"] == "tester", (rc, out))
(vm / "user-data").unlink()
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("a rebuild keeps the account", rc == 0 and guest_users(vm) == ([("tester", 2000), ("maint", 2001)], {"root:tester"}), (rc, out))
moved_to = host("account-moved"); shutil.copytree(h / "var/lib/stackshot-vm", moved_to / "var/lib/stackshot-vm")
there = moved_to / "var/lib/stackshot-vm/alice"
rc, out = run(moved_to, "adopt", "alice", "--apply")
(there / "user-data").unlink()
rc2, out2 = run(moved_to, "rebuild", "alice", "--image", str(image), "--apply")
check("an adopted VM keeps the account, at its rebuild too", rc == 0 and rc2 == 0 and guest_users(there)[0][0] == ("tester", 2000), (out, out2))
record = json.loads((vm / "vm.json").read_text())
(vm / "vm.json").write_text(json.dumps({**record, "account": "root"}))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("a record that names a system account is refused", rc == 1 and "not a new user name" in out, out)
h = host("account-default")
rc, out = run(h, *create("alice"), "--apply")
check("without --account it is `member`", rc == 0 and guest_users(h / "var/lib/stackshot-vm/alice") == ([("member", 2000), ("maint", 2001)], {"root:member"}), (rc, out))
h = host("account-refused")
before = tree(h)
for bad in ("default", "root", "maint", "daemon", "nobody", "www-data", "sshd", "sudo", "admin", "systemd-network", "_apt", "Hp", "1hp", "h p", "ab:cd", "", "a" * 33):
    rc, out = run(h, *create("alice", "--account", bad), "--apply")
    check(f"--account {bad!r} is refused with nothing changed", rc == 1 and "not a new user name" in out and tree(h) == before and not known(h), out)

# the lock is held for as long as the command changes the host: asked from inside every command it starts, an undo's included
def never_unlocked(what, root, *args, **extra):
    fake = tmp / f"{root.name}-fake"
    (fake / "calls").unlink(missing_ok=True)
    rc, out = run(root, *args, "--apply", FAKE_PROBE_LOCK="1", **extra)
    free = (fake / "unlocked").read_text() if (fake / "unlocked").exists() else ""
    check(f"the host's lock is held at every command {what} starts", calls(root) and not free, (rc, free, out))


h = host("locked")
never_unlocked("a failed create", h, *create("alice"), FAKE_FAILS="virt-install")
never_unlocked("create", h, *create("alice"))
never_unlocked("rebuild", h, "rebuild", "alice", "--image", str(image))
never_unlocked("remove", h, "remove", "alice")
adopted = host("locked-adopt")
run(h, *create("alice"), "--apply")
shutil.copytree(h / "var/lib/stackshot-vm", adopted / "var/lib/stackshot-vm")
never_unlocked("adopt", adopted, "adopt", "alice")

# the same modes with the real qemu-img and mkfs, which make their files by the process's mask
if shutil.which("qemu-img") and shutil.which("mkfs.ext4"):
    (tmp / "realbin").mkdir()
    for f in (tmp / "bin").iterdir():
        if f.name not in ("qemu-img", "mkfs.ext4"): (tmp / "realbin" / f.name).symlink_to(f)
    h = host("real")
    rc, out = run(h, *create("alice", "--os-disk", "1", "--data-disk", "1"), "--apply", PATH=f"{tmp / 'realbin'}{os.pathsep}{os.environ['PATH']}")
    modes = [oct(mode(p)) for p in sorted((h / "var/lib/stackshot-vm/alice").glob("*.qcow2"))]
    check("with the real qemu-img the disks are the host user's alone", rc == 0 and modes == ["0o600", "0o600"], (modes, out))
else:
    print("note: qemu-img is not installed here, so the real disk modes were not checked")

# 5. a create that fails half way
h = host("half")
before = tree(h)
rc, out = run(h, *create("alice"), "--apply", FAKE_FAILS="virt-install")
check("a failed create says so", rc == 1 and "create failed" in out, out)
check("... and leaves the host as before", tree(h) == before and not known(h), (tree(h), known(h)))
h = host("unformatted")
before = tree(h)
rc, out = run(h, *create("alice"), "--apply", FAKE_FAILS="mkfs.ext4")
check("a data disk that cannot be formatted fails the create, and no VM is started",
      rc == 1 and "create failed" in out and tree(h) == before and "virt-install" not in calls(h), out)

h = host("blind")
rc, out = run(h, *create("alice"), "--apply", FAKE_FAILS="ip")
check("a host whose networks cannot be read gets no VM", rc == 1 and "cannot read the host's networks" in out and "virt-install" not in calls(h), out)

# 6. two VMs on one host share nothing
h = host("two")
for name in ("alice", "bob"):
    rc, out = run(h, *create(name), "--apply")
    check(f"create {name}", rc == 0, out)
a, b = (json.loads((h / f"var/lib/stackshot-vm/{n}/vm.json").read_text()) for n in ("alice", "bob"))
check("each has its own subnet, port, certificate and relay key", a["index"] != b["index"] and a["forward_port"] != b["forward_port"]
      and all((h / f"var/lib/stackshot-vm/alice/{f}").read_text() != (h / f"var/lib/stackshot-vm/bob/{f}").read_text() for f in ("tls.crt", "relay.key")))

# 7. a VM moved from one host to another: its folder is copied, the rest is made on the new host
src, dst = host("from"), host("to")
rc, out = run(src, *create("alice"), "--apply", FAKE_ROUTES='[{"dst": "11.77.0.0/24", "dev": "eth0"}]')
shutil.copytree(src / "var/lib/stackshot-vm", dst / "var/lib/stackshot-vm")
vm = dst / "var/lib/stackshot-vm/alice"
(vm / "data.qcow2").write_text("the user's files")
kept = sorted((p.name, p.read_bytes()) for p in vm.iterdir() if p.name not in ("firewall.nft", "network.xml"))
rc, out = run(dst, "adopt", "alice", "--apply", FAKE_FAILS="virt-install")
check("a failed adopt keeps the folder", rc == 1 and "adopt failed" in out and (vm / "data.qcow2").read_text() == "the user's files"
      and not list((dst / "etc/systemd/system").glob("*.service")), out)
for f in vm.iterdir(): f.chmod(0o644)      # an archive unpacked any which way
for what, disk, said in (("a system disk with a backing file", "OS", '{"format": "qcow2", "backing-filename": "/etc/shadow"}'),
                         ("a data disk with a data file", "DATA", '{"format": "qcow2", "format-specific": {"type": "qcow2", "data": {"data-file": "/dev/sda"}}}'),
                         ("a seed that is a qcow2 disk", "SEED", '{"format": "qcow2", "backing-filename": "/etc/shadow"}'),
                         ("a system disk that is a raw one", "OS", '{"format": "raw"}'),
                         ("a seed that is a qcow2 disk and stands alone", "SEED", '{"format": "qcow2"}'),
                         ("a disk qemu-img says nothing readable about", "OS", "nothing")):
    before = tree(dst)
    rc, out = run(dst, "adopt", "alice", "--apply", **{"FAKE_DISK_" + disk: said})
    check(f"adopt refuses {what}, with nothing changed", rc == 1 and "refused:" in out and tree(dst) == before and not known(dst), out)
rc, out = run(dst, "adopt", "alice", "--apply", FAKE_ROUTES='[{"dst": "11.88.0.0/24", "dev": "eth0"}]')
check("adopt succeeds", rc == 0, out)
check("adopt makes the disks, the keys and the record the host user's alone",
      all(mode(vm / f) == 0o600 for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.key", "relay.key", "user-data", "vm.json")))
check("adopt formats nothing", not formats(dst), formats(dst))
rules = (vm / "firewall.nft").read_text()
check("the rules block the new host's networks, not the old one's", "11.88.0.0/24" in rules and "11.77.0.0/24" not in rules, rules)
check("adopt leaves the disks, the keys and the record as they came",
      kept == sorted((p.name, p.read_bytes()) for p in vm.iterdir() if p.name not in ("firewall.nft", "network.xml")))
seen = calls(dst).splitlines()
own = next((i for i, c in enumerate(seen) if c == f"chown -hR root:root {vm}"), None)
check("adopt makes the folder and all in it root's, and the folder one the hypervisor walks, before the guest is started",
      own is not None and f"chmod 711 {vm}" in seen and own < next(i for i, c in enumerate(seen) if c.startswith("virt-install") and "alice" in c and i > own) and mode(vm) == 0o711, seen)
rc, out = run(dst, "adopt", "alice")
check("a VM this host has already is refused", rc == 1 and "already" in out, out)


def not_adopted(what, says, change):
    """a folder that came with something wrong about it"""
    h = host(f"odd-{len(ran)}")
    shutil.copytree(src / "var/lib/stackshot-vm", h / "var/lib/stackshot-vm")
    change(h / "var/lib/stackshot-vm/alice")
    before = tree(h), [oct(mode(p)) for p in sorted(h.rglob("*")) if not p.is_symlink()]
    rc, out = run(h, "adopt", "alice", "--apply")
    check(f"adopt refuses {what}, with nothing changed", rc == 1 and says in out and before == (tree(h), [oct(mode(p)) for p in sorted(h.rglob("*")) if not p.is_symlink() and p.name != "lock"])
          and not known(h) and "chown" not in calls(h), out)


def linked(name):
    def change(vm):
        (vm / name).unlink(missing_ok=True)
        (vm / name).symlink_to(pub)
    return change


not_adopted("a folder that others can write", "is not a folder that root owns", lambda vm: vm.chmod(0o777))
not_adopted("a folder in one that others can write", "is not a folder that root owns", lambda vm: vm.parent.chmod(0o775))
not_adopted("a disk that is a link", "not a plain file: seed.iso", linked("seed.iso"))
not_adopted("a link where a file would be made", "not a plain file: .firewall.nft.new", linked(".firewall.nft.new"))
not_adopted("a folder within the folder", "not a plain file: more", lambda vm: (vm / "more").mkdir())

# libvirt's hook folder and tmpfiles.d are other software's too: what is there stays, and a file under this VM's name is never written over
for verb in ("create", "adopt"):
    for mine in ("etc/libvirt/hooks/qemu.d/stackshot-vm-alice", "etc/tmpfiles.d/stackshot-vm-alice.conf"):
        h = host(f"taken-{len(ran)}")
        if verb == "adopt": shutil.copytree(src / "var/lib/stackshot-vm", h / "var/lib/stackshot-vm")
        (h / mine).parent.mkdir(exist_ok=True)
        (h / mine).write_text("someone else's")
        before = tree(h)
        rc, out = run(h, *(create("alice") if verb == "create" else ["adopt", "alice"]), "--apply")
        check(f"{verb} does not write over {mine}", rc == 1 and "would be written over" in out and (h / mine).read_text() == "someone else's" and tree(h) == before and not known(h), out)
h = host("hooked")
(h / "etc/libvirt/hooks/qemu.d").mkdir()
theirs = {h / f: text for f, text in (("etc/libvirt/hooks/qemu", "a hook of the host's own"), ("etc/libvirt/hooks/qemu.d/10-other", "another"), ("etc/tmpfiles.d/other.conf", "a rule"))}
for f, text in theirs.items(): f.write_text(text); f.chmod(0o755)
before = tree(h)
rc, out = run(h, *create("alice"), "--apply")
check("a host with hooks of its own keeps them beside the VM's", rc == 0 and {f: f.read_text() for f in theirs} == theirs and (h / "etc/libvirt/hooks/qemu.d/stackshot-vm-alice").is_file(), out)
rc, out = run(h, "remove", "alice", "--apply")
check("... and after the VM is removed", rc == 0 and tree(h) == before and {f: f.read_text() for f in theirs} == theirs, (tree(h), out))

# the hook libvirt runs at each change of any guest, and the rule systemd reads at boot. chown and logger are stand-ins that say what they
# were given: the owner itself is checked in the VM, by host-job.sh
h = host("release")
run(h, *create("alice"), "--apply")
vm, hook, said = h / "var/lib/stackshot-vm/alice", h / "etc/libvirt/hooks/qemu.d/stackshot-vm-alice", tmp / "hook-said"
(tmp / "hookbin").mkdir()
for tool, end in (("chown", 'echo "$REFUSED" >&2; [ -z "$REFUSED" ]'), ("logger", ":"), ("virsh", ":"),
                  ("systemctl", '[ "$DOWN" != unit ]'), ("nft", '[ "$DOWN" != table ]')):
    (tmp / "hookbin" / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >>"$SAID"\n{end}\n'); (tmp / "hookbin" / tool).chmod(0o755)


def hook_runs(*args, refused="", down=""):
    said.write_text("")
    r = subprocess.run([str(hook), *args], env={"PATH": f"{tmp / 'hookbin'}{os.pathsep}{os.environ['PATH']}", "SAID": str(said), "REFUSED": refused, "DOWN": down}, cwd="/",
                       input="<domain/>", capture_output=True, text=True, timeout=60)
    return r.returncode, said.read_text().splitlines()


rc, did = hook_runs("alice", "release", "end", "shutdown")
check("once the guest is off, the hook makes its three disks root's, follows no link, and leaves one line",
      rc == 0 and did[0] == f"chown -h root:root {vm / 'os.qcow2'} {vm / 'data.qcow2'} {vm / 'seed.iso'}" and len(did) == 2 and did[1].startswith("logger -t stackshot-vm alice is off"), (rc, did))
for args in (("alice", "started", "begin", "-"), ("alice", "stopped", "end", "-"), ("bob", "prepare", "begin", "-"), ("bob", "release", "end", "-"), ("alice release", "release", "end", "-"),
             ("alice2", "release", "end", "-"), ("../alice", "release", "end", "-"), ()):
    rc, did = hook_runs(*args)
    check(f"the hook lets {args} pass and does nothing", rc == 0 and did == [], (rc, did))
rc, did = hook_runs("alice", "prepare", "begin", "-")
check("with its rules loaded the VM may start", rc == 0 and did == ["systemctl is-active --quiet stackshot-vm-alice-firewall.service", "nft list table inet ssvm_alice"], (rc, did))
for down in ("unit", "table"):
    rc, did = hook_runs("alice", "prepare", "begin", "-", down=down)
    check(f"with its rules' {down} missing the VM does not start", rc == 1, (rc, did))
rc, did = hook_runs("alice", "release", "end", "-", refused="cannot change seed.iso")
check("a disk that cannot be made root's is said, as an error", rc == 1 and len(did) == 2 and "daemon.err" in did[1] and "NOT" in did[1] and "cannot change seed.iso" in did[1], (rc, did))
rules = [line.split() for line in (h / "etc/tmpfiles.d/stackshot-vm-alice.conf").read_text().splitlines() if not line.startswith("#")]
check("at boot alone, the three disks are made root's", rules == [["z!", str(vm / f), "0600", "root", "root", "-"] for f in ("os.qcow2", "data.qcow2", "seed.iso")], rules)

# a guest that `virsh managedsave` has put away is not listed as running, and goes on from its memory at its next start
h = host("saved"); fake = tmp / "saved-fake"
run(h, *create("alice"), "--apply")
vm = h / "var/lib/stackshot-vm/alice"
(vm / "os.qcow2").write_text("used"); (fake / "dom-alice").write_text("shut off"); (fake / "saved-alice").write_text("")
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("a guest saved with its memory is not rebuilt", rc == 1 and "saved with its memory" in out and "is off" not in out and (vm / "os.qcow2").read_text() == "used"
      and (fake / "saved-alice").exists() and not re.search(r" (shutdown|start) alice", calls(h)[seen:]), out)
(fake / "dom-alice").write_text("running"); (fake / "saved-alice").unlink()
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("... and is once it has been started again", rc == 0 and (vm / "os.qcow2").read_text() == "disk", out)
(vm / "os.qcow2").write_text("used"); seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply", FAKE_SAVED="1")
check("a guest that is saved while a rebuild waits for it to stop is not rebuilt", rc == 1 and "saved with its memory" in out and (vm / "os.qcow2").read_text() == "used"
      and (fake / "saved-alice").exists() and " start alice" not in calls(h)[seen:], out)
(fake / "dom-alice").write_text("shut off"); (fake / "saved-alice").write_text("")
rc, out = run(h, "remove", "alice", "--apply")
check("a guest saved with its memory is removed, that memory with it", rc == 0 and not known(h) and not vm.exists(), (known(h), out))

# a record says which VM it is, and has to say its folder's name: every path and every virsh call is made from it
h = host("renamed")
run(h, *create("alice"), "--apply")
shutil.copytree(h / "var/lib/stackshot-vm/alice", h / "var/lib/stackshot-vm/bob")
for verb in (["remove", "bob"], ["rebuild", "bob", "--image", str(image)], ["adopt", "bob"]):
    rc, out = run(h, *verb, "--apply")
    check(f"{verb[0]} of a folder whose record names another VM is refused", rc == 1 and "records the VM alice" in out
          and (h / "var/lib/stackshot-vm/alice/data.qcow2").is_file() and (tmp / "renamed-fake/dom-alice").read_text() == "running", out)

# a removal that is cut short keeps the record, so the same remove finishes it
if os.geteuid() != 0:              # root deletes from a locked folder too
    h = host("cut-short")
    run(h, *create("alice"), "--apply")
    stuck = h / "var/lib/stackshot-vm/alice/stuck"
    stuck.mkdir()
    (stuck / "file").write_text("held")
    stuck.chmod(0o500)
    rc, out = run(h, "remove", "alice", "--apply")
    check("a remove that cannot delete all of the folder keeps the record", rc == 1 and (stuck.parent / "vm.json").is_file(), out)
    stuck.chmod(0o700)
    rc, out = run(h, "remove", "alice", "--apply")
    check("... and the same remove then finishes", rc == 0 and not stuck.parent.exists(), out)

# 8. a guest is started only with the unit that holds its rules active and their table loaded. rebuild asks before anything changes, and again
# before the start; create and adopt ask before virt-install
UNIT = "stackshot-vm-alice-firewall.service"
VM = "var/lib/stackshot-vm/alice"
HOOK, BOOT_RULE = "etc/libvirt/hooks/qemu.d/stackshot-vm-alice", "etc/tmpfiles.d/stackshot-vm-alice.conf"
h = host("ruled")
run(h, *create("alice"), "--apply")
vm, marker = h / VM, tmp / "ruled-fake" / f"unit-{UNIT}"
(vm / "os.qcow2").write_text("used")


def not_rebuilt(what, **extra):
    seen = len(calls(h))
    rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply", **extra)
    check(f"rebuild with {what} is refused with nothing changed", rc == 1 and "done:" not in out and (vm / "os.qcow2").read_text() == "used"
          and (tmp / "ruled-fake/dom-alice").read_text() == "running" and not re.search(r" (shutdown|start) alice", calls(h)[seen:]), (rc, out))


not_rebuilt("every systemctl call failing", FAKE_FAULT="fail:systemctl")
marker.write_text("stopped")
not_rebuilt("the rules' unit enabled and not active")
marker.unlink()
not_rebuilt("the rules' unit off")
marker.write_text("on")
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply", FAKE_UNIT_STOPS="1")
check("a rules' unit that stops while the guest shuts down leaves the guest off", rc == 1 and "not active" in out and "is off" in out
      and " start alice" not in calls(h)[seen:] and (tmp / "ruled-fake/dom-alice").read_text() == "shut off", (rc, out))
marker.write_text("on")
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("... and the same rebuild starts it once the unit is active", rc == 0 and (tmp / "ruled-fake/dom-alice").read_text() == "running", out)

# a ruleset flushed by hand leaves the unit active and the table gone
table = tmp / "ruled-fake/table-ssvm_alice"
(vm / "os.qcow2").write_text("used")
table.unlink(missing_ok=True)
not_rebuilt("the ruleset flushed and the unit still active")
table.write_text("")
not_rebuilt("a list of the tables that gets no answer", FAKE_FAULT="fail:nft")
seen = len(calls(h))
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply", FAKE_FLUSHED="1")
check("a ruleset flushed while the guest shuts down leaves the guest off", rc == 1 and "not loaded" in out and "is off" in out
      and " start alice" not in calls(h)[seen:] and (tmp / "ruled-fake/dom-alice").read_text() == "shut off", (rc, out))

src = host("unruled-source")
run(src, *create("alice"), "--apply")
for what, extra, said in (("the table is not loaded", {"FAKE_NO_RULES": "1"}, "not loaded"), ("the unit is not active", {"FAKE_NOT_ACTIVE": "1"}, "not active")):
    h = host(f"unruled-{said.split()[1]}")
    before = tree(h)
    rc, out = run(h, *create("alice"), "--apply", **extra)
    check(f"create starts no guest when {what}", rc == 1 and said in out and "virt-install" not in calls(h) and tree(h) == before and not known(h), (rc, out))
    h = host(f"unruled-adopt-{said.split()[1]}")
    shutil.copytree(src / "var/lib/stackshot-vm", h / "var/lib/stackshot-vm")
    (h / VM / "data.qcow2").write_text("the user's files")
    rc, out = run(h, "adopt", "alice", "--apply", **extra)
    check(f"adopt starts no guest when {what}", rc == 1 and said in out and "virt-install" not in calls(h) and not known(h)
          and (h / VM / "data.qcow2").read_text() == "the user's files", (rc, out))

# 9. a command that is killed, or whose session drops, is undone as a failed one is
for sig, name in (("term", "SIGTERM"), ("hup", "SIGHUP")):
    h = host(f"killed-{sig}")
    before = tree(h)
    rc, out = run(h, *create("alice"), "--apply", FAKE_FAULT=f"{sig}:virt-install")
    check(f"a create ended by {name} is undone", rc == 1 and f"killed by {name}" in out and tree(h) == before and not known(h), (rc, tree(h), known(h), out))
    h = host(f"killed-adopt-{sig}")
    run(host(f"source-{sig}"), *create("alice"), "--apply")
    shutil.copytree(tmp / f"source-{sig}/var/lib/stackshot-vm", h / "var/lib/stackshot-vm")
    (h / VM / "data.qcow2").write_text("the user's files")
    rc, out = run(h, "adopt", "alice", "--apply", FAKE_FAULT=f"{sig}:virt-install")
    check(f"an adopt ended by {name} is undone, and keeps the data disk", rc == 1 and not known(h) and not list((h / "etc/systemd/system").glob("*.service"))
          and (h / VM / "data.qcow2").read_text() == "the user's files", (rc, known(h), out))
    rc, out = run(h, "adopt", "alice", "--apply")
    check(f"... and the same adopt then goes through ({name})", rc == 0 and (h / VM / "data.qcow2").read_text() == "the user's files", out)

for what, extra in (("a failed create", {"FAKE_FAILS": "virt-install"}), ("a killed create", {"FAKE_FAULT": "term:virt-install"})):
    h = host(f"again-{what.split()[1]}")
    before = tree(h)
    rc, out = run(h, *create("alice"), "--apply", FAKE_AGAIN="virsh net-undefine", **extra)
    check(f"a second signal does not cut off the undo of {what}", rc == 1 and tree(h) == before and not known(h), (rc, tree(h), known(h), out))

# a dropped session takes the terminal with it: what cannot be printed any more is no reason to leave the undo undone
h = host("gone")
before = tree(h)
fake = tmp / "gone-fake"
env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(fake), "FAKE_ROOT": str(h),
       "FAKE_PAUSE": "virt-install", "FAKE_FAULT": "hup:virt-install"}
p = subprocess.Popen([sys.executable, CREATE, *create("alice"), "--apply", "--host-root", str(h)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
try:
    end = time.monotonic() + 60
    while not (fake / "paused").exists() and p.poll() is None and time.monotonic() < end: time.sleep(0.05)
    p.stdout.close()
    (fake / "go").write_text("")
    p.wait(60)
finally:
    if p.poll() is None: p.kill(); p.wait()
check("a create whose terminal is gone is still undone", tree(h) == before and not known(h), (p.returncode, tree(h), known(h)))

h = host("nohup")
was = signal.signal(signal.SIGHUP, signal.SIG_IGN)      # inherited by the command, as under nohup
try:
    rc, out = run(h, *create("alice"), "--apply", FAKE_AGAIN="virt-install")
finally:
    signal.signal(signal.SIGHUP, was)
check("a command started with SIGHUP ignored keeps going", rc == 0 and (tmp / "nohup-fake/dom-alice").read_text() == "running", (rc, out))

# 10. every command vm/create.py starts fails, hangs or is not installed, one at a time and from each point of a run on. Whatever happens:
# no command hangs or ends in a traceback; a question without an answer changes nothing; as long as libvirt has the guest, its rules,
# their unit, what makes libvirt require them, what makes its disks root's again, its record and its disks are all there; a failed create or adopt is undone, and where the host stops answering
# half way, what is left can be removed later
fresh, made, moved = host("fresh"), host("made"), host("moved")
rc, out = run(made, *create("alice"), "--apply")
check("faults: the VM the cases start from is made", rc == 0, out)
shutil.copytree(made / VM, moved / VM)
VERBS = {"create": (fresh, create("alice")), "adopt": (moved, ["adopt", "alice"]), "remove": (made, ["remove", "alice"]),
         "rebuild": (made, ["rebuild", "alice", "--image", str(image)])}
for tool in TOOLS:
    (tmp / f"no-{tool}").mkdir()
    for other in TOOLS:
        if other != tool: (tmp / f"no-{tool}" / other).symlink_to(tmp / "bin" / other)
case_ids = itertools.count()


def copy_of(root):
    new = tmp / f"case{next(case_ids)}"
    shutil.copytree(root, new); shutil.copytree(tmp / f"{root.name}-fake", tmp / f"{new.name}-fake")
    for log in ("calls", "keys"): (tmp / f"{new.name}-fake" / log).unlink(missing_ok=True)
    return new


def snapshot(root, verb):
    """every file with its content, and what libvirt and systemd hold; adopt writes two files of the folder anew"""
    skip = {root / "etc/stackshot-vm/lock", *((root / VM / f for f in ("firewall.nft", "network.xml")) if verb == "adopt" else ())}
    return {**{str(p.relative_to(root)): p.read_bytes() if p.is_file() else None for p in root.rglob("*") if p not in skip and not in_kept(root, p)}, **known(root)}


def unguarded(root):
    """what a guest or a network that libvirt still has lacks"""
    fake, units, vm = tmp / f"{root.name}-fake", root / "etc/systemd/system", root / VM
    need = []
    if (fake / "net-ssvm-alice").exists(): need = [vm / "vm.json"]
    if (fake / "dom-alice").exists():
        need = [root / HOOK, root / BOOT_RULE, fake / f"unit-{UNIT}", fake / "table-ssvm_alice", units / UNIT, *(units / f"{d}.service.d/{UNIT.removesuffix('.service')}.conf" for d in ("libvirtd", "virtqemud")),
                *(vm / f for f in ("firewall.nft", "vm.json", "os.qcow2", "data.qcow2"))]
    return [p.name for p in need if not p.exists()] + ["a running libvirt"] * (fake / "libvirt-stopped").exists()


def broken(verb, fault, path):
    """one run with one fault: what is wrong with where it ended"""
    start, args = VERBS[verb]
    root = copy_of(start)
    before = snapshot(root, verb)
    rc, out = run(root, *args, "--apply", limit=30, PATH=str(path), FAKE_FAULT=fault, STACKSHOT_VM_TOOL_WAIT="3" if "hang" in fault else "")
    after, how, where = snapshot(root, verb), *(fault.split(":") if fault else ("", ""))
    keys = tmp / f"{root.name}-fake/keys"
    changing = [k for k in keys.read_text().splitlines() if not k.startswith(QUESTIONS)] if keys.is_file() else []
    bad = []
    if rc not in (0, 1) or "Traceback" in out: bad.append(f"exit {rc}")
    if rc == 0 and sorted(after) != ends[verb]: bad.append("says it is done, and is not")
    if unguarded(root): bad.append(f"libvirt has it still, without {', '.join(unguarded(root))}")
    if verb == "remove" and how[:5] == "late-" and where != "systemctl daemon-reload" and rc != 0: bad.append("stopped at what had ended, whatever its command said")
    if (not fault or where.startswith(QUESTIONS) or where in ("virsh", "systemctl")) and (after != before or rc != 1): bad.append("went on without an answer")
    if verb in ("create", "adopt") and rc != 0 and after != before:
        if where[:1] != "@" or not [k for k in changing if k.startswith(("virsh", "virt-install", "systemctl"))]: bad.append("not undone")
        elif verb == "adopt" and "still to do" not in out: bad.append("does not say what is left")
    if verb == "rebuild":
        if after.get(f"{VM}/data.qcow2") != before[f"{VM}/data.qcow2"] or "dom-alice" not in after: bad.append("the user's disk or the VM is gone")
        if where == "virsh shutdown" and how in ("fail", "hang") and after != before: bad.append("rebuilt a guest that was not shut down")
    # and with the host well again, the next command ends what this one left
    if rc != 0 and verb != "adopt" and after != before:
        again, said = run(root, *(args if verb == "rebuild" else ["remove", "alice"]), "--apply", PATH=str(tmp / "bin"))
        if again != 0 or sorted(snapshot(root, verb)) != ends["rebuild" if verb == "rebuild" else "remove"]: bad.append(f"cannot be put right afterwards: {said[-200:]}")
    shutil.rmtree(root); shutil.rmtree(tmp / f"{root.name}-fake")
    return "; ".join(bad) + f" | {out[-300:]}" if bad else ""


ends, cases = {}, []
for verb, (start, args) in VERBS.items():
    root = copy_of(start)
    rc, out = run(root, *args, "--apply", PATH=str(tmp / "bin"))
    check(f"faults: {verb} succeeds without one", rc == 0 and not unguarded(root), out)
    ends[verb] = sorted(snapshot(root, verb))
    keys = (tmp / f"{root.name}-fake/keys").read_text().splitlines()
    for key in dict.fromkeys(keys):
        cases += [(f"{verb}: `{key}` {how}s", verb, f"{how}:{key}", tmp / "bin")
                  for how in (("fail", "hang") if key.startswith(QUESTIONS) else ("fail", "hang", "late-fail", "late-hang"))]
    cases += [(f"{verb}: every {tool} call {how}s", verb, f"{how}:{tool}", tmp / "bin")
              for tool in dict.fromkeys(k.split()[0] for k in keys if " " in k) for how in ("fail", "hang")]
    cases += [(f"{verb}: {tool} is not installed", verb, "", tmp / f"no-{tool}") for tool in dict.fromkeys(k.split()[0] for k in keys)]
    for n, key in enumerate(keys, 1):
        cases += [(f"{verb}: call {n} (`{key}`) {what}", verb, f"fail:{at}{n}", tmp / "bin") for at, what in (("=", "fails"), ("@", "and every later one fail"))]
        cases += [(f"{verb}: SIG{sig.upper()} at call {n} (`{key}`)", verb, f"{sig}:={n}", tmp / "bin") for sig in ("term", "hup")]
with concurrent.futures.ThreadPoolExecutor(max(4, min(12, os.cpu_count() or 4))) as pool:
    for (what, *_), bad in zip(cases, pool.map(lambda c: broken(*c[1:]), cases), strict=True): check(what, not bad, bad)
source = pathlib.Path(CREATE).read_text()
check("vm/create.py starts commands in one place, which knows a failed one from a hung one", len(re.findall(r"subprocess\.\w+\(|os\.(?:system|popen|exec|spawn)", source)) == 1)

# 11. the test-VM script's disk checks, which run before it writes anything (a stand-in df answers)
TESTVM = os.path.join(STACK, "vm", "test", "testvm.sh")
(tmp / "dfbin").mkdir()
df = tmp / "dfbin" / "df"
df.write_text(f"#!{sys.executable}\nimport os, sys\nfree = os.environ.get('FAKE_FREE_' + ('BACKING' if sys.argv[-1] == '/srv/drive' else 'TMP'), '')\n"
              "if not free: sys.exit(1)\nprint('Filesystem 1024-blocks Used Available Capacity Mounted')\nprint('d 1 1', int(free) * 1048576, '1% /')\n")
df.chmod(0o755)
# the kernel's release says whether this is WSL, and under WSL the mount table says which paths are Windows drives
for f, text in (("uname", 'echo "${FAKE_RELEASE:-6.8.0-generic}"'), ("findmnt", "if [ -n \"${FAKE_TABLE:-}\" ]; then cat \"$FAKE_TABLE\"; else printf '%s\\n' \"${FAKE_MOUNTS:-}\"; fi")):
    (tmp / "dfbin" / f).write_text(f"#!/bin/sh\n{text}\n"); (tmp / "dfbin" / f).chmod(0o755)


RUNS = tmp / "runs"; RUNS.mkdir()      # the script counts the runs in this folder, not the ones up on the machine under test


def preflight(tmp_free, drive_free, check=True, **settings):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("TESTVM_")},
           "PATH": f"{tmp / 'dfbin'}{os.pathsep}{os.environ['PATH']}", "TESTVM_BACKING": "/srv/drive", "TESTVM_ROOT": str(RUNS),
           "FAKE_FREE_TMP": tmp_free, "FAKE_FREE_BACKING": drive_free, **settings}
    r = subprocess.run(["bash", TESTVM, *(["--check"] if check else []), os.path.join(STACK, "vm/test/host-job.sh")], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


rc, out = preflight("500", "500")
check("test VM: with room, the check passes and names the cap", rc == 0 and "disk cap 24 GiB" in out, out)
(RUNS / "stackshot-testvm.up").mkdir()
with open(RUNS / "stackshot-testvm.up" / ".lock", "w") as lock:      # a run holds its folder's lock while it is up
    fcntl.flock(lock, fcntl.LOCK_EX)
    rc, out = preflight("500", "500")
    check("test VM: a run already up is counted and refused", rc == 75 and "1 test VM run(s) up" in out, out)
    rc, out = preflight("500", "500", TESTVM_MAX="2")
    check("test VM: a second run is let in when two may be up, and needs its own room", rc == 0, out)
rc, out = preflight("500", "500")
check("test VM: a folder whose run is gone is not counted", rc == 0, out)
rc, out = preflight("500", "1")
check("test VM: a full drive behind the Linux disk is refused", rc == 77 and "/srv/drive has 1 GiB free" in out, out)
rc, out = preflight("30", "500")
check("test VM: too little room for the folder is refused", rc == 77 and "64 GiB is needed" in out, out)
rc, out = preflight("500", "")
check("test VM: free space that cannot be read is refused", rc == 77 and "cannot read" in out, out)
rc, out = preflight("100", "500", TESTVM_RESERVE_GIB="100")
check("test VM: the reserve can be set", rc == 77 and "124 GiB is needed" in out, out)
rc, out = preflight("500", "500", TESTVM_MEM="lots")
check("test VM: a size that is not one is refused", rc == 77 and "memory size" in out, out)

# under WSL: /mnt/c need not be the C: drive, so the drive is found in the mount table. A backslash shows there as \x5c
WSL = {"FAKE_RELEASE": "6.6.0-microsoft-standard-WSL2", "FAKE_MOUNTS": "\n".join((
    "/ ext4 /dev/sdd", "/usr/lib/wsl/drivers 9p drivers", "/srv/other 9p D:\\x5c", "/srv/drive 9p C:\\x5c"))}
rc, out = preflight("500", "1", TESTVM_BACKING="", **WSL)
check("test VM under WSL: the mount of the C: drive is found and its free space checked", rc == 77 and "/srv/drive has 1 GiB free" in out, (rc, out))
rc, out = preflight("500", "500", TESTVM_BACKING="", **{**WSL, "FAKE_MOUNTS": "/ ext4 /dev/sdd\n/srv/drive drvfs C:"})
check("... also where it is mounted as drvfs", rc == 0 and "/srv/drive" in out, (rc, out))
rc, out = preflight("500", "1", TESTVM_BACKING="", **{**WSL, "FAKE_MOUNTS": "/ ext4 /dev/sdd\n/srv/drive 9p C:\\x5cUsers\\x5ca"})
check("... and with no mount of the drive itself, a mounted folder of it", rc == 77 and "/srv/drive has 1 GiB free" in out, (rc, out))
rc, out = preflight("500", "500", TESTVM_BACKING="/mnt/c", **WSL)
check("test VM under WSL: a path that is not a drive mount is refused", rc == 77 and "refused: /mnt/c is not the mount point of a Windows drive: set TESTVM_BACKING" in out, (rc, out))
rc, out = preflight("500", "500", TESTVM_BACKING="/srv/drive", **{**WSL, "FAKE_MOUNTS": WSL["FAKE_MOUNTS"] + "\n/srv/drive tmpfs none"})
check("... and so is a drive mount with another filesystem mounted over it", rc == 77 and "not the mount point" in out, (rc, out))
rc, out = preflight("500", "500", TESTVM_BACKING="/srv/other", **WSL)
check("test VM under WSL: another drive can be named", rc == 0 and "/srv/other" in out, (rc, out))
rc, out = preflight("500", "500", TESTVM_BACKING="", **{**WSL, "FAKE_MOUNTS": "/ ext4 /dev/sdd\n/srv/other 9p D:\\x5c"})
check("test VM under WSL: with no mount of the C: drive the run is refused", rc == 77 and "no mount of the C: drive" in out, (rc, out))

# an import is checked before anything is written: the operator's key, the sums, the sizes in the definition
export = tmp / "export"; export.mkdir()
for f, text in (("disk.qcow2", "disk"), ("seed.iso", "seed"), ("vm.def", "cpus=2\nmem=2G\ndisk_gib=20\n")): (export / f).write_text(text)
(tmp / "operator").write_text("key"); (tmp / "operator.pub").write_text("ssh-ed25519 AAAAexample")
sums = lambda: (export / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((export / f).read_bytes()).hexdigest()}  {f}\n"
                                                          for f in ("disk.qcow2", "seed.iso", "vm.def")))
sums()
imported = {"TESTVM_IMPORT": str(export), "TESTVM_KEY": str(tmp / "operator")}
rc, out = preflight("500", "500", TESTVM_IMPORT=str(export))
check("test VM: an import without the operator's key is refused", rc == 77 and "needs TESTVM_KEY" in out, out)
rc, out = preflight("500", "500", **imported)
check("test VM: a sound export passes the checks", rc == 0, out)
(export / "disk.qcow2").write_text("changed")
rc, out = preflight("500", "500", **imported)
check("test VM: an export that does not match its sums is refused", rc == 77 and "do not match" in out, out)
(export / "vm.def").write_text("cpus=2\nmem=2G\ndisk_gib=200\n"); sums()
rc, out = preflight("500", "500", **imported)
check("test VM: an imported disk past the cap is refused", rc == 77 and "not within 20 GiB" in out, out)

# a disk `qemu-img` could not read has not been shown to stand alone. Stand-ins: nothing to unpack, no guest, and a qemu-img that answers from its second call on
(export / "vm.def").write_text("cpus=2\nmem=2G\ndisk_gib=20\n"); sums()
for f, text in (("apt-get", "exit 0"), ("ssh", "exit 255"), ("qemu-system-x86_64", f"touch '{tmp / 'guest-started'}'"),
                ("qemu-img", f"[ -e '{tmp / 'asked'}' ] || {{ touch '{tmp / 'asked'}'; exit 1; }}\necho '\"virtual-size\": {20 << 30},'")):
    (tmp / "dfbin" / f).write_text(f"#!/bin/sh\n{text}\n"); (tmp / "dfbin" / f).chmod(0o755)
rc, out = preflight("500", "500", check=False, **imported)
check("test VM: an imported disk that cannot be read is refused, and no guest starts", rc == 77 and "cannot read" in out and not (tmp / "guest-started").exists(), (rc, out))
check("... and the run's folder is gone", not list(RUNS.glob("stackshot-testvm.*/disk.qcow2")), list(RUNS.iterdir()))

# what goes into the guest: the files git tracks. A made-up checkout holds the script, a job, and two files that must stay here; a
# stand-in ssh answers for the guest and keeps the archive it is sent
checkout = tmp / "checkout"; (checkout / "vm/test").mkdir(parents=True)
shutil.copy(TESTVM, checkout / "vm/test/testvm.sh")
(checkout / "job.sh").write_text("true\n"); (checkout / ".gitignore").write_text("*.env\n")
for argv in (["init", "-q"], ["add", "."]): subprocess.run(["git", "-C", str(checkout), *argv], check=True, capture_output=True, timeout=60)
(checkout / "made-up.env").write_text("ignored"); (checkout / "vm/notes.txt").write_text("untracked")
(tmp / "dfbin" / "ssh").write_text(f"#!/bin/sh\nfor last; do :; done\ncase $last in 'tar '*) cat >'{tmp / 'sent.tar'}';; esac\n")


def from_checkout(job):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TESTVM_", "GIT_"))},
           "PATH": f"{tmp / 'dfbin'}{os.pathsep}{os.environ['PATH']}", "TESTVM_BACKING": "/srv/drive", "TESTVM_ROOT": str(RUNS),
           "FAKE_FREE_TMP": "500", "FAKE_FREE_BACKING": "500", **imported}
    r = subprocess.run(["bash", str(checkout / "vm/test/testvm.sh"), str(checkout / job)], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


(export / "vm.def").write_text("cpus=2\nmem=2G\ndisk_gib=20\n"); sums()
rc, out = from_checkout("job.sh")
sent = []
if (tmp / "sent.tar").is_file():
    with tarfile.open(tmp / "sent.tar") as archive: sent = sorted(archive.getnames())
check("test VM: the guest gets the tracked files and nothing else", rc == 0 and sent == [".gitignore", "job.sh", "vm/test/testvm.sh"], (rc, sent, out))
(checkout / "new-job.sh").write_text("true\n")
rc, out = from_checkout("new-job.sh")
check("test VM: a job script git does not track is refused", rc == 77 and "not a file git tracks" in out, (rc, out))

# the watch under WSL: while the job runs the stand-in ssh writes the mount table anew, then waits for the watch to speak
table, said = tmp / "mounts", tmp / "watched"
(tmp / "dfbin" / "ssh").write_text(f"#!/bin/sh\nfor last; do :; done\ncase $last in 'tar '*) cat >/dev/null;; 'sudo bash '*) printf '%s\\n' \"$FAKE_AFTER\" >'{table}'\n"
                                   f"    i=0; while [ $i -lt $FAKE_TICKS ] && ! grep -q 'DISK LIMIT' '{said}'; do sleep 0.1; i=$((i + 1)); done;; esac\n")


def watched(after, ticks):
    table.write_text(WSL["FAKE_MOUNTS"] + "\n")
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TESTVM_", "GIT_"))}, **WSL, **imported,
           "PATH": f"{tmp / 'dfbin'}{os.pathsep}{os.environ['PATH']}", "TESTVM_ROOT": str(RUNS), "FAKE_FREE_TMP": "500", "FAKE_FREE_BACKING": "500",
           "FAKE_TABLE": str(table), "FAKE_AFTER": after, "FAKE_TICKS": str(ticks)}
    with open(said, "w") as out:
        subprocess.run(["bash", str(checkout / "vm/test/testvm.sh"), str(checkout / "job.sh")], env=env, stdout=out, stderr=out, timeout=90)
    return said.read_text()


out = watched(WSL["FAKE_MOUNTS"].replace("\n/srv/drive 9p C:\\x5c", ""), 300)
check("test VM under WSL: a drive that leaves the mount table during a run stops the VM, though df still answers for its folder",
      "DISK LIMIT: the mount table no longer lists /srv/drive" in out, out)
out = watched(WSL["FAKE_MOUNTS"], 70)
check("... and a drive that stays mounted does not", "DISK LIMIT" not in out and "job rc=0" in out, out)

# host-job.sh compares two lists of what the host holds: two that could not be read would be equal
hostjob = pathlib.Path(STACK, "vm/test/host-job.sh").read_text()
listing = re.search(r"^fail\(\).*$", hostjob, re.M)[0] + "\n" + re.search(r"^snapshot\(\) .*?^}$", hostjob, re.M | re.S)[0]
h = host("listed")
for tool in ("", "virsh", "nft", "ip"):
    failed = tmp / f"failed-{tool}"
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / "listed-fake"), "FAKE_ROOT": str(h), "FAKE_FAILS": tool, "FAILED": str(failed)}
    r = subprocess.run(["bash", "-c", f"set -uo pipefail\n{listing}\nsnapshot '{tmp / 'list'}'"], env=env, capture_output=True, text=True, timeout=60)
    check(f"host job: a list of the host {f'that {tool} did not answer for fails the job' if tool else 'is taken'}", failed.is_file() == bool(tool), (r.returncode, r.stdout, r.stderr))

# 9. the VM's sign-ins (--signins): the folder `vm/keys.py issue` makes, carried here. A stand-in for the board's server answers on loopback; what the real
# one answers is held in tests/vm_keys_scenario.py
BOARD = {}       # token -> (the machine it proves, is it held to a member's own)
SEEN = []        # (path, Authorization) of every call the stand-in got
ANSWER = {}      # "as": a status every call gets instead, with a page that is not the server's


class Board(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append((self.path, self.headers.get("Authorization", "")))
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if "as" in ANSWER:
            status, body = ANSWER["as"], "<html>sign in first</html>"
        elif token not in BOARD:
            status, body = 401, "unauthorized: a machine token is required"
        elif self.path == "/client/whoami":
            status, body = 200, json.dumps({"machine": BOARD[token][0]})
        elif BOARD[token][1]:
            status, body = 403, "Refused: this call is not open to a member who is no admin of the instance."
        else:
            status, body = 200, "{}"
        self.send_response(status)
        if status == 302: self.send_header("Location", f"{ELSEWHERE}{self.path}")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a): pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Board)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


URL, ELSEWHERE = serve(), serve()


def made_up(prefix=""):
    return prefix + secrets.token_urlsafe(32)


def bundle(name, machine="alice", held=True, url=URL):
    """a bundle as `vm/keys.py issue` makes it, its token live on the stand-in"""
    folder = tmp / name
    (folder / "agent-keys").mkdir(parents=True, mode=0o700); folder.chmod(0o700)
    files = {"client.token": made_up(), "client.url": url,
             "agent-keys/alice-front.key": made_up("ssk_"), "agent-keys/alice-back.key": made_up("ssk_")}
    for f, line in files.items():
        (folder / f).write_text(line + "\n"); (folder / f).chmod(0o600)
    BOARD[files["client.token"]] = (machine, held)
    return folder, files


def secret_in(text, files):
    return any(line in text for f, line in files.items() if f != "client.url")


def seeded(vm):
    data = json.loads((vm / "user-data").read_text().split("\n", 1)[1])
    return {f["path"].removeprefix("/etc/stackshot-vm/signins/"): f for f in data["write_files"] if f["path"].startswith("/etc/stackshot-vm/signins/")}


h = host("signins")
empty = tree(h)


def refused(what, folder, files, said):
    rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply")
    check(f"sign-ins: {what} is refused, and nothing is made", rc == 1 and said in out and tree(h) == empty and not known(h), (rc, out, tree(h)))
    check(f"sign-ins: {what}: the refusal shows no secret", not secret_in(out, files), out)


refused("a folder that is not there", tmp / "no-bundle", {}, "--signins")
for what, spoil, said in (
        ("a folder others can read", lambda f: f.chmod(0o755), "owner's alone"),
        ("a token others can read", lambda f: (f / "client.token").chmod(0o640), "owner's alone"),
        ("a key others can read", lambda f: (f / "agent-keys/alice-back.key").chmod(0o604), "owner's alone"),
        ("a file more than the bundle's", lambda f: (f / "owner.token").write_text("x"), "exactly"),
        ("a missing address", lambda f: (f / "client.url").unlink(), "exactly"),
        ("one key alone", lambda f: (f / "agent-keys/alice-back.key").unlink(), "exactly"),
        ("a token that is a link", lambda f: ((f / "client.token").rename(f.parent / f"{f.name}.aside"), (f / "client.token").symlink_to(f.parent / f"{f.name}.aside")), "cannot read"),
        ("a key that is no key", lambda f: (f / "agent-keys/alice-back.key").write_text("hello\n"), "is not what"),
        ("an address with a login in it", lambda f: (f / "client.url").write_text("https://me:pw@board.example\n"), "is not what")):
    folder, files = bundle(f"bundle-{len(ran)}")
    spoil(folder)
    refused(what, folder, files, said)

for what, more, said in (("another machine's token", {"machine": "bob"}, "as the machine alice"), ("a token that reaches more than a member", {"held": False}, "one member's own"),
                         ("a server that is not there", {"url": "http://127.0.0.1:9"}, "no answer")):
    folder, files = bundle(f"bundle-{len(ran)}", **more)
    refused(what, folder, files, said)
    check(f"sign-ins: {what}: the bundle is left as it was", (folder / "client.token").is_file())
folder, files = bundle(f"bundle-{len(ran)}")
del BOARD[files["client.token"]]
refused("an ended token", folder, files, "as the machine alice")
folder, files = bundle(f"bundle-{len(ran)}")
ANSWER["as"] = 302
SEEN.clear()
rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply")
check("sign-ins: a redirect is not followed with the token", rc == 1 and len(SEEN) == 1 and tree(h) == empty, (rc, out, [p for p, _ in SEEN]))
ANSWER.clear()

folder, files = bundle("first")
SEEN.clear()
rc, out = run(h, *create("alice"), "--signins", str(folder))
check("sign-ins: the plan asks the server nothing, changes nothing and keeps the bundle", rc == 0 and not SEEN and tree(h) == empty and folder.is_dir(), (rc, out))
check("sign-ins: the plan shows no secret", not secret_in(out, files), out)
rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply", FAKE_FAULT="fail:virt-install")
check("sign-ins: a create that fails leaves no VM, keeps the bundle and says the sign-ins are live",
      rc == 1 and tree(h) == empty and (folder / "client.token").is_file() and "still live" in out and "revoke --machine alice" in out, (rc, out))
rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply")
vm = h / "var/lib/stackshot-vm/alice"
check("sign-ins: create succeeds and deletes the bundle", rc == 0 and not folder.exists(), (rc, out))
check("sign-ins: create shows no secret, and starts no command with one", not secret_in(out + calls(h), files), out)
got = seeded(vm)
check("sign-ins: the guest is given the token, the address and both keys, the account's own alone",
      {f: (s["content"], s["owner"], s["permissions"], s["defer"]) for f, s in got.items()} == {f: (line + "\n", "member:member", "0600", True) for f, line in files.items()}, sorted(got))
check("sign-ins: the host keeps the token and the address, root's alone",
      [((vm / f).read_text().strip(), mode(vm / f)) for f in ("client.token", "client.url")] == [(files[f], 0o600) for f in ("client.token", "client.url")])
check("sign-ins: the host keeps no key outside the seed", not list(vm.rglob("*.key")) or all(p.name in ("tls.key", "relay.key") for p in vm.rglob("*.key")))


def held_back(what, *args, said="revoke --machine alice"):
    was, running, seen = tree(h), known(h), len(calls(h))
    rc, out = run(h, *args, "--apply")
    check(f"sign-ins: {what} is refused, and the VM stays as it is",
          rc == 1 and said in out and tree(h) == was and known(h) == running and not re.search(r"virsh .*(shutdown|destroy|undefine)", calls(h)[seen:]), (rc, out))
    check(f"sign-ins: {what}: the refusal shows no secret", not secret_in(out, files), out)


held_back("remove while the server takes them", "remove", "alice")
held_back("rebuild while the server takes them", "rebuild", "alice", "--image", str(image))
ANSWER["as"] = 401
held_back("remove on a 401 that is not the server's", "remove", "alice")
ANSWER["as"] = 500
held_back("remove on a server that fails", "remove", "alice")
ANSWER.clear()
(vm / "client.url").write_text("http://127.0.0.1:9\n")
held_back("remove with no server to ask", "remove", "alice", said="no answer")
(vm / "client.url").write_text(URL + "\n")
second, files_2 = bundle("second")
held_back("rebuild with new sign-ins while the old are live", "rebuild", "alice", "--image", str(image), "--signins", str(second))
rc, out = run(h, "remove", "alice")
check("sign-ins: the plan of a remove says what it waits for", rc == 0 and "refuse" in out and vm.is_dir(), out)

del BOARD[files["client.token"]]
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--signins", str(second), "--apply", FAKE_FAULT="fail:qemu-img convert")
check("sign-ins: a rebuild that fails keeps the new bundle", rc == 1 and (second / "client.token").is_file(), (rc, out))
held_back("remove after that failed rebuild, the new ones being live", "remove", "alice")
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--signins", str(second), "--apply")
check("sign-ins: the same rebuild run again succeeds", rc == 0 and not second.exists(), (rc, out))
got = seeded(vm)
check("sign-ins: the rebuilt guest is given the new ones, and nothing of the old",
      {f: s["content"].strip() for f, s in got.items()} == files_2 and not secret_in((vm / "user-data").read_text(), files), sorted(got))
check("sign-ins: the host keeps the new token", (vm / "client.token").read_text().strip() == files_2["client.token"])
del BOARD[files_2["client.token"]]
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("sign-ins: a rebuild without new ones, the old being ended, leaves none", rc == 0 and not seeded(vm) and not (vm / "client.token").exists() and not (vm / "client.url").exists(), (rc, out))

third, files_3 = bundle("third")
rc, out = run(h, "rebuild", "alice", "--image", str(image), "--signins", str(third), "--apply")
check("sign-ins: a VM without them is given them by a rebuild", rc == 0 and seeded(vm) and not third.exists(), (rc, out))
(vm / "client.token").chmod(0o644)
gone = host("signins-moved")
shutil.copytree(vm, gone / "var/lib/stackshot-vm/alice")
(gone / "var/lib/stackshot-vm").chmod(0o755); (gone / "var/lib/stackshot-vm/alice").chmod(0o711)
rc, out = run(gone, "adopt", "alice", "--apply")
check("sign-ins: adopt makes the kept token root's alone again", rc == 0 and f"{gone / 'var/lib/stackshot-vm/alice/client.token'}" in calls(gone), (rc, out, calls(gone)))
(vm / "client.token").chmod(0o600)
SEEN.clear()
rc, out = run(h, "remove", "alice", "--moved", "--apply")
check("sign-ins: the copy left behind by a move is removed with them live", rc == 0 and not vm.exists() and not SEEN and "stay live" in out, (rc, out))

folder, files = bundle("last")
h = host("signins-removed")
empty = tree(h)
rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply")
del BOARD[files["client.token"]]
rc2, out2 = run(h, "remove", "alice", "--apply")
check("sign-ins: once they are ended the VM is removed, and the host is as before", (rc, rc2) == (0, 0) and tree(h) == empty, (out, out2, tree(h)))

# one of client.url and client.token never stays for the other's sake
import importlib.util
_spec = importlib.util.spec_from_file_location("vm_create_cut", CREATE)
cut = importlib.util.module_from_spec(_spec); sys.modules["vm_create_cut"] = cut; _spec.loader.exec_module(cut)
_unlink, _iterdir = pathlib.Path.unlink, pathlib.Path.iterdir


def no_url(path, *a, **k):
    if path.name == "client.url":
        raise OSError(5, "it stays")
    return _unlink(path, *a, **k)


def both(name):
    folder = tmp / name
    folder.mkdir()
    for f in ("client.url", "client.token", "vm.json"):
        (folder / f).write_text("x\n")
    return folder


def stopped_at_the_address(call, *a):
    pathlib.Path.unlink, pathlib.Path.iterdir = no_url, lambda p: iter(sorted(_iterdir(p), reverse=True))      # the address listed first
    try:
        call(*a)
    except OSError:
        pass
    finally:
        pathlib.Path.unlink, pathlib.Path.iterdir = _unlink, _iterdir


folder = both("cut-keep")
stopped_at_the_address(cut.run_step, cut.Step("signins", folder), None, None)
check("sign-ins: what is cut off while removing the two files has removed the token", not (folder / "client.token").exists(), list(folder.iterdir()))
folder = both("cut-remove")
stopped_at_the_address(cut.remove_folder, folder)
check("sign-ins: a removal of the folder that is cut off has removed the token before the address", not (folder / "client.token").exists() and (folder / "vm.json").is_file(), list(folder.iterdir()))
folder, files = bundle("cut-spent")
stopped_at_the_address(cut.spent, files, folder)
check("sign-ins: a file of the bundle that stays does not keep the others", sorted(p.name for p in folder.iterdir()) == ["client.url"], list(folder.iterdir()))

folder, files = bundle("by-hand")
h = host("signins-by-hand")
rc, out = run(h, *create("alice"), "--signins", str(folder), "--apply")
vm = h / "var/lib/stackshot-vm/alice"
(vm / "client.token").unlink()
for f in (".client.token.new", ".client.url.new"):
    (vm / f).write_text("x\n")
rc2, out2 = run(h, "rebuild", "alice", "--image", str(image), "--apply")
check("sign-ins: a rebuild after the token was deleted by hand leaves no address and no half-written file",
      (rc, rc2) == (0, 0) and not [p.name for p in vm.iterdir() if "client." in p.name], (out, out2, sorted(p.name for p in vm.iterdir())))

# a VM made with --no-keys takes no sign-ins: they are credential files the account reads
folder, files = bundle("keyless-signins")
h = host("signins-keyless")
before = tree(h)
rc, out = run(h, *create("alice"), "--no-keys", "--signins", str(folder), "--apply")
check("sign-ins: create --no-keys refuses --signins, makes nothing and keeps the bundle",
      rc != 0 and "--no-keys cannot be combined with --signins" in out and tree(h) == before and (folder / "client.token").is_file(), (rc, out))
rc, out = run(h, *create("alice"), "--no-keys", "--apply")
rc2, out2 = run(h, "rebuild", "alice", "--image", str(image), "--signins", str(folder), "--apply")
check("sign-ins: a rebuild of a --no-keys VM refuses --signins and keeps the bundle",
      rc == 0 and rc2 != 0 and "takes no --signins" in out2 and (folder / "client.token").is_file()
      and not (h / "var/lib/stackshot-vm/alice/client.token").exists(), (out, out2))

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
_scratch.cleanup()
sys.exit(1 if fails else 0)
