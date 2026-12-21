"""hosted.py — the GitHub-hosted runners' section of the CI runners page: per listed repo, the hosted jobs running now (pull request, job name with its shard, minutes running), the
hosted jobs queued (and for how long), the account's concurrent-job limit as "N of limit", and the minutes used this month.

Where the facts come from (read only, GET only; the page's own reader runners._get, so the hourly ledger, the ETag cache and the token are the page's):
  jobs     GET <repo>/actions/runs?status=in_progress and ?status=queued (at most RUNS_MAX runs each), then each run's jobs at the path the runner page's own job lookups use
           (runs/<id>/jobs?filter=latest&per_page=100), so a run both reads is answered from the ETag cache and a 304 is not counted. A run whose updated_at has not changed keeps its jobs
           in this module's memory, so a steady CI costs the two list calls per refresh and nothing else. At most READS_MAX job reads per repo per refresh; what is left over is said quietly.
           A job is hosted when its labels do not name self-hosted (the page's recent-jobs rule: no labels, then the runner's name).
  repo     GET <repo> once per REPO_S: whether it is private and who owns it (the same path the page's owner read uses).
  plan     GET /orgs/<owner> once per SLOW_S: plan.name, which GitHub shows to the organization's owners only; [runners] hosted_plan names the plan when the token cannot read it. GitHub
           has no API for the concurrent-job limit: it is a table of the plan's published limits (PLANS). Unknown plan: "limit not readable".
  minutes  GET /organizations/<owner>/settings/billing/usage/summary?repository=<owner>/<repo> once per SLOW_S per repo (a user: /users/<owner>/...): the Actions minutes this month.
           A token without the billing permission gets 403/404: "not readable", said quietly. A public repository's standard-runner minutes are free; a private one's are counted against the plan's included minutes.
Every part is its own try: a read that fails is tried once more (a dropped call: no answer, 5xx), and when it still fails the part keeps its last good answer with the time it is from; the
other parts are not touched. Nothing here ever raises into a page. Called by runners.serve_live() only while LIVE is on (server.py turns it on at start, never at import, so a test that renders the
page makes no GitHub call), and the refresh runs in a thread of its own: a page draws the last answer at once."""
from __future__ import annotations

import re
import threading
from typing import Any

from stackshot.core import config as _cfg
from stackshot.web import runners as _r

LIVE = False
CACHE_S = 90.0           # the jobs of a repo are read again after this long (a page asks every 30 s; a viewer-driven refresh, so nobody watching means no call)
FAIL_S = 30.0            # a part whose read failed is tried again after this long
REPO_S = 600.0           # the repo (private or not, owner) and the plan are kept this long
SLOW_S = 600.0           # the month's minutes are kept this long
RUNS_MAX = 10            # runs of each status looked at per repo
READS_MAX = 8            # job reads per repo per refresh (a run already in memory costs none)
WAIT_S = 6.0             # a page with nothing read yet waits this long for the first refresh
CALL_S = 8.0
MEMO_MAX = 200
# GitHub's published limits per plan (docs: "Actions limits", "GitHub Actions billing"): concurrent jobs on standard hosted runners, and the included Linux minutes a month (the included compute is
# a dollar amount, $12 / $18 / $18 / $300; 2,000 / 3,000 / 3,000 / 50,000 minutes at the standard Linux rate of $0.006 a minute).
PLANS: dict[str, tuple[int, int]] = {"free": (20, 2000), "pro": (40, 3000), "team": (60, 3000), "enterprise": (500, 50000)}
_SHARD = re.compile(r"(\d+)\s*(?:of|/)\s*(\d+)", re.I)
_PARTS: dict[tuple[str, str], dict[str, Any]] = {}        # (part, key) → {at: when last read well, tried: when last asked, val, err}; guarded by _L
_MEMO: dict[tuple[Any, Any], list[dict[str, Any]]] = {}   # (run id, updated_at) → that run's jobs; guarded by _L
_L = threading.Lock()
_TH: dict[str, Any] = {"thread": None}


def enabled() -> bool:
    return bool(_cfg.get("runners", "hosted") is not False) and _r.enabled()


def _now() -> float:
    return _r._now()


def _twice(read: Any) -> Any:
    """One dropped call is asked again at once: no answer, or a 5xx. A refusal (403, 404) or a held ledger is not asked again."""
    try:
        return read()
    except _r.RunnersError as e:
        if e.code is None and "hourly cap" not in str(e) or (e.code or 0) >= 500:
            return read()
        raise


def _part(kind: str, key: str, ttl: float, read: Any) -> dict[str, Any]:
    """The part's state, read again when it is older than `ttl` (a failed one after FAIL_S). A failed read keeps `val` and `at` of the last good one and sets `err`."""
    with _L:
        st = _PARTS.get((kind, key))
    now = _now()
    if st and now - st["tried"] < (FAIL_S if st["err"] else ttl):
        return st
    try:
        new = {"at": now, "tried": now, "val": _twice(read), "err": ""}
    except Exception as e:  # noqa: BLE001  — a part that fails keeps its last good answer
        new = {"at": (st or {}).get("at", 0.0), "tried": now, "val": (st or {}).get("val"), "err": _r._say(e), "code": getattr(e, "code", None)}
    with _L:
        _PARTS[(kind, key)] = new
    return new


def _shard(name: str) -> str:
    m = _SHARD.search(name)
    return f"{m[1]} of {m[2]}" if m else ""


def _hosted(job: dict[str, Any]) -> bool:
    labels = [str(x).lower() for x in (job.get("labels") or [])]
    name = str(job.get("runner_name") or "")
    return "self-hosted" not in labels if labels else (not name or name.startswith("GitHub Actions"))


def _jobs_of_run(repo: str, run: dict[str, Any], dl: float, reads: list[int]) -> list[dict[str, Any]] | None:
    """One run's jobs: from memory when the run's updated_at is the one seen, else one read (None when this refresh's reads are used up)."""
    mk = (run.get("id"), run.get("updated_at"))
    with _L:
        hit = _MEMO.get(mk)
    if hit is not None:
        return hit
    if reads[0] >= READS_MAX:
        return None
    reads[0] += 1
    jd = _r._get(f"{_r._api(repo)}/actions/runs/{run.get('id')}/jobs?filter=latest&per_page=100", min(CALL_S, _r._left(dl)))
    jobs = [j for j in ((jd.get("jobs") if isinstance(jd, dict) else None) or []) if isinstance(j, dict)]
    with _L:
        _MEMO[mk] = jobs
        while len(_MEMO) > MEMO_MAX:
            _MEMO.pop(next(iter(_MEMO)))
    return jobs


def _read_jobs(repo: str) -> dict[str, Any]:
    """{running: [...], queued: [...], skipped}: the hosted jobs of the repo's in-progress and queued runs. A job: the run's PR, branch, event, workflow and links as the page's own job
    line has them (runners._job_info), the job's name and shard, `started` (running) or `created` (queued)."""
    dl = _r._mono() + float(_r.conf("build_s"))
    api, reads, skipped = _r._api(repo), [0], 0
    seen: set[Any] = set()
    out: dict[str, list[dict[str, Any]]] = {"running": [], "queued": []}
    for status in ("in_progress", "queued"):
        d = _r._get(f"{api}/actions/runs?status={status}&per_page={RUNS_MAX}", min(CALL_S, _r._left(dl)))
        for run in ((d.get("workflow_runs") if isinstance(d, dict) else None) or [])[:RUNS_MAX]:
            if not isinstance(run, dict):
                continue
            try:
                jobs = _jobs_of_run(repo, run, dl, reads)
            except _r.RunnersError:                    # one run's jobs that did not come leave that run out of this read
                jobs = None
            if jobs is None:
                skipped += 1
                continue
            for job in jobs:
                st = job.get("status")
                if job.get("id") in seen or st not in ("in_progress", "queued") or not _hosted(job):
                    continue
                seen.add(job.get("id"))
                info = _r._job_info(repo, {"run": run, "job": job, "repo": repo})
                info["shard"] = _shard(info["job"])
                if st == "in_progress":
                    out["running"].append(info)
                else:
                    info["created"] = _r._epoch(job.get("created_at")) or _r._epoch(run.get("created_at"))
                    out["queued"].append(info)
    out["running"].sort(key=lambda j: j["started"] or 1e18)
    out["queued"].sort(key=lambda j: j["created"] or 1e18)
    return {**out, "skipped": skipped}


def _read_repo(repo: str) -> dict[str, Any]:
    dl = _r._mono() + float(_r.conf("build_s"))
    d = _r._get(_r._api(repo), min(CALL_S, _r._left(dl)))
    o = d.get("owner") if isinstance(d, dict) else None
    login = str(o.get("login") or "") if isinstance(o, dict) else ""
    if not _r._LOGIN.fullmatch(login) or not isinstance(d.get("private"), bool):
        raise _r.RunnersError(f"GitHub's answer for {repo} named no usable account")
    return {"login": login, "type": str(o.get("type") or ""), "private": d["private"], "name": str(d.get("name") or repo)}


def _read_plan(login: str, typ: str) -> dict[str, Any]:
    """The plan's name when GitHub shows it (an organization's owners see it); "" when it does not (a 403 or 404 is not a failure: the token just cannot see it)."""
    if typ.lower() != "organization":
        return {"name": ""}
    try:
        d = _r._get(f"/orgs/{login}", CALL_S)
    except _r.RunnersError as e:
        if e.code in (403, 404):
            return {"name": ""}
        raise
    p = d.get("plan") if isinstance(d, dict) else None
    return {"name": str(p.get("name") or "").lower() if isinstance(p, dict) else ""}


def _read_minutes(login: str, typ: str, repo: str) -> dict[str, Any]:
    """{used}: this month's Actions minutes of the repo (every minute-counted Actions line of the billing summary). 403/404: {used: None}, the token cannot read billing."""
    base = f"/organizations/{login}" if typ.lower() == "organization" else f"/users/{login}"
    try:
        d = _r._get(f"{base}/settings/billing/usage/summary?repository={login}/{repo}", CALL_S)
    except _r.RunnersError as e:
        if e.code in (403, 404, 410):
            return {"used": None}
        raise
    items = d.get("usageItems") if isinstance(d, dict) else None
    if not isinstance(items, list):
        raise _r.RunnersError("GitHub's billing answer had an unexpected shape")
    used = 0.0
    for it in items:
        if isinstance(it, dict) and str(it.get("product") or "").lower() == "actions" and str(it.get("unitType") or "").lower() == "minutes":
            try:
                used += float(it.get("grossQuantity") or 0)
            except (TypeError, ValueError):
                pass
    return {"used": used}


def _one(repo: str) -> dict[str, Any]:
    """Everything one repo's section draws, each part kept on its own. The jobs part is the section; plan and minutes are lines in it."""
    info = _part("repo", repo, REPO_S, lambda: _read_repo(repo))
    me = info["val"] or {}
    out: dict[str, Any] = {"repo": repo, "private": me.get("private"), "owner": me.get("login") or "", "jobs": None, "plan": "", "minutes": None}
    jobs = _part("jobs", repo, CACHE_S, lambda: _read_jobs(repo))
    if jobs["val"] is not None:
        out["jobs"] = {**jobs["val"], "at": jobs["at"], "late": bool(jobs["err"])}
    else:
        out["jobs_error"] = jobs["err"]
    if me:
        login, typ = me["login"], me["type"]
        out["plan"] = str(_cfg.get("runners", "hosted_plan") or "").strip().lower() or str((_part("plan", login, REPO_S, lambda: _read_plan(login, typ))["val"] or {}).get("name") or "")
        mn = _part("minutes", repo, SLOW_S, lambda: _read_minutes(login, typ, me["name"]))
        out["minutes"] = {"used": (mn["val"] or {}).get("used"), "at": mn["at"], "late": bool(mn["err"]), "read": mn["val"] is not None}
    return out


def refresh() -> dict[str, dict[str, Any]]:
    """Read every listed repo (side by side), then fill the account lines: the running count per owner across the listed repos, and the limit and included minutes of its plan."""
    from concurrent.futures import ThreadPoolExecutor
    repos = _r._repos()
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(repos)))) as ex:
        rows = list(ex.map(lambda r: _safe(r), repos))
    out = dict(zip(repos, rows))
    for row in rows:
        lim, inc = PLANS.get(row.get("plan") or "", (None, None))
        mine = [r for r in rows if r.get("owner") == row.get("owner") and r.get("jobs")]
        row["limit"] = {"n": lim, "running": sum(len(r["jobs"]["running"]) for r in mine), "plan": row.get("plan") or ""}
        mn = row.get("minutes")
        if mn:
            mn["included"] = inc if row.get("private") else None
            same = [r for r in rows if r.get("owner") == row.get("owner") and r.get("private") and r.get("minutes")]
            mn["total"] = sum(float(r["minutes"]["used"] or 0) for r in same) if row.get("private") and all(r["minutes"].get("used") is not None for r in same) else None
    return out


def _safe(repo: str) -> dict[str, Any]:
    try:
        return _one(repo)
    except Exception as e:  # noqa: BLE001  — never a broken page
        return {"repo": repo, "private": None, "owner": "", "jobs": None, "jobs_error": _r._say(e), "plan": "", "minutes": None}


def _go() -> None:
    try:
        view_now = refresh()
    except Exception:  # noqa: BLE001
        return
    with _L:
        _TH["view"] = (_now(), view_now)


def view() -> dict[str, dict[str, Any]]:
    """What a page draws: the last refresh at once. When it is older than CACHE_S one refresh starts in a thread of its own (one at a time); a page with nothing yet waits WAIT_S for it."""
    with _L:
        have = _TH.get("view")
        th = _TH["thread"]
        if (have is None or _now() - have[0] >= CACHE_S) and (th is None or not th.is_alive()):
            th = threading.Thread(target=_go, name="runners-hosted", daemon=True)
            _TH["thread"] = th
            try:
                th.start()
            except Exception:  # noqa: BLE001
                th = None
    if have is None and th is not None:
        th.join(WAIT_S)
        with _L:
            have = _TH.get("view")
    return have[1] if have else {}


def reset() -> None:
    """For a test: forget everything read."""
    with _L:
        _PARTS.clear()
        _MEMO.clear()
        _TH.clear()
        _TH["thread"] = None
