#!/usr/bin/env python3
"""tools/deploy_timer.py: the server host deploys merged main by itself, one allowed commit at a time, run by root from a root-owned copy of this file (docs/deploy-timer.md).

    deploy_timer.py                  one tick: deploy the allowed commit when every gate is open, then check the server
    deploy_timer.py facts <commit>   what an allow of that commit would cover: its PRs' verify PASS lines, the listed paths, database changes
    deploy_timer.py allow <commit> [--reader <PR>=<session>]...
                                     print those facts, then record one yes for that one commit, with the reader of each merged PR as given by whoever allows
    deploy_timer.py stop [why...]    the stop switch: no tick moves anything until `resume`
    deploy_timer.py resume           the way back from `stop`, typed or set by the timer itself
    deploy_timer.py status           the switch, the live commit, the allows, the failed commits and the alarms not yet delivered
    deploy_timer.py check [--modes]  whether every file the timer relies on has a safe owner and mode, and alarm_to holds two names (--modes: the first alone, for the installer)

Everything that runs code of the server's checkout (deploy.sh, git in it, the board and live checks, the board client) runs as the server account, in a process of its own; this process, its
files and its settings are root's. No request ref is read: nothing outside this box says what to deploy.
"""
from __future__ import annotations

import contextlib
import fnmatch
import functools
import grp
import hashlib
import http.client
import importlib.util
import io
import json
import os
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import syslog
import tempfile
import time
import tomllib
import urllib.parse
import urllib.request
from pathlib import Path

LIB = Path(__file__).resolve().parent      # the installed copy: -I leaves it off sys.path, and nothing is imported from the checkout


def beside(name: str):
    spec = importlib.util.spec_from_file_location(name, LIB / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


du = beside("deploy_unit")
rg = beside("review_gate")

READS: list[str] = []      # the API reads of this process: what a tick that does not deploy waits for depends on their number
_github = du.github


def counted(path: str, until: float, auth: str):
    READS.append(path)
    return _github(path, until, auth)


du.github = counted

PROGRAM = ("deploy_timer.py", "deploy_unit.py", "review_gate.py")
SETTINGS_FILE = "/etc/stackshot-deploy/settings.toml"
SETTINGS_ENV = "STACKSHOT_DEPLOY_SETTINGS"
STANDIN = "STACKSHOT_DEPLOY_STANDIN"      # the suite's: no root, one account for both sides; never honored as root
STATE_DIR = "/var/lib/stackshot-deploy"
RECORD_KEY = "/etc/stackshot-deploy/record-key"      # the deployer's key: root's alone, so deployed code cannot write the release state with it
ME = "tools/deploy_timer.py"
REQUIRED_JOB = "suites"      # the required check of the merge queue (.github/workflows/tests.yml)
DB_PATHS = ("stackshot/registry/migrations/*", "stackshot/service/migrations.py", "stackshot/service/canvas_migrate.py", "stackshot/registry/db.py")   # what a revert does not undo
# release.sh's session_need "notice" files: a change sessions must be told of
NOTICE_PATHS = ("tests/tool_text.snapshot/*", "stackshot/model/next_rules.py", "stackshot/model/model_guards.py", "stackshot/model/owner_steps.py", "stackshot/model/bullet_text.py", "audit_rubric.txt")
DRILL = "STACKSHOT_DEPLOY_DRILL"      # a full commit id whose after-deploy check counts as failed; only with drill_allowed
SENDER = "deploy-timer"
COMMAND = "sudo stackshot-deploy"      # the wrapper tools/deploy_timer_install.sh writes
READERS = " --reader <PR>=<session> (one for each merged PR that `facts` names)"
LIVE_TIMEOUT = 240
NOTICE_TIMEOUT = 60
RETRY = 600      # an allowed commit that was not deployed: GitHub is asked about it again no sooner than this...
PER_READ = 90      # ...and no sooner than this for each read the last look cost: under 40 reads an hour of the 60 an address has without a token
COMMENT_PAGES = 5      # of 100 comments each; a pull request with more is refused: anyone can comment on a public one
DEPLOY_TIMEOUT = 3000
RELEASED_TIMEOUT = 600      # every `client.py released` of one deploy together
ROOT_GROUPS = ("root", "sudo", "wheel", "admin", "docker", "lxd", "incus-admin", "disk")
NO_ADDRESS = ("example.com", "example.org", "example.net")
SHA = r"[0-9a-f]{40}"
READER = re.compile(r"([1-9][0-9]*)=([A-Za-z0-9][A-Za-z0-9._-]*)")      # what follows --reader: a PR number and its reader's session
def standin() -> bool:
    return os.environ.get(STANDIN) == "1" and os.geteuid() != 0


def settings() -> dict:
    path = Path(os.environ.get(SETTINGS_ENV) or SETTINGS_FILE)
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    text = lambda k, d="": str(raw.get(k) or d).strip()
    words = lambda k: [x for x in raw.get(k) or [] if isinstance(x, str) and x.strip()] if isinstance(raw.get(k), list) else []
    url = urllib.parse.urlsplit(text("board_url"))
    host = (url.hostname or "").lower()
    named = host and not any(host == n or host.endswith("." + n) for n in NO_ADDRESS)
    cfg = {"file": path, "enabled": raw.get("enabled") is True, "server_user": text("server_user"), "checkout": text("checkout"), "config": text("config"), "repo_url": text("repo_url"),
           "state": Path(text("state_dir", STATE_DIR)), "token_file": text("token_file"), "alarm_to": words("alarm_to"), "alarm_cmd": text("alarm_cmd"),
           "db_paths": [*DB_PATHS, *words("db_paths")], "drill_allowed": raw.get("drill_allowed") is True,
           "url": f"{url.scheme}://{url.netloc.rsplit('@', 1)[-1]}" if url.scheme in ("http", "https") and named else "",
           "auth_base": text("auth_base"), "ui_open": raw.get("ui_open") is True, "record_key_file": text("record_key_file", RECORD_KEY)}
    missing = [k for k in ("server_user", "checkout", "repo_url") if not cfg[k]]
    if missing:
        raise ValueError(f"{path} lacks {', '.join(missing)}")
    return cfg


# ---------------------------------------------------------------- owners and modes

def unsafe(path: Path, owner: int) -> str:
    """Why someone other than root or `owner` could change what `path` names, "" when no one can. Every folder above it counts, and where a link leads too."""
    for start in dict.fromkeys((Path(os.path.abspath(path)), Path(os.path.realpath(path)))):
        for p in (start, *start.parents):
            st = os.lstat(p)
            if st.st_uid not in (0, owner):
                return f"{p} is owned by uid {st.st_uid}"
            if stat.S_ISLNK(st.st_mode):
                continue
            if st.st_mode & 0o022 and not (p != start and st.st_mode & stat.S_ISVTX):      # a sticky folder above lets others add entries, not move ours
                return f"{p} is writable by its group or by everyone"
            if "system.posix_acl_access" in os.listxattr(p):
                return f"{p} has an access list, which can give write beyond its mode"
    return ""


def privileged(user: str) -> str:
    """How the server account could act as root, and so write anything here; "" when it could not."""
    acct = pwd.getpwnam(user)
    if acct.pw_uid == 0:
        return f"{user} is root"
    names = {grp.getgrgid(g).gr_name for g in os.getgrouplist(user, acct.pw_gid)}
    if names & set(ROOT_GROUPS):
        return f"{user} is in the group {', '.join(sorted(names & set(ROOT_GROUPS)))}"
    if shutil.which("sudo"):
        r = subprocess.run(["sudo", "-n", "-l", "-U", user], env={"LC_ALL": "C", "PATH": os.environ.get("PATH", "")}, capture_output=True, text=True, timeout=30)
        if "is not allowed to run sudo" not in r.stdout + r.stderr:
            return f"{user} has a sudo rule (sudo -l -U {user})"
    return ""


def warn(why: str) -> None:
    """A known gap that stops nothing: said on stderr and in the system log."""
    text = f"WARNING: known gap: the server account can act as root, so deployed code could write an allow ({why})"
    print(text, file=sys.stderr, flush=True)
    syslog.syslog(syslog.LOG_WARNING, f"stackshot-deploy: {text}")


def refusal(cfg: dict) -> str:
    """Why this install cannot be trusted with a deploy, "" when it can."""
    owner = os.geteuid()
    if not standin():
        if owner != 0:
            return "the timer and its commands run as root (sudo)"
        if pwd.getpwnam(cfg["server_user"]).pw_uid == 0:
            return "the server account must not be root"
        why = privileged(cfg["server_user"])
        if why:
            warn(why)
    state = cfg["state"]
    paths = [cfg["file"], LIB, *(LIB / n for n in PROGRAM), state, state / "allow", *(state / "allow").glob("*"),
             *(p for p in (state / "stop", state / "live", state / "record.json", state / "mirror.git", state / "mirror.git/config", state / "mirror.git/hooks") if p.exists())]
    token = Path(cfg["token_file"]) if cfg["token_file"] else None
    key = Path(cfg["record_key_file"])
    key = key if key.exists() else None      # none: no deploy, as the record cannot be written
    for path in [*paths, *([token] if token else []), *([key] if key else [])]:
        try:
            why = unsafe(path, owner)
        except OSError as e:
            why = f"{path} cannot be read ({type(e).__name__})"
        if why:
            return why
    for secret in (token, key):
        if secret and secret.stat().st_mode & 0o077:
            return f"{secret} is readable by others: chmod 600"
    return ""


# ---------------------------------------------------------------- the server account's side

def account(cfg: dict) -> tuple[dict, dict]:
    """(how to start a process as the server account, its environment). Nothing of this process's environment goes along."""
    acct = pwd.getpwnam(cfg["server_user"])
    env = {"HOME": acct.pw_dir, "USER": acct.pw_name, "LOGNAME": acct.pw_name, "PATH": f"{acct.pw_dir}/.local/bin:/usr/local/bin:/usr/bin:/bin",
           "XDG_RUNTIME_DIR": f"/run/user/{acct.pw_uid}", "LANG": "C.UTF-8"}
    if cfg["config"]:
        env["STACKSHOT_CONFIG"] = cfg["config"]
    if standin():
        env.update({k: os.environ[k] for k in ("HOME", "PATH", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL", du.API_STANDIN, STANDIN) if k in os.environ})
    ids = {} if acct.pw_uid == os.geteuid() else {"user": acct.pw_uid, "group": acct.pw_gid, "extra_groups": os.getgrouplist(acct.pw_name, acct.pw_gid)}
    return ids, env


def clean(value):
    """The server account's words without control characters, a newline apart: they cannot rewrite what a terminal already shows."""
    if isinstance(value, str):
        return "".join(c for c in value.replace("\t", " ") if c.isprintable() or c == "\n")
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items()}
    return [clean(v) for v in value] if isinstance(value, list) else value


def shown(text: str) -> None:
    """Print the server account's output, each line marked as its own."""
    for line in clean(text).splitlines():
        print(f"server| {line}", flush=True)


def server(cfg: dict, op: str, timeout: int = 600, quiet: bool = False, **kw) -> dict:
    """Run `op` (server_side) as the server account. What comes back is that account's word: nothing is allowed on it. `quiet` drops what it printed: a person is reading."""
    ids, env = account(cfg)
    ask = json.dumps({"checkout": cfg["checkout"], **kw}).encode()
    with tempfile.TemporaryFile() as out:      # a file, not a pipe: a process a restart leaves behind never holds the timer
        # a session of its own: it gets no hold on the terminal of a root shell, and it leads a process group that holds all it starts
        child = subprocess.Popen([sys.executable, "-I", "-B", str(LIB / "deploy_timer.py"), "__server", op], stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, env=env, cwd="/",
                                 start_new_session=True, **ids)
        try:
            child.communicate(ask, timeout=timeout)
        except subprocess.TimeoutExpired as e:
            raise OSError(f"the server account's {op} did not end in {timeout} s") from e
        finally:
            if child.poll() is None:      # deploy.sh must not run on beside a rollback
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        rc = child.returncode
        out.seek(0)
        lines = out.read().decode("utf-8", "replace").splitlines()
    found = next((x[7:] for x in reversed(lines) if x.startswith("RESULT ")), None)
    said = [x for x in lines if not x.startswith("RESULT ")]
    if said and not quiet:
        shown("\n".join(said))
    result = clean(json.loads(found)) if found else None
    if not isinstance(result, dict):
        raise OSError(f"the server account's {op} ended with status {rc} and no result")
    return result


def state_folder(saved: str) -> Path:
    """The checkout's releases folder, as its config.py says; `saved`, the one it said before, when that code no longer does."""
    try:
        folder = du.state_dir()
        if folder.is_absolute():
            return folder
        why = "config.py names no state folder"
    except (OSError, subprocess.SubprocessError) as e:
        why = f"config.py cannot say where the state folder is ({type(e).__name__})"
    if not saved:
        raise OSError(why)
    print(f"{why}: using {saved}")
    return Path(saved)


def server_side(op: str, a: dict) -> dict:
    """In the server account's process, with its rights: the one place that runs anything of the checkout."""
    du.HERE = Path(a["checkout"])
    os.chdir(du.HERE)
    if op == "look":
        folder = state_folder(a.get("folder", ""))
        try:
            good = (folder / "last-good").read_text().strip()
        except FileNotFoundError:
            good = None
        except (OSError, ValueError):
            good = ""
        moves = du.reflog()
        return {"head": du.head(), "last_good": good, "held": held(folder), "folder": str(folder), "moves": hashlib.sha256(moves).hexdigest() if moves else ""}
    if op in ("deploy", "back"):
        folder = Path(a["folder"])      # as `look` found it before anything moved: the code being left may not be able to say
        began = []

        def last_look() -> str:
            if Path(a["stop_file"]).exists():
                return f"stopped: {read(Path(a['stop_file'])).strip()}"
            began.append(True)      # deploy.sh is next
            return ""

        try:
            if op == "deploy":
                du.git("fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
            with du.lock(folder / "deploy.lock", du.LOCK_WAIT):
                if du.head() != a["expect"]:
                    return {"refused": f"the checkout moved to {du.head()[:12]} meanwhile", "head": du.head()}
                if op == "back":
                    rc, said = du.deploy_sh(a["to"], folder, rollback=True, down=a["down"], came_from=a["came_from"])
                else:
                    rc, said = du.deploy(a["target"], a["rollback"], folder, last_look)
        except (OSError, subprocess.SubprocessError, du.Refused) as e:
            if op == "back" or began:
                raise
            return {"refused": str(e), "head": du.head()}      # a failed fetch or a busy lock: the deploy never started
        return {"rc": rc, "said": said, "head": du.head()}
    if op == "unrecord":
        folder = Path(a["folder"])
        with du.lock(folder / "last-good.lock", 30):
            if read(folder / "last-good").strip() == a["after"]:
                put(folder / "last-good", a["before"] + "\n")
        return {}
    if op == "verdicts":      # review_gate's `--answer`, by this copy of it, from this checkout's config and verdict record; --here: the timer runs on the server's box
        rg.ENGINE = du.HERE
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                rc, err = rg.answer(["--here", *a["args"]]), ""
            except Exception as e:  # noqa: BLE001  (whatever fails, the answer was not had)
                rc, err = 1, f"{type(e).__name__}: {e}"
        return {"rc": rc, "out": out.getvalue(), "err": err}
    if op == "boards":
        why, _, bad = du.boards(du.checker(), 90)
        return {"why": why, "bad": sorted(bad)}
    if op == "check":
        try:
            r = subprocess.run([sys.executable, "-I", "tools/live_check.py", *a["args"]], capture_output=True, text=True, errors="replace", timeout=a["limit"])
        except subprocess.TimeoutExpired:
            return {"rc": None, "late": True, "out": ""}
        except OSError as e:
            return {"rc": None, "late": False, "out": type(e).__name__}
        return {"rc": r.returncode, "late": False, "out": r.stdout + r.stderr}
    if op == "released":
        return {"unsaid": released(a["before"], a["after"], time.monotonic() + a["budget"])}
    if op in ("message", "cmd"):
        argv = [sys.executable, "stackshot/fleet/client.py", "message", a["who"], a["text"], "--sender", SENDER] if op == "message" else [*shlex.split(a["who"]), a["text"]]
        try:
            return {"ok": subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=150).returncode == 0}
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False}
    if op == "notice":
        ask = "import json; from stackshot.core import config; print(json.dumps(config.notice_cmd()))"
        r = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True, timeout=60)
        if r.returncode:
            return {"ok": False}
        cmd = json.loads(r.stdout.splitlines()[-1])
        if not cmd:
            print("notice: none sent, no [fleet] notice_cmd is set")
            return {"ok": True}
        if not shutil.which(cmd[0]):      # it will not appear by itself: no tick tries again
            return {"ok": True, "missing": cmd[0]}
        try:
            return {"ok": subprocess.run([*cmd, a["text"]], capture_output=True, stdin=subprocess.DEVNULL, timeout=NOTICE_TIMEOUT).returncode == 0}
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False}
    raise ValueError(f"no such step: {op}")


# ---------------------------------------------------------------- the timer's own files

def read(path: Path) -> str:
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""


def put(path: Path, text: str) -> None:
    """Whole or not at all, also through a power cut."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}")
    with open(tmp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    sync_folder(path.parent)


def sync_folder(path: Path) -> None:
    folder = os.open(path, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class Store:
    """record.json in the root-owned state folder, written under the timer's lock. The stop switch and each allow are files of their own, so a person never races a tick."""

    def __init__(self, folder: Path):
        self.folder, self.path = folder, folder / "record.json"
        self.stop, self.allow, self.live = folder / "stop", folder / "allow", folder / "live"
        self.data = {"failed": [], "pending": None, "alarms": [], "told": [], "release": None, "result_sent": None, "sent": None, "held": ""}
        try:
            text = self.path.read_text()
        except FileNotFoundError:
            return
        found = json.loads(text)      # a file that does not read stops the tick: a failed commit must not be forgotten
        if not isinstance(found, dict):
            raise ValueError("not an object")
        self.data.update(found)
        p = self.data["pending"]
        if not all(isinstance(self.data[k], list) for k in ("failed", "alarms", "told")) or not (p is None or (isinstance(p, dict) and {"from", "to", "db"} <= set(p))):
            raise ValueError("not the timer's record")

    def save(self) -> None:
        put(self.path, json.dumps(self.data))

    def alarm(self, key: str, text: str) -> None:
        """Queue one message for `key`, once. It stays queued until every receiver has it."""
        if key not in self.data["told"]:
            self.data["told"] = [*self.data["told"], key][-200:]
            self.data["alarms"].append({"text": f"[deploy-timer] {text}", "sent": []})
            print(f"ALARM: {printable(text)}", flush=True)
        self.save()

    def notice(self, text: str) -> None:
        """release.sh's notice to running sessions, through [fleet] notice_cmd; queued like an alarm."""
        self.data["alarms"].append({"text": text if len(text) <= 400 else text[:399] + chr(0x2026), "sent": [], "notice": True})
        self.save()

    def halt(self, why: str) -> None:
        put(self.stop, why + "\n")


def deliver(alarm: dict, cfg: dict) -> bool:
    """A board message to each alarm_to, and alarm_cmd, which needs no board server; alarm["sent"] keeps who has it. True when all have. A notice goes to [fleet] notice_cmd alone."""
    if alarm.get("notice"):
        receivers = [("notice", "")]
    else:
        receivers = [("message", to) for to in cfg["alarm_to"]] + ([("cmd", cfg["alarm_cmd"])] if cfg["alarm_cmd"] else [])
    for kind, who in receivers:
        mark = f"{kind}:{who}"
        if mark in alarm["sent"]:
            continue
        try:
            r = server(cfg, kind, who=who, text=alarm["text"])
            ok = r.get("ok") is True
            if r.get("missing"):
                alarm["missing"] = str(r["missing"])
        except (OSError, ValueError):
            ok = False
        if ok:
            alarm["sent"].append(mark)
        else:
            print(f"{'the notice' if kind == 'notice' else 'the alarm'} did not reach {who or '[fleet] notice_cmd'}; it is tried again at the next tick", flush=True)
    return bool(receivers) and all(f"{k}:{w}" in alarm["sent"] for k, w in receivers)


def send(store: Store, cfg: dict) -> None:
    """Deliver what is queued. What fails is tried again at the next tick."""
    for alarm in list(store.data["alarms"]):
        if deliver(alarm, cfg):
            store.data["alarms"].remove(alarm)
            if "missing" in alarm:
                store.alarm(f"nonotice:{alarm['missing']}", f"[fleet] notice_cmd starts with {printable(alarm['missing'])}, which this box does not have: no notice to sessions is sent from here (one was: {alarm['text']})")
        store.save()


# ---------------------------------------------------------------- the server's release state record (stackshot/service/release_state.py), which a VM reads before it queues a change

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):      # the key goes to board_url and nowhere else
        return None


def write_state(cfg: dict, state: str, pr: int) -> str:
    """One write of the record, by root itself with the deployer's key: why the server did not take it, "" when it did."""
    url = urllib.parse.urlsplit(cfg["url"])
    if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost", "::1"):
        return "board_url is not https"
    try:
        key = read(Path(cfg["record_key_file"])).strip()
        if not key:
            return f"{cfg['record_key_file']} holds no key"
        ask = urllib.request.Request(f"{cfg['url']}/client/release-state", method="POST", data=json.dumps({"state": state, "pr": pr}).encode(),
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": SENDER})
        with urllib.request.build_opener(NoRedirect).open(ask, timeout=30) as r:
            return "" if r.status == 200 else f"the server answered {r.status}"
    except (OSError, ValueError, http.client.HTTPException) as e:
        code = getattr(e, "code", None)
        return f"the server answered {code}" if code else f"the server could not be asked ({type(e).__name__})"


def say_state(store: Store, cfg: dict, state: str, pr: int) -> str:
    """write_state, keeping what the server last took. After a write that failed nothing is taken for known, so the next report says it all again."""
    why = write_state(cfg, state, pr)
    store.data["sent"] = None if why else [state, pr]
    store.save()
    if why:
        print(f"release state {state} not written: {why}", flush=True)
    return why


def report(store: Store, cfg: dict) -> None:
    """Bring the server's record up to what the timer knows. While nothing may go on it (the stop switch, a release.sh hold or pause, a deploy not finished) that is `unclear` alone: a `good` or
    `failed` reads as not paused, so no result is written until that is over. What is not taken is tried at the next tick; until then the record says what it said, which during a deploy is paused."""
    result, sent = store.data["release"], store.data["sent"]
    if store.stop.exists() or store.data["held"] or store.data["pending"]:
        want = ["unclear", (result or sent or [None, 0])[1]]
    else:
        if result and result != store.data["result_sent"]:
            if say_state(store, cfg, *result):
                return
            store.data["result_sent"] = result
        want = result or (["unclear", sent[1]] if sent and sent[0] == "running" else None)
    if want and want != store.data["sent"]:
        say_state(store, cfg, *want)
    else:
        store.save()


def pr_of(sha: str) -> int:
    """The PR that the merge `sha` of main merged, 0 when it is none."""
    m = re.match(r"Merge pull request #([0-9]+) ", du.git("log", "-1", "--format=%s", sha).stdout)
    return int(m[1]) if m else 0


def unreadable(folder: Path, cfg: dict, error: Exception) -> None:
    """The record cannot be trusted, so it is not written over: who has been told is a file of its own, gone once the record reads again."""
    text = f"[deploy-timer] {folder / 'record.json'} cannot be read ({type(error).__name__}): nothing is deployed until it is mended (or removed, which forgets the failed commits)."
    print(f"ALARM: {text}", flush=True)
    try:
        sent = [str(x) for x in json.loads(read(folder / "unreadable") or "[]")]
    except (ValueError, TypeError):
        sent = []
    alarm = {"text": text, "sent": sent}
    deliver(alarm, cfg)
    write_state(cfg, "unclear", 0)      # nothing is deployed, so nothing may be queued on the last result
    put(folder / "unreadable", json.dumps(alarm["sent"]))


# ---------------------------------------------------------------- the gates
# They read a bare repository of the timer's own, fetched from repo_url: git in the server's checkout would run that checkout's hooks and config.

def token(cfg: dict) -> str:
    return read(Path(cfg["token_file"])).strip() if cfg["token_file"] else ""


def mirror(cfg: dict) -> None:
    """Fetch main into the timer's repository; from here on du's and rg's git run there, never in the checkout."""
    folder = cfg["state"] / "mirror.git"
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    os.environ.setdefault("HOME", str(cfg["state"]))
    auth = token(cfg)      # "" = every read is anonymous: the repository is public
    du.token = lambda: auth
    du.HERE = cfg["state"]
    if not (folder / "HEAD").exists():
        du.git("init", "--quiet", "--bare", str(folder))
    du.HERE = folder
    os.chdir(folder)      # review_gate's git runs where the process is
    du.git("config", "remote.origin.url", cfg["repo_url"])
    du.git("fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")


def known(sha: str) -> bool:
    return bool(re.fullmatch(SHA, sha or "")) and du.git("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode == 0


def main_head() -> str:
    return du.git("rev-parse", "refs/remotes/origin/main").stdout.strip()


def ahead(sha: str) -> list[str]:
    """main's own line after `sha`, newest first."""
    return du.git("rev-list", "--first-parent", f"{sha}..refs/remotes/origin/main").stdout.split()


def base_of(store: "Store", reported: str) -> str:
    """Where the changes to judge start: the commit the timer last saw live, kept in a root-owned file, unless the checkout is behind it. The server account can report a later commit
    than it runs; that must not hide changes from whoever allows."""
    live = read(store.live).strip()
    return live if known(live) and du.is_ancestor(live, reported) else reported


def held(folder: Path) -> str:
    """Why release.sh keeps deploys waiting on this box: its hold (docs/release.md, THE HOLD; 120 minutes at most) or its deploy pause."""
    if (folder / "deploy.paused").exists():
        return "release.sh paused deploys (release.sh deploy --resume)"
    hold = folder / "hold"
    if not hold.exists():
        return ""
    cap = hold.stat().st_mtime + 120 * 60
    until = re.search(r"^until=([0-9]{1,12})$", hold.read_text(errors="replace"), re.M)
    return "release.sh holds deploys" if time.time() < (min(int(until[1]), cap) if until else cap) else ""


def runs(sha: str, event: str) -> tuple[str, list[dict]]:
    url = du.git("remote", "get-url", "origin").stdout.strip()
    found = re.search(r"([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    if not found:
        raise du.Refused("the origin URL names no repository")
    repo = "/".join(found.groups())
    listed = du.github(f"/repos/{repo}/actions/workflows/{du.WORKFLOW}/runs?event={event}&head_sha={sha}&per_page=20", time.monotonic() + 60, du.token())
    try:
        return repo, sorted((r for r in listed["workflow_runs"] if r["head_sha"] == sha and r["event"] == event), key=lambda r: r["id"], reverse=True)
    except (KeyError, TypeError) as e:
        raise du.Refused("GitHub's answer is not a list of runs") from e


def queue_verdict(sha: str) -> str:
    """passed, waiting, failed, or none: whether GitHub's merge queue built this very commit and its required check passed on it."""
    repo, found = runs(sha, "merge_group")
    found = [r for r in found if str(r.get("head_branch", "")).startswith("gh-readonly-queue/main/")]
    if not found:
        return "none"
    if found[0]["status"] != "completed":
        return "waiting"
    jobs = du.github(f"/repos/{repo}/actions/runs/{int(found[0]['id'])}/jobs?per_page=100", time.monotonic() + 60, du.token()).get("jobs") or []
    required = [j.get("conclusion") for j in jobs if j.get("name") == REQUIRED_JOB]
    return "passed" if found[0].get("conclusion") == "success" and required == ["success"] else "failed"


def main_verdict(sha: str) -> str:
    """passed, waiting or failed: main's own full run on the commit (deploy_unit.main_passed reads it again before anything moves)."""
    found = runs(sha, "push")[1]
    if not found or found[0]["status"] != "completed":
        return "waiting"
    try:
        du.main_passed(sha, time.monotonic() + 60)
    except du.Refused as e:
        if "has not passed" not in str(e):
            raise
        return "failed"
    return "passed"


def changed(old: str, new: str) -> list[str]:
    """The paths that differ, as they are: without -z git quotes a non-ASCII name, and no glob matches that."""
    return du.git("diff", "--name-only", "--no-renames", "-z", old, new).stdout.split("\0")[:-1]


def db_changes(old: str, new: str, globs: list[str]) -> list[str]:
    return [n for n in changed(old, new) if any(fnmatch.fnmatchcase(n, g) for g in globs)]


def listing(names: list[str]) -> str:
    """Paths for a person to read: a name cannot add a line of its own."""
    return ", ".join(printable(n) for n in names)


def repository() -> str:
    found = re.search(r"([^/:]+)/([^/]+?)(?:\.git)?/?$", du.git("remote", "get-url", "origin").stdout.strip())
    if not found:
        raise du.Refused("the origin URL names no repository")
    return "/".join(found.groups())


def unreviewed(before: str, target: str) -> str:
    """Why a merge between the two has no standing verify PASS (tools/review_gate.py), "" when each has one. The PASS comment is one the bot account can write, so it is no guard by itself: the allow is."""
    repo = repository()
    for line in du.git("log", "--first-parent", "--reverse", "--format=%H%x09%P%x09%s", f"{before}..{target}").stdout.splitlines():
        sha, parents, subject = line.split("\t", 2)
        m = re.match(r"Merge pull request #([0-9]+) ", subject)
        if not m or len(parents.split()) != 2:
            return f"{sha[:12]} is not the merge of a pull request"
        base, head = parents.split()
        try:
            rg.stands(int(m[1]), head, repo, base)
        except rg.Refused as e:
            return f"PR #{m[1]}: {e}"
    return ""


def ask_server(cfg: dict, args: list[str]) -> tuple[int, bytes, str]:
    """review_gate.asked: the server account answers, so root imports nothing of the checkout."""
    try:
        r = server(cfg, "verdicts", timeout=180, quiet=True, args=args)
        return int(r["rc"]), str(r["out"]).encode(), str(r["err"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise rg.Alarm(f"the server's verdicts could not be asked for ({e})") from None


def unpassed(cfg: dict, before: str, target: str) -> str:
    """Why a merge between the two may not go out on the server's review verdicts, "" when each may. A repository [review_verdicts] repos does not name needs none; when it is named,
    each merged PR needs the server's PASS as release.sh asks for it (review_gate.judge_merged). What cannot be asked or read refuses."""
    rg.asked = functools.partial(ask_server, cfg)
    repo = repository()
    for line in du.git("log", "--first-parent", "--reverse", "--format=%H%x09%P%x09%s", f"{before}..{target}").stdout.splitlines():
        sha, parents, subject = line.split("\t", 2)
        m = re.match(r"Merge pull request #([0-9]+) ", subject)
        if not m or len(parents.split()) != 2:
            return f"{sha[:12]} is not the merge of a pull request"
        try:
            rg.judge_merged(int(m[1]), parents.split()[1], repo, sha)
        except rg.Refused as e:
            return f"PR #{m[1]}: {e}"
    return ""


def guarded(before: str, target: str) -> list[str]:
    """The changed paths on the running commit's second-review list: whoever allows them checks for two readers."""
    text = du.git("show", f"{before}:{rg.LIST}", check=False).stdout
    entries = [e for e in (x.split("#", 1)[0].strip() for x in text.splitlines()) if e]
    return [n for n in changed(before, target) if not entries or rg.listed(n, entries)]      # no list to read: every path counts


def printable(text: str) -> str:
    return "".join(c for c in " ".join(text.split()) if c.isprintable())


@functools.lru_cache(maxsize=None)
def read_pull(pr: int, repo: str) -> dict:
    """review_gate.read_pull over GitHub's REST API, which answers for a public repository with or without a token. Anyone can write a comment there, so what counts is what GitHub records
    of its account (type and numeric id), never its text or login; every page is read, so no flood of comments hides a later FAIL."""
    def get(path: str):
        return du.github(f"/repos/{repo}/{path}", time.monotonic() + 60, du.token())

    def who(user: dict | None) -> dict | None:
        return user and {"__typename": user["type"], "databaseId": user["id"], "login": user["login"]}

    try:
        author = who(get(f"pulls/{int(pr)}")["user"])
        nodes = []
        for page in range(1, COMMENT_PAGES + 1):
            found = get(f"issues/{int(pr)}/comments?per_page=100&page={page}")
            nodes += [{"databaseId": c["id"], "createdAt": c["created_at"], "body": c["body"], "author": who(c["user"])} for c in found]
            if len(found) < 100:
                return {"author": author, "comments": {"nodes": nodes}}
    except (KeyError, TypeError) as e:
        raise du.Refused(f"the comments of PR #{pr} could not be read") from e
    raise du.Refused(f"PR #{pr} has more than {COMMENT_PAGES * 100} comments")


rg.read_pull = read_pull


def pr_facts(number: int, merge: str, base: str, head: str, entries: list[str], db_paths: list[str], reader: str | None) -> tuple[list[str], bool]:
    """One merged PR: its author, what it touches, and every verify PASS comment that covers its diff, as GitHub records it; and whether one of them names this exact head."""
    pull = rg.read_pull(number, repository())
    names = changed(base, merge)
    listed = [n for n in names if rg.listed(n, entries)]
    database = [n for n in names if any(fnmatch.fnmatchcase(n, g) for g in db_paths)]
    now = rg.patch_id(head, base)
    try:
        author, passes, exact = rg.who(pull["author"]), [], False
        for c in pull["comments"]["nodes"]:
            by = rg.who(c.get("author"))
            first, _, rest = (c.get("body") or "").partition("\n")
            m = rg.VERDICT_RE.fullmatch(first.rstrip("\r"))
            if m and by in rg.ALLOWED and (by != author or by == rg.BOT) and (m[1] == now or m[2] == head):
                exact = exact or m[2] == head
                passes.append(f"  verify PASS by {printable(c['author']['login'])} at {printable(c['createdAt'])}, head {m[2]}, reader {reader or 'not given'}" + (f": {printable(rest)[:300]}" if rest.strip() else ""))
        opened = printable((pull["author"] or {}).get("login") or "?")
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise du.Refused(f"the comments of PR #{number} could not be read") from e
    return [f"PR #{number} opened by {opened}; listed paths: {listing(listed) or 'none'}; database: {listing(database) or 'none'}; PASS comments for this diff: {len(passes)}", *passes], exact


def facts(cfg: dict, base: str, target: str, readers: dict[int, str]) -> tuple[str, list[str], list[int]]:
    """What the person who allows `target` checks: for each PR since `base` its PASS lines, then the listed paths and database changes of the whole step. Second, what `allow` refuses for; third, the merged PRs `readers` names no reader for."""
    text = du.git("show", f"{base}:{rg.LIST}", check=False).stdout
    entries = [e for e in (x.split("#", 1)[0].strip() for x in text.splitlines()) if e]
    lines = [f"commit {target} (changes since {base})", f"required checks: merge queue {queue_verdict(target)}, main's run {main_verdict(target)}"]
    lacking, merged = [], []
    for line in du.git("log", "--first-parent", "--reverse", "--format=%H%x09%P%x09%s", f"{base}..{target}").stdout.splitlines():
        sha, parents, subject = line.split("\t", 2)
        m = re.match(r"Merge pull request #([0-9]+) ", subject)
        if m and len(parents.split()) == 2:
            first, head = parents.split()
            merged.append(int(m[1]))
            said, exact = pr_facts(int(m[1]), sha, first, head, entries, cfg["db_paths"], readers.get(int(m[1])))
            lines += said
            if not exact:
                lacking.append(f"PR #{m[1]} has no verify PASS with head={head}")
        else:
            lines.append(f"{sha[:12]} is NOT the merge of a pull request: {printable(subject)[:100]}")
            lacking.append(f"{sha[:12]} is not the merge of a pull request")
    lacking += [f"--reader names PR #{n}, which is not merged in this range" for n in readers if n not in merged]
    unread = [n for n in merged if n not in readers]
    lines.append("The PRs' comments are written by shared accounts: a login names no reader, so whoever allows names each PR's.")
    if unread:
        lines.append(f"`allow` needs: {' '.join(f'--reader {n}=<session>' for n in unread)}")
    listed, db = guarded(base, target), db_changes(base, target, cfg["db_paths"])
    lines.append(f"listed paths touched (two readers): {'yes: ' + listing(listed) if listed else 'no'}")
    lines.append(f"database change: {'yes: ' + listing(db) if db else 'no'}")
    why = unreviewed(base, target)
    if why:
        lines.append(f"THE TIMER WILL REFUSE THIS COMMIT: {why}")
    passless = unpassed(cfg, base, target)
    if passless:
        lacking.append(passless)
    lines += [f"ALLOW WILL REFUSE: {x}" for x in lacking]
    return "\n".join(lines), lacking, unread


# ---------------------------------------------------------------- after a deploy

def check_server(cfg: dict, sha: str) -> tuple[str, str]:
    """("ok" | "soft" | "failed" | "unknown", why). failed goes back; soft and unknown are told and stay."""
    if cfg["drill_allowed"] and os.environ.get(DRILL) == sha:
        return "failed", f"drill: {DRILL} names this commit"
    args = ["--url", cfg["url"], "--expect-sha", sha, "--repo", cfg["checkout"], "--retry-seconds", "90"]
    args += ["--auth-base", cfg["auth_base"]] if cfg["auth_base"] else []
    args += ["--ui-open"] if cfg["ui_open"] else []
    try:
        r = server(cfg, "check", timeout=LIVE_TIMEOUT + 60, args=args, limit=LIVE_TIMEOUT)
    except (OSError, ValueError) as e:
        return "unknown", f"the live check could not be run ({e})"
    if r.get("late"):
        return "failed", f"the live check did not end in {LIVE_TIMEOUT} s"
    if r.get("rc") is None:
        return "unknown", f"the live check could not be started ({r.get('out')})"
    lines = str(r.get("out", "")).strip().splitlines()
    why = " / ".join(x for x in lines if x.startswith("FAIL")) or (lines[-1] if lines else f"status {r['rc']}")
    return {0: "ok", 1: "failed", 2: "soft"}.get(r["rc"], "unknown"), why[:400]


def go_back(cfg: dict, folder: str, before: str, at: str, down: str, came_from: str = "") -> str:
    """deploy.sh's rollback from `at` to `before`; returns where the checkout is then, "" when it failed. `down` = "unknown" when a board was not vouched for before this: the boards then warn and
    do not fail the way back."""
    if before in du.NEVER_ROLLBACK:
        return ""
    try:
        r = server(cfg, "back", timeout=DEPLOY_TIMEOUT, folder=folder, to=before, expect=at, down=down, came_from=came_from)
    except (OSError, ValueError) as e:
        print(f"the way back did not run through: {e}", flush=True)
        return ""
    shown(r.get("said") or r.get("refused") or "")
    return before if r.get("rc") == 0 and r.get("head") == before else ""


def released(before: str, after: str, deadline: float) -> list[str]:
    """release.sh's last two calls for each PR that went live: the server settles the items with a release step (client.py released), then writes the live line (--checked). Never fails the tick.
    Returns the PRs a call of which did not run to its end by `deadline`."""
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    found = re.search(r"([^/:]+)/([^/]+?)(?:\.git)?/?$", du.git("remote", "get-url", "origin").stdout.strip())
    unsaid = []
    for line in du.git("log", "--first-parent", "--reverse", "--format=%H %s", f"{before}..{after}").stdout.splitlines():
        m = re.fullmatch(r"([0-9a-f]+) Merge pull request #([0-9]+) .*", line)
        if not (m and found):
            continue
        argv = [uv, "run", "--project", str(du.HERE), "--locked", "--extra", "server", "python", "stackshot/fleet/client.py", "released",
                "--pr", f"https://github.com/{found[1]}/{found[2]}/pull/{m[2]}", "--sha", m[1]]
        for more in ([], ["--checked", after]):
            try:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(argv, 0)
                r = subprocess.run([*argv, *more], cwd=du.HERE, capture_output=True, text=True, timeout=min(300, left))
                print(f"released PR #{m[2]}: {(r.stdout + r.stderr).strip()[:300]}", flush=True)
            except (OSError, subprocess.TimeoutExpired) as e:
                print(f"released PR #{m[2]}: not said ({type(e).__name__})", flush=True)
                unsaid.append(m[2])
    return list(dict.fromkeys(unsaid))


def tell_released(store: Store, cfg: dict, before: str, after: str) -> None:
    """The live deploy's last step, after its record is saved: a slow board holds up nothing, and what was not said is an alarm."""
    try:
        unsaid = server(cfg, "released", timeout=RELEASED_TIMEOUT, before=before, after=after, budget=RELEASED_TIMEOUT * 9 // 10).get("unsaid")
        why = f"PR #{', #'.join(unsaid)} not said in time" if unsaid else ""
    except (OSError, ValueError) as e:
        why = str(e)
    if why:
        store.alarm(f"released:{after}", f"{after[:12]} is live, and `client.py released` did not finish ({why}): the items of its PRs may not show it.")


def unrecord(store: Store, cfg: dict, pending: dict) -> None:
    """Take a failed commit out of last-good. Called once the alarm is queued and the way back is done, so it holds up neither."""
    before, after = pending["from"], pending["to"]
    try:
        server(cfg, "unrecord", folder=pending.get("folder", ""), before=before, after=after)
    except (OSError, ValueError) as e:
        store.alarm(f"unrecord:{after}", f"last-good may still name the failed commit {after[:12]} ({e}): see that it holds {before}.")


def fail(store: Store, sha: str) -> None:
    store.data["failed"] = [*[x for x in store.data["failed"] if x != sha], sha][-100:]
    store.save()


def conclude(store: Store, cfg: dict, rc: int, said: str, at: str) -> str:
    """What became of the pending deploy, the checkout now at `at`: check the server, go back or stop, and tell. Returns the record's outcome word."""
    p = store.data["pending"]
    before, after, db = p["from"], p["to"], p["db"]
    short, moved = f"{after[:12]}", at != before
    unvouched = re.search(r"^boards not vouched: (.*)$", said, re.M)
    keep = False      # pending stays while a way back is not done: the tick after `resume` finishes it
    if rc and not moved and "the checkout did not move" in said:      # deploy.sh refused: the allow is spent, the commit is not given up
        store.data["pending"] = None
        store.alarm(f"refused:{after}:{int(time.time())}", f"deploy.sh refused {short} and nothing moved ({(said.splitlines() or [''])[-1][:300]}). The allow is spent: {COMMAND} allow {after}{READERS}")
        du.record(store.folder, f"timer-{short}-{int(time.time())}", rc, said, {"by": SENDER, "from": before, "target": after, "db": db, "outcome": "refused", "to": at})
        print(f"{short}: refused", flush=True)
        return "refused"
    if rc:
        state, why = "failed", (said.splitlines() or [f"status {rc}"])[-1][:400]
    else:
        state, why = (p["checked"], "") if p.get("checked") else check_server(cfg, after)
    if state == "failed":
        fail(store, after)      # first: a tick killed while it goes back never tries the commit again
        if db and moved:
            outcome = "stopped"
            store.halt(f"{short} changes a database and failed: not rolled back")
            store.alarm(f"db:{after}", f"the deploy of {short} failed ({why}). It changes a database, so it was NOT rolled back. The timer is stopped; the server needs a person.")
        else:
            ok = "FAILED too" not in said      # "FAILED too": deploy_unit's own rollback did
            if ok and moved and at != before:
                back = go_back(cfg, p.get("folder", ""), before, at, "unknown" if unvouched else "")
                ok, at = bool(back), back or at
            if ok:
                outcome = "rolled back" if rc == 0 or moved or "rolled back to" in said else "not deployed"
                store.alarm(f"failed:{after}", f"the deploy of {short} failed ({why}). The server is at {at[:12]} ({outcome}); {short} is not tried again.")
                if outcome == "rolled back":
                    back_state, fault = check_server(cfg, before)
                    if back_state != "ok":
                        store.alarm(f"after-back:{after}", f"the server went back to {before[:12]} and the public check there did not pass ({back_state}): {fault}")
            else:
                outcome, keep = "stopped", True
                store.halt(f"the rollback from {short} to {before[:12]} failed")
                store.alarm(f"back:{after}", f"the deploy of {short} failed ({why}) and the rollback to {before[:12]} FAILED. The timer is stopped; the server needs a person.")
        unrecord(store, cfg, p)      # deploy_unit records last-good before the live check: a failed commit is no way back
    elif unvouched:
        outcome = "stopped"
        store.halt(f"{short} is live and a board is not vouched for: {unvouched[1]}")
        store.alarm(f"boards:{after}", f"{short} is deployed and a board could not be vouched for ({unvouched[1][:300]}). The timer is stopped until that is dealt with.")
    else:
        outcome = "live"
        p["checked"] = state      # a tick killed from here on has its verdict
        store.save()
        if state != "ok":
            store.alarm(f"check:{after}", f"{short} is deployed; the live check {'found a lesser fault' if state == 'soft' else 'could not run'}: {why}")
        told = [n for n in changed(before, after) if any(fnmatch.fnmatchcase(n, g) for g in NOTICE_PATHS)]
        if told:
            pr = re.match(r"Merge pull request #([0-9]+) ", du.git("log", "-1", "--format=%s", after).stdout)
            what = f"stackshot PR #{pr[1]}" if pr else f"stackshot {after[:7]}"
            more = f" and {len(told) - 6} more" if len(told) > 6 else ""
            store.notice(f"release: {what} \u2014 {what} is live at {after[:7]}; what sessions are told changed in {listing(told[:6])}{more}; nothing to reload")
    if outcome in ("live", "rolled back"):
        put(store.live, (after if outcome == "live" else before) + "\n")
    if not keep:
        store.data["pending"] = None
    if outcome == "live":
        store.data["release"] = ["unclear" if state == "unknown" else "good", pr_of(after)]
    elif state == "failed":
        store.data["release"] = ["failed", pr_of(after)]
    else:      # "stopped" with a live commit a board is not vouched for on
        store.data["release"] = ["unclear", pr_of(after)]
    store.save()
    report(store, cfg)
    du.record(store.folder, f"timer-{after[:12]}-{int(time.time())}", rc, said, {"by": SENDER, "from": before, "target": after, "db": db, "outcome": outcome, "to": at})
    print(f"{short}: {outcome}", flush=True)
    if outcome == "live" and state == "ok":
        tell_released(store, cfg, before, after)
    return outcome


def unwell(cfg: dict, sha: str) -> str:
    """Why the server at `sha` is not vouched for: its boards, then the public site. "" when it is."""
    try:
        found = server(cfg, "boards")
    except (OSError, ValueError) as e:
        return f"the boards could not be asked: {e}"
    if found["why"] or found["bad"]:
        return found["why"] or f"not answering: {' '.join(found['bad'])}"
    state, why = check_server(cfg, sha)
    return "" if state in ("ok", "soft") else f"the public check did not pass ({state}): {why}"


def interrupted(store: Store, cfg: dict, at: str, moves: str) -> None:
    """A tick that was killed with a deploy pending, the checkout now at `at`. With its verdict saved the deploy is live; without one it failed: a killed deploy.sh may have left services
    on either commit, and it does nothing when asked for the commit the checkout is at, so only the way back restarts and checks them again."""
    p = store.data["pending"]
    before, after = p["from"], p["to"]
    if p.get("checked") and at == after and after not in store.data["failed"]:
        conclude(store, cfg, 0, "the tick was interrupted after its check", at)
        return
    if at == before and after not in store.data["failed"] and moves and p.get("moves") == moves:
        # HEAD has not moved since the deploy was asked for, and deploy.sh restarts nothing before it moves the checkout: the commit never started
        store.data["pending"] = None
        store.alarm(f"unstarted:{after}:{int(time.time())}", f"the deploy of {after[:12]} never started and nothing moved. The allow is spent: {COMMAND} allow {after}{READERS}")
        du.record(store.folder, f"timer-{after[:12]}-{int(time.time())}", 1, "never started", {"by": SENDER, "from": before, "target": after, "db": p["db"], "outcome": "not started", "to": at})
        print(f"{after[:12]}: not started", flush=True)
        return
    fail(store, after)
    what = f"a deploy of {after[:12]} was interrupted with the checkout at {at[:12]}; {after[:12]} is not tried again"
    key, outcome = f"interrupted:{after}:{int(time.time())}", "stopped"      # a key of its own each time: a second failure is told again
    if p["db"] and at != before:
        store.halt(f"an interrupted deploy of {after[:12]} changes a database: not rolled back")
        store.alarm(key, f"{what}. It changes a database, so it was NOT rolled back. The timer is stopped; the server needs a person.")
        store.data["pending"] = None
    else:
        if at not in (before, after):
            why = "the checkout is at neither end of that deploy"
        elif not go_back(cfg, p.get("folder", ""), before, at, "unknown", after if at == before else ""):
            why = "the way back FAILED"
        else:
            at, why = before, unwell(cfg, before)
        if why:
            store.halt(f"the way back from an interrupted deploy of {after[:12]} is not done: {why}")
            store.alarm(key, f"{what}. The way back to {before[:12]} is not done: {why}. The timer is stopped; put the checkout at {before[:12]}, then `resume` (it deploys that commit again and checks it).")
        else:
            outcome = "rolled back"
            put(store.live, before + "\n")
            store.alarm(key, f"{what}. The server is back at {before[:12]} and passed its checks.")
            store.data["pending"] = None
    unrecord(store, cfg, p)
    store.data["release"] = ["failed", pr_of(after)]
    store.save()
    du.record(store.folder, f"timer-{after[:12]}-{int(time.time())}", 1, what, {"by": SENDER, "from": before, "target": after, "db": p["db"], "outcome": outcome, "to": at})
    print(f"{after[:12]}: {outcome}", flush=True)


def drop_older(store: Store, sha: str) -> None:
    """A newer allow or deploy takes back the allows of older commits: none stays armed for after a rollback."""
    for f in list(store.allow.iterdir()):
        if f.name != sha and known(f.name) and du.is_ancestor(f.name, sha):
            f.unlink()
    sync_folder(store.allow)


def not_ready(store: Store, cfg: dict, base: str, target: str) -> str:
    """The gates GitHub and the server's verdicts answer: "" when the runs and the reviews of the allowed commit pass, else why it waits."""
    short = target[:12]
    queue = queue_verdict(target)
    if queue in ("none", "failed"):
        store.alarm(f"queue:{target}", f"main's commit {short} did not come through the merge queue with its required check passed ({queue}): not deployed.")
        return f"{short}: merge queue {queue}"
    full = main_verdict(target) if queue == "passed" else "waiting"
    if full == "failed":
        store.alarm(f"red:{target}", f"main's own run failed on {short}: not deployed.")
    if full != "passed":
        return f"{short}: its runs are {full}"
    why = unreviewed(base, target)
    if why:
        store.alarm(f"review:{target}:{why[:60]}", f"{short} is not deployed: {why[:400]}. A merged PR needs a standing `verify: PASS`; release it by hand with release.sh.")
        return f"{short}: no verify PASS ({why})"
    why = unpassed(cfg, base, target)
    if why:
        store.alarm(f"verdict:{target}", f"{short} is not deployed: {why[:400]}. Where the server lists this repository in [review_verdicts] repos, each merged PR needs the server's PASS.")
        return f"{short}: no server PASS ({why})"
    return ""


def step(store: Store, cfg: dict) -> str:
    """One tick's work under the timer's lock; the line says why nothing was deployed, or "" after a deploy."""
    if store.stop.exists():
        return f"stopped: {read(store.stop).strip()}"
    try:
        look = server(cfg, "look", folder=store.data.get("folder", ""))
    except (OSError, ValueError) as e:
        store.alarm(f"look:{read(store.live).strip()}", f"the server's checkout cannot be looked at ({e}): nothing is deployed or rolled back until it can. The server needs a person.")
        return "the checkout cannot be looked at"
    store.data["told"] = [k for k in store.data["told"] if not k.startswith("look:")]      # a later failure is told again
    store.data["folder"] = look["folder"]
    store.data["held"] = look["held"]
    store.save()
    if look["held"]:
        return look["held"]
    mirror(cfg)
    reported = look["head"]
    if store.data["pending"]:
        if not known(reported):
            return f"the checkout is at {reported[:12]}, which main does not have: the pending deploy waits"
        interrupted(store, cfg, reported, look["moves"])
        return ""
    if known(reported) and du.is_ancestor(main_head(), reported):
        return f"nothing to deploy (at {reported[:12]})"
    if not (known(reported) and du.is_ancestor(reported, main_head())):
        store.alarm(f"diverged:{reported}", f"the server's checkout ({reported[:12]}) is not on main; nothing is deployed until it is.")
        return "the checkout is not on main"
    base = base_of(store, reported)
    if not store.live.exists():
        put(store.live, reported + "\n")
    # the newest allowed commit; with none, main's head is what an allow is asked for
    allowed = {f.name for f in store.allow.iterdir()}
    target = next((s for s in ahead(reported) if s in allowed and s not in store.data["failed"]), main_head())
    short = target[:12]
    if target in store.data["failed"]:
        return f"{short} failed before and is not tried again"
    good = look["last_good"]
    if good is not None and not (re.fullmatch(r"[0-9a-f]{7,64}", good) and du.git("cat-file", "-e", f"{good}^{{commit}}", check=False).returncode == 0):
        store.alarm(f"lastgood:{target}", f"the server's last-good record holds no commit of main, so a rollback by hand cannot be ruled out: {short} is not deployed.")
        return "last-good does not name a commit"
    if good and du.is_ancestor(target, good):
        store.alarm(f"byhand:{target}", f"{short} was live before and the server went back from it by hand: the timer does not deploy it again.")
        return f"{short} was rolled back by hand"
    if any(du.git("cat-file", "-e", f"{target}:{f}", check=False).returncode for f in (ME, du.ME, "tools/review_gate.py")):
        return f"{short} has no {ME}: it is older than the timer"
    db = db_changes(base, target, cfg["db_paths"])
    if target not in allowed:      # asked from the timer's own git: GitHub is read only for an allowed commit
        listed = guarded(base, target)
        what = f"listed paths: {listing(listed[:5]) or 'none'}; database change: {'yes (' + listing(db[:5]) + '), which a rollback does not undo' if db else 'no'}"
        store.alarm(f"ask:{target}", f"OWNER TO DECIDE: {target} is on main and waits for an allow ({what}). Read it: {COMMAND} facts {target} ; then: {COMMAND} allow {target}{READERS}")
        return f"{short} waits for an allow"
    stamp = (store.allow / target).stat().st_mtime_ns      # a new allow asks at once
    last = store.data.get("asked") or {}
    if last.get("commit") == target and last.get("allow") == stamp and time.time() < last["until"]:
        return f"{short}: not ready at the last look; GitHub is asked again in {int((last['until'] - time.time()) // 60) + 1} min"
    count = len(READS)
    try:
        why = not_ready(store, cfg, base, target)
    finally:
        store.data["asked"] = {"commit": target, "allow": stamp, "until": time.time() + max(RETRY, (len(READS) - count) * PER_READ)}
        store.save()
    if why:
        return why
    if store.stop.exists():
        return f"stopped: {read(store.stop).strip()}"
    pr = pr_of(target)
    why = say_state(store, cfg, "unclear", pr)      # before anything moves; the allow is kept when the server does not take it
    if why:
        store.alarm(f"record:{target}", f"{short} is not deployed: the release state record could not be written ({why}). Nothing moves until it can.")
        return f"{short}: the release state record could not be written ({why})"
    drop_older(store, target)
    (store.allow / target).unlink()      # spent before anything moves: one allow, one try
    sync_folder(store.allow)
    store.data["pending"] = {"from": reported, "to": target, "db": bool(db), "folder": look["folder"], "moves": look["moves"]}
    store.save()
    say_state(store, cfg, "running", pr)      # not taken: the record still says unclear
    r = server(cfg, "deploy", timeout=DEPLOY_TIMEOUT, folder=look["folder"], target=target, rollback="-" if db else reported, expect=reported, stop_file=str(store.stop))
    if "refused" in r:
        store.data["pending"] = None      # refused before anything moved
        store.alarm(f"refused:{target}:{int(time.time())}", f"{short} was not deployed and nothing moved: {r['refused'][:300]}. The allow is spent: {COMMAND} allow {target}{READERS}")
        return f"waiting: {r['refused']}"
    shown(r["said"])
    conclude(store, cfg, r["rc"], r["said"], r["head"])
    return ""


def tick() -> int:
    cfg = settings()
    if not cfg["enabled"]:
        print("off: enabled is not true in the settings")
        return 0
    if len(set(cfg["alarm_to"])) < 2 or not cfg["url"]:
        print("refused: two names in alarm_to and a public board_url are needed: without them a failed deploy would be neither seen nor told", file=sys.stderr)
        return 1
    why = refusal(cfg)
    if why:
        print(f"refused: {why}", file=sys.stderr)
        return 1
    folder = cfg["state"]
    with du.lock(folder / "lock", du.LOCK_WAIT):
        try:
            store = Store(folder)
        except (OSError, ValueError) as e:
            unreadable(folder, cfg, e)
            return 1
        if (folder / "unreadable").exists():      # the server was told `unclear` meanwhile: say the last result again
            store.data["sent"] = None
        (folder / "unreadable").unlink(missing_ok=True)
        send(store, cfg)
        try:
            why = step(store, cfg)
        except (du.Refused, rg.Refused) as e:      # a rate limit or an outage: nothing passes on it
            why = f"waiting: {e}"
            store.alarm(f"unread:{read(store.live).strip()}", f"GitHub cannot be read, so nothing is deployed until it can: {str(e)[:300]}")
        finally:
            report(store, cfg)
            send(store, cfg)
    if why:
        print(printable(why))
    return 0


def reader_args(words: list[str]) -> dict[int, str] | None:
    """`--reader <PR>=<session>` pairs, one per PR; None for anything else."""
    if len(words) % 2:
        return None
    found = {}
    for flag, value in zip(words[::2], words[1::2], strict=True):
        m = READER.fullmatch(value)
        if flag != "--reader" or not m or int(m[1]) in found:
            return None
        found[int(m[1])] = m[2]
    return found


def allow(sha: str, record: bool, readers: dict[int, str]) -> int:
    cfg = settings()
    why = refusal(cfg)
    if why:
        print(f"refused: {why}", file=sys.stderr)
        return 1
    store = Store(cfg["state"])
    reported = server(cfg, "look", quiet=True, folder=store.data.get("folder", ""))["head"]
    mirror(cfg)
    if not (known(reported) and du.is_ancestor(reported, main_head()) and sha in ahead(reported)):
        print(f"refused: {sha[:12]} is not a commit of main's own line ahead of the server's ({printable(reported)[:12]})", file=sys.stderr)
        return 1
    if sha in store.data["failed"]:
        print(f"refused: {sha[:12]} failed before and is not tried again", file=sys.stderr)
        return 1
    said, lacking, unread = facts(cfg, base_of(store, reported), sha, readers)
    lacking += [f"PR #{n} has no --reader {n}=<session>" for n in unread]
    print(said, flush=True)
    if record and lacking:
        print(f"refused: nothing is recorded: {'; '.join(lacking)}", file=sys.stderr)
        return 1
    if record:
        put(store.allow / sha, f"{int(time.time())} {printable(os.environ.get('SUDO_USER') or '')}\n" + "".join(f"reader {n}={s}\n" for n, s in sorted(readers.items())))
        drop_older(store, sha)
        print(f"recorded: one allow for {sha}")
    return 0


def status() -> int:
    cfg = settings()
    store = Store(cfg["state"])
    print(f"switch: {'STOPPED: ' + read(store.stop).strip() if store.stop.exists() else 'running'}")
    print(f"live: {printable(server(cfg, 'look', quiet=True, folder=store.data.get('folder', ''))['head'])}")
    print(f"allowed, not yet deployed: {' '.join(sorted(f.name for f in store.allow.glob('*'))) or 'none'}")
    print(f"failed, not tried again: {' '.join(x[:12] for x in store.data['failed']) or 'none'}")
    print(f"alarms not delivered: {len(store.data['alarms'])}")
    return 0


def stop_folder() -> Path:
    try:
        return settings()["state"]
    except (OSError, ValueError):      # the stop switch works with settings that do not read
        return Path(STATE_DIR)


def main(argv: list[str]) -> int:
    os.umask(0o022)
    try:
        if not argv:
            return tick()
        if argv[0] == "__server" and len(argv) == 2 and os.geteuid() != 0:
            print("RESULT " + json.dumps(server_side(argv[1], json.load(sys.stdin))), flush=True)
            return 0
        if argv[0] == "stop":
            put(stop_folder() / "stop", (" ".join(argv[1:]) or "stopped by hand") + "\n")      # not through Store: it must work when the record does not read
            print("stopped. A deploy under way finishes, with its check; no other starts. The way back: resume")
            return 0
        if argv == ["resume"]:
            (stop_folder() / "stop").unlink(missing_ok=True)
            print("running again from the next tick")
            return 0
        if argv == ["status"]:
            return status()
        if argv[0] == "check" and argv[1:] in ([], ["--modes"]):
            cfg = settings()
            why = refusal(cfg)
            if not why and not argv[1:] and len(set(cfg["alarm_to"])) < 2:
                why = "two names in alarm_to are needed: without them a failed deploy would not be told"
            print(f"refused: {why}" if why else "owners and modes are right")
            return 1 if why else 0
        if argv[0] in ("allow", "facts") and len(argv) >= 2 and re.fullmatch(SHA, argv[1]):
            readers = reader_args(argv[2:])
            if readers is not None and (argv[0] == "allow" or not readers):
                return allow(argv[1], argv[0] == "allow", readers)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, du.Refused, rg.Refused) as e:
        print(f"deploy timer: {e}", file=sys.stderr)
        return 1
    print("usage: deploy_timer.py [stop [why] | resume | status | check [--modes] | facts <full commit id> | allow <full commit id> [--reader <PR>=<session>]...]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
