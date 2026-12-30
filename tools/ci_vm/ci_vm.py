#!/usr/bin/env python3
"""tools/ci_vm/ci_vm.py: a host of self-hosted GitHub Actions runners, each job in a KVM guest made for it and deleted when it ends.
The host holds no GitHub sign-in: runner configs are made elsewhere (mint.py) and handed to `spool-put`. Stdlib only.

    ci_vm.py --config FILE setup [--apply] | image | proof [net|keys|clean|pair|all] | run
    ci_vm.py --config FILE pause | resume | lease --minutes N | demand | spool-state | spool-put | halt jobs|build | clean

Everything but `setup` without --apply needs root. docs/ci-runner-vms.md is the page."""
import argparse, contextlib, dataclasses, fcntl, http.client, ipaddress, json, os, re, secrets, shutil, socket, sys, time, urllib.request
from pathlib import Path

import logic
from logic import Refused, create

RELEASES = "https://api.github.com/repos/actions/runner/releases/latest"
RUNS = "https://api.github.com/repos/{repo}/actions/runs?status={status}&per_page=1"
FETCH_WAIT = 60
TICK = 5
BUILD_WAIT = 45 * 60
PROBE_WAIT = 10 * 60
PEER_PORT = 7777                     # what the peer guest of the net proof listens on
HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[1]
UNIT_FOLDER = Path("/etc/systemd/system")
UNITS = ("ci-vm-firewall.service", "ci-vm.service", "ci-vm-image.service", "ci-vm-image.timer")


# ---- the state folder --------------------------------------------------------------------------------------------------

def folder_of(path, mode=0o711):
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(mode)          # 0711: the hypervisor's user walks through, and lists nothing
    return path


def state_folder(cfg, name=None, mode=0o711):
    top = folder_of(cfg.state_dir)
    return folder_of(top / name, mode) if name else top


def slot_folder(cfg, n):
    return cfg.state_dir / "slots" / str(n)


def make_slot_folder(cfg, n):
    state_folder(cfg, "slots")
    return folder_of(slot_folder(cfg, n))


@contextlib.contextmanager
def lock(cfg, name):
    fd = os.open(state_folder(cfg) / f"{name}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused(f"another '{name}' is running on this host") from None
        yield
    finally:
        os.close(fd)


def read_record(cfg, n):
    try:
        said = json.loads((slot_folder(cfg, n) / "slot.json").read_text())
    except (OSError, ValueError):
        return None
    return said if isinstance(said, dict) and said.get("phase") in ("boot", "idle", "busy") else None


def write_record(cfg, n, record):
    create.write(slot_folder(cfg, n) / "slot.json", json.dumps(record), 0o600)


def console(cfg, n):
    text = []
    for name in ("console.log.0", "console.log"):
        with contextlib.suppress(FileNotFoundError):
            with open(slot_folder(cfg, n) / name, "rb") as f:
                f.seek(max(0, os.fstat(f.fileno()).st_size - 1_000_000))
                text.append(f.read(1_000_000).decode(errors="replace"))
    return "".join(text)


# ---- guests ------------------------------------------------------------------------------------------------------------

def running():
    return set(create.listed("list"))


def destroy(n):
    name = logic.name(n)
    if name not in running():
        return
    try:
        create.act([*create.VIRSH, "destroy", name])
    except Refused:
        if name in running():          # one that ended by itself meanwhile is what was wanted
            raise


def discard(cfg, n):
    destroy(n)
    if slot_folder(cfg, n).exists():
        shutil.rmtree(slot_folder(cfg, n))


def overlay(cfg, n, base):
    folder = make_slot_folder(cfg, n)
    create.act(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", base, folder / "os.qcow2"])
    return folder


def boot(cfg, n, size, user_data):
    folder = slot_folder(cfg, n)
    seeds = [folder / "user-data", folder / "meta-data", folder / "network-config"]
    try:
        for path, text in zip(seeds, (user_data, logic.meta_data(n, f"{logic.name(n)}-{secrets.token_hex(8)}"), logic.network_config(cfg, n)), strict=True):
            create.write(path, text, 0o600)
        create.act(["genisoimage", "-quiet", "-output", folder / "seed.iso", "-volid", "cidata", "-joliet", "-rock", *seeds])
    finally:
        seeds[0].unlink(missing_ok=True)          # it holds the runner config
    (folder / "seed.iso").chmod(0o600)
    create.write(folder / "domain.xml", logic.domain_xml(n, size, folder), 0o600)
    create.act([*create.VIRSH, "create", folder / "domain.xml"])


def wait_off(cfg, n, wait):
    """until the build or proof guest has powered off. Without the firewall rules it is destroyed: the controller watches only job slots"""
    end = time.monotonic() + wait
    while True:
        up = logic.name(n) in running()
        if not rules_loaded(cfg):
            destroy(n)
            raise Refused("the firewall rules are not loaded: the guest was destroyed")
        if not up:
            return
        if time.monotonic() >= end:
            raise Refused(f"the guest did not power off in {wait} s")
        time.sleep(TICK)


# ---- the host ----------------------------------------------------------------------------------------------------------

def current_base(cfg):
    images = cfg.state_dir / "images"
    try:
        name = (images / "current").read_text().strip()
    except FileNotFoundError:
        raise Refused("no image has been built") from None
    if not name or "/" in name or not (images / name).is_file():
        raise Refused(f"{images / 'current'} names no image")
    return images / name


def host_has():
    return (os.cpu_count() or 1, *logic.memory_of(Path("/proc/meminfo").read_text()))


def host_room(cfg, size, sizes):
    return logic.room(cfg, size, sizes, *host_has())


def proven(cfg):
    """the record of the proofs, only while it is about the image in use, the checkout's job scripts and the config's repository list:
    a repository taken off the list is allowed no more, image rebuilt or not"""
    try:
        said = json.loads((cfg.state_dir / "proof.json").read_text())
        base = current_base(cfg)
        if (said["base"] == base.name and said["mtime_ns"] == base.stat().st_mtime_ns and said["at"]
                and said["digest"] == repo_digest() and said["repositories"] == logic.repositories_file(cfg)):
            return said
    except (OSError, ValueError, KeyError, TypeError, Refused):
        pass
    return None


def rules_loaded(cfg):
    """the live table, rule by rule, is what the rules file loads to in a network namespace of its own: a table that only has the name,
    or lost one rule, is not loaded"""
    listing = ["nft", "-s", "list", "table", "inet", logic.TABLE]
    try:
        live = create.ask(listing)
        wanted = create.ask(["unshare", "--net", "sh", "-c", f'nft -f "$1" && {" ".join(listing)}', "sh", str(cfg.state_dir / "firewall.nft")])
    except Refused:
        return False
    return bool(live.strip()) and live == wanted


def held_memory(n):
    """the host memory the guest's hypervisor process holds"""
    try:
        said = create.ask([*create.VIRSH, "dommemstat", logic.name(n)])
    except Refused:
        said = ""
    found = re.search(r"^rss ([0-9]+)$", said, re.M)
    return f"{int(found[1]) // 1024} MiB of host memory" if found else "an unknown amount of memory"


def job_sizes(cfg, up):
    return [cfg.size for n in cfg.indexes if logic.name(n) in up]


def all_sizes(cfg, up):
    return job_sizes(cfg, up) + [cfg.build for n in (logic.BUILD, logic.PROOF) if logic.name(n) in up]


def paused_now(cfg, now):
    try:
        lease = (cfg.state_dir / "lease").read_text()
    except (OSError, ValueError):
        lease = None
    return logic.paused(cfg, now, lease, (cfg.state_dir / "pause").exists())


# ---- the spool: runner configs waiting for a slot ------------------------------------------------------------------------

def spooled(cfg, now):
    """the waiting files, oldest first; one too old to use is deleted here"""
    found = []
    for path in sorted((cfg.state_dir / "spool").glob("*.json")):
        with contextlib.suppress(FileNotFoundError):
            if now - path.stat().st_mtime > logic.SPOOL_MAX_AGE:
                path.unlink()
            else:
                found.append(path)
    return found


def take_spooled(cfg, now, digest):
    for path in spooled(cfg, now):
        try:
            text = path.read_text()
        except (OSError, ValueError):
            text = ""
        path.unlink(missing_ok=True)          # a config is used once
        try:
            runner, jitconfig, made_for = logic.spool_config(text)
        except Refused as e:
            create.say(f"spool: dropped a file: {e}")
            continue
        if made_for == digest:
            return runner, jitconfig
        create.say(f"spool: dropped {runner}, made for another image")
    return None


def spool_put(cfg, text):
    if len(text) > 100_000:
        raise Refused("too long for a runner config")
    runner, jitconfig, digest = logic.spool_config(text)
    proof = proven(cfg)
    if not proof or proof["digest"] != digest:
        raise Refused("no proven image of that digest on this host")
    if len(spooled(cfg, time.time())) >= cfg.slots:
        raise Refused("the spool is full")
    path = state_folder(cfg, "spool", 0o700) / f"{time.time_ns()}-{secrets.token_hex(4)}.json"
    create.write(path, json.dumps({"runner_name": runner, "jitconfig": jitconfig, "digest": digest}), 0o600)
    return 0


def spool_state(cfg):
    now = time.time()
    proof, free = proven(cfg), 0
    if proof and not paused_now(cfg, now) and rules_loaded(cfg):
        sizes = job_sizes(cfg, running())
        free = logic.free_slots(cfg, len(sizes), len(spooled(cfg, now)), sizes, *host_has())
    print(json.dumps({"free": free, "digest": proof and proof["digest"], "proof_at": proof and proof["at"]}))
    return 0


# ---- GitHub, without a sign-in -------------------------------------------------------------------------------------------

def fetch(url, to=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ci-vm"}), timeout=FETCH_WAIT) as answer:
            if not answer.geturl().startswith("https://"):
                raise Refused(f"{url} led off https")
            if to is None:
                body = answer.read(5_000_001)
                if len(body) > 5_000_000:
                    raise Refused(f"{url} answered with too much")
                return body.decode()
            with open(to, "wb") as f:
                shutil.copyfileobj(answer, f)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise Refused(f"cannot fetch {url}: {e}") from None


def demand(cfg):
    up = running()
    slots = [n for n in cfg.indexes if logic.name(n) in up]
    busy = sum(1 for n in slots if (read_record(cfg, n) or {}).get("phase") == "busy")
    try:
        waiting = logic.waiting([json.loads(fetch(RUNS.format(repo=repo, status=status)))
                                 for repo in cfg.repositories for status in ("queued", "in_progress")])
    except (Refused, ValueError):
        waiting = None
    print(json.dumps({"guests": len(slots), "busy": busy, "waiting": waiting}))
    return 0


# ---- the controller ----------------------------------------------------------------------------------------------------

class Controller:
    def __init__(self, cfg):
        self.cfg = cfg
        self.failures = {}
        self.retry_at = {}
        self.notes = {}
        self.paused_since = None
        self.paused_for = None
        self.ended = {}          # per slot, when the guest of its last job ended

    def reload(self, path):
        """take the repository list as the config has it now (the rest holds until a restart); False when it cannot be read"""
        try:
            listed = logic.parse_config(path.read_text()).repositories
        except (Refused, OSError, ValueError) as e:
            self.note("config", str(e))
            return False
        self.notes.pop("config", None)
        self.cfg = dataclasses.replace(self.cfg, repositories=listed)
        return True

    def measure(self, index, record, said, now):
        """once per guest, when its runner listens for a job: print, to within a tick, how long that took from the start of its boot,
        how long from the end of the slot's last job, and what the idle guest holds"""
        if "listening_at" in record or logic.LISTENING not in said:
            return record
        create.say(f"measure: slot {index}: ready {now - record['created']:.0f} s after the boot began; the guest holds {held_memory(index)}")
        if index in self.ended:
            create.say(f"measure: slot {index}: the next guest was ready {now - self.ended.pop(index):.0f} s after the last job's guest ended")
        return {**record, "listening_at": now}

    def leftover(self, index):
        """print what stays on the host between a job's guest and the next"""
        cfg, folder = self.cfg, slot_folder(self.cfg, index)
        left = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
        create.say(f"measure: slot {index}: left after the job: {'its guest still runs' if logic.name(index) in running() else 'no guest'}, "
                   f"{'files ' + ' '.join(left) if left else 'no file of the slot'}, {len(spooled(cfg, time.time()))} runner configs waiting, "
                   f"{host_has()[2]} MiB of host memory available, {shutil.disk_usage(cfg.state_dir).free // 2 ** 30} GiB of disk free")

    def note(self, index, message):
        if self.notes.get(index) != message:
            self.notes[index] = message
            create.say(f"slot {index}: {message}")

    def fail(self, index, now):
        self.failures[index] = self.failures.get(index, 0) + 1
        self.retry_at[index] = now + logic.backoff(self.failures[index])

    def tick(self, now, config_read=True):
        cfg = self.cfg
        if not paused_now(cfg, now):
            self.paused_since = None
        elif self.paused_since is None:
            self.paused_since = now
        self.paused_for = None if self.paused_since is None else now - self.paused_since
        up, rules, proof = running(), rules_loaded(cfg), proven(cfg) if config_read else None
        if not rules:          # the build and proof guests too: their own commands watch the rules, and may be gone
            for index in (logic.BUILD, logic.PROOF):
                if logic.name(index) in up:
                    try:
                        destroy(index)
                        self.note(index, "destroyed: the firewall rules are not loaded")
                    except (Refused, OSError) as e:
                        self.note(index, str(e))
        for index in cfg.indexes:
            try:
                self.step(index, up, rules, proof, now)
            except (Refused, OSError) as e:
                self.note(index, str(e))
                self.fail(index, now)
                try:
                    if logic.name(index) not in running():
                        discard(cfg, index)
                except (Refused, OSError) as again:
                    self.note(index, str(again))

    def step(self, index, up, rules, proof, now):
        cfg = self.cfg
        record = read_record(cfg, index)
        if record:
            said = console(cfg, index)
            advanced = self.measure(index, logic.advance(record, said, now), said, now)
            if advanced != record:
                write_record(cfg, index, advanced)
                record = advanced
        action, reason = logic.decide(cfg, record, logic.name(index) in up, now, self.paused_for, rules, bool(proof))
        if action == "start":
            self.start(index, up, proof, now)
        elif action in ("destroy", "clean"):
            discard(cfg, index)
            up.discard(logic.name(index))
            self.note(index, reason)
            if record and record["phase"] == "busy":
                self.ended[index] = now
                self.leftover(index)
            if rules and proof and reason != "giving way":
                if logic.failed(record, now):
                    self.fail(index, now)
                else:
                    self.failures.pop(index, None)
                    self.retry_at.pop(index, None)
        elif not record:
            self.note(index, reason)

    def start(self, index, up, proof, now):
        cfg = self.cfg
        if now < self.retry_at.get(index, 0):
            return
        base = current_base(cfg)
        if base.name != proof["base"]:
            return
        why = host_room(cfg, cfg.size, job_sizes(cfg, up) + [cfg.build, logic.PEER])
        if why:
            return self.note(index, why)
        if shutil.disk_usage(cfg.state_dir).free < cfg.size.disk_gib * 2 ** 30:
            return self.note(index, "not enough free disk")
        discard(cfg, index)
        job = take_spooled(cfg, now, proof["digest"])
        if not job:
            return self.note(index, "waiting for a runner config")
        runner, jitconfig = job
        overlay(cfg, index, base)
        write_record(cfg, index, logic.record(now, runner, base.name))
        boot(cfg, index, cfg.size, logic.job_user_data(cfg, jitconfig))
        up.add(logic.name(index))
        self.note(index, f"started {runner}")


def run(cfg, config_path):
    with lock(cfg, "run"):
        controller = Controller(cfg)
        while True:
            try:
                controller.tick(time.time(), controller.reload(config_path))
            except (Refused, OSError) as e:
                controller.note("host", str(e))
            time.sleep(TICK)


# ---- the image ---------------------------------------------------------------------------------------------------------

def guest_file(name):
    return (HERE / "guest" / name).read_text()


def keep_image(cfg, disk):
    images = state_folder(cfg, "images")
    name = f"base-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.qcow2"
    unfinished = images / f".{name}.new"
    try:
        create.act(["qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", disk, unfinished])
        unfinished.chmod(0o444)
        os.replace(unfinished, images / name)
    finally:
        unfinished.unlink(missing_ok=True)
    return images / name


def build_candidate(cfg, url, digest):
    try:
        folder = make_slot_folder(cfg, logic.BUILD)
        download = folder / "download.img"
        fetch(cfg.image_url, to=download)
        if create.checksum(download) != logic.sum_of(fetch(cfg.sums_url), cfg.image_url.rsplit("/", 1)[1]):
            raise Refused("the cloud image does not have the SHA-256 its sums file gives")
        create.stands_alone(download, "qcow2")
        create.act(["qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", download, folder / "os.qcow2"])
        create.act(["qemu-img", "resize", folder / "os.qcow2", f"{cfg.build.disk_gib}G"])
        download.unlink()
        files = [(f"/opt/ci-vm/{name}", guest_file(name), 0o755) for name in ("provision.sh", *logic.PAIR)]
        files.append(("/opt/ci-vm/repositories", logic.repositories_file(cfg), 0o644))
        boot(cfg, logic.BUILD, cfg.build, logic.user_data(files, ["bash", "/opt/ci-vm/provision.sh", url, digest]))
        wait_off(cfg, logic.BUILD, BUILD_WAIT)
        said = console(cfg, logic.BUILD)
        if logic.IMAGE_OK not in said:
            create.say(said[-4000:])
            raise Refused("the build did not finish: the old image is kept")
        return keep_image(cfg, folder / "os.qcow2")
    finally:
        discard(cfg, logic.BUILD)


def image(cfg):
    with lock(cfg, "image"):
        if not rules_loaded(cfg):
            raise Refused("the firewall rules are not loaded: run setup --apply")
        try:
            release = json.loads(fetch(RELEASES))
        except ValueError:
            raise Refused("GitHub's answer about the runner release is not JSON") from None
        url, digest = logic.pick_runner(release)
        discard(cfg, logic.BUILD)
        why = host_room(cfg, cfg.build, all_sizes(cfg, running()))
        if why:
            raise Refused(f"cannot build now: {why}")
        candidate = build_candidate(cfg, url, digest)
        try:
            with lock(cfg, "proof"):
                if prove(cfg, candidate, list(PROOFS)):
                    raise Refused("the new image failed its proofs: it is not used")
                publish(cfg, candidate)
        finally:
            current = cfg.state_dir / "images" / "current"
            if not current.exists() or current.read_text().strip() != candidate.name:
                candidate.unlink(missing_ok=True)
    return 0


def publish(cfg, base):
    images = cfg.state_dir / "images"
    keep = {base.name}
    with contextlib.suppress(FileNotFoundError):
        keep.add((images / "current").read_text().strip())
    create.write(images / "current", f"{base.name}\n", 0o644)
    write_proof(cfg, base)
    for folder in (cfg.state_dir / "slots").glob("[0-9]*"):
        keep.add((read_record(cfg, int(folder.name)) or {}).get("base"))
    for old in images.glob("base-*.qcow2"):
        if old.name not in keep:
            old.unlink()


# ---- the proofs --------------------------------------------------------------------------------------------------------

class NoRoom(Refused):
    """a guest that could not be started for lack of room says nothing about the image: the proof on record stays"""


def room_for_probe(cfg, n, size, held=()):
    discard(cfg, n)
    why = host_room(cfg, size, [*job_sizes(cfg, running()), *held])
    if why:
        raise NoRoom(f"cannot start a proof guest now: {why}")
    if not rules_loaded(cfg):
        raise Refused("the firewall rules are not loaded")


def start_probe(cfg, n, size, base, params):
    """boot slot n from this image to run probe.py with these parameters; the nonce its report carries"""
    overlay(cfg, n, base)
    nonce = secrets.token_hex(8)
    files = [("/run/ci-vm-job/probe.py", guest_file("probe.py"), 0o700),
             ("/run/ci-vm-job/probe.json", json.dumps({**params, "nonce": nonce}), 0o600)]
    boot(cfg, n, size, logic.user_data(files, ["sh", "-c", "python3 -I /run/ci-vm-job/probe.py; poweroff"]))
    return nonce


@contextlib.contextmanager
def probe_guest(cfg, base, params, held=()):
    """a guest of this image that runs probe.py with these parameters: (its folder, what it reported, whether it reached the end)"""
    room_for_probe(cfg, logic.PROOF, cfg.build, held)
    try:
        nonce = start_probe(cfg, logic.PROOF, cfg.build, base, params)
        wait_off(cfg, logic.PROOF, PROBE_WAIT)
        yield (slot_folder(cfg, logic.PROOF), *logic.probe_results(console(cfg, logic.PROOF), nonce))
    finally:
        discard(cfg, logic.PROOF)


@contextlib.contextmanager
def peer_guest(cfg, base):
    """a second guest, on the build slot (the caller holds the image lock), that listens: its address, once it says it does"""
    room_for_probe(cfg, logic.BUILD, logic.PEER)
    address = logic.guest(cfg, logic.BUILD)
    try:
        nonce = start_probe(cfg, logic.BUILD, logic.PEER, base, {"mode": "listen", "address": address, "port": PEER_PORT, "seconds": PROBE_WAIT})
        end = time.monotonic() + PROBE_WAIT
        while True:
            said = logic.probe_results(console(cfg, logic.BUILD), nonce)[0].get("listening")
            if not rules_loaded(cfg):
                raise Refused("the firewall rules are not loaded")
            if said == ["yes"]:
                break
            if said or logic.name(logic.BUILD) not in running() or time.monotonic() >= end:
                raise Refused("the peer guest did not come to listen")
            time.sleep(TICK)
        yield address
    finally:
        discard(cfg, logic.BUILD)


def connects(address, port):
    try:
        socket.create_connection((address, port), timeout=5).close()
    except OSError:
        return False
    return True


def own_addresses():
    rows = json.loads(create.ask(["ip", "-j", "-4", "addr", "show"]))
    return [info["local"] for row in rows for info in row.get("addr_info", []) if info.get("local")]


def proof_net(cfg, base):
    own = own_addresses()
    failures = logic.proof_targets(cfg, own)
    if failures:
        return failures
    reachable = [a for a in own if not ipaddress.ip_address(a).is_loopback]
    if not reachable:
        return ["the host has only loopback addresses"]
    failures = [f"proof.{key} does not answer the host itself" for key, (address, port) in cfg.proof.items() if not connects(address, port)]
    if failures:
        return failures
    with socket.socket() as listener:          # something of the host's that does listen, on every address
        listener.bind(("0.0.0.0", 0))
        listener.listen()
        port = listener.getsockname()[1]
        closed = [[f"host{i}", a, port] for i, a in enumerate(dict.fromkeys([*reachable, logic.gateway(cfg, logic.PROOF)]))]
        closed += [[key, address, p] for key, (address, p) in cfg.proof.items()]
        closed.append(["ipv6", "2606:4700:4700::1111", 443])
        with peer_guest(cfg, base) as peer:          # another guest that does listen: no guest may reach it
            closed.append(["peer", peer, PEER_PORT])
            params = {"mode": "net", "connect": [*closed, ["internet", "1.1.1.1", 443]], "resolve": "github.com"}
            with probe_guest(cfg, base, params, held=[logic.PEER]) as (_, results, ended):
                pass
            stayed = logic.name(logic.BUILD) in running()
    failures = logic.verdict(results, ended, {**{t[0]: "closed" for t in closed}, "internet": "open", "resolve": "open"})
    return failures if stayed else [*failures, "the peer guest ended before the probe did"]


def proof_keys(cfg, base):
    with probe_guest(cfg, base, {"mode": "keys"}) as (_, results, ended):
        pass
    return [f"found {f}" for f in results.get("finding", [])] + logic.verdict(results, ended, {"findings": "0"})


def proof_clean(cfg, base):
    before = create.checksum(base)
    with probe_guest(cfg, base, {"mode": "leave"}) as (_, results, ended):
        pass
    failures = logic.verdict(results, ended, {"failed": "0", "process": "running", "tool": "changed"})
    if failures:
        return failures
    with probe_guest(cfg, base, {"mode": "look"}) as (_, results, ended):
        pass
    failures = [f"a later guest sees {f}" for f in results.get("present", [])] + logic.verdict(results, ended, {"seen": "0", "process": "none", "tool": "unchanged"})
    if create.checksum(base) != before:
        failures.append("the base image changed")
    return failures


def repo_digest():
    return logic.pair_digest(*((HERE / "guest" / name).read_bytes() for name in logic.PAIR))


def proof_pair(cfg, base):
    with probe_guest(cfg, base, {"mode": "pair"}) as (_, results, ended):
        pass
    return logic.verdict(results, ended, {"dotenv": "absent"}) + logic.pair_failures(results, repo_digest(), logic.repositories_file(cfg).encode())


def proof_fork(cfg, base):
    """the image's job hook, run as the runner runs it: a listed repository's own push passes; a fork's pull request and an unlisted one are held"""
    params = {"mode": "hook", "repository": cfg.repositories[0], "hook": "/opt/ci-vm/job_started.sh", "list": "/opt/ci-vm/repositories"}
    with probe_guest(cfg, base, params) as (_, results, ended):
        pass
    return logic.verdict(results, ended, {"own": "passed", "fork": "held", "unlisted": "held"})


PROOFS = {"net": proof_net, "keys": proof_keys, "clean": proof_clean, "pair": proof_pair, "fork": proof_fork}


def prove(cfg, base, names):
    failed = 0
    for name in names:
        try:
            failures = PROOFS[name](cfg, base)
        except NoRoom:
            raise
        except (Refused, OSError, ValueError) as e:
            failures = [str(e)]
        if failures:
            failed += 1
            (cfg.state_dir / "proof.json").unlink(missing_ok=True)
            print(f"FAIL {name}: {'; '.join(failures)}", flush=True)
        else:
            print(f"PASS {name}", flush=True)
    return failed


def write_proof(cfg, base):
    said = {"base": base.name, "mtime_ns": base.stat().st_mtime_ns, "digest": repo_digest(), "repositories": logic.repositories_file(cfg), "at": int(time.time())}
    create.write(cfg.state_dir / "proof.json", json.dumps(said), 0o600)


def proof(cfg, which):
    with lock(cfg, "image"), lock(cfg, "proof"):          # the net proof's second guest uses the build slot
        base = current_base(cfg)
        if prove(cfg, base, list(PROOFS) if which == "all" else [which]):
            return 1
        if which == "all":
            write_proof(cfg, base)
    return 0


# ---- setup, clean, pause -----------------------------------------------------------------------------------------------

def units(cfg, config_path):
    values = {"@CHECKOUT@": str(CHECKOUT), "@CONFIG@": str(config_path.resolve()), "@RULES@": str(cfg.state_dir / "firewall.nft")}
    for value in values.values():
        if not re.fullmatch(r"[A-Za-z0-9._/-]+", value):
            raise Refused(f"a unit cannot name this path: {value!r}")
    rendered = {}
    for name in UNITS:
        text = (HERE / "units" / f"{name}.in").read_text()
        for mark, value in values.items():
            text = text.replace(mark, value)
        rendered[name] = text
    return rendered


def setup(cfg, config_path, apply):
    linked = create.linked_subnets()
    clash = logic.clashes(linked, cfg.subnet)
    if clash:
        raise Refused(f"network.subnet {cfg.subnet} overlaps a network of this host: {', '.join(map(str, clash))}")
    rules = logic.firewall(cfg, linked)
    rendered = units(cfg, config_path)
    indexes = (logic.BUILD, logic.PROOF, *cfg.indexes)
    print(f"firewall rules ({cfg.state_dir / 'firewall.nft'}):\n{rules}")
    for name, text in rendered.items():
        print(f"unit {UNIT_FOLDER / name}:\n{text}")
    print("libvirt networks: " + " ".join(logic.name(n) for n in indexes))
    if not apply:
        print("nothing was changed: run again with --apply")
        return 0
    create.check_apply(["virsh", "systemctl", "qemu-img", "genisoimage", "nft", "ip", "unshare"])
    if not Path("/dev/kvm").exists():
        raise Refused("no /dev/kvm: this host cannot run guests")
    if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        raise Refused("IPv4 forwarding is off (net.ipv4.ip_forward)")
    with lock(cfg, "proof"):
        (cfg.state_dir / "proof.json").unlink(missing_ok=True)          # a proof is of the host as it was
        create.write(cfg.state_dir / "firewall.nft", rules, 0o600)
        for name, text in rendered.items():
            create.write(UNIT_FOLDER / name, text, 0o644)
        create.act(["systemctl", "daemon-reload"])
        create.act(["systemctl", "enable", "ci-vm-firewall.service"])
        create.act(["systemctl", "restart", "ci-vm-firewall.service"])
        for n in indexes:
            define_network(cfg, n)
        create.act(["systemctl", "enable", "--now", "ci-vm-image.timer"])
    return 0


def define_network(cfg, n):
    name = logic.name(n)
    if not create.holds(("the network {} is defined", name)):
        path = cfg.state_dir / "network.xml"
        try:
            create.write(path, logic.network_xml(cfg, n), 0o600)
            create.act([*create.VIRSH, "net-define", path])
        finally:
            path.unlink(missing_ok=True)
    create.act([*create.VIRSH, "net-autostart", name])
    if not create.holds(("the network {} is up", name)):
        create.act([*create.VIRSH, "net-start", name])


def clean(cfg):
    for folder in (cfg.state_dir / "slots").glob("*"):          # an older, larger slot count's too
        if folder.name.isdigit():
            discard(cfg, int(folder.name))
    for path in (cfg.state_dir / "spool").glob("*.json"):
        path.unlink(missing_ok=True)
    return 0


def halt(cfg, which):
    """destroy the job slots' guests, or the build and proof guests: what a unit does when it ends, so that none runs unwatched"""
    build = which == "build"
    with lock(cfg, "image") if build else contextlib.nullcontext():          # held: someone else's build or proof is using them
        found = {int(m[1]) for name in running() if (m := re.fullmatch(r"ci-vm-([0-9]+)", name))}
        found |= {int(f.name) for f in (cfg.state_dir / "slots").glob("*") if f.name.isdigit()}
        for n in sorted(found):
            if (n < logic.FIRST_SLOT) is build:
                discard(cfg, n)
    return 0


def pause(cfg):
    create.write(state_folder(cfg) / "pause", "", 0o600)
    return 0


def resume(cfg):
    (cfg.state_dir / "pause").unlink(missing_ok=True)
    return 0


def lease(cfg, minutes):
    create.write(state_folder(cfg) / "lease", str(int(time.time()) + 60 * max(minutes, 0)), 0o600)
    return 0


def parser():
    p = argparse.ArgumentParser(prog="ci_vm.py", description="a host of single-job GitHub Actions runner guests")
    p.add_argument("--config", required=True, type=Path)
    verbs = p.add_subparsers(dest="verb", required=True)
    verbs.add_parser("setup").add_argument("--apply", action="store_true")
    verbs.add_parser("proof").add_argument("which", nargs="?", default="all", choices=[*PROOFS, "all"])
    verbs.add_parser("halt").add_argument("which", choices=["jobs", "build"])
    verbs.add_parser("lease").add_argument("--minutes", type=int, required=True)
    for verb in ("image", "run", "pause", "resume", "demand", "spool-state", "spool-put", "clean"):
        verbs.add_parser(verb)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    os.umask(0o077)
    create.catch_kills()          # told to end, every `finally` still removes its guest
    try:
        if os.geteuid() and not (a.verb == "setup" and not a.apply):
            raise Refused("this needs root")
        cfg = logic.parse_config(a.config.read_text())
        if a.verb == "setup":
            return setup(cfg, a.config, a.apply)
        if a.verb == "proof":
            return proof(cfg, a.which)
        if a.verb == "lease":
            return lease(cfg, a.minutes)
        if a.verb == "spool-put":
            return spool_put(cfg, sys.stdin.read(100_001))
        if a.verb == "halt":
            return halt(cfg, a.which)
        if a.verb == "run":
            return run(cfg, a.config)
        return {"image": image, "pause": pause, "resume": resume, "demand": demand, "spool-state": spool_state, "clean": clean}[a.verb](cfg)
    except (Refused, OSError) as e:
        create.say(f"refused: {e}")
        return 1
    except create.Killed:
        create.say("stopped")
        return 0 if a.verb == "run" else 1


if __name__ == "__main__":
    sys.exit(main())
