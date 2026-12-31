"""vm_github.py: one VM's GitHub installation tokens, minted by the server so the GitHub App's private key never leaves this machine.

  `POST /client/vm-github-tokens`  `Authorization: Bearer <the delivery key of a VM [vm_github] token_machines names>`; the body and the query are never read
  → 200 {"tokens": {"<owner, lower case>": {"token", "expires_at" (epoch seconds), "repositories": ["owner/name"], "permissions": {…}}}}
  404 while the route is off; 401 for no client token (a pass, a session's key, a sign-in and no header alike); 403 for a token that is no VM's delivery key (the VM's own machine token included), for the key of a VM token_machines does not name and for one that is given no repository; 503 for a config that cannot be used; 502 when GitHub did not give what was asked for.

  `POST /client/vm-github-tokens`  `Authorization: Bearer <the key of a job account, a client name ending -vmjob>`, body {"job": "<name>"}, from one of the addresses the job's row names
  → 200 the same shape, with exactly the rights and repositories the job table gives that job, each token for at most an hour
  404 with no token_machines; 400 for a body that names no job; 403 for a job the table does not give this key on a token machine, and for a call from another address; 503 for a table that cannot be used; 502 as above.

  `POST /client/vm-release-autonomy`  the same key, and nothing else is read
  → 200 {"release_auto": true | false}: whether the `release` level of the person the VM works for is `auto`. That person is the member the key or the VM's machine token records, else the instance's owner.
  false for every other level and for a profile that says nothing readable (core/autonomy.py); refused as above for any other caller, and 503 when the person cannot be told. Read only: nothing is written.

A delivery key is a client token under a name of its own that ends `-deliver`, which `delivery` gives to one VM. Every session of a VM can use the VM's machine token, so that one is given nothing; the delivery key is held where no session reads it. web/delivery_gate.py refuses it everywhere but a POST of one of its routes (web/member_reach.py `DELIVERY_ROUTES`).

[vm_github] machine, token_machines, delivery, group (docs/client-contract.md). `machine` names the VMs (service/member_scope.py holds them); `token_machines`, the ones among them that are given a token; `delivery`, `{ <VM> = "<its delivery key's name>" }`: none is given while either is not written. Tokens come from the
[vm_github.group.<name>] tables alone, each with `machines`, `app_dir`, `permissions` and `write`: `permissions` holds `contents = "write"`, and may hold `pull_requests = "write"`, `metadata = "read"`, `workflows = "write"`, `actions = "write"` and `checks = "read"`, nothing else; a token is asked with the first three whatever is written. `read` is left out or empty. A wider or
misspelt value refuses the machines of that group alone, every other one is served as written, and `alert_tick` raises the service's job alert for the group; nothing is widened or passed over. `workflows`, `actions` and `checks` are each asked only where the group names it, and only for a group an entry of the pin file `PIN` names: its one machine, exactly its two or three `write` repositories and the delivery key that calls (`_pinned`). The file holds one entry a VM, and one bad or doubled entry refuses it whole (`_pins`). It is a file of root's that the server cannot write, which no config or environment setting moves. `app_dir` holds app.json ({"app_id" or "client_id", "installations": {login: installation id}, "key": <file name, optional>}) and the App's private key (the one *.pem there unless
`key` names it). One token per owner, since an installation belongs to one account.

A job key is held like a delivery key, to the token route alone. What it may get is in the job table `JOBS`, a file of root's held to the pin file's rules and read at every call, so a job taken out of it is off at once; `[vm_github]` gives it only `token_machines`.
The table holds `withheld = ["owner/name"]` (repositories no job gets: the private rule and skill repositories), `review_vm = "<VM>"` (the one VM whose jobs may hold `statuses`; optional) and one `[job.<name>]` table a job with `vm`, `vm_kind`, `private_rules_or_skills`, `key`, `addresses`, `app_dir`, `repos` and `permissions`, all of them and nothing else.
`vm_kind` is `"writing"` or `"review"` (the review VM) and `private_rules_or_skills` is `"none"`, the row's statement that no repository of it is a private rule or skill repository; `withheld` still refuses the ones it lists.
`addresses` are the single IP addresses the call may come from, never loopback: it is the address `web/routes/client_api.py` `_peer` gives, so behind a proxy that names no caller every job is refused.
A job may hold the rights of `_JOB_RIGHTS` alone, at the levels said there, and any other right is refused; `statuses` is for a row of `vm_kind` review on `review_vm` alone.

Each token is asked of GitHub with the repositories and the permissions said here, and GitHub's answer is checked against them; a different answer is revoked and nothing is served. Nothing is kept: no cache, no file. No log line, answer or
error text holds a token, the key or a text GitHub sent."""
from __future__ import annotations

import base64
import datetime as dt
import http.client
import ipaddress
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NamedTuple

from stackshot.core import autonomy as _autonomy, config as _cfg

PERMISSIONS = {"contents": "write", "pull_requests": "write", "metadata": "read"}     # what every token is asked for, whatever a group says
PINNED_ONLY = {"workflows": "write", "actions": "write", "checks": "read"}     # each added to them where a group the pin file names asks for it
PIN = Path("/etc/stackshot-vm-github/workflows-pin.toml")     # `machine = "<VM>"`, `delivery = "<its delivery key's client name>"` and `write = ["owner/name", …]` of two or three, once at the top or in one [[pin]] table a VM; PIN, PIN_OWNER and PIN_TOP are set by tests alone
PIN_OWNER = 0          # who must own the file and every folder above it
PIN_TOP = Path("/")    # where the walk down to the file starts
JOBS = Path("/etc/stackshot-vm-github/jobs.toml")     # the job table, owned and walked as the pin file is (PIN_OWNER, PIN_TOP); tests alone set it
JOBS_MAX = 65536
JOB_SUFFIX = "-vmjob"     # the end of a job account's client name
JOB_SECONDS = 3600 + 300     # the longest a job's token may still live when it arrives: an hour, and the two clocks' difference
_JOB_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_JOB_KEYS = frozenset({"vm", "vm_kind", "private_rules_or_skills", "key", "addresses", "app_dir", "repos", "permissions"})
_VM_KINDS = ("writing", "review")
_JOB_RIGHTS = {     # {right: the levels a job may hold it at}; a right not listed here is refused
    **dict.fromkeys(("contents", "pull_requests", "issues", "actions", "actions_variables", "merge_queues", "deployments"), ("read", "write")),
    "checks": ("read",), "metadata": ("read",), "statuses": ("write",),
}
_TOLD: dict[str, bool] = {}     # {alert unit: whether its last report was a failure}, so `alert_tick` reports a change once
_GROUP_KEYS = frozenset({"machines", "app_dir", "permissions", "write", "read"})
REPO = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*)/((?!\.{1,2}$)[A-Za-z0-9._-]+)")


class Failed(Exception):
    """A mint that cannot be done. The text is written by this module alone, so it is safe to log and to answer."""


class Denied(Exception):
    """A job this caller is not given. The text is for the log alone."""


class Grant(NamedTuple):
    """What one token is asked for: its permissions, its repositories (names, all of one account) and the App folder it is minted from."""
    permissions: dict[str, str]
    names: list[str]
    app: Path


def table() -> dict[str, Any]:
    """[vm_github] as written, {} when it is no table."""
    v = _cfg.get("vm_github", default=None)
    return v if isinstance(v, dict) else {}


def token_machines(t: dict[str, Any]) -> tuple[str, ...]:
    """The machines of the table `t` that are given a token. Failed when one of them is not among the VMs `machine` names."""
    listed = _cfg.VM_GITHUB_TOKEN_MACHINES.of(t)
    if set(listed) - set(_cfg.VM_GITHUB_MACHINE.of(t)):
        raise Failed("[vm_github] token_machines names a machine that [vm_github] machine does not")
    return listed


def delivery_key(name: str) -> bool:
    """Whether the client name `name` is a delivery key's: by the name alone, so it is held to its routes whatever the config says, or once said."""
    return name.endswith(_cfg.VM_DELIVERY_SUFFIX)


def job_key(name: str) -> bool:
    """Whether the client name `name` is a job account's key: by the name alone, as `delivery_key`."""
    return name.endswith(JOB_SUFFIX)


def delivery(t: dict[str, Any]) -> dict[str, str]:
    """{delivery key's name: its VM} of the table `t`. Failed for a VM `machine` does not name, a name that is no delivery key's or is itself a VM, and one key given to two VMs."""
    v = _cfg.VM_GITHUB_DELIVERY.of(t)
    vms = set(_cfg.VM_GITHUB_MACHINE.of(t))
    out: dict[str, str] = {}
    for vm, key in v.items() if isinstance(v, dict) else [("", None)]:
        if vm not in vms or not isinstance(key, str) or not delivery_key(key) or key in vms or key in out:
            raise Failed(f'[vm_github] delivery is {{ <a VM of machine> = "<a client name of its own ending {_cfg.VM_DELIVERY_SUFFIX}>" }}, one key a VM')
        out[key] = vm
    return out


def machines() -> tuple[str, ...]:
    """The VMs that are given a token, none while the route is off: no token_machines, or nothing that says an App."""
    t = table()
    if not (t.get(_cfg.VM_GITHUB_GROUP.key) or t.get(_cfg.VM_GITHUB_APP_DIR.key)):
        return ()
    return _cfg.VM_GITHUB_TOKEN_MACHINES.of(t)


def _root_file(path: Path, what: str, most: int) -> bytes:
    """The first `most` bytes of the file `path`, called `what` in the errors. Failed unless it is a regular file of mode 644 reached from PIN_TOP through folders alone, no link followed, with the file and every folder owned by PIN_OWNER and writable by neither group nor others, and the server itself is not root."""
    if os.geteuid() == 0:
        raise Failed(f"{what} is not read: the server runs as root, so it could write it")
    fds: list[int] = []
    try:
        *folders, name = path.relative_to(PIN_TOP).parts
        fds.append(os.open(PIN_TOP, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
        for part in folders:
            fds.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fds[-1]))
        fds.append(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fds[-1]))     # non-blocking: a pipe put there is refused below, not waited on
        for fd in fds:
            st = os.fstat(fd)
            if st.st_uid != PIN_OWNER or st.st_mode & 0o022:
                raise Failed(f"{what} or a folder above it is not root's, or is writable by group or others")
        if not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o644:
            raise Failed(f"{what} is no regular file of mode 644")
        return os.read(fds[-1], most)
    except (OSError, ValueError) as e:
        raise Failed(f"{what} cannot be read ({type(e).__name__})") from None
    finally:
        for fd in fds:
            os.close(fd)


def _pins() -> list[dict[str, Any]]:
    """The pin file's entries: its own `machine`, `delivery` and `write`, or its [[pin]] tables of those three. Failed, for the whole file, on any other shape, on one entry that is not exactly those, and on a machine or a delivery key named twice."""
    raw = _root_file(PIN, "the pin file", 4097)
    if len(raw) > 4096:     # a cut file could still parse, with an entry lost
        raise Failed("the pin file is over 4096 bytes")
    try:
        pin = tomllib.loads(raw.decode("utf-8"))
    except ValueError:
        raise Failed("the pin file is no TOML text") from None
    entries = pin["pin"] if set(pin) == {"pin"} else [pin]
    if not isinstance(entries, list) or not entries or not all(
            isinstance(e, dict) and set(e) == {"machine", "delivery", "write"} and isinstance(e["machine"], str) and isinstance(e["delivery"], str)
            and isinstance(e["write"], list) and all(isinstance(r, str) for r in e["write"]) for e in entries):
        raise Failed("the pin file holds machine, delivery and write, or [[pin]] tables of those three, nothing else")
    if any(len({e[k] for e in entries}) != len(entries) for k in ("machine", "delivery")):
        raise Failed("the pin file names a machine or a delivery key twice")
    return entries


def _pinned(mine: list[str], repos: list[str], client: str) -> None:
    """Failed unless the pin file's entry for the one machine of `mine` names exactly the calling client `client` and exactly the two or three repositories of `repos` (the repositories' case aside). No other entry counts."""
    pin = next((e for e in _pins() if mine == [e["machine"]]), None)
    want = sorted(r.lower() for r in repos)
    if pin is None or len(set(want)) != len(want) or len(want) not in (2, 3) or sorted(r.lower() for r in pin["write"]) != want:
        raise Failed("the pin file does not name this group's one machine and its two or three write repositories")
    if pin["delivery"] != client:
        raise Failed("the pin file does not name the calling client")


def _group(what: str, g: Any, listed: tuple[str, ...], vm: str, client: str) -> tuple[list[str], dict[str, Grant]]:
    """(the machines, {owner: the grant}) of one group table, as the client `client` of the machine `vm` is given it; the pin is read for that machine's own groups alone. Failed when it cannot be used."""
    if not isinstance(g, dict) or set(g) - _GROUP_KEYS:
        raise Failed(f"{what} holds machines, app_dir, permissions, write and read, nothing else")
    mine, folder, repos = g.get("machines"), g.get("app_dir"), g.get("write")
    if not isinstance(mine, list) or not mine or any(m not in listed for m in mine):
        raise Failed(f"{what} needs machines, each one a machine [vm_github] gives a token")
    if not isinstance(folder, str) or not folder.strip():
        raise Failed(f"{what} needs app_dir")
    perms = g.get("permissions")
    if not isinstance(perms, dict) or perms.get("contents") != "write" or not perms.items() <= {**PERMISSIONS, **PINNED_ONLY}.items():
        raise Failed(f'{what} permissions is {{ contents = "write", pull_requests = "write" }} or contents alone, with workflows = "write", actions = "write" and checks = "read" for a pinned group, nothing wider or else')
    if g.get("read", []) != []:
        raise Failed(f"{what} read is left out or empty: a token is given for write repositories alone")
    if not isinstance(repos, list) or not repos or not all(isinstance(r, str) and REPO.fullmatch(r) for r in repos):
        raise Failed(f"{what} write is a list of owner/name")
    asked = PERMISSIONS
    extra = {k: v for k, v in PINNED_ONLY.items() if k in perms}
    if extra and vm in mine:
        try:
            _pinned(mine, repos, client)
            asked = {**PERMISSIONS, **extra}
        except Failed as e:
            print(f"vm-github: {what}: {', '.join(extra)} refused: {e}", file=sys.stderr, flush=True)
    grants: dict[str, Grant] = {}
    for repo in repos:
        owner, name = repo.split("/")
        grants.setdefault(owner.lower(), Grant(asked, [], Path(os.path.expanduser(folder)))).names.append(name)
    return mine, grants


def _groups(groups: Any, listed: tuple[str, ...], vm: str = "", client: str = "") -> tuple[dict[str, dict[str, Grant]], dict[str, str], dict[str, str]]:
    """({machine: {owner: the grant}}, {machine: why it is refused}, {group: what is wrong with it}) of the [vm_github.group.<name>] tables. A group that cannot be used refuses the machines it names and no other."""
    if not isinstance(groups, dict):
        raise Failed("[vm_github] group holds one table a group: [vm_github.group.<name>]")
    out: dict[str, dict[str, Grant]] = {}
    refused: dict[str, str] = {}
    faults: dict[str, str] = {}
    for name, g in groups.items():
        what = f"[vm_github] group {name[:40]!r}"
        try:
            mine, grants = _group(what, g, listed, vm, client)
        except Failed as e:
            faults[name] = str(e)
            named = g.get("machines") if isinstance(g, dict) else None
            for machine in named if isinstance(named, list) else [named]:
                if isinstance(machine, str):
                    refused[machine] = str(e)
            continue
        for machine in mine:
            have = out.setdefault(machine, {})
            if set(have) & set(grants):
                faults[name] = refused[machine] = "[vm_github] a machine is given repositories of one account by two groups"
            have.update(grants)
    return out, refused, faults


def source(who: str, client: str) -> dict[str, Grant]:
    """{owner: the grant} of the token machine `who` for its calling client `client`, {} when it is given nothing. Failed when a group that names it cannot be used."""
    t = table()
    listed = token_machines(t)
    groups = t.get(_cfg.VM_GITHUB_GROUP.key)
    if not groups:
        raise Failed("[vm_github] needs a [vm_github.group.<name>] table: app_dir, write and read outside one give nobody a token")
    out, refused, _faults = _groups(groups, listed, who, client)
    if who in refused:
        raise Failed(refused[who])
    return out.get(who, {})


def _job_table() -> dict[str, Any]:
    """The job table as written. Failed when it cannot be used as a whole."""
    raw = _root_file(JOBS, "the job table", JOBS_MAX + 1)
    if len(raw) > JOBS_MAX:
        raise Failed(f"the job table is over {JOBS_MAX} bytes")
    try:
        doc = tomllib.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Failed("the job table is no TOML text") from None
    withheld, jobs = doc.get("withheld"), doc.get("job", {})
    if set(doc) - {"withheld", "review_vm", "job"} or not isinstance(withheld, list) or not all(isinstance(r, str) and REPO.fullmatch(r) for r in withheld) or not isinstance(jobs, dict) or not isinstance(doc.get("review_vm", ""), str):
        raise Failed("the job table holds withheld (a list of owner/name), review_vm and [job.<name>] tables, nothing else")
    return doc


def _address(said: Any) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The one IP address `said` is, an IPv4-mapped IPv6 address as the IPv4 address it carries; None for anything else."""
    try:
        ip = ipaddress.ip_address(said) if isinstance(said, str) else None
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _job_grants(doc: dict[str, Any], job: str, who: str, listed: tuple[str, ...], peer: str) -> dict[str, Grant]:
    """{owner: the grant} of the job `job` for the key `who` calling from the address `peer`, `listed` being the token machines. Denied when the job is not this caller's; Failed when its entry gives what no job may have or cannot be read."""
    jobs = doc.get("job", {})
    g = jobs.get(job)
    if g is None:
        raise Denied("the job table has no such job")
    what = f"the job table's job {job!r}"
    if not isinstance(g, dict) or set(g) != _JOB_KEYS:
        raise Failed(f"{what} holds vm, vm_kind, private_rules_or_skills, key, addresses, app_dir, repos and permissions, all of them and nothing else")
    vm, key, folder, repos, perms = g["vm"], g["key"], g["app_dir"], g["repos"], g["permissions"]
    kind, addresses = g["vm_kind"], g["addresses"]
    if key != who:
        raise Denied("the job names another account")
    if vm not in listed:
        raise Denied("the job's VM is not in token_machines")
    if any(isinstance(o, dict) and o.get("key") == who and o.get("vm") != vm for o in jobs.values()):
        raise Failed(f"{what}: its key is also written for another VM, and a key is one account's")
    if kind not in _VM_KINDS:
        raise Failed(f'{what} vm_kind is "writing" or "review"')
    if g["private_rules_or_skills"] != "none":
        raise Failed(f'{what} private_rules_or_skills is "none": no job gets a private rule or skill repository')
    allowed = [_address(a) for a in addresses] if isinstance(addresses, list) else []
    if not allowed or any(a is None or a.is_loopback or a.is_unspecified for a in allowed):
        raise Failed(f"{what} addresses is a list of IP addresses, none of them loopback or unspecified")
    caller = _address(peer)
    if caller not in allowed:
        raise Denied(f"the call is from {caller or 'no address'}, which the job does not name")
    if not isinstance(folder, str) or not folder.strip():
        raise Failed(f"{what} needs app_dir")
    if not isinstance(repos, list) or not repos or not all(isinstance(r, str) and REPO.fullmatch(r) for r in repos):
        raise Failed(f"{what} repos is a list of owner/name")
    if {r.lower() for r in repos} & {r.lower() for r in doc["withheld"]}:
        raise Failed(f"{what} names a withheld repository")
    if not isinstance(perms, dict) or not perms or not all(v in ("read", "write") for v in perms.values()):
        raise Failed(f'{what} permissions is a table of GitHub rights, each "read" or "write"')
    for right, level in perms.items():
        if level not in _JOB_RIGHTS.get(right, ()):
            raise Failed(f"{what} asks for a right no job may have")
        if right == "statuses" and (kind != "review" or vm != doc.get("review_vm")):
            raise Failed(f"{what}: statuses is for a job of vm_kind review on review_vm alone")
    asked = {**perms, "metadata": "read"}     # GitHub gives it with any repository right, so the answer holds it
    grants: dict[str, Grant] = {}
    for repo in repos:
        owner, name = repo.split("/")
        grants.setdefault(owner.lower(), Grant(asked, [], Path(os.path.expanduser(folder)))).names.append(name)
    return grants


def _job_answer(who: str, body: Any, peer: str) -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the job key `who` asking with `body` from the address `peer`, and the call's one log line."""
    job = body.get("job") if isinstance(body, dict) and set(body) == {"job"} else None
    job = job if isinstance(job, str) and _JOB_NAME.fullmatch(job) else ""
    status, out, said = 500, {"error": "the tokens could not be minted"}, "failed"
    try:
        t = table()
        if not _cfg.VM_GITHUB_TOKEN_MACHINES.of(t):
            status, out, said = 404, {"error": "no such write"}, "refused: the route is off"
        elif not job:
            status, out, said = 400, {"error": 'the body is {"job": "<name>"}'}, "refused: the body names no job"
        else:
            grants = _job_grants(_job_table(), job, who, token_machines(t), peer)
            tokens = mint(grants, JOB_SECONDS)
            rights = next(iter(grants.values())).permissions
            status, out = 200, {"tokens": tokens}
            said = f"granted: repos={','.join(r for e in tokens.values() for r in e['repositories'])} rights={','.join(f'{k}:{v}' for k, v in sorted(rights.items()))}"
    except Denied as e:
        status, out, said = 403, {"error": "this account is given no such job"}, f"refused: {e}"
    except Failed as e:
        status, out, said = 503 if str(e).startswith(("[vm_github]", "app.json", "the job table")) else 502, {"error": str(e)}, f"refused: {e}"
    except Exception as e:  # noqa: BLE001  — its text could quote an input, so only its type is said
        said = f"failed: {type(e).__name__}"
    print(f"vm-github: job={job or 'none'} account={who} {said}", file=sys.stderr, flush=True)
    return status, out


def _alert_states() -> dict[str, bool]:
    """{alert unit: whether it is failing}: one unit a group, and one for the table as a whole."""
    t = table()
    groups = t.get(_cfg.VM_GITHUB_GROUP.key) or {}
    out = {"vm-github-config": False}
    try:
        _out, _refused, faults = _groups(groups, token_machines(t))
    except Failed:
        out["vm-github-config"] = True
        return out
    for name in groups:
        unit = "vm-github-group." + re.sub(r"[^A-Za-z0-9_.-]+", "-", name)[:60]
        out[unit] = out.get(unit, False) or name in faults
    return out


def alert_tick() -> None:
    """The runner's ten-minute look: a group or a table that cannot be used is the service's job alert (service/job_alert.py), one item a unit, which the first look that finds it usable closes. A report that was not taken is tried again. Never raises."""
    try:
        if not machines():
            return
        states = _alert_states()
        from stackshot.service import job_alert as _jobalert  # noqa: PLC0415  (it reaches member_scope, which imports this module)
        host = re.sub(r"[^A-Za-z0-9_.-]+", "-", os.uname().nodename)[:63]
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for unit, failing in states.items():
            if _TOLD.get(unit) == failing:
                continue
            body = {"unit": unit, "host": host, "time": now}
            status, out = _jobalert._jobalert_failed_post("server", {**body, "project": "-"}) if failing else _jobalert._jobalert_ok_post("server", body)
            if status == 200:
                _TOLD[unit] = failing
            else:
                print(f"vm-github: {unit}: no alert: {out.get('error')}", file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001  — its text could quote an input, so only its type is said
        print(f"vm-github: tick not run: {type(e).__name__}", file=sys.stderr, flush=True)


def _app(d: Path) -> tuple[str, dict[str, int], Path]:
    """(the JWT issuer, {owner: installation id}, the key file) of the App folder `d`."""
    try:
        raw = json.loads((d / "app.json").read_text(encoding="utf-8"))
        iss = str(raw.get("client_id") or raw.get("app_id") or "")
        installs = {str(k).lower(): int(v) for k, v in raw["installations"].items()}
        name = str(raw.get("key") or "")
        keys = [d / name] if name and Path(name).name == name else [] if name else list(d.glob("*.pem"))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise Failed("[vm_github] app_dir has no usable app.json (app_id, installations)") from None
    if not iss or len(keys) != 1 or not keys[0].is_file():
        raise Failed("[vm_github] app_dir needs app_id in app.json and exactly one private key file")
    return iss, installs, keys[0]


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _jwt(iss: str, key: Path) -> str:
    """GitHub's app JWT, RS256 signed by the openssl CLI (the server has no dependency that signs RSA)."""
    now = int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()) + "." + _b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": iss}).encode())
    r = subprocess.run([shutil.which("openssl") or "openssl", "dgst", "-sha256", "-sign", str(key)], input=head.encode(), capture_output=True, timeout=30, check=False)
    if r.returncode != 0 or not r.stdout:
        raise Failed("openssl could not sign with the app key")
    return head + "." + _b64(r.stdout)


def _api(method: str, path: str, bearer: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    url = str(_cfg.get("github", "api_url") or "https://api.github.com").rstrip("/") + path
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {bearer}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "stackshot"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            out = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise Failed(f"GitHub answered HTTP {e.code} to {method} {path}") from None
    except (OSError, ValueError, http.client.HTTPException) as e:     # a cut answer (IncompleteRead) is no OSError
        raise Failed(f"GitHub could not be asked ({type(e).__name__}) for {method} {path}") from None
    if not isinstance(out, dict):
        raise Failed(f"GitHub's answer to {method} {path} is not an object")
    return out


def _revoke(token: str) -> None:
    try:
        _api("DELETE", "/installation/token", token)
    except Failed as e:     # it expires within the hour; said, never with the token
        print(f"vm-github: a token that was not served could not be revoked: {e}", file=sys.stderr, flush=True)


def _checked(owner: str, perms: dict[str, str], names: list[str], got: dict[str, Any]) -> dict[str, Any]:
    """The entry to serve, when GitHub's answer is exactly what was asked; Failed otherwise."""
    want = sorted(f"{owner}/{n}".lower() for n in names)
    try:
        have = sorted(str(r["full_name"]) for r in got["repositories"])
        expires = dt.datetime.fromisoformat(got["expires_at"].replace("Z", "+00:00")).timestamp()
        token = got["token"]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Failed(f"GitHub's token answer for {owner} lacks its token, expiry or repositories") from None
    if not isinstance(token, str) or not token or got.get("permissions") != perms or [r.lower() for r in have] != want:
        raise Failed(f"GitHub's token for {owner} is not limited to the asked repositories and permissions: not served")
    return {"token": token, "expires_at": int(expires), "repositories": have, "permissions": perms}


def mint(grants: dict[str, Grant], longest: int = 0) -> dict[str, dict[str, Any]]:
    """{owner: the entry} for every owner of `grants`, each from the App of its grant, all or none: when one cannot be had, those already minted are revoked. With `longest`, a token that lives more seconds than that is one that cannot be had."""
    apps = {owner: _app(g.app) for owner, g in grants.items()}
    missing = sorted(owner for owner, (_iss, installs, _key) in apps.items() if owner not in installs)
    if missing:
        raise Failed(f"app.json lists no installation for {', '.join(missing)}")
    out: dict[str, dict[str, Any]] = {}
    made: list[str] = []
    try:
        for owner in sorted(grants):
            perms, names, _folder = grants[owner]
            iss, installs, key = apps[owner]
            jwt = _jwt(iss, key)
            account = _api("GET", f"/app/installations/{installs[owner]}", jwt).get("account")
            if not isinstance(account, dict) or str(account.get("login", "")).lower() != owner:
                raise Failed(f"the installation app.json lists for {owner} is on another account")
            got = _api("POST", f"/app/installations/{installs[owner]}/access_tokens", jwt, {"repositories": names, "permissions": perms})
            if isinstance(got.get("token"), str):
                made.append(got["token"])
            out[owner] = _checked(owner, perms, names, got)
            if longest and out[owner]["expires_at"] - time.time() > longest:
                raise Failed(f"GitHub's token for {owner} lives longer than an hour: not served")
    except BaseException:
        for token in made:
            _revoke(token)
        raise
    return out


def answer(who: str, body: Any = None, peer: str = "") -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the client name `who` whose token the request proved ("" = none), and the call's one log line. `body` and `peer`, the address the call comes from, are read for a job key alone. While the route is off a call with no client token writes no line here, so a stranger cannot fill the log; the request log still has the request."""
    if job_key(who):
        return _job_answer(who, body, peer)
    allowed = machines()
    if not allowed:
        if who:
            print(f"vm-github: machine={who} refused: the route is off", file=sys.stderr, flush=True)
        return 404, {"error": "no such write"}
    status, out, said = 500, {"error": "the tokens could not be minted"}, "failed"
    try:
        if not who:
            status, out, said = 401, {"error": "unauthorized: a machine token is required"}, "refused: not a machine token"
        elif not (vm := delivery(table()).get(who, "")):
            status, out, said = 403, {"error": "only a VM's delivery key may fetch these"}, "refused: not a delivery key"
        elif vm not in allowed:
            status, out, said = 403, {"error": "this VM is given no token"}, "refused: not a token machine"
        else:
            grants = source(vm, who)
            if not grants:
                status, out, said = 403, {"error": "this machine is given no repository"}, "refused: given no repository"
            else:
                tokens = mint(grants)
                status, out, said = 200, {"tokens": tokens}, "minted for " + ", ".join(r for t in tokens.values() for r in t["repositories"])
    except Failed as e:
        status, out, said = 503 if str(e).startswith(("[vm_github]", "app.json")) else 502, {"error": str(e)}, f"failed: {e}"
    except Exception as e:  # noqa: BLE001  — its text could quote an input, so only its type is said
        said = f"failed: {type(e).__name__}"
    print(f"vm-github: machine={who or 'none'} {said}", file=sys.stderr, flush=True)
    return status, out


def _works_for(who: str, vm: str) -> str:
    """The person whose autonomy profile speaks for the VM `vm` and its delivery key `who`. Failed when that cannot be told."""
    from stackshot.service import member_scope as _scope     # it imports this module
    named = [_scope._token_member(who), _scope._token_member(vm)]
    if None in named:
        raise Failed("the clients file cannot be read")
    people = [_scope._recorded(m) for m in named if m]
    if any(p is None for p in people) or len({p.name for p in people}) > 1:
        raise Failed("the key and the VM do not name one member of this board")
    return people[0].name if people else _cfg.owner()


def release_autonomy(who: str) -> tuple[int, dict[str, Any]]:
    """(status, JSON) of `vm-release-autonomy` for the client name `who` ("" = none), and the call's one log line. A caller takes anything but 200 with true as no."""
    allowed = machines()
    if not allowed:
        if who:
            print(f"vm-autonomy: machine={who} refused: the route is off", file=sys.stderr, flush=True)
        return 404, {"error": "no such write"}
    status, out, said = 500, {"error": "the autonomy level could not be read"}, "failed"
    try:
        if not who:
            status, out, said = 401, {"error": "unauthorized: a machine token is required"}, "refused: not a machine token"
        elif not (vm := delivery(table()).get(who, "")):
            status, out, said = 403, {"error": "only a VM's delivery key may read this"}, "refused: not a delivery key"
        elif vm not in allowed:
            status, out, said = 403, {"error": "this VM is given no token"}, "refused: not a token machine"
        else:
            auto = _autonomy.level(_works_for(who, vm), "release") == "auto"
            status, out, said = 200, {"release_auto": auto}, f"read: release_auto={str(auto).lower()}"
    except Failed as e:
        status, out, said = 503, {"error": str(e)}, f"failed: {e}"
    except Exception as e:  # noqa: BLE001  — its text could quote an input, so only its type is said
        said = f"failed: {type(e).__name__}"
    print(f"vm-autonomy: machine={who or 'none'} {said}", file=sys.stderr, flush=True)
    return status, out
