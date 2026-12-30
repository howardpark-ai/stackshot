"""vm_github.py: one VM's GitHub installation tokens, minted by the server so the GitHub App's private key never leaves this machine.

  `POST /client/vm-github-tokens`  `Authorization: Bearer <the delivery key of a VM [vm_github] token_machines names>`; the body and the query are never read
  → 200 {"tokens": {"<owner, lower case>": {"token", "expires_at" (epoch seconds), "repositories": ["owner/name"], "permissions": {…}}}}
  404 while the route is off; 401 for no client token (a pass, a session's key, a sign-in and no header alike); 403 for a token that is no VM's delivery key (the VM's own machine token included), for the key of a VM token_machines does not name and for one that is given no repository; 503 for a config that cannot be used; 502 when GitHub did not give what was asked for.

  `POST /client/vm-release-autonomy`  the same key, and nothing else is read
  → 200 {"release_auto": true | false}: whether the `release` level of the person the VM works for is `auto`. That person is the member the key or the VM's machine token records, else the instance's owner.
  false for every other level and for a profile that says nothing readable (core/autonomy.py); refused as above for any other caller, and 503 when the person cannot be told. Read only: nothing is written.

A delivery key is a client token under a name of its own that ends `-deliver`, which `delivery` gives to one VM. Every session of a VM can use the VM's machine token, so that one is given nothing; the delivery key is held where no session reads it. web/delivery_gate.py refuses it everywhere but a POST of one of its routes (web/member_reach.py `DELIVERY_ROUTES`).

[vm_github] machine, token_machines, delivery, group (docs/client-contract.md). `machine` names the VMs (service/member_scope.py holds them); `token_machines`, the ones among them that are given a token; `delivery`, `{ <VM> = "<its delivery key's name>" }`: none is given while either is not written. Tokens come from the
[vm_github.group.<name>] tables alone, each with `machines`, `app_dir`, `permissions` and `write`: `permissions` holds `contents = "write"`, and may hold `pull_requests = "write"` and `metadata = "read"`, nothing else; a token is asked with all three whatever is written. `read` is left out or empty. A wider or
misspelt value refuses every machine; nothing is widened or passed over. `app_dir` holds app.json ({"app_id" or "client_id", "installations": {login: installation id}, "key": <file name, optional>}) and the App's private key (the one *.pem there unless
`key` names it). One token per owner, since an installation belongs to one account.

Each token is asked of GitHub with the repositories and the permissions said here, and GitHub's answer is checked against them; a different answer is revoked and nothing is served. Nothing is kept: no cache, no file. No log line, answer or
error text holds a token, the key or a text GitHub sent."""
from __future__ import annotations

import base64
import datetime as dt
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NamedTuple

from stackshot.core import autonomy as _autonomy, config as _cfg

PERMISSIONS = {"contents": "write", "pull_requests": "write", "metadata": "read"}     # what every token is asked for, whatever a group says
_GROUP_KEYS = frozenset({"machines", "app_dir", "permissions", "write", "read"})
REPO = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*)/((?!\.{1,2}$)[A-Za-z0-9._-]+)")


class Failed(Exception):
    """A mint that cannot be done. The text is written by this module alone, so it is safe to log and to answer."""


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


def _groups(groups: Any, listed: tuple[str, ...]) -> dict[str, dict[str, Grant]]:
    """{machine: {owner: the grant}} of the [vm_github.group.<name>] tables. Every group is judged, so one that cannot be read refuses every machine."""
    if not isinstance(groups, dict):
        raise Failed("[vm_github] group holds one table a group: [vm_github.group.<name>]")
    out: dict[str, dict[str, Grant]] = {}
    for name, g in groups.items():
        what = f"[vm_github] group {name[:40]!r}"
        if not isinstance(g, dict) or set(g) - _GROUP_KEYS:
            raise Failed(f"{what} holds machines, app_dir, permissions, write and read, nothing else")
        mine, folder, repos = g.get("machines"), g.get("app_dir"), g.get("write")
        if not isinstance(mine, list) or not mine or any(m not in listed for m in mine):
            raise Failed(f"{what} needs machines, each one a machine [vm_github] gives a token")
        if not isinstance(folder, str) or not folder.strip():
            raise Failed(f"{what} needs app_dir")
        perms = g.get("permissions")
        if not isinstance(perms, dict) or perms.get("contents") != "write" or not perms.items() <= PERMISSIONS.items():
            raise Failed(f'{what} permissions is {{ contents = "write", pull_requests = "write" }} or contents alone, nothing wider or else')
        if g.get("read", []) != []:
            raise Failed(f"{what} read is left out or empty: a token is given for write repositories alone")
        if not isinstance(repos, list) or not repos:
            raise Failed(f"{what} write is a list of owner/name")
        grants: dict[str, Grant] = {}
        for repo in repos:
            m = REPO.fullmatch(repo) if isinstance(repo, str) else None
            if not m:
                raise Failed(f"{what} write is a list of owner/name")
            grants.setdefault(m[1].lower(), Grant(PERMISSIONS, [], Path(os.path.expanduser(folder)))).names.append(m[2])
        for machine in mine:
            have = out.setdefault(machine, {})
            if set(have) & set(grants):
                raise Failed("[vm_github] a machine is given repositories of one account by two groups")
            have.update(grants)
    return out


def source(who: str) -> dict[str, Grant]:
    """{owner: the grant} of the token machine `who`, {} when it is given nothing."""
    t = table()
    listed = token_machines(t)
    groups = t.get(_cfg.VM_GITHUB_GROUP.key)
    if not groups:
        raise Failed("[vm_github] needs a [vm_github.group.<name>] table: app_dir, write and read outside one give nobody a token")
    return _groups(groups, listed).get(who, {})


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


def mint(grants: dict[str, Grant]) -> dict[str, dict[str, Any]]:
    """{owner: the entry} for every owner of `grants`, each from the App of its grant, all or none: when one cannot be had, those already minted are revoked."""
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
    except BaseException:
        for token in made:
            _revoke(token)
        raise
    return out


def answer(who: str) -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the client name `who` whose token the request proved ("" = none), and the call's one log line. While the route is off a call with no client token writes no line here, so a stranger cannot fill the log; the request log still has the request."""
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
            grants = source(vm)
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
