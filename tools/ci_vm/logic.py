"""The decisions and file texts of the CI runner VMs: what a config says, when a slot's guest is started or destroyed, how much
room there is, what the firewall, libvirt and cloud-init are told, and how GitHub's and the guest's answers are read. No I/O: ci_vm.py
(the host) and mint.py (where the runner configs are made) do that. docs/ci-runner-vms.md is the page."""
import base64, binascii, datetime, hashlib, ipaddress, json, math, re, sys, tomllib, urllib.parse
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vm"))      # vm/create.py: the VM helpers already held by tests
import create                                                            # noqa: E402

Refused = create.Refused

BUILD, PROOF, FIRST_SLOT = 0, 1, 2
LAST_INDEX = 255
MAX_SLOTS = LAST_INDEX - FIRST_SLOT + 1
TABLE = "ci_vm"
BRIDGE = "civm"
RUNNER_UP, JOB_STARTED, IMAGE_OK, PROBE = "CI_VM_RUNNER_UP", "CI_VM_JOB_STARTED", "CI_VM_IMAGE_OK", "CI_VM_PROBE"
LISTENING = "CI_VM_LISTENING"
SPOOL_MAX_AGE = 3600
PAIR = ("job_started.sh", "run_one_job.sh")      # the two reviewed guest files, in the order they are hashed
LAN = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TAILNET = ipaddress.ip_network("100.64.0.0/10")
BUILD_MINUTES = 45
YOUNG = 300                                      # a guest that ends younger than this without a job counts as a failed start


@dataclass(frozen=True)
class Size:
    cpus: int
    memory_mib: int
    disk_gib: int
    wall_minutes: int


SIZES = {"light": Size(2, 4096, 30, 60), "heavy": Size(4, 8192, 40, 200)}
PEER = Size(1, 1024, 10, 10)          # the net proof's second guest: it only listens


@dataclass(frozen=True)
class Config:
    repositories: tuple
    state_dir: Path
    slots: int
    kind: str
    size: Size
    reserve_cpus: int
    reserve_memory_mib: int
    lease: bool
    give_way_minutes: int
    boot_minutes: int
    idle_minutes: int
    subnet: ipaddress.IPv4Network
    dns: tuple
    refuse: tuple
    image_url: str
    sums_url: str
    build: Size
    proof: dict

    @property
    def indexes(self):
        return range(FIRST_SLOT, FIRST_SLOT + self.slots)


# ---- the two config files ------------------------------------------------------------------------------------------------

NEEDED = object()


def _toml(text):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise Refused(f"the config is not TOML: {e}") from None


def _table(value, where, keys):
    """a table holding none but these keys: a key nobody reads (a token file, a misspelled limit) is refused, not skipped"""
    if not isinstance(value, dict):
        raise Refused(f"{where} is not a table")
    unknown = sorted(set(value) - set(keys))
    if unknown:
        raise Refused(f"{where} has a key that is not known: {', '.join(unknown)}")
    return value


def _get(table, where, key, kind, default=NEEDED, low=None):
    if key not in table:
        if default is NEEDED:
            raise Refused(f"{where}: {key} is missing")
        return default
    value = table[key]
    if type(value) is not kind:          # not isinstance: true is not a number here
        raise Refused(f"{where}: {key} is not of type {kind.__name__}")
    if low is not None and value < low:
        raise Refused(f"{where}: {key} is below {low}")
    return value


def _strings(table, where, key, pattern, default=NEEDED):
    values = _get(table, where, key, list, default)
    if not all(isinstance(v, str) and re.fullmatch(pattern, v) for v in values):
        raise Refused(f"{where}: {key} has an entry of the wrong shape")
    return values


def _network(text):
    try:
        return ipaddress.IPv4Network(text)
    except ValueError:
        raise Refused(f"not an IPv4 network: {text!r}") from None


def _address(text):
    try:
        return ipaddress.IPv4Address(text)
    except ValueError:
        raise Refused(f"not an IPv4 address: {text!r}") from None


def target(text, key):
    """("192.0.2.1", 22) of "192.0.2.1:22" """
    if not isinstance(text, str) or not re.fullmatch(r"[0-9.]+:[0-9]{1,5}", text):
        raise Refused(f"proof: {key} is not IPv4:port")
    address, port = text.rsplit(":", 1)
    if not 1 <= int(port) <= 65535:
        raise Refused(f"proof: {key} has no such port")
    return str(_address(address)), int(port)


def _https(table, key):
    url = _get(table, "image", key, str)
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        parts, host = None, None
    if not host or parts.scheme != "https" or "@" in parts.netloc or "?" in url or "#" in url or url.split() != [url]:
        raise Refused(f"image: {key} is not a plain https address")
    return url


def parse_config(text):
    top = _table(_toml(text), "the config", ("state_dir", "repositories", "host", "size", "limits", "network", "image", "proof"))
    state_dir = _get(top, "the config", "state_dir", str, "/var/lib/ci-vm")
    if not re.fullmatch(r"/[A-Za-z0-9._/-]+", state_dir) or ".." in state_dir.split("/"):
        raise Refused("state_dir is not a plain absolute path")
    repositories = _strings(top, "the config", "repositories", r"[A-Za-z0-9-]+/(?!\.\.?$)[A-Za-z0-9._-]+")
    if not repositories:
        raise Refused("repositories is empty")

    host = _table(top.get("host", {}), "host", ("slots", "kind", "reserve_cpus", "reserve_memory_mib", "lease", "give_way_minutes"))
    slots = _get(host, "host", "slots", int, low=1)
    if slots > MAX_SLOTS:
        raise Refused(f"host: slots is above {MAX_SLOTS}")
    kind = _get(host, "host", "kind", str)
    if kind not in SIZES:
        raise Refused("host: kind is light or heavy")

    sizes = {}
    size_tables = _table(top.get("size", {}), "size", tuple(SIZES))
    for name, usual in SIZES.items():
        where = f"size.{name}"
        table = _table(size_tables.get(name, {}), where, ("cpus", "memory_mib", "disk_gib", "wall_minutes"))
        sizes[name] = Size(*(_get(table, where, key, int, getattr(usual, key), 1) for key in ("cpus", "memory_mib", "disk_gib", "wall_minutes")))

    limits = _table(top.get("limits", {}), "limits", ("boot_minutes", "idle_minutes"))
    network = _table(top.get("network", {}), "network", ("subnet", "dns", "refuse"))
    subnet = _network(_get(network, "network", "subnet", str, "10.232.0.0/16"))
    if subnet.prefixlen != 16 or not any(subnet.subnet_of(n) for n in LAN):
        raise Refused("network: subnet is not a private /16")
    refuse = tuple(_network(n) for n in _strings(network, "network", "refuse", r"[0-9./]+", []))
    dns = tuple(_address(a) for a in _strings(network, "network", "dns", r"[0-9.]+", ["1.1.1.1", "9.9.9.9"]))
    if not dns:
        raise Refused("network: dns is empty")
    if any(a in n for a in dns for n in (*create.BLOCKED, *refuse)):
        raise Refused("network: dns names a resolver that guests may not reach")

    image = _table(top.get("image", {}), "image", ("url", "sums_url", "cpus", "memory_mib"))
    build = Size(_get(image, "image", "cpus", int, 2, 1), _get(image, "image", "memory_mib", int, 4096, 1024), sizes[kind].disk_gib, BUILD_MINUTES)

    proof = top.get("proof", {})
    if not isinstance(proof, dict):
        raise Refused("proof is not a table")
    for name in proof:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or re.fullmatch(r"host[0-9]+|internet|ipv6|resolve", name):
            raise Refused(f"proof: {name!r} is not a name a target may have")

    return Config(repositories=tuple(repositories), state_dir=Path(state_dir), slots=slots, kind=kind, size=sizes[kind],
                  reserve_cpus=_get(host, "host", "reserve_cpus", int, low=0), reserve_memory_mib=_get(host, "host", "reserve_memory_mib", int, low=0),
                  lease=_get(host, "host", "lease", bool, False), give_way_minutes=_get(host, "host", "give_way_minutes", int, 0, 0),
                  boot_minutes=_get(limits, "limits", "boot_minutes", int, 15, 1), idle_minutes=_get(limits, "limits", "idle_minutes", int, 360, 1),
                  subnet=subnet, dns=tuple(str(a) for a in dns), refuse=refuse, image_url=_https(image, "url"), sums_url=_https(image, "sums_url"),
                  build=build, proof={name: target(value, name) for name, value in proof.items()})


# ---- what each guest is called and where it sits ---------------------------------------------------------------------------

def name(n):
    return f"ci-vm-{n}"


def bridge(n):
    return f"{BRIDGE}{n}"


def mac(n):
    return f"52:54:00:c1:00:{n:02x}"


def gateway(cfg, n):
    return str(cfg.subnet.network_address + 256 * n + 1)


def guest(cfg, n):
    return str(cfg.subnet.network_address + 256 * n + 2)


def clashes(linked, subnet):
    """the host's linked networks that overlap the guests' subnet, our own bridges' /24s aside"""
    return [n for n in linked if n.overlaps(subnet) and not (n.prefixlen == 24 and n.subnet_of(subnet))]


# ---- a slot's life -----------------------------------------------------------------------------------------------------

def record(now, runner, base):
    return {"phase": "boot", "created": now, "busy_at": None, "runner": runner, "base": base}


def advance(record, console, now):
    if record["phase"] == "busy":
        return record
    if JOB_STARTED in console:
        return {**record, "phase": "busy", "busy_at": now}
    if record["phase"] == "boot" and RUNNER_UP in console:
        return {**record, "phase": "idle"}
    return record


def decide(cfg, record, guest_up, now, paused_for=None, rules=True, proven=True):
    """(start|wait|destroy|clean, why) for one slot"""
    if not guest_up:
        if record:
            return "clean", "its guest is gone"
        if not rules:
            return "wait", "the firewall rules are not loaded"
        if not proven:
            return "wait", "no proven image"
        if paused_for is not None:
            return "wait", "paused"
        return "start", "the slot is empty"
    if not rules:
        return "destroy", "the firewall rules are not loaded"
    if not record:
        return "destroy", "a guest without a record"
    phase = record["phase"]
    busy = phase == "busy"
    if not proven and not busy:
        return "destroy", "no proven image"
    if paused_for is not None and (not busy or paused_for >= cfg.give_way_minutes * 60):
        return "destroy", "giving way"
    if phase == "boot" and now - record["created"] > cfg.boot_minutes * 60:
        return "destroy", "the runner did not come up in time"
    if phase == "idle" and now - record["created"] > cfg.idle_minutes * 60:
        return "destroy", "idle too long"
    if busy and now - record["busy_at"] > cfg.size.wall_minutes * 60:
        return "destroy", "the job ran past its limit"
    return "wait", phase


def failed(record, now):
    return bool(record) and record["phase"] != "busy" and (record["phase"] == "boot" or now - record["created"] < YOUNG)


def backoff(n):
    return 0 if n < 1 else min(900, 15 * 2 ** min(n - 1, 10))


def paused(cfg, now, lease_text, pause_file_exists):
    """a pause file always wins. With host.lease the host is also paused unless a lease says until when not to be: one that has run
    out, is missing or cannot be read pauses it"""
    if pause_file_exists:
        return True
    if not cfg.lease:
        return False
    try:
        return now >= int(lease_text.strip())
    except (AttributeError, ValueError):
        return True


# ---- room --------------------------------------------------------------------------------------------------------------

def memory_of(meminfo):
    """(MemTotal, MemAvailable) in MiB"""
    found = dict(re.findall(r"^(MemTotal|MemAvailable):\s+([0-9]+) kB$", meminfo, re.M))
    if len(found) != 2:
        raise Refused("cannot read the host's memory")
    return int(found["MemTotal"]) // 1024, int(found["MemAvailable"]) // 1024


def room(cfg, size, running_sizes, total_cpus, total_mib, available_mib):
    """None when one more guest of this size fits, else why not"""
    if size.cpus + sum(s.cpus for s in running_sizes) > total_cpus - cfg.reserve_cpus:
        return "no CPUs left"
    if size.memory_mib + sum(s.memory_mib for s in running_sizes) > total_mib - cfg.reserve_memory_mib:
        return "no memory left"
    if size.memory_mib > available_mib:
        return "not enough memory available now"
    return None


def free_slots(cfg, jobs_up, pending, running, total_cpus, total_mib, available_mib):
    sizes = [*running, cfg.build, PEER, *[cfg.size] * pending]        # the room of the net proof's two guests is always kept
    free = 0
    while jobs_up + pending + free < cfg.slots and room(cfg, cfg.size, sizes, total_cpus, total_mib, available_mib) is None:
        sizes.append(cfg.size)
        free += 1
    return free


# ---- the reviewed pair and minting -----------------------------------------------------------------------------------------

def pair_digest(hook, shell):
    return hashlib.sha256(hook + shell).hexdigest()[:12]


def repositories_file(cfg):
    return "".join(f"{r}\n" for r in cfg.repositories)


def pair_failures(results, digest, listed):
    """what a guest read of its own image (base64) against what the checkout and the config say it should hold"""
    try:
        hook, shell, repositories = (base64.b64decode(results[key][0], validate=True) for key in ("hook", "shell", "repositories"))
    except (KeyError, IndexError, ValueError, binascii.Error):
        hook = shell = repositories = b""
    if not (hook and shell and repositories):
        return ["the image's files could not be read"]
    failures = []
    if pair_digest(hook, shell) != digest:
        failures.append("the image's job scripts are not the checkout's: rebuild the image")
    if repositories != listed:
        failures.append("the image's repository list is not the config's: rebuild the image")
    return failures


def proof_targets(cfg, own):
    """what is wrong with the proof targets: one that is the host's own address would be dropped as input, and prove nothing about forwarding"""
    failures = [f"proof.{key} is not set" for key in ("lan", "tailnet") if key not in cfg.proof]
    for key, (address, _) in cfg.proof.items():
        ip = ipaddress.ip_address(address)
        if address in own:
            failures.append(f"proof.{key} is one of the host's own addresses")
        if ip in cfg.subnet:
            failures.append(f"proof.{key} is inside the guests' subnet")
        if key == "lan" and not any(ip in n for n in (*LAN, *cfg.refuse)):
            failures.append("proof.lan is neither a private address nor in network.refuse")
        if key == "tailnet" and ip not in TAILNET:
            failures.append(f"proof.tailnet is not inside {TAILNET}")
    return failures


def runner_labels(labels, digest, proof_at):
    checked = datetime.datetime.fromtimestamp(proof_at, datetime.timezone.utc).strftime("%Y%m%dT%H%M")
    return [*labels, f"pair-{digest}", f"checked-{checked}"]


def may_mint(state, digest, now, max_age_s):
    """None when a host that says this may be given runners, else why not"""
    if not isinstance(state, dict) or type(state.get("free")) is not int or state["free"] < 0:
        return "the host's answer is not understood"
    at = state.get("proof_at")
    if not state.get("digest") or type(at) not in (int, float) or not math.isfinite(at):
        return "the host has no proven image"
    if state["digest"] != digest:
        return "the host's image holds other job scripts than this checkout: rebuild it"
    if at < now - max_age_s or at > now + 300:
        return "the host's proof is too old, or dated ahead of this clock"
    return None


@dataclass(frozen=True)
class MintHost:
    name: str
    command: tuple
    labels: tuple


def parse_mint_config(text):
    """(organization, runner group, the oldest proof accepted in seconds, hosts)"""
    top = _table(_toml(text), "the mint config", ("org", "runner_group_id", "max_proof_age_hours", "hosts"))
    org = _get(top, "the mint config", "org", str)
    if not re.fullmatch(r"[A-Za-z0-9-]+", org):
        raise Refused("org is not an organization name")
    group = _get(top, "the mint config", "runner_group_id", int, low=1)
    age = _get(top, "the mint config", "max_proof_age_hours", int, 30, 1) * 3600
    tables = top.get("hosts")
    if not isinstance(tables, dict) or not tables:
        raise Refused("the mint config names no host")
    hosts = []
    for host, table in tables.items():
        where = f"hosts.{host}"
        if not re.fullmatch(r"[a-z0-9-]{1,30}", host):
            raise Refused(f"{host!r} is not a host name")
        _table(table, where, ("command", "labels"))
        command = _strings(table, where, "command", r"[A-Za-z0-9._@:/=+-]+")       # ssh hands these to a shell
        labels = _strings(table, where, "labels", r"(?!(?i:pair-|checked-))[A-Za-z0-9._-]{1,64}")
        if not command or not labels:
            raise Refused(f"{where}: command and labels may not be empty")
        hosts.append(MintHost(host, tuple(command), tuple(labels)))
    return org, group, age, hosts


# ---- the firewall ------------------------------------------------------------------------------------------------------

def firewall(cfg, linked):
    """nft text that replaces the whole table in one load. A guest reaches public IPv4 addresses and nothing else: not the host, not
    another guest, no private, shared or linked network"""
    blocked = ", ".join(str(n) for n in ipaddress.collapse_addresses([*create.BLOCKED, *linked, *cfg.refuse]))
    sources = "".join(f'\n        iifname "{bridge(n)}" ip saddr != {guest(cfg, n)} drop' for n in (BUILD, PROOF, *cfg.indexes))
    return f"""table inet {TABLE}
delete table inet {TABLE}
table inet {TABLE} {{
    set blocked4 {{
        type ipv4_addr
        flags interval
        elements = {{ {blocked} }}
    }}
    chain input {{
        type filter hook input priority filter - 5; policy accept;
        iifname "{BRIDGE}*" drop
    }}
    chain forward {{
        type filter hook forward priority filter - 5; policy accept;
        iifname "{BRIDGE}*" jump from_guest
        oifname "{BRIDGE}*" jump to_guest
    }}
    chain from_guest {{
        meta nfproto != ipv4 drop{sources}
        oifname "{BRIDGE}*" drop
        ip daddr @blocked4 drop
        accept
    }}
    chain to_guest {{
        ct state established,related accept
        drop
    }}
    chain postrouting {{
        type nat hook postrouting priority srcnat; policy accept;
        ip saddr {cfg.subnet} oifname != "{BRIDGE}*" masquerade
    }}
}}
"""


# ---- libvirt and cloud-init --------------------------------------------------------------------------------------------

def network_xml(cfg, n):
    return f"""<network>
  <name>{name(n)}</name>
  <forward mode='open'/>
  <bridge name='{bridge(n)}' stp='off' delay='0'/>
  <dns enable='no'/>
  <ip address='{gateway(cfg, n)}' netmask='255.255.255.0'/>
</network>
"""


def domain_xml(n, size, folder):
    return f"""<domain type='kvm'>
  <name>{name(n)}</name>
  <memory unit='MiB'>{size.memory_mib}</memory>
  <vcpu>{size.cpus}</vcpu>
  <os>
    <type arch='x86_64' machine='q35'>hvm</type>
    <boot dev='hd'/>
  </os>
  <features><acpi/><apic/></features>
  <cpu mode='host-passthrough'>
    <feature policy='disable' name='vmx'/>
    <feature policy='disable' name='svm'/>
  </cpu>
  <on_poweroff>destroy</on_poweroff>
  <on_reboot>destroy</on_reboot>
  <on_crash>destroy</on_crash>
  <devices>
    <disk type='file' device='disk'>
      <driver name='qemu' type='qcow2' discard='unmap'/>
      <source file='{folder}/os.qcow2'/>
      <target dev='vda' bus='virtio'/>
    </disk>
    <disk type='file' device='cdrom'>
      <driver name='qemu' type='raw'/>
      <source file='{folder}/seed.iso'/>
      <target dev='sda' bus='sata'/>
      <readonly/>
    </disk>
    <interface type='network'>
      <source network='{name(n)}'/>
      <mac address='{mac(n)}'/>
      <model type='virtio'/>
    </interface>
    <serial type='pty'>
      <log file='{folder}/console.log' append='off'/>
      <target port='0'/>
    </serial>
    <console type='pty'><target type='serial' port='0'/></console>
    <rng model='virtio'><backend model='random'>/dev/urandom</backend></rng>
    <memballoon model='none'/>
  </devices>
</domain>
"""


def user_data(files, command):
    """cloud-init's user data: these (path, content, mode) files, then this one command; no account, password or SSH key"""
    return "#cloud-config\n" + json.dumps({
        "users": [], "ssh_pwauth": False, "disable_root": True, "ssh_deletekeys": False, "ssh_genkeytypes": [],
        "write_files": [{"path": path, "content": content, "permissions": f"{mode:04o}"} for path, content, mode in files],
        "runcmd": [command]})


def job_user_data(cfg, jitconfig):
    cap = (cfg.idle_minutes + cfg.size.wall_minutes) * 60
    return user_data([("/run/ci-vm-job/jitconfig", jitconfig, 0o600)], ["bash", "/opt/ci-vm/run_one_job.sh", str(cap)])


def meta_data(n, instance):
    return json.dumps({"instance-id": instance, "local-hostname": name(n)})


def network_config(cfg, n):
    return json.dumps({"version": 2, "ethernets": {"lan": {
        "match": {"macaddress": mac(n)}, "set-name": "lan0", "addresses": [f"{guest(cfg, n)}/24"], "dhcp6": False, "accept-ra": False,
        "routes": [{"to": "default", "via": gateway(cfg, n)}], "nameservers": {"addresses": list(cfg.dns)}}}})


# ---- reading what comes from outside -----------------------------------------------------------------------------------

def one_job(said):
    runner, jitconfig = said.get("runner_name"), said.get("jitconfig")
    if not isinstance(runner, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", runner):
        raise Refused("not a runner name")
    if not isinstance(jitconfig, str) or not re.fullmatch(r"[A-Za-z0-9+/=_-]{1,65536}", jitconfig):
        raise Refused("not a runner config")
    return runner, jitconfig


def spool_config(text):
    try:
        said = json.loads(text)
    except (ValueError, RecursionError):
        said = None
    if not isinstance(said, dict) or set(said) != {"runner_name", "jitconfig", "digest"}:
        raise Refused("not a runner config")
    digest = said["digest"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{12}", digest):
        raise Refused("not a digest")
    return (*one_job(said), digest)


def pick_runner(release):
    """(address, SHA-256) of the Linux x64 runner in GitHub's answer about the latest release of actions/runner"""
    try:
        version = re.fullmatch(r"v([0-9]+\.[0-9]+\.[0-9]+)", release["tag_name"])[1]
        asset = next(a for a in release["assets"] if a["name"] == f"actions-runner-linux-x64-{version}.tar.gz")
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", asset["digest"])[1]
        url = asset["browser_download_url"]
        if not url.startswith("https://github.com/actions/runner/releases/download/") or url.split() != [url]:
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        raise Refused("the latest runner release is not as expected") from None
    return url, digest


def sum_of(sums, file_name):
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].removeprefix("*") == file_name and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            return parts[0]
    raise Refused(f"the sums file has no SHA-256 for {file_name}")


def waiting(answers):
    if not all(isinstance(a, dict) and type(a.get("total_count")) is int for a in answers):
        return None
    return sum(a["total_count"] for a in answers)


def probe_results(console, nonce):
    """({name: [values]}, whether the probe reached its end) of the lines a probe with this nonce wrote"""
    results = {}
    for line in console.splitlines():
        parts = line.strip().split(" ", 3)
        if len(parts) >= 3 and parts[0] == PROBE and parts[1] == nonce:
            results.setdefault(parts[2], []).append(parts[3] if len(parts) == 4 else "")
    return results, "end" in results


def verdict(results, ended, expected):
    failures = [] if ended else ["the probe did not finish"]
    return failures + [f"{key}: expected {value}, got {', '.join(results.get(key, [])) or 'nothing'}"
                       for key, value in expected.items() if results.get(key) != [value]]
