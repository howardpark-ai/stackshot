"""review_verdicts.py: the second review's verdicts as a separate reviewer account records them on the server box, and what a release reads of them (docs/client-contract.md, "Review verdicts").

    python3 -m stackshot.core.review_verdicts check  <owner/name> --patch-id X [--pr N] [--head H]      exit 0: the switch is off, or the verdict is PASS; 1: anything else
    python3 -m stackshot.core.review_verdicts commit <owner/name> <commit> [--checkout DIR]             the same for a merged commit, by its patch id against its first parent

Both ask the server box: this one, or over ssh when [release] deploy_ssh names it. With the repository's switch off they exit 0 and look at no commit, diff or record.
A release is to call these; the change to release.sh and tools/review_gate.py that does so is separate.

[review_verdicts], in the board's own config file alone: `key` the client name of the reviewer's token (ends -verdict), `repos` the repositories where only these verdicts count (none by default),
`alert_to` the session told of a hit cap or an outage.

The record is one append-only file in the state folder, one JSON object a line: a verdict, or the owner's allow of a rerun. A verdict is judged by its patch id: among those written since the
last allow for that patch id a FAIL beats everything, then UNCLEAR, then PASS. `reasons` is kept in the file and is never read back out: no answer, log line or message holds it."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core.xlock import XLock

SUFFIX = _cfg.REVIEW_KEY_SUFFIX
RESULTS = ("PASS", "FAIL", "UNCLEAR")
FIELDS = frozenset({"repo", "pr", "head", "base", "patch_id", "result", "reasons", "run"})
REASONS_MAX, REASONS_LINES = 600, 5
HEAD_CAP = 4              # a PASS is turned away once one repo+pr+head has this many verdicts since the last allow
DAY_CAP = 100             # ...or once this many were written in any 24 hours, all repositories together
OUTAGE_S = 3600.0         # a verdict asked for where the switch is on, and still not there after this long
DAY_S = 86400.0
MISSING_MAX = 200
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
_SHA = re.compile(r"[0-9a-f]{40}")


class Unreadable(Exception):
    """The config or the record cannot be read: nothing may be taken as passed."""


def record_file() -> Path:
    return _cfg.state("review-verdicts.jsonl")


def marks_file() -> Path:
    return _cfg.state("review-verdicts-marks.json")


def _lock() -> XLock:
    return XLock("review-verdicts")


def _table() -> dict[str, Any]:
    t = _cfg.get("review_verdicts", default=None)
    if t is None:
        return {}
    if not isinstance(t, dict):
        raise Unreadable("[review_verdicts] is no table")
    return t


def key_name() -> str:
    """The reviewer's client name, "" while none is configured or the one written does not end as a reviewer key does."""
    v = _cfg.REVIEW_VERDICTS_KEY.of(_table())
    return v if isinstance(v, str) and v.endswith(SUFFIX) else ""


def repos() -> frozenset[str]:
    v = _cfg.REVIEW_VERDICTS_REPOS.of(_table())
    if not isinstance(v, list) or not all(isinstance(r, str) and _REPO.fullmatch(r) for r in v):
        raise Unreadable('[review_verdicts] repos is a list of "owner/name"')
    return frozenset(r.lower() for r in v)


def on(repo: str) -> bool:
    return repo.lower() in repos()


def _rows() -> list[dict[str, Any]]:
    try:
        raw = record_file().read_bytes()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Unreadable(f"the verdict record cannot be read ({e.__class__.__name__})") from None
    out = []
    for line in raw.split(b"\n"):
        try:
            row = json.loads(line)
        except ValueError:       # a write that was cut off: it was never answered as stored
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _append(row: dict[str, Any]) -> None:
    """One line, on disk before this returns. A cut-off line left by an earlier write is closed first, so it takes nothing of this one with it."""
    p = record_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        size = os.fstat(fd).st_size
        lead = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""
        data = lead + json.dumps(row, separators=(",", ":")).encode() + b"\n"
        while data:
            data = data[os.write(fd, data):]
        os.fsync(fd)
    finally:
        os.close(fd)


def _standing(rows: list[dict[str, Any]], repo: str, patch_id: str) -> list[dict[str, Any]]:
    """The verdicts for `patch_id` of `repo` that count: those written after the owner's last allow for it."""
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("repo") == repo and r.get("patch_id") == patch_id:
            if r.get("allow"):
                out = []
            else:
                out.append(r)
    return out


def _worst(results: list[str]) -> str:
    """FAIL, else UNCLEAR, else PASS, else "" for none. A result that is none of the three reads as UNCLEAR."""
    if not results:
        return ""
    if "FAIL" in results:
        return "FAIL"
    return "PASS" if all(r == "PASS" for r in results) else "UNCLEAR"


def check_fields(body: Any) -> str:
    """Why `body` is no verdict, "" when it is one. The words are this module's: nothing of the body is repeated."""
    if not isinstance(body, dict) or set(body) != FIELDS:
        return "the fields are exactly " + ", ".join(sorted(FIELDS))
    if not isinstance(body["repo"], str) or not _REPO.fullmatch(body["repo"]):
        return "repo = owner/name"
    if type(body["pr"]) is not int or not 0 < body["pr"] < 10 ** 9:
        return "pr = a pull request number"
    if not all(isinstance(body[k], str) and _SHA.fullmatch(body[k]) for k in ("head", "base", "patch_id")):
        return "head, base and patch_id = 40 lower-case hex digits"
    if body["result"] not in RESULTS:
        return "result = PASS, FAIL or UNCLEAR"
    if type(body["run"]) is not int or body["run"] not in (1, 2):
        return "run = 1 or 2"
    why = body["reasons"]
    if not isinstance(why, str) or len(why) > REASONS_MAX or why.count("\n") >= REASONS_LINES or any(c != "\n" and not c.isprintable() for c in why):
        return f"reasons = at most {REASONS_LINES} lines and {REASONS_MAX} characters of plain text"
    return ""


def add(body: dict[str, Any], now: float | None = None) -> tuple[int, dict[str, Any]]:
    """(status, JSON) of one verdict. The same verdict sent again is answered as stored and written once. The caps limit PASS rows: a FAIL or UNCLEAR is always stored, as a lost one would let a later PASS through."""
    if why := check_fields(body):
        return 400, {"error": why}
    now = time.time() if now is None else now
    row = {**body, "repo": body["repo"].lower(), "at": int(now)}
    same = FIELDS - {"reasons"}
    with _lock():
        rows = _rows()
        standing = _standing(rows, row["repo"], row["patch_id"])
        if any(all(r.get(k) == row[k] for k in same) for r in standing):
            return 200, {"ok": True, "already": True}
        of_head = [r for p in {r.get("patch_id") for r in rows if r.get("repo") == row["repo"] and r.get("pr") == row["pr"] and r.get("head") == row["head"]}
                   for r in _standing(rows, row["repo"], str(p)) if r.get("pr") == row["pr"] and r.get("head") == row["head"]]
        day = sum(not r.get("allow") and now - float(r.get("at") or 0) < DAY_S for r in rows)
        if row["result"] == "PASS" and (len(of_head) >= HEAD_CAP or day >= DAY_CAP):
            _mark_cap(now)
            return 429, {"error": f"a cap is hit: no PASS past {HEAD_CAP} verdicts for one head or {DAY_CAP} in 24 hours"}
        _append(row)
    return 200, {"ok": True}


def allow(repo: str, patch_id: str, who: str, now: float | None = None) -> str:
    """The owner's allow of a rerun: what was said of `patch_id` so far no longer counts. "" when written, else why not. The caller has proven that `who` is the owner."""
    if not (_REPO.fullmatch(repo) and _SHA.fullmatch(patch_id)):
        return "repo = owner/name and patch_id = 40 lower-case hex digits"
    repo = repo.lower()
    with _lock():
        if _worst([r.get("result") for r in _standing(_rows(), repo, patch_id)]) not in ("FAIL", "UNCLEAR"):
            return "no FAIL or UNCLEAR stands for this patch id"
        _append({"allow": True, "repo": repo, "patch_id": patch_id, "by": who, "at": int(time.time() if now is None else now)})
    return ""


def lookup(repo: str, *, pr: int | None = None, head: str = "", patch_id: str = "", required: bool = False, now: float | None = None) -> dict[str, Any]:
    """{"on", "verdict", "verdicts": [{"pr", "head", "base", "result", "run", "at"}]} for a patch id, a pull request's head, or both. The patch ids of the head are judged with it, so a FAIL of one of them
    stands under any head, and one that waits for its rerun keeps the verdict from being PASS. `required`: the caller needs a verdict to go on, so a missing one is noted for the outage message."""
    repo = repo.lower()
    rows = _rows()
    ids = {patch_id} if patch_id else set()
    if head:
        ids |= {str(r.get("patch_id")) for r in rows if r.get("repo") == repo and r.get("head") == head and (pr is None or r.get("pr") == pr)}
    per_id = {i: _standing(rows, repo, i) for i in ids}
    found = sorted((r for got in per_id.values() for r in got), key=lambda r: r.get("at") or 0)
    worst = [_worst([r.get("result") for r in got]) for got in per_id.values()]
    verdict = "FAIL" if "FAIL" in worst else "UNCLEAR" if "UNCLEAR" in worst else "PASS" if worst and all(w == "PASS" for w in worst) else ""
    is_on = on(repo)
    if required and is_on and not verdict:
        _mark_missing(repo, pr, head, patch_id, time.time() if now is None else now)
    return {"on": is_on, "verdict": verdict, "verdicts": [{k: r.get(k) for k in ("pr", "head", "base", "result", "run", "at")} for r in found]}


# ---------------------------------------------------------------- what the server tells [review_verdicts] alert_to

def _marks() -> dict[str, Any]:
    try:
        m = json.loads(marks_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    m = m if isinstance(m, dict) else {}
    return {"missing": dict(m.get("missing") or {}), "cap": float(m.get("cap") or 0), "told": dict(m.get("told") or {})}


def _keep(marks: dict[str, Any]) -> None:
    p = marks_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(marks), encoding="utf-8")
    os.replace(tmp, p)


def _mark_cap(now: float) -> None:
    with _lock():
        marks = _marks()
        marks["cap"] = now
        _keep(marks)


def _mark_missing(repo: str, pr: int | None, head: str, patch_id: str, now: float) -> None:
    """Only a configured repository is noted (`on`), so what a message names is never the caller's own words."""
    with _lock():
        marks = _marks()
        ref = f"{repo} {patch_id or head}"
        if ref not in marks["missing"]:
            while len(marks["missing"]) >= MISSING_MAX:
                del marks["missing"][min(marks["missing"], key=lambda k: marks["missing"][k]["at"])]
            marks["missing"][ref] = {"repo": repo, "pr": pr, "head": head, "patch_id": patch_id, "at": now}
            _keep(marks)


def due(now: float) -> dict[str, str]:
    """{kind: message} of what is to be told: "cap" and "outage", each at most once in 24 hours. It drops the notes a verdict has since answered."""
    out: dict[str, str] = {}
    with _lock():
        marks = _marks()
        late = []
        for ref, m in list(marks["missing"].items()):
            if now - m["at"] >= DAY_S or lookup(m["repo"], pr=m["pr"], head=m["head"], patch_id=m["patch_id"])["verdict"]:
                del marks["missing"][ref]
            elif now - m["at"] >= OUTAGE_S:
                late.append(m)
        if late and now - float(marks["told"].get("outage") or 0) >= DAY_S:
            first = late[0]
            out["outage"] = (f"[stackshot] Review verdicts are not arriving: {len(late)} asked for over {int(OUTAGE_S // 60)} minutes ago and still missing, among them one of "
                             f"{first['repo']}" + (f" PR #{first['pr']}" if first["pr"] else "") + ". Nothing is released there without them. Check the reviewer account.")
        if marks["cap"] and now - marks["cap"] < DAY_S and now - float(marks["told"].get("cap") or 0) >= DAY_S:
            out["cap"] = f"[stackshot] The review verdict cap was hit ({HEAD_CAP} for one head, {DAY_CAP} in 24 hours): a PASS was turned away. Check the reviewer account."
        _keep(marks)
    return out


def told(kind: str, now: float) -> None:
    with _lock():
        marks = _marks()
        marks["told"][kind] = now
        _keep(marks)


# ---------------------------------------------------------------- the readers that are no HTTP caller: the commands a release calls

def patch_id_of(checkout: str, old: str, new: str) -> str:
    """The patch id of `old`..`new` as tools/review_gate.py computes one: no setting of the user or the machine, so it is the same wherever it is computed. "" for an empty diff."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1")
    git = ["git", "-C", checkout, "-c", "core.attributesFile=" + os.devnull]
    try:
        diff = subprocess.run([*git, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", old, new, "--"], capture_output=True, timeout=180, env=env, check=True).stdout
        out = subprocess.run([*git, "patch-id", "--verbatim"], input=diff, capture_output=True, timeout=180, env=env, check=True).stdout
    except (OSError, subprocess.SubprocessError) as e:
        raise Unreadable(f"git could not compute the patch id ({e.__class__.__name__})") from None
    ids = [line.split()[0] for line in out.decode().split("\n") if line.strip()]
    return ids[0] if len(ids) == 1 else ""


def _server_host() -> str:
    """The ssh host of the server box, "" when it is this one."""
    host = _cfg.release_deploy_ssh()
    if host and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._@:-]*", host):
        raise Unreadable("[release] deploy_ssh is not an ssh host name")
    return host


def _remote(host: str, args: str) -> Any:
    """The JSON this module's `args` print on the server box. `args` hold checked values alone."""
    run = f"cd ~/stackshot && exec timeout -k 2 40 python3 -m stackshot.core.review_verdicts {args}"
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, run], capture_output=True, timeout=60, check=True)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise Unreadable(f"the server's verdicts could not be read over ssh ({e.__class__.__name__})") from None


def switched_on(repo: str) -> bool:
    """Whether only the server's verdicts count for `repo`: read here when this box is the server, else asked of it, since the table is the server's."""
    if not _REPO.fullmatch(repo):
        raise Unreadable("repo = owner/name")
    host = _server_host()
    if not host:
        return on(repo)
    out = _remote(host, f"switch {repo}")
    if not isinstance(out, dict) or type(out.get("on")) is not bool:
        raise Unreadable("the server did not say whether the switch is on")
    return out["on"]


def ask(repo: str, *, patch_id: str, pr: int | None = None, head: str = "") -> dict[str, Any]:
    """`lookup` for a release, asked of the server box: this one, or over ssh when [release] deploy_ssh names it. Unreadable when it cannot be had."""
    if not (_REPO.fullmatch(repo) and _SHA.fullmatch(patch_id) and (not head or _SHA.fullmatch(head))):
        raise Unreadable("repo = owner/name, patch id and head = 40 hex digits")
    host = _server_host()
    if not host:
        return lookup(repo, pr=pr, head=head, patch_id=patch_id, required=True)
    out = _remote(host, f"read {repo} --patch-id {patch_id}" + (f" --pr {int(pr)}" if pr else "") + (f" --head {head}" if head else ""))
    if not isinstance(out, dict) or type(out.get("on")) is not bool or out.get("verdict") not in ("", *RESULTS):
        raise Unreadable("the server's answer is no verdict")
    return out


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="review_verdicts", description="the second review's verdicts, for a release")
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in ("check", "read", "commit", "switch"):
        s = sub.add_parser(verb)
        s.add_argument("repo")
        if verb == "commit":
            s.add_argument("commit")
            s.add_argument("--checkout", default=".")
        elif verb != "switch":
            s.add_argument("--patch-id", required=True)
            s.add_argument("--pr", type=int)
            s.add_argument("--head", default="")
    a = ap.parse_args(argv)
    try:
        if a.verb == "switch":    # what `switched_on` runs on the server box
            if not _REPO.fullmatch(a.repo):
                raise Unreadable("repo = owner/name")
            print(json.dumps({"on": on(a.repo)}))
            return 0
        if a.verb != "read" and not switched_on(a.repo):
            print(json.dumps({"on": False, "verdict": "", "verdicts": []}))
            return 0
        if a.verb == "read":      # what `ask` runs on the server box: the answer is the output, whatever it says
            if not (_REPO.fullmatch(a.repo) and _SHA.fullmatch(a.patch_id)):
                raise Unreadable("repo = owner/name, patch id = 40 hex digits")
            print(json.dumps(lookup(a.repo, pr=a.pr, head=a.head, patch_id=a.patch_id, required=True)))
            return 0
        if a.verb == "commit":
            if not _SHA.fullmatch(a.commit):
                raise Unreadable("commit = 40 hex digits")
            got = ask(a.repo, patch_id=patch_id_of(a.checkout, a.commit + "^1", a.commit))
        else:
            got = ask(a.repo, patch_id=a.patch_id, pr=a.pr, head=a.head)
    except Unreadable as e:
        print(f"review verdicts: {e}", file=sys.stderr)
        return 1
    print(json.dumps(got))
    return 0 if not got["on"] or got["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
