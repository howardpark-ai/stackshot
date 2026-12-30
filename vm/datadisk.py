#!/usr/bin/env python3
"""vm/datadisk.py — copies of the data disk of a VM that vm/create.py made: back one up without its credential files, check a copy, put one
back. Stdlib only, beside create.py.

    vm/datadisk.py backup  NAME --to DIR [--apply]      DIR is made, and holds the copy
    vm/datadisk.py check   DIR                          all of a copy is there and unchanged
    vm/datadisk.py restore NAME --from DIR [--apply]    the VM is off; its present disk is set aside, never written over

A new VM takes a copy with `create.py create NAME ... --restore-from DIR`. Without --apply a command prints its plan and changes nothing.
docs/user-vm.md says what a copy holds and leaves out."""
import argparse, contextlib, fnmatch, os, re, shutil, signal, struct, sys, uuid
from pathlib import Path

import create as vm

# what a copy leaves out: the files that hold a sign-in, a token or a private key. A pattern is a file's name, or the end of its path, and
# `folder/*` is everything below that folder. Not every secret of a user's is in one of these (one typed into a chat stays in its
# transcript), so a copy is carried as a secret all the same
CREDENTIALS = (
    ".credentials.json*", ".claude.json*",      # Claude Code: the sign-in, connectors' tokens and their settings, in any config folder
    "client.token", "client-tokens/*.token", "agent-keys/*",                    # machine tokens, as used and as the server box mints them, and agents' keys
    ".config/stackshot/portal-token", ".config/stackshot/notifications-token", ".config/stackshot/render-cookie*", ".cache/stackshot/gh-token",
    ".config/stackshot/*.token", ".config/stackshot/*.key", ".config/stackshot/*.password", ".config/stackshot/*.env", ".config/stackshot/*secret*",
    ".config/gh/hosts.yml", ".config/gws/*", ".config/gcloud/*", ".config/rclone/rclone.conf", ".codex/auth.json",
    ".aws/credentials", ".git-credentials", ".netrc", ".ssh/id_*",
    ".config/stackshot/boards/*/secrets/*",     # a board's own secrets folder, whole
    ".gbrain/config.json*", ".gbrain-owner.json",                               # gbrain's: a database address, API keys, a token
)
# stackshot's settings folder is its secrets folder too ([paths] secrets), so what is directly in it is left out, a folder of it whole,
# unless named here; its cache folder keeps no file of its own. Both are those of an account's home folder
SETTINGS, CACHE = (".config", "stackshot"), (".cache", "stackshot")
SETTINGS_KEPT = ("*.toml*", "client.url", "plugin.json", "test-launcher", "clean-text-deny", "frontdoor-members.json", "translate-names.json",
                 "locales", "boards")          # and jobs/stackshot.toml, the settings beside a jobs-only sign-in
PATTERNS = tuple(pattern.split("/") for pattern in CREDENTIALS)
# one piece of what `debugfs -f` prints for `ls -p` commands: the echo of a command (the inode listed), an entry (inode, mode, name; a uid or gid
# of 2^31 or more prints negative) or the blank line after a listing
PIECE = re.compile(r"debugfs: ls -p <([0-9]+)>\n|/([0-9]+)/([0-7]{6})/-?[0-9]+/-?[0-9]+/([^/]*)/[0-9]*/\n|\n")


def matches(parts, want):
    return len(parts) == len(want) and all(fnmatch.fnmatchcase(part, w) for part, w in zip(parts, want, strict=True))


def credential(path):
    """the pattern that names the file at `path` (the account's folder first), or a folder it is in"""
    named = next((want for end in range(1, len(path) + 1) for want in PATTERNS if len(want) <= end and matches(path[end - len(want):end], want)), None)
    return named or unlisted(path[1:])


def unlisted(under):
    """the same for stackshot's two folders, where a file is left out unless it is known to hold no secret. Below a folder that is left out
    the pattern ends in `*`: a link there goes with it, while one that stands in the folder's own place is refused"""
    folder, rest = under[:2], under[2:]
    if rest and folder == SETTINGS and rest != ("jobs", "stackshot.toml") and not any(fnmatch.fnmatchcase(rest[0], kept) for kept in SETTINGS_KEPT):
        return [*SETTINGS, rest[0], "*"] if len(rest) > 1 else [*SETTINGS, rest[0]]
    return [*CACHE, rest[0]] if len(rest) == 1 and folder == CACHE else None


def leads_to_credentials(path):
    """a link at `path` (the account's folder first) stands where a folder of credentials would, so they are elsewhere, under other names"""
    under = path[1:]
    return path[-1] in ("agent-keys", "client-tokens") or any(0 < len(under) < len(want) and matches(under, want[:len(under)]) for want in PATTERNS)


def tool(*argv, ok=(0,)):
    """a command that reads or writes a whole disk: what it printed"""
    r = vm.call(argv, vm.DISK, capture_output=True)
    if r.returncode not in ok:
        raise vm.Refused(f"failed ({r.returncode}): {' '.join(map(str, argv))} {r.stderr.strip()[-300:]}".rstrip())
    return r.stdout


def domain_state(name):
    if not vm.holds(("the VM {} is defined", name)):
        raise vm.Refused(f"libvirt has no VM {name} here")
    state = vm.ask([*vm.VIRSH, "domstate", name]).strip()
    if state not in ("running", "shut off"):
        raise vm.Refused(f"{name} is {state}: see why, then run this again with it running or shut off")
    return state


def must_be_off(name):
    """a disk that is changed under a guest, or under the memory it was saved with, is a broken filesystem"""
    if domain_state(name) != "shut off":
        raise vm.Refused(f"{name} is running: `virsh -c qemu:///system shutdown {name}`, wait until it is off, then run this again")
    if vm.holds(("the VM {} is saved with its memory", name)):
        raise vm.Refused(f"{name} was not shut down but saved with its memory (`virsh managedsave`): start it, shut it down, then run this again")


def resume(name):
    """the guest this command paused goes on, whatever ended the command: nothing that tells it to end is heard meanwhile"""
    heard = {number: signal.signal(number, signal.SIG_IGN) for number in (*vm.KILLS, signal.SIGINT)}
    try:
        if vm.ask([*vm.VIRSH, "domstate", name]).strip() == "paused":
            vm.act([*vm.VIRSH, "resume", name])
    except vm.Refused:
        vm.say(f"{name} may still be paused: `virsh -c qemu:///system resume {name}`")
        raise
    finally:
        for number, handler in heard.items():
            signal.signal(number, handler)


def read_disk(name, data, raw, running):
    """`data` as it is at one instant. A running guest stands still while it is read, so the copy is what a power cut would have left"""
    if not running:
        tool("qemu-img", "convert", "-f", "qcow2", "-O", "raw", data, raw)
        return
    try:
        vm.act([*vm.VIRSH, "suspend", name])
        tool("qemu-img", "convert", "-U", "-f", "qcow2", "-O", "raw", data, raw)      # -U: the paused guest still holds the file
    finally:
        resume(name)


def repair(raw):
    """replays the journal; 1 is "something was put right" and nothing worse"""
    tool("e2fsck", "-fy", raw, ok=(0, 1))


def disk_id(raw):
    """the UUID in the superblock of the data disk's filesystem, which no user of the guest can set"""
    with open(raw, "rb") as f:
        f.seek(1024)
        block = f.read(1024)
    if len(block) < 1024 or struct.unpack_from("<H", block, 56)[0] != 0xEF53 or block[120:136].rstrip(b"\0") != vm.DATA_LABEL.encode():
        raise vm.Refused(f"the data disk holds no filesystem labelled {vm.DATA_LABEL}")
    return str(uuid.UUID(bytes=block[104:120]))


def listings(said):
    """{inode: [(inode, mode, name)]} of what debugfs printed. A name is printed as it is, newlines and all, so it can hold what looks like the
    echo of a command; it cannot hold a "/", which ext4 refuses and e2fsck repairs. So the text is read from the front, piece by piece, a name
    whole inside its entry, and never searched. Anything that is no piece is refused: what follows it is not known"""
    found, entries, at = {}, [], 0
    while at < len(said):
        piece = PIECE.match(said, at)
        if not piece:
            raise vm.Refused(f"cannot read what debugfs listed of the data disk, at {said[at:at + 80]!r}")
        at = piece.end()
        listed, child, mode, name = piece.groups()
        if listed:
            entries = found.setdefault(int(listed), [])
        elif child:
            entries.append((int(child), mode, name))
    return found


def credential_files(raw, script):
    """(inode, path) of each file that CREDENTIALS names on the filesystem in `raw`. e2fsprogs reads it: nothing of the guest's is mounted
    on the host, or unpacked there"""
    found, level, seen = [], {2: ()}, {2}      # 2: the root folder's inode
    while level:
        script.write_text("".join(f"ls -p <{inode}>\n" for inode in level))
        listed = listings(tool("debugfs", "-f", script, raw))
        deeper = {}
        for inode, path in level.items():
            entries = listed.get(inode, [])
            if "." not in (name for _, _, name in entries):
                raise vm.Refused(f"cannot list /{'/'.join(path)} of the data disk, so what it holds is not known")
            for child, mode, name in entries:
                here = (*path, name)
                if not child or name in (".", ".."):
                    continue
                if mode.startswith("04"):
                    if child not in seen:
                        seen.add(child)
                        deeper[child] = here
                    continue
                want = credential(here)
                if mode.startswith("12") and (leads_to_credentials(here) if not want else want[-1] != "*"):
                    raise vm.Refused(f"/{'/'.join(here)} on the data disk is a link, so the credentials it leads to cannot be told from the user's files")
                if want:
                    found.append((child, here))
        level = deeper
    return found


def strip_credentials(raw, script):
    """their paths. The inodes are cleared and the filesystem repaired; what their blocks held goes when `e2image` copies the used ones alone"""
    found = credential_files(raw, script)
    if found:
        script.write_text("".join(f"clri <{inode}>\n" for inode, _ in found))
        tool("debugfs", "-w", "-f", script, raw)
        repair(raw)
        if credential_files(raw, script):
            raise vm.Refused("credential files are still on the copy")
    script.unlink(missing_ok=True)
    return sorted("/".join(path) for _, path in found)


def destination(host, to):
    """(where the copy goes, where it is made). Never over anything, and never where `remove` would take it"""
    to = Path(to).resolve()
    work = to.with_name(f".{to.name}.partial")
    if os.path.lexists(to):
        raise vm.Refused(f"{to} exists: a copy is never written over")
    if not to.parent.is_dir():
        raise vm.Refused(f"there is no folder {to.parent}")
    if host.state in to.parents or to == host.state:
        raise vm.Refused(f"{to} is inside {host.state}, the VMs' own folders")
    vm.roots_above(host, to)                    # or `restore` would not take the copy back
    if os.path.lexists(work):
        raise vm.Refused(f"{work} is left from a backup that was cut off, and may hold credential files: delete it, then run this again")
    return to, work


def backup(host, spec, to, apply):
    folder = host.vm(spec.name)
    data = folder / "data.qcow2"
    if not data.is_file():
        raise vm.Refused(f"the data disk is missing ({data})")
    running = domain_state(spec.name) == "running"
    vm.stands_alone(data, "qcow2", held=running)
    to, work = destination(host, to)
    print(f"plan: backup {spec.name} to {to}",
          f"{'pause  the guest, read its data disk, let it go on' if running else 'read   the data disk (the guest is off)'}",
          "repair the copy's filesystem (e2fsck), then take out: " + ", ".join(CREDENTIALS),
          f"       and all in {'/'.join(SETTINGS)}/ but {', '.join(SETTINGS_KEPT)}, and each file directly in {'/'.join(CACHE)}/",
          f"write  {to}/data.qcow2 (the used blocks alone, compressed) and {to}/manifest.json (600)", sep="\n")
    if not apply:
        print("nothing was changed; --apply does it")
        return 0
    vm.check_apply(["virsh", "qemu-img", "e2fsck", "debugfs", "e2image"])
    sys.stdout.flush()
    work.mkdir(mode=0o700)
    try:
        raw, clean = work / "data.raw", work / "used.raw"
        read_disk(spec.name, data, raw, running)
        repair(raw)
        ident = disk_id(raw)
        known = vm.disk_id_of(folder)
        if known and known != ident:
            raise vm.Refused(f"{data} holds the filesystem {ident}, not {known}, which {spec.name} had: see whose disk it is")
        left_out = strip_credentials(raw, work / "debugfs.cmd")
        tool("e2image", "-ra", raw, clean)
        raw.unlink()
        tool("qemu-img", "convert", "-c", "-f", "raw", "-O", "qcow2", clean, work / "data.qcow2")
        clean.unlink()
        vm.write_manifest(work, spec, ident, "removed", left_out)
        vm.checked_copy(work, spec.name, spec.account)      # read back before it is called a copy
        vm.roots_copy(host, work)                           # as `restore` will: a destination may ignore chown and chmod
        vm.write(folder / vm.DISK_ID, ident + "\n", 0o600)
        os.rename(work, to)
        vm.sync_folder(to.parent)
    finally:
        if work.is_dir():
            shutil.rmtree(work)
    print(f"done: backup {spec.name}; left out: {', '.join(left_out) or 'nothing'}")
    return 0


def restore(host, spec, source, apply):
    folder = host.vm(spec.name)
    data, new = folder / "data.qcow2", folder / ".data.qcow2.restoring"
    must_be_off(spec.name)
    source = Path(source).resolve()
    vm.roots_copy(host, source)
    copy = vm.checked_copy(source, spec.name, spec.account)
    if "data.qcow2" not in copy["files"]:
        raise vm.Refused(f"{source} holds no data.qcow2")
    ours = vm.disk_id_of(folder)
    if not ours or copy["disk_id"] != ours:
        raise vm.Refused(f"{source} is not a copy of this VM's disk ({'no disk of this VM has been backed up' if not ours else f'it is of {copy['disk_id']}, this VM had {ours}'}). "
                         f"A new VM takes it with `create {spec.name} ... --restore-from {source}`")
    n = 1
    while os.path.lexists(aside := folder / f"data-before-restore-{n}.qcow2"):
        n += 1
    print(f"plan: restore {spec.name} from {source} (made {copy['made']})", f"write  {new} from {source}/data.qcow2, and compare the two",
          f"rename {data} -> {aside}   [kept]" if data.exists() else f"(no {data} to set aside)", f"rename {new} -> {data}", sep="\n")
    if not apply:
        print("nothing was changed; --apply does it")
        return 0
    vm.check_apply(["virsh", "qemu-img"])
    sys.stdout.flush()
    try:
        new.unlink(missing_ok=True)
        tool("qemu-img", "convert", "-f", "qcow2", "-O", "qcow2", source / "data.qcow2", new)
        tool("qemu-img", "compare", source / "data.qcow2", new)
        new.chmod(0o600)
        must_be_off(spec.name)                  # again: it may have been started while the disk was written
        if data.exists():
            os.link(data, aside)                # the present disk has its second name before the first goes to the new one
        os.replace(new, data)
        vm.sync_folder(folder)
    finally:
        new.unlink(missing_ok=True)
    print(f"done: restore {spec.name}. `virsh -c qemu:///system start {spec.name}` starts it; the user signs in again")
    return 0


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="verb", required=True)
    for verb, flag, dest, help_text in (("backup", "--to", "to", "a folder to make; it must not exist"), ("restore", "--from", "source", "a checked copy of this VM's")):
        s = sub.add_parser(verb)
        s.add_argument("name")
        s.add_argument(flag, dest=dest, required=True, metavar="DIR", help=help_text)
        s.add_argument("--apply", action="store_true", help="do it (without this the plan is printed and nothing changes)")
        s.add_argument("--host-root", default="/", help=argparse.SUPPRESS)      # the tests' stand-in for the host's file system
    sub.add_parser("check").add_argument("folder", metavar="DIR")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.verb == "check":
            said = vm.checked_copy(Path(a.folder).resolve())
            print(f"checked: a copy of the data disk of {said['name']} (account {said['account']}), made {said['made']}, credential files {said['credentials']}")
            return 0
        if not vm.NAME.fullmatch(a.name):
            raise vm.Refused("a name is 2 to 32 of a-z, 0-9 and '-', starting with a letter")
        host = vm.Host(a.host_root)
        vm.check_host(host)
        if a.apply and str(host.root) == "/" and os.geteuid() != 0:
            raise vm.Refused("--apply needs root")
        with vm.lock_host(host) if a.apply else contextlib.nullcontext():      # no rebuild or removal under a copy
            spec = vm.load(host, a.name)
            if a.apply:
                os.umask(0o077)
                vm.catch_kills()
            return backup(host, spec, a.to, a.apply) if a.verb == "backup" else restore(host, spec, a.source, a.apply)
    except (vm.Refused, OSError) as e:
        vm.say(f"refused: {e}")
        return 1
    except vm.Killed as e:
        vm.say(f"stopped: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
