#!/usr/bin/env python3
"""vm_jobs.py: the VM's side of the board's jobs (stackshot/core/vm_jobs.py). It long-polls `POST /client/jobs` with this machine's token, beside the puller and apart from it, runs each job and answers
`POST /client/job-result`. Every program is started from an argv list, with no shell; a job's args are checked here, and any other verb is refused.

    model       {system, text, model}: `claude -p` in an empty temporary directory, the model with no tool and so no file and no network -> {text, usage}; at most 120 s. Text is data: nothing of it is run.
    delivered   {session, id}: `sala chat delivered --session S --json ID` -> {state}; 20 s, and it stops 2 s before the job's time ends so the answer is still read.
    spawn-lead  {item, project, lead}: `sala op spawn --auto ... --from stackshot-auto` -> {code, name}; 30 s. A job id is run once, a restart included.
                sala takes this call over ssh from the server's address alone, so from inside the VM it answers code 10 until sala takes a local one.
    sessions    {}: `sala sessions --json` -> {sessions: [{name, aliases, live, role, id}]}; 20 s.

A job's time is its `ttl`, the seconds left when it was handed out, counted on this machine's monotonic clock; one with none left is neither run nor answered. A failed model call carries a short `reason`,
withheld when it quotes the job. The poll carries `salamander_commit`, the commit of the checkout $STACKSHOT_SALA (default `sala`) runs from.

    python3 client/vm_jobs.py            poll for ever
    python3 client/vm_jobs.py --once     one poll without waiting, its job run and answered, then exit (1 when the server was not reached)

Its log lines hold a job's id, verb, duration, outcome and size, never its args or result."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.core import vm_jobs as _vmjobs  # noqa: E402  (the limits of a job)
from stackshot.fleet import client as _client  # noqa: E402  (the address, the token, the POST)

SLOTS = 2                            # model calls run at once
SALA_SLOTS = 4                       # the other verbs, apart: a slow one never takes a model call's place
INFLIGHT = 16                        # jobs held (running or waiting for a place) before the polling stops
CAPS = {"model": _vmjobs.TIMEOUT_MAX, "delivered": 20.0, "spawn-lead": 30.0, "sessions": 20.0}
ANSWER_MARGIN = 2.0                   # seconds `delivered` stops before its job's time ends, so that a `timeout` answer is still read
RAN_KEEP = 86400.0                   # seconds a spawn's job id is remembered
NAME_RE = r"[A-Za-z0-9_.][A-Za-z0-9_.-]{0,79}"      # no leading "-": it would read as an option
STATES = ("unknown", "waiting", "answered", "held", "drawn")
QUEUED_RE = re.compile(r"^queued op \S+: salamander spawn (\S+)", re.M)      # sala's line for a queued spawn
_PLACES = {True: threading.Semaphore(SLOTS), False: threading.Semaphore(SALA_SLOTS)}
POLL_S = 50
RETRY_S = 10.0
_UNSET = ("ANTHROPIC_", "CLAUDE_CODE_USE_", "STACKSHOT_CLIENT_PASS")      # the call runs on this machine's signed-in CLI, never on a key or another provider


def claude() -> str:
    return shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")


def run_model(args: object, limit: float) -> tuple[str, dict]:
    """(an error word, {reason} or {}) or ("", {text, usage}) for one `model` job given `limit` seconds."""
    if not isinstance(args, dict):
        return "bad_args", {}
    system, text, model = args.get("system"), args.get("text"), args.get("model")
    if not (isinstance(system, str) and isinstance(text, str) and isinstance(model, str) and _vmjobs.MODEL.fullmatch(model) and "\0" not in system
            and len(system.encode("utf-8", "replace")) <= _vmjobs.SYSTEM_MAX and len(text.encode("utf-8", "replace")) <= _vmjobs.TEXT_MAX):
        return "bad_args", {}
    argv = [claude(), "-p", "--model", model, "--tools", "", "--output-format", "json", "--no-session-persistence", "--disable-slash-commands",
            "--strict-mcp-config", "--safe-mode", "--setting-sources", "project", "--system-prompt", system]
    env = {k: v for k, v in os.environ.items() if not k.startswith(_UNSET) and k != "CLAUDE_CODE_ENTRYPOINT"}
    env["CLAUDE_CODE_DISABLE_ATTACHMENTS"] = "1"      # an @path in the text attaches no file
    try:
        with tempfile.TemporaryDirectory(prefix=_cfg.ROUTER_CWD_PREFIX) as cwd:      # the prefix the puller knows a model call by
            p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, start_new_session=True)
            try:
                stdout, stderr = p.communicate(text.encode("utf-8", "replace"), timeout=limit)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)      # its own group, started just above
                p.communicate()
                return "timeout", {}
    except OSError as e:
        return "unavailable", {"reason": f"{type(e).__name__}: {e.strerror}"}
    try:
        d = json.loads(stdout)
    except ValueError:
        d = None
    if p.returncode != 0 or not isinstance(d, dict) or d.get("is_error"):      # the CLI's own error words, as run_call's note has them; never its answer
        said = (d.get("result") if isinstance(d, dict) and d.get("is_error") else "") or stderr.decode("utf-8", "replace")
        return "failed", {"reason": _vmjobs.safe_reason(f"exit {p.returncode}: {said}" if str(said).strip() else f"exit {p.returncode}", system, text)}
    usage = d.get("usage")
    return "", {"text": str(d.get("result") or ""), "usage": {k: v for k, v in usage.items() if isinstance(v, (int, float))} if isinstance(usage, dict) else {}}


def sala_exe() -> str:
    return os.environ.get("STACKSHOT_SALA") or shutil.which("sala") or os.path.expanduser("~/.local/bin/sala")


def salamander_commit() -> str:
    """The 40 hex of the checkout `sala` runs from (<checkout>/bin/salamander); "" when it cannot be told."""
    root = Path(os.path.realpath(sala_exe())).parent.parent
    if not (root / ".git").exists():      # never the commit of a repository around it
        return ""
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    head = r.stdout.strip()
    return head if r.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", head) else ""


def _run(argv: list[str], limit: float) -> tuple[int | None, str]:
    """(exit code, stdout) of one sala call in a process group of its own; the code is None when it was killed at `limit`. Its output goes to a file, so a child that keeps it open cannot hold the read."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_CLIENT_PASS")}
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        try:
            p.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)      # its own group, started just above
            p.wait()
            return None, ""
        out.seek(0)
        return p.returncode, out.read(1 << 20).decode("utf-8", "replace")


def _matches(args: object, **shape: str) -> bool:
    return isinstance(args, dict) and set(args) == set(shape) and all(isinstance(args[k], str) and re.fullmatch(v, args[k]) for k, v in shape.items())


def _first_time(job: str) -> bool:
    """Note the job id on disk before its command runs; False when it is there already."""
    d = Path(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")) / "stackshot" / "vm-jobs-ran"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in d.iterdir():
        try:
            if old.stat().st_mtime < time.time() - RAN_KEEP:
                old.unlink()
        except OSError:
            pass
    try:
        os.close(os.open(d / job, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        return False
    return True


def run_delivered(args: object, limit: float) -> tuple[str, dict]:
    if not _matches(args, session=NAME_RE, id=r"m-[0-9a-f]{8}"):
        return "bad_args", {}
    code, out = _run([sala_exe(), "chat", "delivered", "--session", args["session"], "--json", args["id"]], limit)
    if code is None:
        return "timeout", {}
    try:
        state = json.loads(out)[args["id"]]["state"]
    except (ValueError, KeyError, TypeError):
        state = None
    return ("", {"state": state}) if code == 0 and state in STATES else ("failed", {})


def run_spawn_lead(job: str, args: object, limit: float) -> tuple[str, dict]:
    if not _matches(args, item=r"[A-Za-z0-9][A-Za-z0-9-]{0,63}#[0-9]{1,9}", project=r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}", lead=NAME_RE) or not re.fullmatch(r"[0-9a-f]{32}", job):
        return "bad_args", {}
    argv = [sala_exe(), "op", "spawn", "--auto", "--item", args["item"], "--project", args["project"], "--lead", args["lead"], "--from", "stackshot-auto"]
    if not _first_time(job):
        return "failed", {}
    code, out = _run(argv, limit)
    if code is None:
        return "timeout", {}
    name = ""
    for line in out.splitlines():      # sala's JSON line, else its line for a queued spawn (as service/autospawn.py reads them)
        try:
            v = json.loads(line)
        except ValueError:
            continue
        if isinstance(v, dict):
            name = str(v.get("name") or "")
            break
    if code == 0 and not name and (queued := QUEUED_RE.search(out)):
        name = queued.group(1)
    return "", {"code": code, "name": name if re.fullmatch(NAME_RE, name) else ""}


def run_sessions(args: object, limit: float) -> tuple[str, dict]:
    if args != {}:
        return "bad_args", {}
    code, out = _run([sala_exe(), "sessions", "--json"], limit)
    if code is None:
        return "timeout", {}
    try:
        rows = json.loads(out)["sessions"]
        found = [{"name": str(r["name"]), "aliases": [a for a in r.get("aliases") or [] if isinstance(a, str)], "live": r.get("state") == "live",
                  "role": r.get("role") if isinstance(r.get("role"), str) else None,
                  **({"id": r["id"]} if isinstance(r.get("id"), str) and _vmjobs.SESSION_ID.fullmatch(r["id"]) else {})} for r in rows if isinstance(r, dict) and r.get("name")]
    except (ValueError, KeyError, TypeError):
        return "failed", {}
    return ("", {"sessions": found}) if code == 0 else ("failed", {})


def _do(job: str, verb: str, args: object, limit: float) -> tuple[str, dict]:
    try:
        if verb == "model":
            return run_model(args, limit)
        if verb == "delivered":
            return run_delivered(args, limit)
        if verb == "spawn-lead":
            return run_spawn_lead(job, args, limit)
        return run_sessions(args, limit)
    except OSError:      # the program cannot be started
        return "unavailable", {}


def _answer(job_id: str, error: str, result: dict) -> int:
    status, _ = _client.post("job-result", {"id": job_id, "ok": not error, **({"error": error, **result} if error else {"result": result})}, timeout=30)
    return status


def run_job(job: dict, got: float | None = None) -> None:
    """Run one job, handed out at monotonic time `got`, when its verb has a free place, and answer it. A job out of time is neither run nor answered."""
    got = time.monotonic() if got is None else got
    job_id, verb = str(job.get("id") or ""), str(job.get("verb") or "")
    shown = f"id={job_id[:32]} verb={verb[:16]} vm={socket.gethostname()}"
    if verb not in CAPS:
        print(f"vm-jobs: {shown} unknown verb refused answered={_answer(job_id, 'unavailable', {})}", file=sys.stderr, flush=True)
        return
    with _PLACES[verb == "model"]:
        t0 = time.monotonic()
        ttl = job.get("ttl")
        left = float(ttl) - (t0 - got) if isinstance(ttl, (int, float)) else float(job.get("expires") or 0) - time.time()
        if left < 0.5:
            print(f"vm-jobs: {shown} outcome=expired", file=sys.stderr, flush=True)
            return
        try:
            limit = max(left - ANSWER_MARGIN, left / 2) if verb == "delivered" else left
            error, result = _do(job_id, verb, job.get("args"), min(CAPS[verb], limit))
        except Exception as e:  # noqa: BLE001  — its text could quote the job
            error, result = "failed", {"reason": type(e).__name__}
    print(f"vm-jobs: {shown} duration={time.monotonic() - t0:.2f}s outcome={error or 'ok'} bytes_out={len(json.dumps(result))} answered={_answer(job_id, error, result)}",
          file=sys.stderr, flush=True)


def poll(wait: int) -> list[dict] | None:
    """The jobs handed to this machine, [] for none, None when the server gave no answer to work from."""
    commit = salamander_commit()
    status, d = _client.post("jobs", {"wait": wait, **({"salamander_commit": commit} if commit else {})}, timeout=wait + 15)
    if status != 200 or not isinstance(d, dict):
        print(f"vm-jobs: poll answered {status}", file=sys.stderr, flush=True)
        return None
    return [j for j in d.get("jobs") or [] if isinstance(j, dict)]


def main(argv: list[str]) -> int:
    for k in [k for k in os.environ if k.startswith("STACKSHOT_CLIENT_PASS")]:      # the route takes this machine's token alone
        del os.environ[k]
    if argv == ["--once"]:
        jobs = poll(0)
        for job in jobs or []:
            run_job(job)
        return 1 if jobs is None else 0
    if argv:
        print("usage: vm_jobs.py [--once]", file=sys.stderr)
        return 2
    slots = threading.Semaphore(INFLIGHT)

    def work(job: dict, got: float) -> None:
        try:
            run_job(job, got)
        finally:
            slots.release()

    while True:
        slots.acquire()
        jobs = poll(POLL_S)
        if not jobs:
            slots.release()
            if jobs is None:
                time.sleep(RETRY_S)
            continue
        threading.Thread(target=work, args=(jobs[0], time.monotonic()), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
