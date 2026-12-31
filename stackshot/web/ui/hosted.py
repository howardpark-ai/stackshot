"""ui/hosted.py — the GitHub-hosted row of the CI runners page's machines table, from the snapshot's `hosted` (hosted.py): one row per account. A tap on the row's name opens "N of limit" for
the account's concurrent hosted jobs, each repo's minutes this month, the running hosted jobs (the job's own name with its shard, the pull request, how long it has run), the queued ones
as a count with the longest wait, and what the row is, with the plan's limit. Every part that was not read says so in one quiet grey line; a part kept from an earlier read says when it is
from. Escapes everything it draws."""
from __future__ import annotations

import html as _html
import re
import urllib.parse
from typing import Any

from stackshot.core import config as _cfg
from stackshot.web import i18n as _i18n
from stackshot.web.runners import _now, since as _since, with_since as _with_since


_QUEUE_REF = re.compile(r"gh-readonly-queue/.+/pr-(\d+)-[0-9a-f]{40}")      # a merge queue's temporary branch
_PULL_REF = re.compile(r"refs/pull/(\d+)/(?:head|merge)")
_VERSION_TAG = re.compile(r"v\d+(?:\.\d+)+(?:[-+][\w.-]+)?")                    # a tag push names the bare tag, so a version number is how it is told from a branch


def _ref_name(j: dict[str, Any]) -> str:
    """What a run's ref is, in a few words; a shape not known here is the ref as it is."""
    ref, event = str(j.get("branch") or ""), j.get("event")
    queued = _QUEUE_REF.fullmatch(ref)
    if queued:
        return _i18n.t("runners.ref.merge_queue", n=queued[1])
    pull = _PULL_REF.fullmatch(ref)
    if j.get("pr") or pull:
        return _i18n.t("runners.ref.pr", n=j.get("pr") or pull[1])
    if event == "schedule":
        return _i18n.t("runners.ref.scheduled")
    if ref.startswith("refs/tags/") or (ref and (event == "release" or (event == "push" and _VERSION_TAG.fullmatch(ref)))):
        return _i18n.t("runners.ref.tag", tag=ref.removeprefix("refs/tags/"))
    return ref.removeprefix("refs/heads/")


def _e(s: Any) -> str:
    return _html.escape(str(s), quote=True)


def _n(x: Any) -> str:
    return f"{int(round(float(x))):,}"


def _at(t: float, now: float) -> str:
    import datetime as dt
    d = dt.datetime.fromtimestamp(t, _cfg.tz())
    fmt = "%H:%M" if d.date() == dt.datetime.fromtimestamp(now, _cfg.tz()).date() else "%m-%d %H:%M"
    return f"{d.strftime(fmt)} {_cfg.tz_abbr()}"


def _job(j: dict[str, Any], row: dict[str, Any], repo: str, now: float) -> str:
    """One job in a runner's two-line form: the job's own name (it carries the shard: "web-shard 7 of 8") and its state word, then the repo and what the ref is (linked to the pull
    request, else the run) and the time."""
    full = j.get("full") or (f"{row['owner']}/{repo}" if row.get("owner") else repo)
    name = " · ".join(p for p in (repo, _ref_name(j)) if p)
    href = f"https://github.com/{full}/pull/{int(j['pr'])}" if j.get("pr") else j.get("url") or (f"https://github.com/{full}/tree/{urllib.parse.quote(j['branch'], safe='/')}" if j.get("branch") else "")
    what = f'<a href="{_e(href)}" target="_blank" rel="noopener">{_e(name)}</a>' if href else _e(name)
    since = j.get("started")
    tail = f'<span class="rtail"> · {_since(since, now)}</span>' if since else ""
    word = _i18n.t("runners.hosted.running")
    return (f'<li class="rn rhj running"><span class="rdot" aria-hidden="true"></span><b class="rname">{_e(j.get("job") or repo)}</b> '
            f'<span class="rst">{_e(word)}</span> <span class="rjob"><span class="rwhat">{what}</span>{tail}</span></li>')


def _waiting(jobs: list[dict[str, Any]], now: float) -> str:
    """The queued jobs as one line: how many, and the longest wait when a time was read. "" with none."""
    if not jobs:
        return ""
    line = _e(_i18n.t("runners.hosted.waiting_n", n=len(jobs)))
    began = [j["created"] for j in jobs if j.get("created")]
    if began:
        line += " · " + _with_since("runners.slots.longest_wait", min(began), now)
    return f'<p class="sub rhnote rhwait" role="status">{line}</p>'


def _limit(row: dict[str, Any]) -> str:
    lim = row.get("limit") or {}
    if lim.get("n"):
        return _i18n.t("runners.hosted.limit", n=lim["running"], limit=lim["n"])
    return _i18n.t("runners.hosted.limit_unread", n=lim.get("running", 0))


def _minutes(row: dict[str, Any], now: float) -> str:
    mn = row.get("minutes")
    if not mn or mn.get("used") is None:
        return _i18n.t("runners.hosted.minutes_unread")
    if row.get("private") and mn.get("included"):
        if mn.get("total") is None:
            return _i18n.t("runners.hosted.minutes_unread")
        line = _i18n.t("runners.hosted.minutes_private", used=_n(mn["total"]), included=_n(mn["included"]))
    elif row.get("private"):
        line = _i18n.t("runners.hosted.minutes_private_open", used=_n(mn["used"]))
    else:
        line = _i18n.t("runners.hosted.minutes_public", used=_n(mn["used"]))
    return line + (" · " + _i18n.t("runners.hosted.late", at=_at(mn["at"], now)) if mn.get("late") and mn.get("at") else "")


def _about(row: dict[str, Any]) -> str:
    """What the row is, then the plan's limit and what happens past the free minutes (free tier and the way past it): the last words of what the row opens."""
    lim, plan = (row.get("limit") or {}), row.get("plan") or ""
    mn = row.get("minutes") or {}
    if lim.get("n"):
        tier = _i18n.t("runners.hosted.tier", plan=plan, limit=lim["n"], included=_n(mn.get("included") or _plan_minutes(plan)))
    else:
        tier = _i18n.t("runners.hosted.tier_unread")
    return _i18n.t("runners.hosted.about_row") + " " + tier


def _plan_minutes(plan: str) -> int:
    from stackshot.web.hosted import PLANS
    return PLANS.get(plan, (0, 0))[1]


def machine_cell(key: str, name: str, body: str, dot: bool | None = None, cls: str = "mname") -> str:
    """The name of a row of the machines' table: a button that opens `body` (the jobs running there) in a popup, by ui/explain.py's script. `dot` is the on / off mark
    before the name (None: none). The popup holds links and buttons, so it is a group and takes focus, and it holds no "?" of its own."""
    k = _e(key)
    mark = "" if dot is None else f'<span class="mdot{" up" if dot else ""}" aria-hidden="true"></span><span class="sr">{_e(_i18n.t("runners.m.on" if dot else "runners.m.off"))} </span>'
    return (f'<div class="xp rm" data-xp="{k}" data-xp-click><button type="button" class="xp-b rmb" id="xpb-{k}" aria-expanded="false" aria-controls="xp-{k}">{mark}<span class="{cls}">{_e(name)}</span></button>'
            f'<div class="xp-pop rpop" id="xp-{k}" role="group" aria-label="{_e(name)}" tabindex="-1" hidden>{body}</div></div>')


def _account(owner: str, rows: dict[str, dict[str, Any]], now: float, many: bool) -> str:
    """One account's row of the machines' table. Behind its name: running of the limit and each repo's minutes; then every repo's running jobs, the count of the queued ones, per repo
    the quiet lines (nothing running, not read yet, from an earlier read, runs not looked at), and what the row is.
    The row's two counts take only repos whose jobs the last refresh read (`late` is set by a failed one, after its retry, and lasts until a refresh reads them); with a repo
    left out, or runs skipped, they say "at least", or "?" with nothing counted."""
    read = {repo: r for repo, r in rows.items() if r.get("jobs") is not None}
    first = next(iter(read.values()), next(iter(rows.values())))
    name = _i18n.t("runners.hosted.machine") + (f" ({owner})" if many and owner else "")
    suffix = "-" + "".join(c if c.isalnum() else "-" for c in owner) if many else ""
    lines = [_e(_limit(first))] if read else []
    lines += [_e(f"{repo}: {_minutes(r, now)}") for repo, r in read.items()]
    running = sorted(((j, repo, r) for repo, r in read.items() for j in r["jobs"]["running"]), key=lambda x: x[0].get("started") or 1e18)
    lis = [_job(j, r, repo, now) for j, repo, r in running]
    waiting = _waiting([j for r in read.values() for j in r["jobs"]["queued"]], now)
    notes = []
    for repo, r in rows.items():
        jobs = r.get("jobs")
        if jobs is None:
            notes.append((repo, _i18n.t("runners.hosted.none_yet")))
            continue
        if not jobs["running"] and not jobs["queued"]:
            notes.append((repo, _i18n.t("runners.hosted.idle")))
        if jobs.get("late"):
            notes.append((repo, _i18n.t("runners.hosted.late", at=_at(jobs["at"], now))))
        if jobs.get("skipped"):
            notes.append((repo, _i18n.t("runners.hosted.skipped", n=jobs["skipped"])))
    cell = (f'<ul class="rl">{"".join(lis)}</ul>' if lis else "") + waiting + "".join(f'<p class="sub rhnote" role="status">{_e(f"{repo}: {note}")}</p>' for repo, note in notes)
    state = "".join(f"<div>{line}</div>" for line in lines)
    limit = (first.get("limit") or {}).get("n")
    now_read = [r["jobs"] for r in read.values() if not r["jobs"].get("late")]      # an old count is never drawn as a current one
    n = sum(len(jobs["running"]) for jobs in now_read)
    used, ci = f"{n} / {limit}", str(n)
    if len(now_read) < len(rows) or any(jobs.get("skipped") for jobs in now_read):
        used = _i18n.t("runners.slots.at_least", used=used) if n else f"? / {limit}"
        ci = _i18n.t("runners.slots.at_least", used=ci) if n else "?"
    used = used if limit else "–"
    queued = sum(len(jobs["queued"]) for jobs in now_read)
    if queued:
        ci += " · " + _i18n.t("runners.hosted.waiting_n", n=queued)
    head = machine_cell("rh" + suffix, name, f'<div class="mstate">{state}</div>{cell}<p class="sub rhnote rhabout">{_e(_about(first))}</p>', cls="mname hosted")
    return (f'<tr class="rhrow"><th scope="row">{head}</th>'
            f'<td>{_e(used)}</td><td>{_e(ci)}</td><td>–</td></tr>')


def hosted_rows(snap: dict[str, Any], now: float | None = None) -> str:
    """The table rows of snap["hosted"]: one per account that owns listed repos (the limit of concurrent hosted jobs is the account's, so its repos share a row). "" when the snapshot
    has none (the feature off, or the first read not done yet). A repo whose owner was never read joins the only account known."""
    now = _now() if now is None else now
    hosted = snap.get("hosted") or {}
    owners = list(dict.fromkeys(r.get("owner") for r in hosted.values() if r.get("owner"))) or [""]
    groups: dict[str, dict[str, Any]] = {o: {} for o in owners}
    for repo, row in hosted.items():
        groups[row.get("owner") or owners[0]][repo] = row
    return "".join(_account(owner, rows, now, len(owners) > 1) for owner, rows in groups.items() if rows)


CSS = """
.rhj a{color:var(--acc)}.rhj .rst{text-transform:lowercase}.rhnote{margin:2px 0;overflow-wrap:anywhere}
"""
