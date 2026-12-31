#!/usr/bin/env python3
"""vm/create.py — a virtual machine for one user on a libvirt host: create it, rebuild its system disk, remove it (keeping the data disk), or take in one moved here. Stdlib only.

    vm/create.py create  NAME --image FILE --server IP:PORT --maint-key FILE.pub [--account USER] [--no-keys | [--signins DIR] [--restore-from DIR]] [--apply]
    vm/create.py rebuild NAME --image FILE [--shutdown-wait SECONDS] [--signins DIR] [--apply]
    vm/create.py remove  NAME [--moved] [--apply]
    vm/create.py adopt   NAME [--apply]        a VM whose folder was copied here from another host
    vm/create.py firewall NAME [--server IP:PORT] [--calls VM]... [--called-by VM]... [--no-peers] [--apply]

Without --apply the command prints its plan and changes nothing. docs/user-vm.md says what the host needs and what the guest may reach.
--signins DIR is the folder `vm/keys.py issue --machine NAME` made on the board's host: it goes into the guest and is deleted here.
vm/datadisk.py, beside this file, backs a data disk up and restores it."""
import argparse, contextlib, fcntl, hashlib, http.client, ipaddress, json, os, re, secrets, shutil, signal, stat, subprocess, sys, time, urllib.error, urllib.request, uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

ACCOUNT, MAINT = "member", "maint"        # the guest's two accounts: the one that runs everything (--account), and the operator's
# accounts and groups a guest holds or a package makes, so that none of them is taken for the account that runs everything, and `default`,
# which cloud-init reads as the image's own user, with sudo that asks no password
RESERVED = frozenset("""default root maint daemon bin sys sync games man lp mail news uucp proxy www-data backup list irc gnats nobody nogroup adm tty disk
    kmem dialout fax voice cdrom floppy tape sudo audio dip operator src shadow utmp video sasl plugdev staff users input sgx kvm render
    lxd netdev admin crontab rdma clock syslog messagebus uuidd tss sshd ssh pollinate tcpdump landscape fwupd-refresh polkitd usbmux
    dhcpcd libuuid ssl-cert mlocate plocate lpadmin scanner colord avahi ntp chrony dnsmasq docker libvirt libvirt-qemu libvirt-dnsmasq""".split())
ACCOUNT_UID, MAINT_UID = 2000, 2001        # fixed, so the files on the data disk keep their owner across a rebuilt system disk
DATA_SERIAL, DATA_LABEL = "stackshot-data", "stackshot-home"
GUEST_DIR = "/etc/stackshot-vm"
DISKS = ("os.qcow2", "data.qcow2", "seed.iso")      # what libvirt hands to the hypervisor's user while the guest runs
LISTEN_PORT = 8443                        # the guest's HTTPS listener, the one thing forwarded to it
# what the member's agents run on (docs/user-vm.md): Ubuntu's own packages, and the two GUEST_SETUP downloads
PACKAGES = ["tmux", "python3", "git", "caddy", "ttyd", "curl", "ca-certificates"]
GUEST_SETUP_PATH = "/usr/local/sbin/stackshot-guest-setup"
CLAUDE_VERSION, CLAUDE_KEY_SHA256 = "2.1.358-1", "bd70a5e4a268002704024ceba7f8446024114e94f3f0bdd11c23a9e592be81c6"
UV_VERSION, UV_SHA256 = "0.14.0", "5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9"
GUEST_SETUP = f"""#!/bin/bash
# vm/create.py made this: cloud-init runs it as root on the first boot of a system disk. What it downloads is checked before it is used.
set -euo pipefail
account=$1
# the packages start services of their own that nothing here uses: a web server on port 80, a terminal with a login prompt
for unit in caddy.service ttyd.service; do systemctl disable --now "$unit" || echo "no $unit to disable"; done
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
# Claude Code, from Anthropic's apt repository: apt checks each package against this key, and the key is checked here
curl -fsSL --retry 5 -o claude.asc https://downloads.claude.ai/keys/claude-code.asc
echo "{CLAUDE_KEY_SHA256}  claude.asc" | sha256sum -c --quiet
install -D -m 644 claude.asc /etc/apt/keyrings/claude-code.asc
echo "deb [signed-by=/etc/apt/keyrings/claude-code.asc] https://downloads.claude.ai/claude-code/apt/latest latest main" >/etc/apt/sources.list.d/claude-code.list
apt-get -o DPkg::Lock::Timeout=600 update
apt-get -o DPkg::Lock::Timeout=600 install -y claude-code={CLAUDE_VERSION}
# uv: the release's own archive
curl -fsSL --retry 5 -o uv.tar.gz https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz
echo "{UV_SHA256}  uv.tar.gz" | sha256sum -c --quiet
tar -xzf uv.tar.gz
install -m 755 uv-x86_64-unknown-linux-gnu/uv uv-x86_64-unknown-linux-gnu/uvx /usr/local/bin/
# last: from here the account's units start at boot (a rebuild finds them on the data disk), and they need claude and uv
loginctl enable-linger "$account"            # the agents run while nobody is logged in, and the account has no sudo to ask for it
"""

PEER_PORT = 22                            # ssh, the one thing a peer VM may call on a guest (`firewall --calls`)
FORWARD_BASE = 24000
DNS = ["1.1.1.1", "9.9.9.9", "8.8.8.8"]     # the guest's resolvers without `create --dns`: a network may not reach some of them
VM_RANGE = "10.231.0.0/16"                # every VM's own network is one /24 of it, by its index
VIRSH = ["virsh", "-c", "qemu:///system"]
NAME = re.compile(r"[a-z][a-z0-9-]{0,30}[a-z0-9]")      # a VM's
MADE = "user.stackshot-vm.made"           # an attribute on each folder this command made: it deletes no other folder
# never reachable from a guest, whatever the host routes: every range the standard library calls private (private-use, loopback,
# link-local and the other special ones), so that this file names no network of anyone's, and the two it leaves out: shared address
# space (overlay networks use it) and multicast
BLOCKED = (*ipaddress.IPv4Address._constants._private_networks, *map(ipaddress.ip_network, ("100.64.0.0/10", "192.0.0.0/24", "224.0.0.0/4")))


class Refused(Exception):
    pass


# ---- being told to end -------------------------------------------------------------------------------------------------

KILLS = (signal.SIGTERM, signal.SIGHUP)      # SIGHUP: the SSH session dropped


class Killed(KeyboardInterrupt):
    """raised where the command stands when it is told to end, so that it is undone as after a Ctrl-C"""


def deaf():
    """from here on these are ignored, by this command and by what it starts, so that an undo runs to its end"""
    for number in KILLS:
        signal.signal(number, signal.SIG_IGN)


HELD = None          # a list while `call` has a command: a kill is put in it, and `call` raises it once the command has ended


def killed(number, frame):
    """Never raise into Popen: between taking its wait lock and the `try` that gives it back, that leaves the lock taken for good"""
    deaf()
    told = Killed(f"killed by {signal.Signals(number).name}")
    if HELD is None:
        raise told
    HELD.append(told)


def catch_kills():
    for number in KILLS:
        if signal.getsignal(number) != signal.SIG_IGN:      # under nohup it stays ignored
            signal.signal(number, killed)


def say(*lines, to=None):
    """to a terminal or pipe that may be gone with the session: what cannot be said is no reason to stop undoing"""
    try:
        print(*lines, sep="\n", file=to or sys.stderr, flush=True)
    except OSError:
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
    account: str
    keys: bool = True      # False: the guest and the VM's folder get no certificate, TLS key or relay key; a record without it has them
    calls: dict = field(default_factory=dict)       # {VM of this host: its index}: whose ssh this guest may call (`firewall --calls`)
    called_by: dict = field(default_factory=dict)   # {VM of this host: its index}: who may call this guest's ssh (`firewall --called-by`)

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
    def network(self): return network_of(self.name)
    @property
    def table(self): return "ssvm_" + self.name.replace("-", "_")
    @property
    def unit(self): return unit_of(self.name)


def network_of(name): return f"ssvm-{name}"
def unit_of(name): return f"stackshot-vm-{name}-firewall.service"


def guests(peers):
    return ", ".join(f"10.231.{index}.2" for index in sorted(peers.values()))


def account_name(name):
    """`name`, if a guest can make it as a new user of its own"""
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name) or name in RESERVED or name.startswith("systemd-"):
        raise Refused(f"the account {name!r} is not a new user name: up to 32 of a-z, 0-9, '_' and '-', starting with a letter, and not one the system has ({MAINT} included)")
    return name


class Host:
    """the host's paths, all under one root ('/' outside the tests)"""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.state = self.root / "var/lib/stackshot-vm"
        self.mark = self.root / "etc/stackshot-vm/host"
        self.units = self.root / "etc/systemd/system"
        self.logs = self.root / "var/log/libvirt/qemu"
        self.owner = 0 if self.root == Path("/") else os.geteuid()      # who the VMs' folders belong to

    def vm(self, name): return self.state / name
    def record(self, name): return self.vm(name) / "vm.json"
    def hook(self, name): return self.root / f"etc/libvirt/hooks/qemu.d/stackshot-vm-{name}"
    def boot_rule(self, name): return self.root / f"etc/tmpfiles.d/stackshot-vm-{name}.conf"
    def dropins(self, unit): return [self.units / f"{daemon}.service.d/{unit.removesuffix('.service')}.conf" for daemon in ("libvirtd", "virtqemud")]


# ---- asking and changing the host -------------------------------------------------------------------------------------

# how long a command may take before it counts as hung, in seconds: a question, a change, and the tools that write a whole disk
ASK, ACT, DISK = 60, 300, 3600
DISK_TOOLS = ("qemu-img", "genisoimage", "mkfs.ext4")
TOOL_WAIT = float(os.environ.get("STACKSHOT_VM_TOOL_WAIT") or 0)     # the tests' one wait for all three


def call(argv, wait, capture_output=False):
    """the one place a command is started. One that is not installed, or has not ended in time, is refused; the exit code is the caller's to read"""
    global HELD
    argv = [str(a) for a in argv]
    wait = TOOL_WAIT or wait
    pipe = subprocess.PIPE if capture_output else None
    HELD = told = []
    out = err = None
    try:
        with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=pipe, stderr=pipe, text=True, errors="replace") as child:
            try:
                end = time.monotonic() + wait
                while not told:                  # in short waits, so that a kill is seen while the command runs
                    try:
                        out, err = child.communicate(timeout=max(0, min(0.1, end - time.monotonic())))
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= end:
                            raise
            finally:
                if child.returncode is None:
                    child.kill()
        child.stdout, child.stderr = out, err       # read by callers as subprocess.run's answer is
        return child
    except subprocess.TimeoutExpired:
        raise Refused(f"no answer in {wait:g} s: {' '.join(argv)}") from None
    except OSError as e:
        raise Refused(f"cannot run {' '.join(argv)}: {e.strerror}") from None
    finally:
        HELD = None
        if told:
            raise told[0]


def ask(argv):
    """what a command that only reads says about the host. No answer is not a "no": a command that fails, hangs or is missing refuses, so
    nothing is deleted, disabled or changed on the strength of it"""
    r = call(argv, ASK, capture_output=True)
    if r.returncode:
        raise Refused(f"cannot tell: failed ({r.returncode}): {' '.join(argv)} {r.stderr.strip()[-300:]}".rstrip())
    return r.stdout


def act(argv, **how):
    """a command that changes the host, done only if it says so"""
    r = call(argv, DISK if argv[0] in DISK_TOOLS else ACT, **how)
    if r.returncode:
        raise Refused(f"failed ({r.returncode}): {' '.join(map(str, argv))} {(r.stderr or '').strip()[-300:]}".rstrip())


def listed(*argv):
    return [line.strip() for line in ask([*VIRSH, *argv, "--name"]).splitlines()]


def unit_state(unit):
    """systemd answers for a unit it does not know too: it is inactive"""
    said = dict(line.split("=", 1) for line in ask(["systemctl", "show", "--property=ActiveState,UnitFileState", unit]).splitlines() if "=" in line)
    if not said.get("ActiveState"):
        raise Refused(f"cannot tell: systemctl show names no state of {unit}")
    return said


def unit_on(unit):
    """started, or to be started at boot"""
    said = unit_state(unit)
    return said["ActiveState"] not in ("inactive", "failed") or said.get("UnitFileState", "").startswith("enabled")


# what a step can depend on. "No" is read off a list libvirt or nft gave, or off systemd's answer, and never off a command that failed
QUESTIONS = {
    "the VM {} is defined": lambda n: n in listed("list", "--all"),
    "the VM {} is running": lambda n: n in listed("list"),
    "the VM {} is saved with its memory": lambda n: n in listed("list", "--all", "--with-managed-save"),
    "the network {} is defined": lambda n: n in listed("net-list", "--all"),
    "the network {} is up": lambda n: n in listed("net-list"),
    "the unit {} is on": unit_on,
    "the unit {} is active": lambda n: unit_state(n)["ActiveState"] == "active",
    "the table {} is loaded": lambda n: f"table inet {n}" in [line.strip() for line in ask(["nft", "list", "tables"]).splitlines()],
}


def holds(question):
    what, name = question
    return QUESTIONS[what](name)


def here_already(name):
    """the first thing of this VM's that the host has, in words, or None"""
    found = (("the VM {} is defined", name), ("the network {} is defined", network_of(name)), ("the unit {} is on", unit_of(name)))
    return next((q[0].format(q[1]) for q in found if holds(q)), None)


def linked_subnets(host_bridge=""):
    """the IPv4 networks the host is directly on, other than this command's own bridges"""
    try:
        rows = json.loads(ask(["ip", "-j", "-4", "route", "show", "scope", "link"]))
    except (Refused, ValueError) as e:       # without them the rules would leave the host's own networks open to the guest
        raise Refused(f"cannot read the host's networks: {e}") from None
    found = []
    for row in rows:
        dst = row.get("dst", "")
        if dst and dst != "default" and not str(row.get("dev", "")).startswith("ssvm"):
            found.append(ipaddress.ip_network(dst, strict=False))
    return found


# ---- the VM's sign-ins -----------------------------------------------------------------------------------------------
# What `vm/keys.py issue` makes on the board's host, carried here: the VM's machine token, the board's address and two agent keys, all the
# member's own. The guest gets them all by cloud-init. The token and the address also stay beside vm.json, root's alone, so that a remove
# or a rebuild can ask the server whether they were ended: this host has no way into the board's, and needs none. Nothing here prints a line
# of them or puts one on a command line

SIGNINS = "signins"                      # their folder in GUEST_DIR
SIGNIN_FILES = ("client.url", "client.token")    # written in this order and removed in the reverse one: a token on file always has its address
SERVER_WAIT = 20
SHAPES = {"client.token": r"[A-Za-z0-9_-]{43}", "client.url": r"https?://[^\s@?#]+", "agent-keys": r"ssk_[A-Za-z0-9_-]{43}"}


def owners_alone(path, kind):
    """`path`, itself and not what a link names, is the `kind` asked for and closed to everyone but its owner"""
    try:
        said = path.lstat()
    except OSError as e:
        raise Refused(f"cannot read {path}: {e.strerror}") from None
    if stat.S_ISLNK(said.st_mode) or not kind(said.st_mode):
        raise Refused(f"cannot read {path}: it is a link, or not the kind of thing `vm/keys.py issue` makes there")
    if said.st_mode & 0o077:
        raise Refused(f"{path} is not its owner's alone (a folder is mode 700, a file 600)")


def line_of(path, shape):
    """the one line of a secret's file, never shown"""
    owners_alone(path, stat.S_ISREG)
    try:
        line = path.read_text(errors="replace").strip()
    except OSError as e:
        raise Refused(f"cannot read {path}: {e.strerror}") from None
    if not re.fullmatch(shape, line):
        raise Refused(f"{path} is not what `vm/keys.py issue` writes there")
    return line


def bundle_of(folder):
    """{a file's path in the bundle: its line}, if `folder` holds exactly what `vm/keys.py issue` makes: nothing else goes into a guest"""
    folder = Path(folder).absolute()
    try:
        for inside in (folder, folder / "agent-keys"):
            owners_alone(inside, stat.S_ISDIR)
        keys = sorted(p.name for p in (folder / "agent-keys").iterdir())
        if sorted(p.name for p in folder.iterdir()) != ["agent-keys", "client.token", "client.url"] \
                or len(keys) != 2 or not all(re.fullmatch(r"\w[\w.-]*\.key", k) for k in keys):
            raise Refused(f"{folder} does not hold exactly client.token, client.url and two agent-keys/NAME.key")
        found = {f: line_of(folder / f, SHAPES[f]) for f in SIGNIN_FILES}
        found |= {f"agent-keys/{k}": line_of(folder / "agent-keys" / k, SHAPES["agent-keys"]) for k in keys}
    except (Refused, OSError) as e:
        raise Refused(f"--signins: {e}") from None
    return found


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def server_says(url, token, read):
    """(status, body) of GET <url>/client/<read> with the token, which goes to that address and nowhere else: no proxy, no redirect"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    request = urllib.request.Request(f"{url.rstrip('/')}/client/{read}", headers={"Authorization": f"Bearer {token}"})
    try:
        try:
            answer = opener.open(request, timeout=SERVER_WAIT)
        except urllib.error.HTTPError as e:
            answer = e
        with answer:
            return answer.code, answer.read(4096).decode("utf-8", "replace")
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise Refused(f"no answer from {url}: {getattr(e, 'reason', type(e).__name__)}") from None


def takes_signins(name, bundle):
    """the server takes the bundle's token as this VM's, and holds it to one member's own. The two agent keys are not asked about: a board takes a key
    only at its MCP sign-in, which not every board serves, and no /client read takes one, so this host has nothing to ask"""
    url, token = bundle["client.url"], bundle["client.token"]
    status, body = server_says(url, token, "whoami")
    try:
        machine = json.loads(body)["machine"] if status == 200 else None
    except (ValueError, KeyError, TypeError):
        machine = None
    if machine != name:
        raise Refused(f"--signins: {url} does not take this token as the machine {name} (it answered {status}): the bundle is made with `vm/keys.py issue --machine {name}`")
    status, body = server_says(url, token, "owners")          # a read closed to every member who is no admin of the instance
    if status != 403 or not body.startswith("Refused:"):
        raise Refused(f"--signins: this token is not held to one member's own (a read closed to members answered {status}), so it goes into no VM")


def kept_token(folder):
    """the token on this host of the sign-ins the VM was given, None when this command gave it none"""
    return line_of(folder / "client.token", SHAPES["client.token"]) if os.path.lexists(folder / "client.token") else None


def signins_ended(name, folder, token):
    """nothing is deleted or rebuilt while the server takes this token. Only its own refusal counts: a proxy's page, a failure and no answer do not"""
    url = line_of(folder / "client.url", SHAPES["client.url"])
    status, body = server_says(url, token, "whoami")
    if status != 401 or not body.startswith("unauthorized:"):
        raise Refused(f"{url} has not refused the sign-ins of {name} (it answered {status}). On the board's host run "
                      f"`python3 vm/keys.py revoke --machine {name}`, then run this again. If that board is gone for good, delete {folder / 'client.token'} and client.url")


def spent(bundle, folder):
    """the bundle goes once its sign-ins are in the VM. Its own files alone, by name"""
    left = None
    for path in [*(folder / f for f in bundle), folder / "agent-keys", folder]:      # one that stays does not keep the others
        try:
            path.rmdir() if path.is_dir() else path.unlink()
        except OSError as e:
            left = left or e.strerror
    if left:
        say(f"the sign-ins are in the VM, but {folder} could not be deleted ({left}): delete it, it holds them")


# ---- the files -------------------------------------------------------------------------------------------------------

def user_data(spec, cert, key, relay_key, signins=None):
    """cloud-init user-data; written as JSON, which is YAML too"""
    def secret(path, content, mode, owner="root"):
        return {"path": f"{GUEST_DIR}/{path}", "content": content, "owner": f"{owner}:{spec.account}", "permissions": mode, "defer": True}

    files = [secret("tls.crt", cert, "0644"), secret("tls.key", key, "0640"), secret("relay.key", relay_key, "0640")] if spec.keys else []
    files += [secret(f"{SIGNINS}/{f}", line + "\n", "0600", spec.account) for f, line in (signins or {}).items()]
    files.append({"path": GUEST_SETUP_PATH, "content": GUEST_SETUP, "permissions": "0755"})
    if spec.server_name:
        files.append({"path": "/etc/hosts", "content": f"{spec.server} {spec.server_name}\n", "append": True})
    data = {
        "ssh_pwauth": False,
        "disable_root": True,
        "users": [
            {"name": spec.account, "uid": ACCOUNT_UID, "shell": "/bin/bash", "lock_passwd": True},
            {"name": MAINT, "uid": MAINT_UID, "homedir": f"/var/lib/{MAINT}", "shell": "/bin/bash", "lock_passwd": True,
             "sudo": "ALL=(ALL) NOPASSWD:ALL", "ssh_authorized_keys": [spec.maint_key]},
        ],
        # the guest only mounts the data disk, and never gets fs_setup: cloud-init runs it again on every new system disk, and with
        # partition "none" it formats over an existing filesystem whatever "overwrite" says.
        # No nofail: a disk that cannot be mounted fails the boot
        "mounts": [[f"LABEL={DATA_LABEL}", "/home", "ext4", "defaults", "0", "2"]],
        "write_files": files,
        "package_update": True,
        "packages": PACKAGES,
        "runcmd": [[GUEST_SETUP_PATH, spec.account]],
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
    # one VM calling another's ssh takes a rule at both ends; with neither, a guest reaches no VM and no VM reaches it
    calls = f"\n        ip daddr {{ {guests(spec.calls)} }} tcp dport {PEER_PORT} accept" if spec.calls else ""
    called = f"\n        ip saddr {{ {guests(spec.called_by)} }} ip daddr {guest} tcp dport {PEER_PORT} accept" if spec.called_by else ""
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
        {server} accept{calls}
        ip daddr @blocked4 drop
        accept
    }}
    chain to_guest {{
        ct state established,related accept
        ip saddr {spec.server} ip daddr {guest} tcp dport {LISTEN_PORT} ct status dnat accept{called}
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
    # no rules, no network: whatever stops the unit (stopping nftables.service does, and flushes every rule) takes the guest's bridge down
    # first. The "-": there is no bridge before the network is made, nor at boot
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
ExecStart=-/usr/sbin/ip link set dev {spec.bridge} up
ExecReload=/usr/sbin/nft -f {rules}
ExecStop=-/usr/sbin/ip link set dev {spec.bridge} down
ExecStop=-/usr/sbin/nft delete table inet {spec.table}

[Install]
WantedBy=multi-user.target
"""


def dropin(spec):
    # ordering only: the rules are loaded before libvirt starts its guests. Not Requires=, which would make one VM's failed unit stop libvirt
    # and every other guest with it; the VM's own hook is what keeps it off without its rules
    return f"[Unit]\nWants={spec.unit}\nAfter={spec.unit}\n"


# While a guest runs, libvirt gives its disks to the hypervisor's user. When it stops, libvirt gives back only what it noted, and it notes no
# read-only disk (the seed) and drops every note a reboot of the host is older than. So the disks are made root's again by the two files below,
# each in the folder its reader documents for it: libvirt's hooks (release: the guest is off and libvirt has done what it does to its
# disks), and systemd's tmpfiles.d, for a guest that was cut off with the host and has not been started since

def release_hook(spec, folder):
    """libvirt runs it for every guest of the host, and waits for it: it calls nothing of libvirt's, and its paths are written here, not given to it"""
    return f"""#!/bin/sh
# vm/create.py made this for the VM {spec.name}, and removes it with the VM
[ "$1" = {spec.name} ] || exit 0
# fail closed, for this VM alone: it does not start without its own rules
if [ "$2" = prepare ]; then
    systemctl is-active --quiet {spec.unit} && nft list table inet {spec.table} >/dev/null 2>&1 && exit 0
    echo "{spec.name} does not start: its firewall rules are not loaded ({spec.unit})" >&2
    exit 1
fi
[ "$2" = release ] || exit 0
if said=$(chown -h root:root {' '.join(str(folder / disk) for disk in DISKS)} 2>&1); then
    logger -t stackshot-vm "{spec.name} is off: its disks are root's"
else
    logger -t stackshot-vm -p daemon.err "{spec.name} is off: its disks are NOT all root's: $said"
    exit 1
fi
"""


def boot_rule(spec, folder):
    # z: only what is there, and no symlink followed; !: at boot alone, never under a guest that runs
    return (f"# vm/create.py made this for the VM {spec.name}, and removes it with the VM\n"
            + "".join(f"z! {folder / disk} 0600 root root -\n" for disk in DISKS))


# ---- steps: what a plan is made of -----------------------------------------------------------------------------------

@dataclass
class Step:
    kind: str                 # ask | need | dir | write | run | end | stop | keys | signins | keep | seed | delete | prune
    what: object              # a path, an argv, or for ask the questions
    content: str = ""
    mode: int = 0o644
    when: tuple = None        # a question: run only if it holds; end: what the command is to end
    may_fail: bool = False    # said, and gone on without: only for what leaves nothing behind
    signins: dict = None      # signins, seed: the bundle's lines, which show() never prints

    def show(self):
        when = self.when and self.when[0].format(self.when[1])
        if self.kind == "ask":
            return "\n".join(["ask    all of these before anything is changed   [no answer: refuse]", *(f"    | {what.format(name)}?" for what, name in self.what)])
        if self.kind == "need":
            return f"need   {when}   [else refuse]"
        if self.kind == "run":
            note = f"   [if {when}]" if when else "   [may fail]" if self.may_fail else ""
            return f"run    {' '.join(map(str, self.what))}{note}"
        if self.kind == "end":
            return f"end    {' '.join(self.what)}   [if {when}; refuse unless that has ended]"
        if self.kind == "stop":
            return f"stop   {' '.join(self.what)}   [then wait up to {self.content} s for it to be off, else refuse]"
        if self.kind == "keep":
            return f"keep   {self.what}/data*.qcow2 -> {self.content}   [moved there with their checksums, never deleted]"
        head = {"dir": f"mkdir  {self.what} ({self.mode:o})", "write": f"write  {self.what} ({self.mode:o})",
                "keys": f"keys   {self.what}: tls.crt, tls.key, relay.key (new, mode 600; kept if present)",
                "signins": f"write  {self.what}: {', '.join(SIGNIN_FILES)} (600), from --signins" if self.signins else f"delete {self.what}: {', '.join(SIGNIN_FILES)}",
                "seed": f"write  {self.what}/user-data (600)", "delete": f"delete {self.what}",
                "prune": f"delete {self.what}   [if empty and made by this command]"}[self.kind]
        return "\n".join([head, *("    | " + line for line in self.content.splitlines())])


def not_saved(spec):
    """libvirt does not list a saved guest as running, and its next start goes on from that memory, over whatever system disk it then finds"""
    if holds(("the VM {} is saved with its memory", spec.name)):
        raise Refused(f"{spec.name} was not shut down but saved with its memory (`virsh managedsave`), so nothing was rebuilt. "
                      f"`virsh -c qemu:///system start {spec.name}`, then run rebuild again")


def run_step(step, spec, host):
    if step.kind == "ask":
        for question in step.what:
            holds(question)
        return
    if step.kind == "need":
        if not holds(step.when):
            raise Refused(step.content)
        return
    if step.kind == "run":
        if step.when and not holds(step.when):
            return
        try:
            act(step.what)
        except Refused as e:
            if not step.may_fail:
                raise
            say(f"went on without it: {e}")
        return
    if step.kind == "end":                   # whether it ended is asked of the host: the command's own exit code says neither
        if not holds(step.when):
            return
        why = "the command said it was done"
        try:
            act(step.what)
        except Refused as e:
            why = e
        if holds(step.when):
            raise Refused(f"{step.when[0].format(step.when[1])} still: {why}")
        return
    if step.kind == "stop":                  # the guest writes out what it holds: it is asked to stop, and never cut off
        running = ("the VM {} is running", spec.name)
        if not holds(("the VM {} is defined", spec.name)):
            raise Refused(f"libvirt has no VM {spec.name} here, so nothing was rebuilt")
        not_saved(spec)
        if holds(running):
            try:
                act(step.what)
            except Refused as e:
                if holds(running):
                    raise Refused(f"{spec.name} was not shut down, so nothing was rebuilt: {e}") from None
        end = time.monotonic() + int(step.content)
        while holds(running):
            if time.monotonic() >= end:
                raise Refused(f"{spec.name} did not stop in {step.content} s, so nothing was rebuilt. Stop it from inside, or, accepting the loss "
                              f"of what it has not written yet, `virsh -c qemu:///system destroy {spec.name}`; then run rebuild again")
            time.sleep(1)
        not_saved(spec)                      # again: it may have been saved while this waited for it to stop
        return
    path = Path(step.what)
    if step.kind == "dir":
        if not path.is_dir():                  # a folder that was here keeps its mode
            try:
                path.mkdir(parents=True)
                path.chmod(step.mode)
                os.setxattr(path, MADE, b"")      # the mark stays with the folder: one removed and made again has none
            except BaseException as e:            # a kill too: no later command would delete a folder without the mark
                if not isinstance(e, FileExistsError):      # that one is someone else's
                    with contextlib.suppress(OSError):
                        path.rmdir()
                raise
            sync_folder(path.parent)
    elif step.kind == "write":
        write(path, step.content, step.mode)
    elif step.kind == "keys":
        if not (path / "tls.crt").is_file():
            act(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                 "-days", "3650", "-subj", f"/CN={spec.name}", "-addext", f"subjectAltName=DNS:{spec.name},IP:{spec.guest}",
                 "-keyout", path / "tls.key", "-out", path / "tls.crt"], capture_output=True)
            (path / "tls.key").chmod(0o600)
            write(path / "relay.key", secrets.token_urlsafe(32) + "\n", 0o600)
    elif step.kind == "signins":
        for f in SIGNIN_FILES if step.signins else reversed(SIGNIN_FILES):
            if step.signins:
                write(path / f, step.signins[f] + "\n", 0o600)
            else:
                (path / f).unlink(missing_ok=True)
                unfinished(path / f).unlink(missing_ok=True)      # a write cut off with the host leaves the line there
    elif step.kind == "seed":
        read = lambda f: (path / f).read_text() if spec.keys else ""
        write(path / "user-data", user_data(spec, read("tls.crt"), read("tls.key"), read("relay.key"), step.signins), 0o600)
    elif step.kind == "keep":
        keep_disks(host, path, Path(step.content), spec)
    elif step.kind == "delete":
        if path.is_dir():
            remove_folder(path)
        else:
            path.unlink(missing_ok=True)
            unfinished(path).unlink(missing_ok=True)
    elif step.kind == "prune":
        if path.is_dir() and MADE in os.listxattr(path) and not any(path.iterdir()):
            path.rmdir()


def remove_folder(folder):
    """a VM's record goes after everything else in its folder: a removal that is cut short can be run again"""
    record = folder / "vm.json"
    if record.is_file():
        for entry in sorted(folder.iterdir(), key=lambda e: e.name != "client.token"):      # the token first (SIGNIN_FILES)
            if entry == record:
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        sync_folder(folder)
    shutil.rmtree(folder)


def unfinished(path):
    """where `write` makes `path`: beside it, under a name that nothing reads (it ends in neither .conf nor .service)"""
    return path.with_name(f".{path.name}.new")


def sync_folder(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(path, content, mode):
    """all of `content`, or the file as it was, after a power cut too: an empty rules file loads without an error and filters nothing"""
    new = unfinished(path)
    try:
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(content)
            f.flush()
            os.fchmod(fd, mode)              # last: libvirt runs whatever in its hook folder may be run, and never half of a hook
            os.fsync(fd)
        os.replace(new, path)
    except BaseException:
        new.unlink(missing_ok=True)
        raise
    sync_folder(path.parent)


# ---- copies of the data disk -------------------------------------------------------------------------------------
# A copy is a folder: the data disk, and manifest.json, which says whose it is and holds its checksum. vm/datadisk.py makes one without
# the credential files; `remove` makes one of the data disks it takes out of a VM's folder

DISK_ID = "data.id"      # in a VM's folder: the UUID of the filesystem on its data disk, by which a copy is known to be of this VM's
KEPT = ".kept"           # in the state folder: the data disks `remove` kept. No VM's name starts with a dot
KEEPING = "keeping"      # in a VM's folder: the folder under KEPT that `remove` is moving its data disks into
DATA_DISKS = re.compile(r"data(-before-restore-[0-9]+)?\.qcow2")      # the one the guest is given, and those a restore set aside


def disk_id_of(folder):
    try:
        return str(uuid.UUID((folder / DISK_ID).read_text().strip()))
    except FileNotFoundError:
        return None
    except ValueError:
        raise Refused(f"{folder / DISK_ID} does not hold a filesystem's UUID") from None


def checksum(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def write_manifest(folder, spec, disk_id, credentials, left_out=()):
    """last into the folder: one without it is no copy"""
    files = {p.name: {"size": p.stat().st_size, "sha256": checksum(p)} for p in sorted(folder.iterdir()) if DATA_DISKS.fullmatch(p.name)}
    write(folder / "manifest.json", json.dumps({"format": 1, "name": spec.name, "account": spec.account, "data_disk": spec.data_disk, "disk_id": disk_id,
                                                 "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "credentials": credentials,
                                                 "left_out": list(left_out), "files": files}, indent=1) + "\n", 0o600)


def checked_copy(folder, name=None, account=None):
    """the manifest of the copy in `folder`, if all in it is what was written there and, where asked, it is of that VM and that account"""
    def no(why):
        return Refused(f"{folder} is not a checked copy of a data disk: {why}")

    manifest = folder / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise no("it has no manifest.json")
    try:
        said = json.loads(manifest.read_text())
        of, user, size = said["name"], said["account"], said["data_disk"]
        said["disk_id"] = said["disk_id"] and str(uuid.UUID(said["disk_id"]))
        files = {n: (f["size"], f["sha256"]) for n, f in said["files"].items()}
        known = (said["format"] == 1 and isinstance(of, str) and isinstance(user, str) and type(size) is int and size > 0
                 and bool(files) and all(DATA_DISKS.fullmatch(n) for n in files))
    except (ValueError, KeyError, TypeError, AttributeError):
        known = False
    if not known:
        raise no("its manifest.json is not one this command wrote")
    if name and of != name:
        raise no(f"it is a copy of the VM {of!r}, not of {name!r}")
    if account and user != account:
        raise no(f"it holds the account {user!r}, not {account!r}")
    if {p.name for p in folder.iterdir()} != {*files, "manifest.json"}:
        raise no("it does not hold what its manifest lists, and that alone")
    for n, (size, digest) in files.items():
        disk = folder / n
        if disk.is_symlink() or not disk.is_file() or disk.stat().st_size != size or checksum(disk) != digest:
            raise no(f"{n} is not the file that was copied: changed, cut short or not a plain file")
        stands_alone(disk, "qcow2")
    return said


def data_disks(folder):
    return [p for p in sorted(folder.glob("*.qcow2")) if DATA_DISKS.fullmatch(p.name)]


def kept_folder(host, name):
    """where `remove` keeps this VM's data disks: the folder that a removal which was cut off had begun, or one that is not there yet"""
    note = host.vm(name) / KEEPING
    if note.is_file():
        begun = note.read_text().strip()
        if not re.fullmatch(re.escape(name) + r"(\.[0-9]+)?", begun):
            raise Refused(f"{note} does not name a folder of {name}'s under {host.state / KEPT}: see what wrote it")
        return host.state / KEPT / begun
    return new_kept_folder(host, name)


def new_kept_folder(host, name):
    there, n = host.state / KEPT / name, 1
    while os.path.lexists(there):
        n += 1
        there = host.state / KEPT / f"{name}.{n}"
    return there


def keep_disks(host, folder, to, spec):
    """every data disk of a VM that is being removed moves into `to`: renamed, so that it is the same file, whole. A removal that is cut
    off anywhere in here is finished by the next: the VM's folder says where its disks were going, and the manifest is written last"""
    disks, disk_id = data_disks(folder), disk_id_of(folder)
    if disks:
        # nothing is renamed over a disk that is there already, or added to a copy that is finished
        if (to / "manifest.json").exists() or any(os.path.lexists(to / d.name) for d in disks):
            seal(to, spec, disk_id)
            to = new_kept_folder(host, spec.name)
        to.parent.mkdir(mode=0o700, exist_ok=True)
        write(folder / KEEPING, to.name + "\n", 0o600)
        to.mkdir(mode=0o700, exist_ok=True)
        for disk in disks:
            os.rename(disk, to / disk.name)
        for changed in (to, to.parent, folder):
            sync_folder(changed)
    seal(to, spec, disk_id)


def seal(to, spec, disk_id):
    """the manifest of the data disks in `to`, if it holds some and has none yet. They are made root's, so `--restore-from` takes them"""
    if (to / "manifest.json").exists() or not data_disks(to):
        return
    for disk in data_disks(to):
        os.chown(disk, os.geteuid(), os.getegid())
        disk.chmod(0o600)
    write_manifest(to, spec, disk_id, "kept")
    say(f"kept: the data disk is in {to}; delete that folder by hand when nothing in it is wanted", to=sys.stdout)


# ---- the plans ---------------------------------------------------------------------------------------------------

def ruled(spec):
    """no guest is started unless its rules are in the kernel now: their unit active, and their table loaded, which the unit stays active
    without after a flush by hand"""
    start_it = f"`systemctl restart {spec.unit}`, then run this again"
    return [
        Step("need", None, f"{spec.unit} is not active, so the guest could run without its rules. {start_it}", when=("the unit {} is active", spec.unit)),
        Step("need", None, f"the table inet {spec.table} is not loaded, so the guest would run without its rules. {start_it}", when=("the table {} is loaded", spec.table)),
    ]


def disk_steps(spec, directory, image, signins=None):
    """the system disk from the image, and the seed cloud-init reads on its first boot"""
    osdisk, seed = directory / "os.qcow2", directory / "seed.iso"
    placeholder = user_data(spec, "<tls.crt>\n", "<tls.key>\n", "<relay.key>\n", {f: f"<{f}>" for f in signins or ()})
    return [
        Step("run", ["qemu-img", "convert", "-O", "qcow2", image, osdisk]),
        Step("run", ["qemu-img", "resize", "-q", osdisk, f"{spec.os_disk}G"]),
        Step("write", directory / "meta-data", meta_data(spec)),
        Step("write", directory / "network-config", network_config(spec)),
        Step("seed", directory, placeholder, signins=signins),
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


def record_of(spec):
    """vm.json: `keys` is written only when it is False and the peers only when there are any, so another VM has the record it always had"""
    return {name: value for name, value in asdict(spec).items() if (name != "keys" or not value) and (name not in ("calls", "called_by") or value)}


def restored_disk_steps(directory, copy, manifest):
    """the data disk from a checked copy, in place of a blank one. The copy stays as it is"""
    source, disk = copy / "data.qcow2", directory / "data.qcow2"
    steps = [
        Step("run", ["qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", source, disk]),
        Step("run", ["qemu-img", "compare", source, disk]),
        private(disk),
    ]
    if manifest["disk_id"]:
        steps.append(Step("write", directory / DISK_ID, manifest["disk_id"] + "\n", 0o600))
    return steps


def create_plan(host, spec, image, linked, signins=None, restored=None):
    d = host.vm(spec.name)
    return [
        Step("dir", host.state, mode=0o755),                        # set outright: a root shell's umask could shut the hypervisor out
        Step("dir", d, mode=0o711),                                  # the hypervisor's user walks through it, and lists nothing
        Step("write", host.record(spec.name), json.dumps(record_of(spec), indent=1) + "\n", 0o600),
        *([Step("keys", d)] if spec.keys else []),
        *([Step("signins", d, signins=signins)] if signins else []),
        *disk_steps(spec, d, image, signins),
        *(restored_disk_steps(d, *restored) if restored else data_disk_steps(spec, d)),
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
        Step("dir", host.hook(spec.name).parent, mode=0o755),
        Step("write", host.hook(spec.name), release_hook(spec, d), 0o755),
        # libvirt looks for hooks when it starts and when it is reloaded; one that is not running has nothing to be told
        *(Step("run", ["systemctl", "try-reload-or-restart", daemon], when=("the unit {} is active", daemon)) for daemon in ("libvirtd.service", "virtqemud.service")),
        Step("write", host.boot_rule(spec.name), boot_rule(spec, d)),
        *ruled(spec),
        Step("run", ["virt-install", "--connect", "qemu:///system", "--name", spec.name, "--memory", spec.memory, "--vcpus", spec.cpus,
                     "--import", "--osinfo", "detect=on,require=off",
                     "--disk", f"path={d / 'os.qcow2'},bus=virtio",
                     "--disk", f"path={d / 'data.qcow2'},bus=virtio,serial={DATA_SERIAL}",
                     "--disk", f"path={d / 'seed.iso'},device=cdrom",
                     "--network", f"network={spec.network},model=virtio,mac={spec.mac}",
                     "--graphics", "none", "--noautoconsole", "--autostart"]),
    ]
    return steps


def undo_adopt_plan(host, spec, reached):
    """the removal without the folder: a VM that was moved here is never deleted by a failed adopt"""
    return [s for s in remove_plan(host, spec, reached) if not (s.kind in ("delete", "prune") and s.what in (host.vm(spec.name), host.state))]


def rebuild_plan(host, spec, image, wait, signins=None, held=False):
    """`held`: the host keeps a file of sign-ins that were ended, and no new ones come"""
    return [
        *ruled(spec),                                                # before the guest is touched, and again at the start, which may be long after
        Step("stop", [*VIRSH, "shutdown", spec.name], str(wait)),
        # before the seed holds them: from then on a remove asks about these
        *([Step("signins", host.vm(spec.name), signins=signins)] if signins or held else []),
        *disk_steps(spec, host.vm(spec.name), image, signins),       # the data disk is in none of these
        private(host.vm(spec.name) / "data.qcow2"),
        *ruled(spec),
        Step("run", [*VIRSH, "start", spec.name]),
    ]


def remove_plan(host, spec, reached=("virt-install", "virsh", "systemctl"), keep=False):
    """The guest ends first, then its network, then the rules. `reached`: the commands a failed create or adopt had started. What it never
    had made (the guest by virt-install, the network by virsh, the unit by systemctl) its undo neither asks about nor touches. `keep`: the
    data disks move aside before the folder goes. An undo does not ask for it: the disk it deletes is the one its own create has just made"""
    running, defined = ("the VM {} is running", spec.name), ("the VM {} is defined", spec.name)
    up, network, on = ("the network {} is up", spec.network), ("the network {} is defined", spec.network), ("the unit {} is on", spec.unit)
    guest, systemd = [], "systemctl" in reached
    if "virt-install" in reached:
        guest += [Step("end", [*VIRSH, "destroy", spec.name], when=running), Step("end", [*VIRSH, "undefine", spec.name, "--nvram", "--managed-save"], when=defined)]
    if "virsh" in reached:
        guest += [Step("end", [*VIRSH, "net-destroy", spec.network], when=up), Step("end", [*VIRSH, "net-undefine", spec.network], when=network)]
    asked = [s.when for s in guest] + [on] * systemd
    steps = [Step("ask", asked)] * bool(asked) + guest
    steps += [Step("delete", host.hook(spec.name)), Step("prune", host.hook(spec.name).parent), Step("delete", host.boot_rule(spec.name))]
    # the drop-ins go first: a host set up before may still say libvirt requires the unit, and stopping the unit would stop libvirt
    for f in host.dropins(spec.unit):
        steps += [Step("delete", f), Step("prune", f.parent)]
    if systemd:
        steps += [Step("run", ["systemctl", "daemon-reload"], when=on), Step("end", ["systemctl", "disable", "--now", spec.unit], when=on)]
    steps += [Step("delete", host.units / spec.unit)]
    if systemd:
        steps += [Step("run", ["systemctl", "daemon-reload"], may_fail=True)]     # the unit is off and its file gone; systemd forgets it at its next reload
    return steps + [
        Step("delete", host.logs / f"{spec.name}.log"),
        *([Step("keep", host.vm(spec.name), str(kept_folder(host, spec.name)))] if keep else []),
        Step("delete", host.vm(spec.name)),                          # disks, keys and the record, last
        Step("prune", host.state),
    ]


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
    account_name(spec.account)
    if spec.dns == DNS[:2]:                  # the former default: its next rebuild gives the guest the third
        spec.dns = list(DNS)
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


def not_written_over(host, name):
    """the two files that libvirt and systemd read for a VM of this name: with no such VM here, one that is there is someone else's"""
    there = [str(p) for p in (host.hook(name), host.boot_rule(name)) if os.path.lexists(p)]
    if there:
        raise Refused(f"{' and '.join(there)} would be written over: see what made it, and remove it if nothing here needs it")


def server_of(text):
    address, sep, port = text.rpartition(":")
    try:
        address, port = str(ipaddress.IPv4Address(address)), int(port)
    except ValueError:
        raise Refused("--server is IPV4-ADDRESS:PORT and --dns an IPv4 address") from None
    if not 0 < port < 65536:
        raise Refused("--server is IPV4-ADDRESS:PORT")
    if ipaddress.ip_address(address) in ipaddress.ip_network(VM_RANGE):
        raise Refused(f"--server is inside the range the VMs use ({VM_RANGE})")
    return address, port


def new_spec(host, a):
    account_name(a.account)
    here = f"{host.vm(a.name)} exists" if host.vm(a.name).exists() else here_already(a.name)
    if here:                                 # a unit that is on would not be started again, so it would not load the new rules
        raise Refused(f"the name {a.name} is in use: {here}")
    not_written_over(host, a.name)
    others = [load(host, p.name) for p in sorted(host.state.glob("*")) if (p / "vm.json").is_file()]
    taken = {s.index for s in others}
    index = a.index if a.index is not None else next((i for i in range(1, 255) if i not in taken), None)
    if index is None or not 1 <= index <= 254 or index in taken:
        raise Refused(f"index {index} is not free (1 to 254, one for each VM)")
    address, port = server_of(a.server)
    try:
        dns = [str(ipaddress.IPv4Address(d)) for d in (a.dns or DNS)]
    except ValueError:
        raise Refused("--server is IPV4-ADDRESS:PORT and --dns an IPv4 address") from None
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
    spec = Spec(a.name, index, address, port, a.server_name or "", key, a.cpus, a.memory, a.os_disk, a.data_disk, forward, dns, a.account, not a.no_keys)
    linked = linked_subnets()
    if any(n.overlaps(spec.subnet) for n in linked):
        raise Refused(f"the host is already on a network that overlaps {spec.subnet}; choose another --index")
    return spec, linked


def stands_alone(disk, kind, held=False):
    """a disk that came from elsewhere is the kind create makes, and names no other file: the guest would be given that file of this host's.
    `held`: a running guest has the file open, and qemu-img refuses to look at it without -U"""
    asked = ["-f", kind] if kind == "qcow2" else []        # the seed is probed, as virt-install probes it
    said = ask(["qemu-img", "info", *(["-U"] if held else []), *asked, "--output=json", str(disk)])
    try:
        info = json.loads(said)
        other = "backing-filename" in info or "data-file" in info.get("format-specific", {}).get("data", {})
        found = info["format"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused(f"cannot tell what {disk} is: qemu-img info answered {said.strip()[:200]!r}") from None
    if other or found != kind:
        raise Refused(f"{disk} is not a {kind} file that stands alone ({'it refers to another file' if other else f'it is {found}'})")


def roots_own(host, path, above=False):
    """`path` is a folder that no one but root can change. `above`: it only leads to such a folder, so it may be a shared one that is
    sticky (/tmp), where no account renames or removes what is another's"""
    said = path.lstat()
    owners = (0, host.owner) if above else (host.owner,)
    shared = above and said.st_mode & stat.S_ISVTX
    if not stat.S_ISDIR(said.st_mode) or said.st_uid not in owners or (said.st_mode & 0o022 and not shared):
        raise Refused(f"{path} is not a folder that root owns and no one else can write (uid {said.st_uid}, mode {said.st_mode & 0o7777:o}); "
                      + ("keep the copy below folders that only root can write" if above else f"`chown root:root {path} && chmod go-w {path}`")
                      + ", then run this again")


def roots_above(host, folder):
    """no other account can swap `folder`, or one on the way to it, for another"""
    for path in folder.parents:
        roots_own(host, path, above=True)


def roots_copy(host, folder):
    """a copy is read by root twice, to check it and to write a disk from it: no one else can change it, or swap it, in between"""
    roots_above(host, folder)
    roots_folder(host, folder, within=())
    for p in folder.iterdir():
        said = p.lstat()
        if said.st_uid != host.owner or said.st_mode & 0o022:
            raise Refused(f"{p} is not a file that root owns and no one else can write (uid {said.st_uid}, mode {said.st_mode & 0o7777:o}); "
                          f"`chown root:root {p} && chmod go-w {p}`, then run this again")


def roots_folder(host, folder, within=None):
    """a folder from elsewhere that no one but root can change while it is taken in, and that leads nowhere else: root sets the owner and
    the mode of what is in it"""
    for path in (*((host.state,) if within is None else within), folder):
        roots_own(host, path)
    other = sorted(p.name for p in folder.iterdir() if p.is_symlink() or not p.is_file())
    if other:
        raise Refused(f"{folder} holds something that is not a plain file: {', '.join(other)}")


def moved_spec(host, name):
    """the record of a folder copied from another host, checked against what this host holds already"""
    if host.vm(name).exists():
        roots_folder(host, host.vm(name))
    spec = load(host, name)
    if spec.calls or spec.called_by:       # a peer is an index on the host it was recorded on
        raise Refused(f"{name} records peers on another host: run `firewall {name} --no-peers --apply` there before the folder is copied")
    here = here_already(name)
    if here:
        raise Refused(f"{name} is on this host already: {here}")
    not_written_over(host, name)
    keys = ("tls.crt", "tls.key", "relay.key") if spec.keys else ()
    missing = [f for f in ("os.qcow2", "data.qcow2", "seed.iso", *keys) if not (host.vm(name) / f).is_file()]
    if missing:
        raise Refused(f"not in {host.vm(name)}: {', '.join(missing)}")
    for f, kind in (("os.qcow2", "qcow2"), ("data.qcow2", "qcow2"), ("seed.iso", "raw")):
        stands_alone(host.vm(name) / f, kind)
    others = [load(host, p.name) for p in sorted(host.state.glob("*")) if p.name != name and (p / "vm.json").is_file()]
    if spec.index in {s.index for s in others} or spec.forward_port in {s.forward_port for s in others}:
        raise Refused(f"index {spec.index} or port {spec.forward_port} is another VM's here; the guest's address is set on its disks")
    linked = linked_subnets()
    if any(n.overlaps(spec.subnet) for n in linked):
        raise Refused(f"the host is already on a network that overlaps {spec.subnet}, the VM's own")
    return spec, linked


def others_of(host, name):
    return [load(host, p.name) for p in sorted(host.state.glob("*")) if p.name != name and (p / "vm.json").is_file()]


def firewall_plan(host, a):
    """this VM's rules made again with a new server address or peers, and loaded. What an option does not name stays as recorded"""
    spec = load(host, a.name)
    if a.server:
        spec.server, spec.port = server_of(a.server)
    if a.no_peers:
        spec.calls, spec.called_by = {}, {}
    for attr in ("calls", "called_by"):
        if names := getattr(a, attr):
            if a.name in names:
                raise Refused(f"{a.name} cannot be its own peer")
            setattr(spec, attr, {name: load(host, name).index for name in names})
    rules = host.vm(spec.name) / "firewall.nft"
    return spec, [*ruled(spec),
                  Step("write", rules, firewall(spec, linked_subnets()), 0o600),
                  Step("run", ["systemctl", "reload", spec.unit]),     # nft loads the whole table or keeps the old one
                  Step("write", host.record(spec.name), json.dumps(record_of(spec), indent=1) + "\n", 0o600)]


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
            s.add_argument("--signins", metavar="DIR", help="the folder `vm/keys.py issue --machine NAME` made: put into the guest, then deleted here")
        if verb == "remove":
            s.add_argument("--moved", action="store_true", help="the VM goes on on another host: remove this copy and leave its sign-ins live")
        if verb == "rebuild":
            s.add_argument("--shutdown-wait", type=int, default=180, metavar="SECONDS", help="how long the guest gets to stop (180)")
    f = sub.add_parser("firewall")
    f.add_argument("name")
    f.add_argument("--apply", action="store_true", help="do it (without this the plan is printed and nothing changes)")
    f.add_argument("--host-root", default="/", help=argparse.SUPPRESS)
    f.add_argument("--server", metavar="IP:PORT", help="the one address the guest may reach besides the internet, and the one forwarded to its listener")
    f.add_argument("--calls", action="append", metavar="VM", help="a VM whose port 22 this guest may call (repeatable; replaces the list)")
    f.add_argument("--called-by", action="append", metavar="VM", help="a VM that may call this guest's port 22 (repeatable; replaces the list)")
    f.add_argument("--no-peers", action="store_true", help="no VM calls this guest and it calls none")
    c = sub.choices["create"]
    c.add_argument("--server", required=True, metavar="IP:PORT", help="the one address and port the guest may reach besides the internet")
    c.add_argument("--server-name", help="a host name the guest resolves to the server's address")
    c.add_argument("--maint-key", required=True, help="the operator's SSH public key, for the maintenance account")
    c.add_argument("--account", default=ACCOUNT, help=f"the guest's user that runs everything ({ACCOUNT}); rebuild and adopt keep it")
    c.add_argument("--no-keys", action="store_true", help="make no certificate, TLS key or relay key, for a VM that serves no listener; rebuild and adopt keep it")
    c.add_argument("--cpus", type=int, default=2)
    c.add_argument("--memory", type=int, default=4096, help="MiB")
    c.add_argument("--os-disk", type=int, default=20, help="GiB")
    c.add_argument("--data-disk", type=int, default=20, help="GiB, mounted at /home")
    c.add_argument("--index", type=int, help="which private subnet, 1 to 254 (default: the first free)")
    c.add_argument("--port", type=int, help=f"the host port forwarded to the guest's listener (default {FORWARD_BASE} + index)")
    c.add_argument("--dns", action="append", help="a public resolver for the guest (repeatable)")
    c.add_argument("--restore-from", metavar="DIR", help="start the data disk from a checked copy of this VM's (vm/datadisk.py, or what remove kept), not blank")
    return p


def undo(verb, host, spec, reached):
    """takes back what a failed create or adopt made. Where the host does not answer, the rest stays together, the rules with the guest and
    the record with both, and is named; the failure that led here is still the one the command ends with"""
    left = (remove_plan if verb == "create" else undo_adopt_plan)(host, spec, reached)
    try:
        while left:
            run_step(left[0], spec, host)
            left.pop(0)
    except (Refused, OSError, KeyboardInterrupt) as e:
        how = f"`remove {spec.name} --apply` does it" if verb == "create" else "do it by hand and adopt again (`remove` would delete the disks too)"
        say(f"not all of it could be removed: {e}\nstill to do, in this order, once the host answers; {how}:", *(s.show() for s in left))


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if not NAME.fullmatch(a.name):
            raise Refused("a name is 2 to 32 of a-z, 0-9 and '-', starting with a letter")
        host = Host(a.host_root)
        check_host(host)
        if a.apply and str(host.root) == "/" and os.geteuid() != 0:
            raise Refused("--apply needs root")
        with lock_host(host) if a.apply else contextlib.nullcontext():     # held until the command has ended, its undo included
            return command(host, a)
    except (Refused, OSError) as e:
        say(f"refused: {e}")
        return 1
    except Killed as e:
        say(f"stopped: {e}")
        return 1


def command(host, a):
    if a.apply:
        os.umask(0o077)                  # qemu-img and openssl make their files by it; what others read gets its mode set outright
        catch_kills()
    tools = ["virsh", "systemctl"]
    if a.verb not in ("remove", "firewall"):
        tools += ["chmod"]
    if a.verb in ("create", "rebuild"):
        tools += ["qemu-img", "genisoimage"]
    if a.verb in ("rebuild", "firewall"):
        tools += ["nft"]
    signins = bundle_of(a.signins) if getattr(a, "signins", None) else None
    needs, notes = [], []            # needs: (what the plan says, the check), all passed before anything is changed
    if a.verb == "create":
        if a.no_keys and a.restore_from:     # a copy can hold credential files (what remove kept does), and a VM without keys takes none
            raise Refused("--no-keys cannot be combined with --restore-from")
        if a.no_keys and signins:
            raise Refused("--no-keys cannot be combined with --signins")
        spec, linked = new_spec(host, a)
        restored = None
        if a.restore_from:
            copy = Path(a.restore_from).resolve()
            roots_copy(host, copy)
            restored = copy, checked_copy(copy, spec.name, spec.account)
            if "data.qcow2" not in restored[1]["files"]:
                raise Refused(f"{copy} holds no data.qcow2")
            spec.data_disk = restored[1]["data_disk"]
        steps = create_plan(host, spec, image_of(a), linked, signins, restored)
        tools += ["virt-install", "openssl", "nft", "mkfs.ext4"]
    elif a.verb == "rebuild":
        spec = load(host, a.name)
        if signins and not spec.keys:
            raise Refused(f"{a.name} was made with --no-keys, so it takes no --signins")
        if not (host.vm(a.name) / "data.qcow2").is_file():
            raise Refused(f"the data disk is missing ({host.vm(a.name) / 'data.qcow2'}); a rebuild would start the user on an empty /home")
        old = kept_token(host.vm(a.name))
        if old and old != (signins or {}).get("client.token"):      # the same token: a rebuild that was cut short, run again
            needs.append((f"the server to refuse the sign-ins {a.name} holds now", lambda: signins_ended(a.name, host.vm(a.name), old)))
        steps = rebuild_plan(host, spec, image_of(a), a.shutdown_wait, signins, held=any(os.path.lexists(host.vm(a.name) / f) for f in SIGNIN_FILES))
    elif a.verb == "firewall":
        spec, steps = firewall_plan(host, a)
    elif a.verb == "adopt":
        spec, linked = moved_spec(host, a.name)
        d = host.vm(spec.name)
        # as create makes them, whatever the copy made of their owners and modes
        steps = [Step("run", ["chown", "-hR", "root:root", d]), Step("run", ["chmod", "711", d]),
                 private(*(d / f for f in ("os.qcow2", "data.qcow2", "seed.iso", "tls.key", "relay.key", "vm.json", "user-data", DISK_ID, *SIGNIN_FILES) if (d / f).is_file()),
                         *sorted(d.glob("data-before-restore-*.qcow2"))),
                 *host_plan(host, spec, linked)]
        tools += ["virt-install", "nft", "chown"]
    else:
        spec = load(host, a.name)
        if named := [o.name for o in others_of(host, a.name) if a.name in o.calls or a.name in o.called_by]:
            raise Refused(f"{', '.join(named)} still names {a.name} as a peer, and the next VM at its address would inherit that: set their peers with `firewall` first")
        steps = remove_plan(host, spec, keep=True)
        if a.moved:
            notes.append(f"the sign-ins of {a.name} stay live, for the copy that was moved")
        elif old := kept_token(host.vm(a.name)):
            needs.append((f"the server to refuse the sign-ins {a.name} was given", lambda: signins_ended(a.name, host.vm(a.name), old)))
    if signins:
        needs.append((f"the server to take --signins as the machine {a.name}'s, held to one member's own", lambda: takes_signins(a.name, signins)))
    print(f"plan: {a.verb} {a.name} (guest {spec.guest}, host port {spec.forward_port}, server {spec.server}:{spec.port})")
    if a.verb == "remove":
        print("this deletes the system disk and the keys; the data disk is kept")
    for line in notes:
        print(line)
    for what, _ in needs:
        print(f"need   {what}   [else refuse]")
    for step in steps:
        print(step.show())
    if signins:
        print(f"delete {Path(a.signins).absolute()}   [when everything above is done]")
    if not a.apply:
        print("nothing was changed; --apply does it")
        return 0
    check_apply(tools)
    for _, check in needs:
        check()
    if a.verb in ("create", "adopt") and str(host.root) == "/" and Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        raise Refused("IPv4 forwarding is off on this host (docs/user-vm.md)")
    sys.stdout.flush()
    started = []
    try:
        for step in steps:
            started.append(step)
            run_step(step, spec, host)
    except (Refused, OSError, KeyboardInterrupt) as e:
        deaf()
        if a.verb in ("create", "adopt"):
            say(f"{a.verb} failed: {e}\nremoving what it made")
            undo(a.verb, host, spec, {s.what[0] for s in started if s.kind == "run"})
        elif a.verb == "rebuild" and any(s.kind == "stop" for s in started[:-1]):
            say(f"{a.name} is off and was not rebuilt to the end; its data disk is as it was. Run the same rebuild again")
        if signins:
            say(f"the sign-ins in {a.signins} are still live: run this again with them, or end them on the board's host with "
                f"`python3 vm/keys.py revoke --machine {a.name}`")
        raise
    if signins:
        spent(signins, Path(a.signins).absolute())
    say(f"done: {a.verb} {a.name}", to=sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
