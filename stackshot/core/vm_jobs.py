"""vm_jobs.py: the board's model calls, run by one VM instead of here. `[vm_jobs] model = true` makes router.run_call queue its call as a file under the state folder; the VM named by
`[vm_jobs] machine` takes it over `POST /client/jobs`, runs it and answers over `POST /client/job-result` (web/routes/client_api.py; client/vm_jobs.py is the VM's side). The setting off, nothing here runs. `[vm_jobs] sala = true` does the same for the fleet tool's calls (verbs delivered, spawn-lead, sessions).

One job is one file, `<id>.json`, and each step is a rename, so a job is handed out once and answered once whichever process asks:
    queue/  asked for, not yet taken         out/  taken by the VM          done/  answered, not yet read by the caller
The caller removes its job when it is answered or its time is up. A job whose time ran out while still in queue/ marks `unfetched`; a hand-out marks `fetched`; the runner's tick
(service/vm_jobs.py) alerts while the first is the newer one.

No log line, note or error holds a job's system prompt, text or result."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg

VERB = "model"
SYSTEM_MAX = 131000          # bytes: the system prompt is one argv string on the VM
TEXT_MAX = 200 * 1024        # bytes
TIMEOUT_MAX = 120.0          # seconds a caller waits at most
WAIT_MAX = 55                # seconds a long poll is held at most
RESULT_BODY_MAX = 2 * 1024 * 1024
MODEL = re.compile(r"[a-z0-9.-]{1,64}")
_ID = re.compile(r"[0-9a-f]{32}")
SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")      # a session's conversation id, as the VM's rows carry it
ERRORS = {"timeout": "timeout", "failed": "error", "bad_args": "error", "unavailable": "spawn"}     # the VM's word -> run_call's status
_STALE = 600.0               # an answer nobody read is removed after this many seconds
_HALF = (".tmp", ".claim", ".staged")      # a file of a step that did not end: dead once older than any job
_TAKING = 5.0                # seconds a caller out of time waits for an answer that is being accepted
REASON_MAX = 160
_QUOTE = 16                  # this many characters in a row from the job in a reason, and the reason is withheld


def safe_reason(said: Any, *secret: str) -> str:
    """The VM's word on why a call failed, as one short line; withheld when it quotes the job (`secret`: its system prompt and text)."""
    line = " ".join("".join(c if c.isprintable() else " " for c in str(said or "")[:4000]).split())[:REASON_MAX]
    for s in (" ".join(x.split()) for x in secret):
        if s and line and (s in line or any(line[i:i + _QUOTE] in s for i in range(len(line) - _QUOTE + 1))):
            return "(reason withheld: it quotes the job)"
    return line


def enabled() -> bool:
    return _cfg.VM_JOBS_MODEL.value()


def sala_enabled() -> bool:
    """[vm_jobs] sala: the fleet tool's calls (delivered, spawn-lead, sessions) are jobs too, and no transcript is read for a `said`."""
    return _cfg.VM_JOBS_SALA.value()


def admits(machine: str, peer: str) -> bool:
    """Whether the client token's machine `machine`, calling from the address `peer`, is this board's job VM."""
    if not machine or machine != _cfg.VM_JOBS_MACHINE.value():
        return False
    caller = _address(peer)
    if caller is None or caller.is_loopback or caller.is_unspecified:
        return False
    return caller in [_address(a) for a in _cfg.VM_JOBS_ADDRESSES.value()]


def _address(said: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The one IP address `said` is, an IPv4-mapped IPv6 address as the IPv4 address it carries; None for anything else."""
    try:
        ip = ipaddress.ip_address(said)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _dir(name: str) -> Path:
    d = _cfg.state("vm_jobs", name)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _mark(name: str) -> None:
    p = _dir("") / name
    p.touch(mode=0o600)
    os.utime(p)


def _put(path: Path, doc: dict[str, Any]) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        os.replace(tmp, path)
    finally:
        _gone(tmp)


def _read(path: Path) -> dict[str, Any] | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _gone(path: Path) -> bool:
    """Remove `path`; False when someone else already had."""
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def take() -> list[dict[str, Any]]:
    """The oldest waiting job, as a list of at most one, moved to out/ so that no other call gets it. A job past its time is removed and marks `unfetched`."""
    queue, out = _dir("queue"), _dir("out")
    waiting = []
    for p in queue.glob("*.json"):
        if job := _read(p):
            waiting.append((float(job.get("expires") or 0), p, job))
    for expires, p, job in sorted(waiting, key=lambda w: w[0]):
        if expires <= time.time():
            if _gone(p):
                _mark("unfetched")
            continue
        try:
            os.rename(p, out / p.name)
        except FileNotFoundError:      # another call took it, or its caller gave up
            continue
        _mark("fetched")
        return [{**job, "ttl": round(max(0.0, expires - time.time()), 3)}]      # the VM goes by the seconds left: its clock may be wrong
    return []


def finish(job_id: Any, ok: bool, payload: Any, reason: str = "") -> bool:
    """Record the VM's answer for a job it took. False for an id that is unknown, already answered, past its time or given up by its caller. The one step that accepts it is the rename of out/:
    the caller, out of time, removes the same file, so an answer is accepted exactly when it will be read."""
    if not (isinstance(job_id, str) and _ID.fullmatch(job_id)):
        return False
    taken = _dir("out") / f"{job_id}.json"
    job = _read(taken)
    if not job or float(job.get("expires") or 0) <= time.time():
        return False
    done = _dir("done") / f"{job_id}.json"
    staged, claim = done.with_suffix(".staged"), taken.with_suffix(".claim")
    try:
        _put(staged, {"ok": ok, "result" if ok else "error": payload, **({} if ok else {"reason": safe_reason(reason)})})
        try:
            os.rename(taken, claim)
        except FileNotFoundError:
            return False
        os.replace(staged, done)
        return True
    finally:
        _gone(staged)
        _gone(claim)


def sweep() -> None:
    """Remove what a caller or a step that died left behind: expired jobs (one still in queue/ marks `unfetched`), answers nobody read and half-written files."""
    now = time.time()
    for name in ("queue", "out"):
        for p in _dir(name).glob("*.json"):
            job = _read(p)
            if job and float(job.get("expires") or 0) <= now and _gone(p) and name == "queue":
                _mark("unfetched")
    for name in ("queue", "out", "done"):
        for p in _dir(name).iterdir():
            try:
                age = now - p.stat().st_mtime
            except FileNotFoundError:
                continue
            if age > (TIMEOUT_MAX if p.suffix in _HALF else _STALE):
                _gone(p)


def unfetched() -> bool:
    """Whether a job ran out of time unfetched and none has been taken since."""
    d = _cfg.state("vm_jobs")
    try:
        missed = (d / "unfetched").stat().st_mtime_ns
    except OSError:
        return False
    try:
        return missed > (d / "fetched").stat().st_mtime_ns
    except OSError:
        return True


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _ask(verb: str, args: dict[str, Any], limit: float) -> tuple[str, str, dict[str, Any], str]:
    """Queue one job and wait for it -> (status, note, the result of a good answer, the job's id)."""
    if _on_event_loop():      # waiting here would hold every reply, the VM's own poll among them
        return "spawn", "vm job: not asked from the server's event loop", {}, ""
    job_id = uuid.uuid4().hex
    name = f"{job_id}.json"
    expires = time.time() + limit
    try:
        queued, done, out = _dir("queue") / name, _dir("done") / name, _dir("out") / name
        _put(queued, {"id": job_id, "verb": verb, "args": args, "expires": expires})
        pause = 0.05
        while not (answer := _read(done)) and time.time() < expires:
            time.sleep(min(pause, max(0.0, expires - time.time())))
            pause = min(pause * 2, 0.5)
        if not answer:
            if _gone(queued):
                _mark("unfetched")
                return "spawn", "vm job: not fetched", {}, job_id
            if not _gone(out):      # an answer is being accepted this moment: it is read
                end, claim = time.monotonic() + _TAKING, out.with_suffix(".claim")
                while not done.exists() and claim.exists() and time.monotonic() < end:
                    time.sleep(0.02)
            answer = _read(done)
        _gone(done)
        _gone(queued)
    except OSError as e:
        return "spawn", f"vm job: {type(e).__name__}", {}, job_id
    if not answer:
        return "timeout", "vm job: no answer", {}, job_id
    if answer.get("ok"):
        result = answer.get("result")
        return "ok", "", result if isinstance(result, dict) else {}, job_id
    code = str(answer.get("error"))
    reason = safe_reason(answer.get("reason"), *(str(v) for k, v in args.items() if k in ("system", "text")))
    return ERRORS.get(code, "error"), f"vm job: {code if code in ERRORS else 'failed'}{f': {reason}' if reason else ''}", {}, job_id


def _log(job_id: str, verb: str, duration: float, status: str, note: str, sent: int, got: int) -> None:
    print(f"vm-jobs: id={job_id or '-'} verb={verb} vm={_cfg.VM_JOBS_MACHINE.value() or '-'} duration={duration}s outcome={status}{f' ({note})' if note else ''} bytes_in={sent} bytes_out={got}",
          file=sys.stderr, flush=True)


def ask(verb: str, args: dict[str, str], limit: float) -> tuple[str, dict[str, Any], str]:
    """One job of the fleet tool's verbs -> (status, result, note), `status` as router.run_call's; anything but "ok" is no answer."""
    t0 = time.monotonic()
    status, note, result, job_id = _ask(verb, args, min(limit, TIMEOUT_MAX))
    _log(job_id, verb, round(time.monotonic() - t0, 2), status, note, len(json.dumps(args)), len(json.dumps(result)))
    return status, result, note


def call(out: dict[str, Any], message: str, system: str, model: str, timeout: float) -> dict[str, Any]:
    """router.run_call's result dict `out`, filled from the VM's answer, and the job's one log line."""
    t0 = time.monotonic()
    if not MODEL.fullmatch(model) or "\0" in system or len(system.encode("utf-8", "replace")) > SYSTEM_MAX or len(message.encode("utf-8", "replace")) > TEXT_MAX:
        status, note, result, job_id = "error", "vm job: bad_args", {}, ""
    else:
        status, note, result, job_id = _ask(VERB, {"system": system, "text": message, "model": model}, min(timeout, TIMEOUT_MAX))
    text = str(result.get("text") or "")
    usage = result.get("usage")
    out.update(status=status, note=note, text=text, duration_s=round(time.monotonic() - t0, 2),
               usage={k: v for k, v in usage.items() if isinstance(v, (int, float)) and not isinstance(v, bool)} if isinstance(usage, dict) else {})
    _log(job_id, VERB, out["duration_s"], status, note, len(system.encode("utf-8", "replace")) + len(message.encode("utf-8", "replace")), len(text.encode("utf-8", "replace")))
    return out


# ------------------------------------------------------------------------------ the fleet's session list, from the VM
SESSIONS_FRESH = 10.0        # seconds a copy is served without asking again
SESSIONS_KEPT = 120.0        # ... and, asked again beside, at most this old: older is unknown
SESSIONS_WAIT = 20.0         # seconds one read waits
_ASKING = threading.Lock()
_FAILED = [-1e9]             # monotonic time of the last read that gave nothing: no caller waits for one again at once


def sessions(may_wait: bool, limit: float = SESSIONS_WAIT) -> list[dict[str, Any]] | None:
    """The VM's live sessions as rows of `sala sessions --json` ({name, aliases, role, state: "live"}), or None when unknown: never an empty list for no answer. The last copy stands for
    SESSIONS_KEPT seconds. `may_wait` False (the caller holds the item lock): only the copy, and a read beside."""
    path = _dir("") / "sessions.json"
    kept = _read(path) or {}
    age = time.time() - float(kept.get("at") or 0)
    rows = kept.get("rows") if age < SESSIONS_KEPT else None
    if rows is not None and age < SESSIONS_FRESH:
        return rows
    if rows is None and may_wait and not _on_event_loop() and time.monotonic() - _FAILED[0] >= SESSIONS_FRESH:
        with _ASKING:
            again = _read(path) or {}      # another thread may have read it while this one waited
            return again["rows"] if time.time() - float(again.get("at") or 0) < SESSIONS_FRESH else _read_sessions(path, limit)
    if _ASKING.acquire(blocking=False):
        def beside() -> None:
            try:
                _read_sessions(path, limit)
            finally:
                _ASKING.release()
        threading.Thread(target=beside, name="vm-sessions", daemon=True).start()
    return rows


def _read_sessions(path: Path, limit: float) -> list[dict[str, Any]] | None:
    status, result, _note = ask("sessions", {}, limit)
    found = result.get("sessions")
    if status != "ok" or not isinstance(found, list):
        _FAILED[0] = time.monotonic()
        return None
    rows = [{"name": r["name"], "aliases": [a for a in r.get("aliases") or [] if isinstance(a, str)], "role": r.get("role"), "state": "live", **({"id": r["id"]} if isinstance(r.get("id"), str) and SESSION_ID.fullmatch(r["id"]) else {})}
            for r in found if isinstance(r, dict) and r.get("live") is True and isinstance(r.get("name"), str)]
    _put(path, {"at": time.time(), "rows": rows})
    return rows
