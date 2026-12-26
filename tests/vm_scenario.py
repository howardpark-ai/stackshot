#!/usr/bin/env python3
"""Scenario test for vm/create.py, the command that makes, rebuilds and removes a user's virtual machine. No VM is started and nothing
outside a scratch folder is touched: the command runs against a scratch host root, with stand-ins for virsh, virt-install, qemu-img,
genisoimage, systemctl, nft and ip on PATH. Booting the machine and what its guest can reach are checked by vm/test/host-job.sh.

Covers: the printed plan against tests/vm_plan.golden (UPDATE_GOLDEN=1 rewrites it) and that printing changes nothing; the refusals
(a host not marked, a name in use, a rebuild without the data disk, a VM this command did not make); create then remove leaves the host
root as it was; a create that fails half way leaves nothing; only create formats the data disk, on the host, and the guest is told to format nothing; a rebuild replaces the system disk only; a folder copied to another host is adopted there; the seed files, which
`cloud-init schema` reads too where cloud-init is installed; the disks' and keys' file modes; a rebuild shuts the guest down or refuses; one changing
command at a time; a record that names another folder, and unreadable host networks, are refused.

    tests/run-suite vm   → exit 0 / 1"""
import fcntl, hashlib, ipaddress, json, os, pathlib, re, shutil, subprocess, sys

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

# one stand-in for every host tool: what virsh knows is a folder of marker files, and each call is logged
FAKE = f"#!{sys.executable}\n" + r'''
import os, pathlib, sys
name, args, state = os.path.basename(sys.argv[0]), sys.argv[1:], pathlib.Path(os.environ["FAKE_STATE"])
with open(state / "calls", "a") as f: f.write(name + " " + " ".join(args) + "\n")
if os.environ.get("FAKE_FAILS") == name: sys.exit(9)
dom, net = lambda n: state / ("dom-" + n), lambda n: state / ("net-" + n)
if name == "ip": print(os.environ.get("FAKE_ROUTES", "[]"))
elif name == "mkfs.ext4": (state / "rawmode").write_text(oct(os.stat(args[-1]).st_mode & 0o777))
elif name == "virt-install": dom(args[args.index("--name") + 1]).write_text("running")
elif name == "qemu-img": pathlib.Path(args[-1] if args[0] == "convert" else args[-2]).write_text("disk") if args[0] != "resize" else None
elif name == "genisoimage": pathlib.Path(args[args.index("-output") + 1]).write_text("iso")
elif name == "virsh":
    verb, n = args[2], args[3]
    if verb == "net-define": net(pathlib.Path(n).read_text().split("<name>")[1].split("<")[0]).write_text("")
    elif verb in ("dominfo", "domstate", "destroy", "shutdown", "undefine", "start"):
        if not dom(n).exists(): sys.exit(1)
        if verb == "domstate": print(dom(n).read_text())
        elif verb == "destroy": dom(n).write_text("shut off")
        elif verb == "shutdown" and not os.environ.get("FAKE_DEAF"): dom(n).write_text("shut off")
        elif verb == "start": dom(n).write_text("running")
        elif verb == "undefine": dom(n).unlink()
    elif verb.startswith("net-"):
        if not net(n).exists(): sys.exit(1)
        if verb == "net-undefine": net(n).unlink()
'''
for tool in ("virsh", "virt-install", "qemu-img", "mkfs.ext4", "genisoimage", "systemctl", "nft", "ip"):
    p = tmp / "bin" / tool
    p.write_text(FAKE); p.chmod(0o755)

image = tmp / "image.img"; image.write_text("image")
pub = tmp / "key.pub"; pub.write_text("ssh-ed25519 AAAAexample operator\n")


def host(name, mark=True):
    root = tmp / name; (tmp / f"{name}-fake").mkdir()
    for d in ("etc/stackshot-vm", "etc/systemd/system", "var/lib"): (root / d).mkdir(parents=True)     # what every Linux host has, and the mark's folder
    if mark: (root / "etc/stackshot-vm/host").write_text("")
    return root


def run(root, *args, **extra):
    env = {**os.environ, "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(tmp / f"{root.name}-fake"), **extra}
    r = subprocess.run([sys.executable, CREATE, *args, "--host-root", str(root)], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p != root / "etc/stackshot-vm/lock")     # the command's lock file stays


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


# 1. the plan
h = host("plan")
before = tree(h)
rc, out = run(h, *create("alice"))
check("plan mode exits 0", rc == 0, out)
check("plan mode changes nothing on the host", tree(h) == before, tree(h))
check("plan mode runs no changing command", not [c for c in calls(h).splitlines()
                                                  if c.split()[0] not in ("virsh", "ip") or c.split()[3:4] not in (["dominfo"], ["net-info"]) and c.split()[0] == "virsh"], calls(h))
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
      next((f"line {i + 1}: {a!r} != {b!r}" for i, (a, b) in enumerate(zip(got.splitlines(), want.splitlines())) if a != b), "lengths differ"))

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
check("libvirt requires the rules' unit", "Requires=stackshot-vm-alice-firewall.service" in dropin.read_text())

check("both disks are the host user's alone", [mode(vm / f) for f in ("os.qcow2", "data.qcow2")] == [0o600, 0o600], [oct(mode(vm / f)) for f in ("os.qcow2", "data.qcow2")])
check("... and so is the raw data disk while it is formatted", (tmp / "life-fake/rawmode").read_text() == "0o600", (tmp / "life-fake/rawmode").read_text())
check("the state folder and the VM's keep the modes the hypervisor walks", (mode(vm.parent), mode(vm)) == (0o755, 0o711))

# 4. the seed
ud = (vm / "user-data").read_text()
data = json.loads(ud.split("\n", 1)[1])
users = {u["name"]: u for u in data["users"]}
check("user-data is cloud-config", ud.startswith("#cloud-config\n"))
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
        check(f"cloud-init schema accepts {name}", r.returncode == 0, r.stdout + r.stderr)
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
check("remove leaves the host as before", tree(h) == before and not list((tmp / "life-fake").glob("*-*")), tree(h))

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
check("... and leaves the host as before", tree(h) == before and not list((tmp / "half-fake").glob("*-*")), tree(h))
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
rc, out = run(dst, "adopt", "alice", "--apply", FAKE_ROUTES='[{"dst": "11.88.0.0/24", "dev": "eth0"}]')
check("adopt succeeds", rc == 0, out)
check("adopt makes the disks, the keys and the record the host user's alone",
      all(mode(vm / f) == 0o600 for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.key", "relay.key", "user-data", "vm.json")))
check("adopt formats nothing", not formats(dst), formats(dst))
rules = (vm / "firewall.nft").read_text()
check("the rules block the new host's networks, not the old one's", "11.88.0.0/24" in rules and "11.77.0.0/24" not in rules, rules)
check("adopt leaves the disks, the keys and the record as they came",
      kept == sorted((p.name, p.read_bytes()) for p in vm.iterdir() if p.name not in ("firewall.nft", "network.xml")))
rc, out = run(dst, "adopt", "alice")
check("a VM this host has already is refused", rc == 1 and "already" in out, out)

# a record says which VM it is, and has to say its folder's name: every path and every virsh call is made from it
h = host("renamed")
run(h, *create("alice"), "--apply")
shutil.copytree(h / "var/lib/stackshot-vm/alice", h / "var/lib/stackshot-vm/bob")
for verb in (["remove", "bob"], ["rebuild", "bob", "--image", str(image)], ["adopt", "bob"]):
    rc, out = run(h, *verb, "--apply")
    check(f"{verb[0]} of a folder whose record names another VM is refused", rc == 1 and "records the VM alice" in out
          and (h / "var/lib/stackshot-vm/alice/data.qcow2").is_file() and (tmp / "renamed-fake/dom-alice").read_text() == "running", out)

# 8. the test-VM script's disk checks, which run before it writes anything (a stand-in df answers)
TESTVM = os.path.join(STACK, "vm", "test", "testvm.sh")
(tmp / "dfbin").mkdir()
df = tmp / "dfbin" / "df"
df.write_text(f"#!{sys.executable}\nimport os, sys\nfree = os.environ.get('FAKE_FREE_' + ('BACKING' if sys.argv[-1] == '/srv/drive' else 'TMP'), '')\n"
              "if not free: sys.exit(1)\nprint('Filesystem 1024-blocks Used Available Capacity Mounted')\nprint('d 1 1', int(free) * 1048576, '1% /')\n")
df.chmod(0o755)


RUNS = tmp / "runs"; RUNS.mkdir()      # the script counts the runs in this folder, not the ones up on the machine under test


def preflight(tmp_free, drive_free, **settings):
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("TESTVM_")},
           "PATH": f"{tmp / 'dfbin'}{os.pathsep}{os.environ['PATH']}", "TESTVM_BACKING": "/srv/drive", "TESTVM_ROOT": str(RUNS),
           "FAKE_FREE_TMP": tmp_free, "FAKE_FREE_BACKING": drive_free, **settings}
    r = subprocess.run(["bash", TESTVM, "--check", "vm/test/host-job.sh"], env=env, capture_output=True, text=True, timeout=60)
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

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
_scratch.cleanup()
sys.exit(1 if fails else 0)
