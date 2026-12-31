"""hosted.py — the GitHub-hosted runners' section of the CI runners page: per listed repo, the hosted jobs running now (pull request, job name with its shard, minutes running), the
hosted jobs queued (and for how long), the account's concurrent-job limit as "N of limit", and the minutes used this month.

Where the facts come from (read only, GET only; the page's own reader runners._get, so the hourly ledger, the ETag cache and the token are the page's):
  jobs     GET <repo>/actions/runs?status=in_progress and ?status=queued (at most RUNS_MAX runs each), then each run's jobs at the path the runner page's own job lookups use
           (runs/<id>/jobs?filter=latest&per_page=100), so a run both reads is answered from the ETag cache. Every listed run's jobs are asked for on each refresh: a run's updated_at does
           not move when one of its jobs finishes, so it cannot say the jobs are unchanged (a finished job would stay "running"). Unchanged jobs answer 304, which is not counted.
           A job is hosted when its labels do not name self-hosted (the page's recent-jobs rule: no labels, then the runner's name).
  repo     GET <repo> once per REPO_S: whether it is private and who owns it (the same path the page's owner read uses).
  plan     GET /orgs/<owner> once per SLOW_S: plan.name, which GitHub shows to the organization's owners only; [runners] hosted_plan names the plan when the token cannot read it. GitHub
           has no API for the concurrent-job limit: it is a table of the plan's published limits (PLANS). Unknown plan: "limit not readable".
  minutes  GET /organizations/<owner>/settings/billing/usage/summary?repository=<owner>/<repo> once per SLOW_S per repo (a user: /users/<owner>/...): the Actions minutes this month.
           A token without the billing permission gets 403/404: "not readable", said quietly. A public repository's standard-runner minutes are free; a private one's are counted against the plan's included minutes.
Every part is its own try: a read that fails is tried once more (a dropped call: no answer, 5xx), and when it still fails the part keeps its last good answer with the time it is from; the
other parts are not touched. Nothing here ever raises into a page. Read only while LIVE is on (server.py turns it on at start, never at import, so a test that renders the
page makes no GitHub call). The server's schedule refreshes it (runners.tick → tick()) in a thread of its own; a page view only draws the last answer."""
from __future__ import annotations

import re
import sys
import threading
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import ghbudget as _gb
from stackshot.web import ghfeed as _feed
from stackshot.web import runners as _r

LIVE = False
_r.HOSTED = sys.modules[__name__]      # the runners page draws and ticks this section; runners.py imports nothing of it
CACHE_S = 600.0          # the jobs of a repo are read again after this long, on the server's schedule (it runs with nobody watching, so it is slow: each read counts against the hourly cap)
FAIL_S = 30.0            # a part whose read failed is tried again after this long
REPO_S = 1800.0          # the repo (private or not, owner) and the plan are kept this long
SLOW_S = 1800.0          # the month's minutes are kept this long
RUNS_MAX = 10            # runs of each status looked at per repo
CALL_S = 8.0
# GitHub's published limits per plan (docs: "Actions limits", "GitHub Actions billing"): concurrent jobs on standard hosted runners, and the included Linux minutes a month (the included compute is
# a dollar amount, $12 / $18 / $18 / $300; 2,000 / 3,000 / 3,000 / 50,000 minutes at the standard Linux rate of $0.006 a minute).
PLANS: dict[str, tuple[int, int]] = {"free": (20, 2000), "pro": (40, 3000), "team": (60, 3000), "enterprise": (500, 50000)}
_SHARD = re.compile(r"(\d+)\s*(?:of|/)\s*(\d+)", re.I)
_PARTS: dict[tuple[str, str], dict[str, Any]] = {}        # (part, key) → {at: when last read well, tried: when last asked, val, err}; guarded by _L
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
    """The part's state, read again when it is older than `ttl` (a failed one after FAIL_S, one the cap held at the next refresh). A failed read keeps `val` and `at` of the last good one and sets `err`."""
    with _L:
        st = _PARTS.get((kind, key))
    now = _now()
    if st and not st.get("held") and now - st["tried"] < (FAIL_S if st["err"] else ttl):
        return st
    n0 = _r.refusals()
    try:
        new = {"at": now, "tried": now, "val": _twice(read), "err": ""}
    except Exception as e:  # noqa: BLE001  — a part that fails keeps its last good answer
        new = {"at": (st or {}).get("at", 0.0), "tried": now, "val": (st or {}).get("val"), "err": _r._say(e), "code": getattr(e, "code", None)}
    new["held"] = _r.refusals() != n0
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


def _add(out: dict[str, list[dict[str, Any]]], repo: str, run: dict[str, Any], job: dict[str, Any]) -> None:
    """A queued or running hosted job's line."""
    info = _r._job_info(repo, {"run": run, "job": job, "repo": repo})
    info["shard"] = _shard(info["job"])
    info["id"] = job.get("id")
    if job.get("status") == "in_progress":
        out["running"].append(info)
    else:
        info["created"] = _r._epoch(job.get("created_at")) or _r._epoch(run.get("created_at"))
        out["queued"].append(info)


def _sort(out: dict[str, list[dict[str, Any]]]) -> None:
    out["running"].sort(key=lambda j: j["started"] or 1e18)
    out["queued"].sort(key=lambda j: j["created"] or 1e18)


def _read_jobs(repo: str) -> dict[str, Any]:
    """{running: [...], queued: [...], skipped}: the hosted jobs of the repo's in-progress and queued runs. A job: the run's PR, branch, event, workflow and links as the page's own job
    line has them (runners._job_info), the job's name and shard, `started` (running) or `created` (queued)."""
    dl = _r._mono() + float(_r.conf("build_s"))
    api, skipped = _r._api(repo), 0
    seen: set[Any] = set()
    out: dict[str, list[dict[str, Any]]] = {"running": [], "queued": []}
    for status in ("in_progress", "queued"):
        d = _r._get(_r._runs_path(repo, status), min(CALL_S, _r._left(dl)))
        for run in ((d.get("workflow_runs") if isinstance(d, dict) else None) or [])[:RUNS_MAX]:
            if not isinstance(run, dict):
                continue
            try:
                jd = _r._get(f"{api}/actions/runs/{run.get('id')}/jobs?filter=latest&per_page=100", min(CALL_S, _r._left(dl)))
            except _r.RunnersError:                    # one run's jobs that did not come leave that run out of this read
                skipped += 1
                continue
            for job in [j for j in ((jd.get("jobs") if isinstance(jd, dict) else None) or []) if isinstance(j, dict)]:
                st = job.get("status")
                if job.get("id") in seen or st not in ("in_progress", "queued") or not _hosted(job):
                    continue
                seen.add(job.get("id"))
                _add(out, repo, run, job)
    _sort(out)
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
        out["jobs_error"], out["jobs_code"] = jobs["err"], jobs.get("code")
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
        with _gb.tag("hosted"):                           # the ledger's caller of this thread's reads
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
    _r.save_state()


def tick() -> None:
    """When the last refresh is older than CACHE_S (cache_s when the cap held a part of it), one starts in a thread of its own (one at a time). The schedule calls this; a page view never does."""
    with _L:
        have = _TH.get("view")
        th = _TH["thread"]
        held = any(st.get("held") for st in _PARTS.values())
        if (have is None or _now() - have[0] >= (float(_r.conf("cache_s")) if held else CACHE_S)) and (th is None or not th.is_alive()):
            th = _TH["thread"] = threading.Thread(target=_go, name="runners-hosted", daemon=True)
            try:
                th.start()
            except Exception:  # noqa: BLE001
                _TH["thread"] = None


def view() -> dict[str, dict[str, Any]]:
    """What a page draws: the last refresh, at once; {} before the first."""
    with _L:
        have = _TH.get("view")
    return _overlay(have[1]) if have else {}


def _overlay(rows: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The last refresh with what webhook deliveries said since each repo's jobs were read (runners.delivered): a job that started, was queued or ended shows at once."""
    if not _r._fed():
        return rows
    out = dict(rows)
    for repo, row in rows.items():
        if not row.get("jobs"):
            continue
        newer = [e for e in _feed.jobs(row["jobs"]["at"]) if e["repo"] == repo and _hosted(e["job"])]
        if not newer:
            continue
        ids = {e["job"]["id"] for e in newer}
        now_jobs = {k: [j for j in row["jobs"][k] if j.get("id") not in ids] for k in ("running", "queued")}
        for e in newer:
            if e["job"].get("status") in ("in_progress", "queued"):
                _add(now_jobs, repo, _r._run_facts(repo, e, None), e["job"])
        _sort(now_jobs)
        out[repo] = {**row, "jobs": {**row["jobs"], **now_jobs}}
    for repo, row in out.items():
        if row.get("limit"):
            running = sum(len(r["jobs"]["running"]) for r in out.values() if r.get("owner") == row.get("owner") and r.get("jobs"))
            out[repo] = {**row, "limit": {**row["limit"], "running": running}}
    return out


def reset() -> None:
    """For a test: forget everything read."""
    with _L:
        _PARTS.clear()
        _TH.clear()
        _TH["thread"] = None
