#!/usr/bin/env python3
"""vm/create.py — a virtual machine for one user on a libvirt host: create it, rebuild its system disk, remove it, or take in one moved here. Stdlib only.

    vm/create.py create  NAME --image FILE --server IP:PORT --maint-key FILE.pub [--apply]
    vm/create.py rebuild NAME --image FILE [--shutdown-wait SECONDS] [--apply]
    vm/create.py remove  NAME [--apply]
    vm/create.py adopt   NAME [--apply]        a VM whose folder was copied here from another host

Without --apply the command prints its plan and changes nothing. docs/user-vm.md says what the host needs and what the guest may reach."""
import argparse, fcntl, ipaddress, json, os, re, secrets, shutil, subprocess, sys, time
from dataclasses import asdict, dataclass
from pathlib import Path

MEMBER, MAINT = "member", "maint"         # the guest's two accounts: the one that runs everything, and the operator's
MEMBER_UID, MAINT_UID = 2000, 2001        # fixed, so the files on the data disk keep their owner across a rebuilt system disk
DATA_SERIAL, DATA_LABEL = "stackshot-data", "stackshot-home"
GUEST_DIR = "/etc/stackshot-vm"
LISTEN_PORT = 8443                        # the guest's HTTPS listener, the one thing forwarded to it
FORWARD_BASE = 24000
VM_RANGE = "10.231.0.0/16"                # every VM's own network is one /24 of it, by its index
VIRSH = ["virsh", "-c", "qemu:///system"]
# never reachable from a guest, whatever the host routes: every range the standard library calls private (private-use, loopback,
# link-local and the other special ones), so that this file names no network of anyone's, and the two it leaves out: shared address
# space (overlay networks use it) and multicast
BLOCKED = (*ipaddress.IPv4Address._constants._private_networks, *map(ipaddress.ip_network, ("100.64.0.0/10", "192.0.0.0/24", "224.0.0.0/4")))


class Refused(Exception):
    pass


@dataclass
class Spec:
    """what one VM was made from; kept as <state>/NAME/vm.json, which is also the mark that this command made the VM"""
    name: str
    index: int
    server: str
    port: int
    server_name: str
    maint_key: str
    cpus: int
    memory: int
    os_disk: int
    data_disk: int
    forward_port: int
    dns: list

    @property
    def subnet(self): return ipaddress.ip_network(f"10.231.{self.index}.0/24")
    @property
    def gateway(self): return f"10.231.{self.index}.1"
    @property
    def guest(self): return f"10.231.{self.index}.2"
    @property
    def mac(self): return f"52:54:00:23:{self.index:02x}:02"
    @property
    def bridge(self): return f"ssvm{self.index}"
    @property
    def network(self): return f"ssvm-{self.name}"
    @property
    def table(self): return "ssvm_" + self.name.replace("-", "_")
    @property
    def unit(self): return f"stackshot-vm-{self.name}-firewall.service"


class Host:
    """the host's paths, all under one root ('/' outside the tests)"""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.state = self.root / "var/lib/stackshot-vm"
        self.mark = self.root / "etc/stackshot-vm/host"
        self.units = self.root / "etc/systemd/system"
        self.logs = self.root / "var/log/libvirt/qemu"

    def vm(self, name): return self.state / name
    def record(self, name): return self.vm(name) / "vm.json"
    def dropins(self, unit): return [self.units / f"{daemon}.service.d/{unit.removesuffix('.service')}.conf" for daemon in ("libvirtd", "virtqemud")]


def capture(argv):
    """(exit code, stdout) of a read-only probe; a command that is not installed counts as a failed one"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except OSError:
        return 127, ""
    return r.returncode, r.stdout


def linked_subnets(host_bridge=""):
    """the IPv4 networks the host is directly on, other than this command's own bridges"""
    rc, out = capture(["ip", "-j", "-4", "route", "show", "scope", "link"])
    try:
        rows = json.loads(out) if rc == 0 else None
    except ValueError:
        rows = None
    if rows is None:                         # without them the rules would leave the host's own networks open to the guest
        raise Refused(f"cannot read the host's networks (`ip route` exit {rc})")
    found = []
    for row in rows:
        dst = row.get("dst", "")
        if dst and dst != "default" and not str(row.get("dev", "")).startswith("ssvm"):
            found.append(ipaddress.ip_network(dst, strict=False))
    return found


# ---- the files -------------------------------------------------------------------------------------------------------

def user_data(spec, cert, key, relay_key):
    """cloud-init user-data; written as JSON, which is YAML too"""
    def secret(path, content, mode):
        return {"path": f"{GUEST_DIR}/{path}", "content": content, "owner": f"root:{MEMBER}", "permissions": mode, "defer": True}

    files = [secret("tls.crt", cert, "0644"), secret("tls.key", key, "0640"), secret("relay.key", relay_key, "0640")]
    if spec.server_name:
        files.append({"path": "/etc/hosts", "content": f"{spec.server} {spec.server_name}\n", "append": True})
    data = {
        "ssh_pwauth": False,
        "disable_root": True,
        "users": [
            {"name": MEMBER, "uid": str(MEMBER_UID), "shell": "/bin/bash", "lock_passwd": True},
            {"name": MAINT, "uid": str(MAINT_UID), "homedir": f"/var/lib/{MAINT}", "shell": "/bin/bash", "lock_passwd": True,
             "sudo": "ALL=(ALL) NOPASSWD:ALL", "ssh_authorized_keys": [spec.maint_key]},
        ],
        # the guest only mounts the data disk, and never gets fs_setup: cloud-init runs it again on every new system disk, and with
        # partition "none" it formats over an existing filesystem whatever "overwrite" says.
        # No nofail: a disk that cannot be mounted fails the boot
        "mounts": [[f"LABEL={DATA_LABEL}", "/home", "ext4", "defaults", "0", "2"]],
        "write_files": files,
    }
    return "#cloud-config\n" + json.dumps(data, indent=1) + "\n"


def meta_data(spec):
    return json.dumps({"instance-id": spec.name, "local-hostname": spec.name}) + "\n"


def network_config(spec):
    """a fixed address, so the host runs no DHCP or DNS service the guest could reach"""
    return json.dumps({"version": 2, "ethernets": {"lan": {
        "match": {"macaddress": spec.mac}, "set-name": "lan0", "addresses": [f"{spec.guest}/24"],
        "routes": [{"to": "default", "via": spec.gateway}], "nameservers": {"addresses": spec.dns}}}}, indent=1) + "\n"


def network_xml(spec):
    """forward mode 'open': libvirt adds no rule of its own, so the table below is the whole policy"""
    return (f"<network>\n  <name>{spec.network}</name>\n  <forward mode='open'/>\n"
            f"  <bridge name='{spec.bridge}' stp='off' delay='0'/>\n  <dns enable='no'/>\n"
            f"  <ip address='{spec.gateway}' netmask='255.255.255.0'/>\n</network>\n")


def firewall(spec, linked):
    blocked = ", ".join(str(n) for n in ipaddress.collapse_addresses([*BLOCKED, *linked]))
    br, guest, server = spec.bridge, spec.guest, f"ip daddr {spec.server} tcp dport {spec.port}"
    return f"""table inet {spec.table}
delete table inet {spec.table}
table inet {spec.table} {{
    set blocked4 {{
        type ipv4_addr
        flags interval
        elements = {{ {blocked} }}
    }}
    chain input {{
        type filter hook input priority filter - 5; policy accept;
        iifname != "{br}" return
        ct state established,related accept
        ip saddr {guest} {server} accept
        drop
    }}
    chain forward {{
        type filter hook forward priority filter - 5; policy accept;
        iifname "{br}" jump from_guest
        oifname "{br}" jump to_guest
    }}
    chain from_guest {{
        meta nfproto != ipv4 drop
        ip saddr != {guest} drop
        ct state established,related accept
        {server} accept
        ip daddr @blocked4 drop
        accept
    }}
    chain to_guest {{
        ct state established,related accept
        ip saddr {spec.server} ip daddr {guest} tcp dport {LISTEN_PORT} ct status dnat accept
        drop
    }}
    chain prerouting {{
        type nat hook prerouting priority dstnat; policy accept;
        iifname != "{br}" ip saddr {spec.server} fib daddr type local tcp dport {spec.forward_port} dnat ip to {guest}:{LISTEN_PORT}
    }}
    chain postrouting {{
        type nat hook postrouting priority srcnat; policy accept;
        ip saddr {guest} oifname != "{br}" masquerade
    }}
}}
"""


def unit_file(spec, rules):
    return f"""[Unit]
Description=Firewall rules of the VM {spec.name}
Before=libvirtd.service virtqemud.service virtnetworkd.service
After=nftables.service
PartOf=nftables.service
ReloadPropagatedFrom=nftables.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f {rules}
ExecReload=/usr/sbin/nft -f {rules}
ExecStop=-/usr/sbin/nft delete table inet {spec.table}

[Install]
WantedBy=multi-user.target
"""


def dropin(spec):
    # fail closed: a host whose rules did not load starts no libvirt, so no guest runs without them
    return f"[Unit]\nRequires={spec.unit}\nAfter={spec.unit}\n"


# ---- steps: what a plan is made of -----------------------------------------------------------------------------------

@dataclass
class Step:
    kind: str                 # dir | write | run | require | stop | keys | seed | delete | prune
    what: object              # a path, or an argv
    content: str = ""
    mode: int = 0o644
    when: list = None         # run only if this probe succeeds
    may_fail: bool = False    # for stopping what may be stopped already

    def show(self):
        if self.kind == "run":
            note = f"   [if: {' '.join(self.when)}]" if self.when else "   [may fail]" if self.may_fail else ""
            return f"run    {' '.join(map(str, self.what))}{note}"
        if self.kind == "require":
            return f"check  {' '.join(self.what)}   [must {f'say {self.content!r}' if self.content else 'fail'}]"
        if self.kind == "stop":
            return f"stop   {' '.join(self.what)}   [then wait up to {self.content} s for 'shut off', else refuse]"
        head = {"dir": f"mkdir  {self.what} ({self.mode:o})", "write": f"write  {self.what} ({self.mode:o})",
                "keys": f"keys   {self.what}: tls.crt, tls.key, relay.key (new, mode 600; kept if present)",
                "seed": f"write  {self.what}/user-data (600)", "delete": f"delete {self.what}",
                "prune": f"delete {self.what}   [if empty]"}[self.kind]
        return "\n".join([head, *("    | " + line for line in self.content.splitlines())])


def run_step(step, spec):
    if step.kind == "run":
        argv = [str(a) for a in step.what]
        if step.when and capture(step.when)[0] != 0:
            return
        r = subprocess.run(argv, stdin=subprocess.DEVNULL)
        if r.returncode and not step.may_fail:
            raise Refused(f"failed ({r.returncode}): {' '.join(argv)}")
        return
    if step.kind == "require":               # nothing under a guest is deleted or rewritten until libvirt says it is stopped or gone
        rc, out = capture(step.what)
        if (out.strip() != step.content or rc != 0) if step.content else rc == 0:
            raise Refused(f"check failed: {' '.join(step.what)}")
        return
    if step.kind == "stop":                  # the guest writes out what it holds: it is asked to stop, and never cut off
        state = lambda: capture([*VIRSH, "domstate", spec.name])[1].strip()
        if state() == "shut off":
            return
        subprocess.run(step.what, stdin=subprocess.DEVNULL)
        end = time.monotonic() + int(step.content)
        while state() != "shut off":
            if time.monotonic() >= end:
                raise Refused(f"{spec.name} did not stop in {step.content} s, so nothing was rebuilt. Stop it from inside, or, accepting the loss "
                              f"of what it has not written yet, `virsh -c qemu:///system destroy {spec.name}`; then run rebuild again")
            time.sleep(1)
        return
    path = Path(step.what)
    if step.kind == "dir":
        if not path.is_dir():                  # a folder that was here keeps its mode
            path.mkdir(parents=True)
            path.chmod(step.mode)
    elif step.kind == "write":
        write(path, step.content, step.mode)
    elif step.kind == "keys":
        if not (path / "tls.crt").is_file():
            r = subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                                "-days", "3650", "-subj", f"/CN={spec.name}", "-addext", f"subjectAltName=DNS:{spec.name},IP:{spec.guest}",
                                "-keyout", str(path / "tls.key"), "-out", str(path / "tls.crt")], capture_output=True, text=True)
            if r.returncode:
                raise Refused(f"openssl failed: {r.stderr.strip()[-300:]}")
            (path / "tls.key").chmod(0o600)
            write(path / "relay.key", secrets.token_urlsafe(32) + "\n", 0o600)
    elif step.kind == "seed":
        read = lambda f: (path / f).read_text()
        write(path / "user-data", user_data(spec, read("tls.crt"), read("tls.key"), read("relay.key")), 0o600)
    elif step.kind == "delete":
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    elif step.kind == "prune":
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def write(path, content, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        os.fchmod(fd, mode)
        f.write(content)


# ---- the plans ---------------------------------------------------------------------------------------------------

def disk_steps(spec, directory, image):
    """the system disk from the image, and the seed cloud-init reads on its first boot"""
    osdisk, seed = directory / "os.qcow2", directory / "seed.iso"
    placeholder = user_data(spec, "<tls.crt>\n", "<tls.key>\n", "<relay.key>\n")
    return [
        Step("run", ["qemu-img", "convert", "-O", "qcow2", image, osdisk]),
        Step("run", ["qemu-img", "resize", "-q", osdisk, f"{spec.os_disk}G"]),
        Step("write", directory / "meta-data", meta_data(spec)),
        Step("write", directory / "network-config", network_config(spec)),
        Step("seed", directory, placeholder),
        Step("run", ["genisoimage", "-quiet", "-output", seed, "-volid", "cidata", "-joliet", "-rock",
                     directory / "user-data", directory / "meta-data", directory / "network-config"]),
        private(osdisk, seed),
    ]


def private(*files):
    """the host user's alone: the disks and the keys, whatever mode they arrived or were made with"""
    return Step("run", ["chmod", "600", *files])


def data_disk_steps(spec, directory):
    """the blank data disk, formatted here and nowhere else: by create, in a folder it has just made"""
    raw, disk = directory / "data.raw", directory / "data.qcow2"
    return [
        Step("run", ["qemu-img", "create", "-q", "-f", "raw", raw, f"{spec.data_disk}G"]),
        Step("run", ["mkfs.ext4", "-q", "-F", "-L", DATA_LABEL, "-E", "root_owner=0:0", raw]),
        Step("run", ["qemu-img", "convert", "-f", "raw", "-O", "qcow2", raw, disk]),
        private(disk),
        Step("delete", raw),
    ]


def create_plan(host, spec, image, linked):
    d = host.vm(spec.name)
    return [
        Step("dir", host.state, mode=0o755),                        # set outright: a root shell's umask could shut the hypervisor out
        Step("dir", d, mode=0o711),                                  # the hypervisor's user walks through it, and lists nothing
        Step("write", host.record(spec.name), json.dumps(asdict(spec), indent=1) + "\n", 0o600),
        Step("keys", d),
        *disk_steps(spec, d, image),
        *data_disk_steps(spec, d),
        *host_plan(host, spec, linked),
    ]


def host_plan(host, spec, linked):
    """what this host holds around the VM's folder: the rules, their unit, the network and the domain. All of it is made from the
    record and from this host's own networks, so none of it moves with the folder"""
    d, rules = host.vm(spec.name), host.vm(spec.name) / "firewall.nft"
    steps = [
        Step("write", rules, firewall(spec, linked), 0o600),
        Step("write", host.units / spec.unit, unit_file(spec, rules)),
    ]
    for f in host.dropins(spec.unit):
        steps += [Step("dir", f.parent, mode=0o755), Step("write", f, dropin(spec))]
    steps += [
        Step("run", ["systemctl", "daemon-reload"]),
        Step("run", ["systemctl", "enable", "--now", spec.unit]),     # the rules are in place before the bridge is
        Step("write", d / "network.xml", network_xml(spec)),
        Step("run", [*VIRSH, "net-define", d / "network.xml"]),
        Step("run", [*VIRSH, "net-autostart", spec.network]),
        Step("run", [*VIRSH, "net-start", spec.network]),
        Step("run", ["virt-install", "--connect", "qemu:///system", "--name", spec.name, "--memory", spec.memory, "--vcpus", spec.cpus,
                     "--import", "--osinfo", "detect=on,require=off",
                     "--disk", f"path={d / 'os.qcow2'},bus=virtio",
                     "--disk", f"path={d / 'data.qcow2'},bus=virtio,serial={DATA_SERIAL}",
                     "--disk", f"path={d / 'seed.iso'},device=cdrom",
                     "--network", f"network={spec.network},model=virtio,mac={spec.mac}",
                     "--graphics", "none", "--noautoconsole", "--autostart"]),
    ]
    return steps


def undo_adopt_plan(host, spec):
    """the removal without the folder: a VM that was moved here is never deleted by a failed adopt"""
    return [s for s in remove_plan(host, spec) if not (s.kind in ("delete", "prune") and s.what in (host.vm(spec.name), host.state))]


def rebuild_plan(host, spec, image, wait):
    return [
        Step("stop", [*VIRSH, "shutdown", spec.name], str(wait)),
        *disk_steps(spec, host.vm(spec.name), image),                # the data disk is in none of these
        private(host.vm(spec.name) / "data.qcow2"),
        Step("run", [*VIRSH, "start", spec.name]),
    ]


def remove_plan(host, spec):
    probe = lambda *a: [*VIRSH, *a]
    steps = [
        Step("run", probe("destroy", spec.name), may_fail=True),
        Step("run", probe("undefine", spec.name, "--nvram"), when=probe("dominfo", spec.name)),
        Step("require", probe("dominfo", spec.name)),
        Step("run", probe("net-destroy", spec.network), may_fail=True),
        Step("run", probe("net-undefine", spec.network), when=probe("net-info", spec.network)),
    ]
    # the drop-ins go first: while libvirt requires the unit, stopping the unit would stop libvirt
    for f in host.dropins(spec.unit):
        steps += [Step("delete", f), Step("prune", f.parent)]
    steps += [
        Step("run", ["systemctl", "daemon-reload"]),
        Step("run", ["systemctl", "disable", "--now", spec.unit], when=["test", "-f", str(host.units / spec.unit)]),
        Step("delete", host.units / spec.unit),
        Step("run", ["systemctl", "daemon-reload"]),
        Step("delete", host.logs / f"{spec.name}.log"),
        Step("delete", host.vm(spec.name)),                          # disks, keys and the record, last
        Step("prune", host.state),
    ]
    return steps


# ---- refusals ----------------------------------------------------------------------------------------------------------

def check_host(host):
    if not host.mark.is_file():
        raise Refused(f"this host is not marked as a VM host: {host.mark} does not exist (docs/user-vm.md)")


def check_apply(tools):
    missing = [t for t in tools if not shutil.which(t)]
    if missing:
        raise Refused(f"not installed: {', '.join(missing)}")


def load(host, name):
    try:
        spec = Spec(**json.loads(host.record(name).read_text()))
    except FileNotFoundError:
        raise Refused(f"no VM named {name} was made by this command ({host.record(name)} does not exist)") from None
    if spec.name != name:                    # every path and every virsh call below is made from the record's name
        raise Refused(f"{host.record(name)} records the VM {spec.name}, not {name}")
    return spec


def lock_host(host):
    """one changing command at a time on a host: two could take one name or index, or remove each other's disks. Root's alone, so no
    other account can hold it"""
    f = os.fdopen(os.open(host.mark.parent / "lock", os.O_WRONLY | os.O_CREAT, 0o600), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise Refused("another vm command is changing this host; run this again when it has ended") from None
    return f


def new_spec(host, a):
    if host.vm(a.name).exists() or capture([*VIRSH, "dominfo", a.name])[0] == 0 or capture([*VIRSH, "net-info", f"ssvm-{a.name}"])[0] == 0:
        raise Refused(f"the name {a.name} is in use")
    others = [load(host, p.name) for p in sorted(host.state.glob("*")) if (p / "vm.json").is_file()]
    taken = {s.index for s in others}
    index = a.index if a.index is not None else next((i for i in range(1, 255) if i not in taken), None)
    if index is None or not 1 <= index <= 254 or index in taken:
        raise Refused(f"index {index} is not free (1 to 254, one for each VM)")
    address, sep, port = a.server.rpartition(":")
    try:
        address, port = str(ipaddress.IPv4Address(address)), int(port)
        dns = [str(ipaddress.IPv4Address(d)) for d in (a.dns or ["1.1.1.1", "9.9.9.9"])]
    except ValueError:
        raise Refused("--server is IPV4-ADDRESS:PORT and --dns an IPv4 address") from None
    if not 0 < port < 65536:
        raise Refused("--server is IPV4-ADDRESS:PORT")
    if ipaddress.ip_address(address) in ipaddress.ip_network(VM_RANGE):
        raise Refused(f"--server is inside the range the VMs use ({VM_RANGE})")
    if a.server_name and not re.fullmatch(r"[A-Za-z0-9.-]+", a.server_name):
        raise Refused("--server-name is a host name")
    try:
        key = Path(a.maint_key).read_text().strip()
    except OSError as e:
        raise Refused(f"--maint-key: {e}") from None
    if "\n" in key or not key.startswith(("ssh-", "ecdsa-", "sk-")):
        raise Refused("--maint-key is one SSH public key file")
    forward = a.port or FORWARD_BASE + index
    if forward in {s.forward_port for s in others}:
        raise Refused(f"port {forward} is forwarded to another VM")
    spec = Spec(a.name, index, address, port, a.server_name or "", key, a.cpus, a.memory, a.os_disk, a.data_disk, forward, dns)
    linked = linked_subnets()
    if any(n.overlaps(spec.subnet) for n in linked):
        raise Refused(f"the host is already on a network that overlaps {spec.subnet}; choose another --index")
    return spec, linked


def moved_spec(host, name):
    """the record of a folder copied from another host, checked against what this host holds already"""
    spec = load(host, name)
    if capture([*VIRSH, "dominfo", name])[0] == 0 or capture([*VIRSH, "net-info", spec.network])[0] == 0:
        raise Refused(f"{name} is defined on this host already")
    missing = [f for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.crt", "tls.key", "relay.key") if not (host.vm(name) / f).is_file()]
    if missing:
        raise Refused(f"not in {host.vm(name)}: {', '.join(missing)}")
    others = [load(host, p.name) for p in sorted(host.state.glob("*")) if p.name != name and (p / "vm.json").is_file()]
    if spec.index in {s.index for s in others} or spec.forward_port in {s.forward_port for s in others}:
        raise Refused(f"index {spec.index} or port {spec.forward_port} is another VM's here; the guest's address is set on its disks")
    linked = linked_subnets()
    if any(n.overlaps(spec.subnet) for n in linked):
        raise Refused(f"the host is already on a network that overlaps {spec.subnet}, the VM's own")
    return spec, linked


def image_of(a):
    if not Path(a.image).is_file():
        raise Refused(f"no image at {a.image}")
    return Path(a.image).resolve()


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="verb", required=True)
    for verb in ("create", "rebuild", "remove", "adopt"):
        s = sub.add_parser(verb)
        s.add_argument("name")
        s.add_argument("--apply", action="store_true", help="do it (without this the plan is printed and nothing changes)")
        s.add_argument("--host-root", default="/", help=argparse.SUPPRESS)     # the tests' stand-in for the host's file system
        if verb in ("create", "rebuild"):
            s.add_argument("--image", required=True, help="an Ubuntu cloud image (QCOW2), verified by you")
        if verb == "rebuild":
            s.add_argument("--shutdown-wait", type=int, default=180, metavar="SECONDS", help="how long the guest gets to stop (180)")
    c = sub.choices["create"]
    c.add_argument("--server", required=True, metavar="IP:PORT", help="the one address and port the guest may reach besides the internet")
    c.add_argument("--server-name", help="a host name the guest resolves to the server's address")
    c.add_argument("--maint-key", required=True, help="the operator's SSH public key, for the maintenance account")
    c.add_argument("--cpus", type=int, default=2)
    c.add_argument("--memory", type=int, default=4096, help="MiB")
    c.add_argument("--os-disk", type=int, default=20, help="GiB")
    c.add_argument("--data-disk", type=int, default=20, help="GiB, mounted at /home")
    c.add_argument("--index", type=int, help="which private subnet, 1 to 254 (default: the first free)")
    c.add_argument("--port", type=int, help=f"the host port forwarded to the guest's listener (default {FORWARD_BASE} + index)")
    c.add_argument("--dns", action="append", help="a public resolver for the guest (repeatable)")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}[a-z0-9]", a.name):
            raise Refused("a name is 2 to 32 of a-z, 0-9 and '-', starting with a letter")
        host = Host(a.host_root)
        check_host(host)
        if a.apply:
            if str(host.root) == "/" and os.geteuid() != 0:
                raise Refused("--apply needs root")
            lock = lock_host(host)           # held until this function returns
            os.umask(0o077)                  # qemu-img and openssl make their files by it; what others read gets its mode set outright
        tools = ["virsh", "systemctl"]
        if a.verb in ("create", "rebuild"):
            tools += ["qemu-img", "genisoimage"]
        if a.verb == "create":
            spec, linked = new_spec(host, a)
            steps = create_plan(host, spec, image_of(a), linked)
            tools += ["virt-install", "openssl", "nft", "mkfs.ext4"]
        elif a.verb == "rebuild":
            spec = load(host, a.name)
            if not (host.vm(a.name) / "data.qcow2").is_file():
                raise Refused(f"the data disk is missing ({host.vm(a.name) / 'data.qcow2'}); a rebuild would start the user on an empty /home")
            steps = rebuild_plan(host, spec, image_of(a), a.shutdown_wait)
        elif a.verb == "adopt":
            spec, linked = moved_spec(host, a.name)
            d = host.vm(spec.name)
            steps = [private(*(d / f for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.key", "relay.key", "vm.json", "user-data") if (d / f).is_file())),
                     *host_plan(host, spec, linked)]
            tools += ["virt-install", "nft"]
        else:
            spec = load(host, a.name)
            steps = remove_plan(host, spec)
        print(f"plan: {a.verb} {a.name} (guest {spec.guest}, host port {spec.forward_port}, server {spec.server}:{spec.port})")
        if a.verb == "remove":
            print("this deletes both disks, the data disk included")
        for step in steps:
            print(step.show())
        if not a.apply:
            print("nothing was changed; --apply does it")
            return 0
        check_apply(tools)
        if a.verb in ("create", "adopt") and str(host.root) == "/" and Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
            raise Refused("IPv4 forwarding is off on this host (docs/user-vm.md)")
        sys.stdout.flush()
        try:
            for step in steps:
                run_step(step, spec)
        except (Refused, OSError, KeyboardInterrupt) as e:
            undo = {"create": remove_plan, "adopt": undo_adopt_plan}.get(a.verb)
            if undo:
                print(f"{a.verb} failed: {e}\nremoving what it made", file=sys.stderr)
                for step in undo(host, spec):
                    run_step(step, spec)
            raise
        print(f"done: {a.verb} {a.name}")
        return 0
    except (Refused, OSError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
