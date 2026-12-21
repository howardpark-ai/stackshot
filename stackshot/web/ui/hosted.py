"""ui/hosted.py — the GitHub-hosted section of the CI runners page, from the snapshot's `hosted` (hosted.py): per repo a heading with a click-only "?", the running hosted jobs (the
pull request, the job's own name with its shard, how long it has run), the queued ones (how long each has waited), "N of limit" for the account's concurrent hosted jobs and the month's
minutes. Every part that was not read says so in one quiet grey line; a part kept from an earlier read says when it is from. Escapes everything it draws."""
from __future__ import annotations

import html as _html
import urllib.parse
from typing import Any

from stackshot.core import config as _cfg
from stackshot.web import i18n as _i18n
from stackshot.web.runners import _now, dur as _dur
from stackshot.web.ui import explain as _xp
from stackshot.web.ui.runners import _ref_name


def _e(s: Any) -> str:
    return _html.escape(str(s), quote=True)


def _n(x: Any) -> str:
    return f"{int(round(float(x))):,}"


def _at(t: float, now: float) -> str:
    import datetime as dt
    d = dt.datetime.fromtimestamp(t, _cfg.tz())
    fmt = "%H:%M" if d.date() == dt.datetime.fromtimestamp(now, _cfg.tz()).date() else "%m-%d %H:%M"
    return f"{d.strftime(fmt)} {_cfg.tz_abbr()}"


def _job(j: dict[str, Any], row: dict[str, Any], repo: str, now: float, queued: bool) -> str:
    """One job: its state word, the repo and what the ref is (linked to the pull request, else the run), the job's name (it carries the shard: "web-shard 7 of 8"), and the time."""
    full = j.get("full") or (f"{row['owner']}/{repo}" if row.get("owner") else repo)
    name = " · ".join(p for p in (repo, _ref_name(j)) if p)
    href = f"https://github.com/{full}/pull/{int(j['pr'])}" if j.get("pr") else j.get("url") or (f"https://github.com/{full}/tree/{urllib.parse.quote(j['branch'], safe='/')}" if j.get("branch") else "")
    what = f'<a href="{_e(href)}" target="_blank" rel="noopener">{_e(name)}</a>' if href else _e(name)
    since = j.get("created") if queued else j.get("started")
    tail = [_e(j["job"])] if j.get("job") else []
    if since:
        tail.append(_e(_i18n.t("runners.hosted.waiting", dur=_dur(now - since)) if queued else _dur(now - since)))
    word = _i18n.t("runners.hosted.queued" if queued else "runners.hosted.running")
    return f'<li class="rhj {"q" if queued else "r"}"><span class="rst">{_e(word)}</span> {what}{"".join(" · " + t for t in tail)}</li>'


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
    """The "?" text: what the section is, then the plan's limit and what happens past the free minutes (free tier and the way past it)."""
    lim, plan = (row.get("limit") or {}), row.get("plan") or ""
    mn = row.get("minutes") or {}
    if lim.get("n"):
        tier = _i18n.t("runners.hosted.tier", plan=plan, limit=lim["n"], included=_n(mn.get("included") or _plan_minutes(plan)))
    else:
        tier = _i18n.t("runners.hosted.tier_unread")
    return _i18n.t("runners.hosted.about") + " " + tier


def _plan_minutes(plan: str) -> int:
    from stackshot.web.hosted import PLANS
    return PLANS.get(plan, (0, 0))[1]


def hosted_html(snap: dict[str, Any], now: float | None = None) -> str:
    """One block per repo of snap["hosted"]; nothing when the snapshot has none (the feature off, or the first read not done yet)."""
    now = _now() if now is None else now
    out = []
    for repo, row in (snap.get("hosted") or {}).items():
        jobs = row.get("jobs")
        head = f'<h2>{_e(_i18n.t("runners.hosted.heading", repo=repo))}</h2>'
        tip = _xp.explain("runners-hosted-" + "".join(c if c.isalnum() else "-" for c in repo), _about(row), _i18n.t("runners.hosted.heading", repo=repo), click_only=True)
        if jobs is None:
            out.append(_xp.head(head, tip) + f'<p class="sub rhnote" role="status">{_e(_i18n.t("runners.hosted.none_yet"))}</p>')
            continue
        lis = [_job(j, row, repo, now, False) for j in jobs["running"]] + [_job(j, row, repo, now, True) for j in jobs["queued"]]
        body = f'<ul class="rhl">{"".join(lis)}</ul>' if lis else f'<p class="sub rhnote">{_e(_i18n.t("runners.hosted.idle"))}</p>'
        notes = []
        if jobs.get("late"):
            notes.append(_i18n.t("runners.hosted.late", at=_at(jobs["at"], now)))
        if jobs.get("skipped"):
            notes.append(_i18n.t("runners.hosted.skipped", n=jobs["skipped"]))
        out.append(_xp.head(head, tip) + f'<p class="rhline">{_e(_limit(row))} · {_e(_minutes(row, now))}</p>' + body
                   + (f'<p class="sub rhnote" role="status">{_e(" · ".join(notes))}</p>' if notes else ""))
    return f'<div class="rhosted">{"".join(out)}</div>' if out else ""


CSS = """
.rhline{margin:2px 0 6px;font-size:14px;font-variant-numeric:tabular-nums}.rhl{list-style:none;margin:0 0 10px;padding:0;font-size:14px}.rhl li{padding:2px 0;overflow-wrap:anywhere}
.rhj.r .rst{color:var(--run)}.rhj.q .rst{color:var(--warn)}.rhl a{color:var(--acc)}.rhnote{margin:2px 0 10px}
"""
