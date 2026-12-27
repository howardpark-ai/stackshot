"""ui/runners.py — the page half of runners.py: the count cards, the machines' table, the Disable / Enable forms and the refresh script, with every
address written through under() (the root).

The snapshot, the switch and the settings (snapshot, peek, switch_box, switch_boxes, switch_enabled, conf, ORG_MARK, SWITCH_ACTIONS) are runners.py's. Only the
markup, the style and the script are here."""
from __future__ import annotations

import datetime as dt
import hashlib
import html as _html
import json
import re
import urllib.parse
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import datewords as _datewords
from stackshot.service import decision_figure as _figure
from stackshot.service.decision_time import PAGE_HOURS, duration, quantile
from stackshot.web import i18n as _i18n
from stackshot.web.runners import LOST_WARN_S, ORG_MARK, ROUTER_VARS, SWITCH_ACTIONS, _columns, _machines, dur as _dur, _now, asof_html, conf, enabled, pending_html, retired, since, switch_boxes, switch_enabled, unused, with_since
from stackshot.web import live as _live
from stackshot.web.ui import explain as _xp
from stackshot.web.ui import hosted as _hosted      # the GitHub-hosted row (ui/hosted.py), one more machine under ours
from stackshot.web.ui.hosted import _ref_name

# ----------------------------------------------------------------------------- the page
def _e(s: Any) -> str:
    return _html.escape(str(s), quote=True)


def _natural(name: str) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def job_name(repo: str, j: dict[str, Any]) -> str:
    """A running job's name, short enough for one line: "<repo> · <what the ref is> / <workflow>"."""
    name = " · ".join(p for p in (repo, _ref_name(j)) if p)
    return f"{name} / {j['workflow']}" if j.get("workflow") else name


def _running(x: dict[str, Any], now: float) -> str:
    j = x["job"] or {}
    ph = j.get("phase") if j.get("phase") in ("starting", "finishing") else ""
    lost_tail = ""
    repo = j.get("repo") or ("" if x["repo"].endswith(ORG_MARK) else x["repo"])      # an org runner whose job was not found has no repo to name
    full = j.get("full") or (f"{conf('owner')}/{repo}" if conf("owner") else repo)      # owner/name for github.com: the run's own full_name (it follows a transfer), else [runners] owner
    if j.get("pr") or j.get("branch"):                        # the link is where the full ref is read: the pull request, else the run
        href = f"https://github.com/{full}/pull/{int(j['pr'])}" if j.get("pr") else j.get("url") or f"https://github.com/{full}/tree/{urllib.parse.quote(j['branch'], safe='/')}"
        what = f'<a href="{_e(href)}" target="_blank" rel="noopener">{_e(job_name(repo, j))}</a>'
    elif ph:                                                  # no PR or branch to link: the repo and the run's name
        what = " · ".join(p for p in (_e(repo), _e(j.get("run") or "")) if p)
    else:                                                     # busy, and no run GitHub lists names its job: said plainly, as a warning only after LOST_WARN_S
        what = _i18n.t("runners.repo_job_not_found", repo=_e(repo)) if repo else _i18n.t("runners.job_not_found")
        waited = now - float(j["gap"]) if j.get("gap") else 0.0
        if waited >= LOST_WARN_S:
            what = f'<span class="rlost">⚠ {what}</span>'
            lost_tail = with_since("runners.job_not_found_long", float(j["gap"]), now)
    tail = [lost_tail] if lost_tail else []
    if j.get("job"):      # the job's own name ("web-shard 7 of 8"): several shards of one run read as one run with several jobs
        tail.append(_e(j["job"]))
    if ph:                                                    # the job's start or end gap, told as such: GitHub's lists are seconds behind the runner
        tail.append(_i18n.t("runners.phase." + ph))
    if j.get("started"):
        tail.append(since(j["started"], now))
    if not what:
        what = tail.pop(0)
    after = "".join(f" · {t}" for t in tail)
    return f'<span class="rjob"><span class="rwhat">{what}</span>' + (f'<span class="rtail">{after}</span>' if after else "") + "</span>"


def _tag(col: str) -> str:
    return _i18n.t("runners.shared", name=col[:-len(ORG_MARK)]) if col.endswith(ORG_MARK) else col


def _li(x: dict[str, Any], now: float, tag: str = "") -> str:
    """One runner: a dot, its name, its state word and what goes with it (the job it is on; why it is offline or disabled). `tag` is the repo list it came from, when the page has more than one."""
    st = x["state"]
    if st == "running":
        cls, word = "running", "running"
        tail = _running(x, now) + (f' <span class="rwhy">{_e(_i18n.t("runners.finishes_stops"))}</span>' if x.get("stopping") else "")
    elif x.get("retired"):
        cls, word, tail = "off", "disabled", f'<span class="rwhy">{_e(_i18n.t("runners.taken_out"))}</span>'
    elif x.get("disabled"):
        cls, word = "off", "disabled"
        tail = "" if x["reason"].startswith("disabled on ") or not x["reason"] else f'<span class="rwhy switch">{_e(x["reason"])}</span>'      # "disabled on <box>" says what the machine's row says already
    elif st == "offline":
        cls, word = ("fault", "offline") if x["kind"] == "fault" else ("idle", "restarting") if x["kind"] == "restarting" else ("offline", "offline")      # restarting: the idle dot and style, no red
        why = _e(x["reason"])
        if x["kind"] == "restarting" and x.get("off_since") is not None:      # the stored reason is English (one snapshot, every reader): this one is said in the request's language
            why = with_since("runners.offline_for", x["off_since"], now)
        tail = f'<span class="rwhy {_e(x["kind"])}">{"⚠ " if x["kind"] == "fault" else ""}{why}</span>'
    else:
        cls, word, tail = "idle", "idle", ""
    tg = f' <span class="rtag">{_e(tag)}</span>' if tag else ""
    return (f'<li class="rn {cls}"><span class="rdot" aria-hidden="true"></span><b class="rname">{_e(x["name"])}</b> '
            f'<span class="rst">{_e(_i18n.t("runners.st." + word))}</span>{tg}{" " + tail if tail else ""}</li>')


def tally(snap: dict[str, Any]) -> dict[str, int]:
    """The count cards: runners (all), running (a job on it), idle (online, free, not disabled), disabled (stopped taking jobs on purpose, by the machine's switch or a hold; not one still on a job) and
    offline (GitHub lists it offline although nothing disabled it, and for OFFLINE_GRACE_S (5 minutes) or more: a fault, or a machine that cannot be reached; a shorter gap is a runner restarting between jobs and counts as idle). The four add up to `runners`."""
    rs = snap.get("runners") or []
    running = sum(1 for x in rs if x["state"] == "running")
    disabled = sum(1 for x in rs if x["state"] != "running" and x.get("disabled"))
    idle = sum(1 for x in rs if (x["state"] == "idle" or x.get("kind") == "restarting") and not x.get("disabled"))      # a runner offline for less than OFFLINE_GRACE_S is between two jobs: idle, not a fault
    offline = sum(1 for x in rs if x["state"] == "offline" and x.get("kind") != "restarting" and not x.get("disabled"))
    return {"runners": len(rs), "running": running, "idle": idle, "disabled": disabled, "offline": offline}


def _cards(t: dict[str, int]) -> str:
    def card(cls: str, n: int, label: str) -> str:
        z = "" if n else " zero"
        return f'<div class="rcard {cls}{z}"><b>{n}</b><span>{label}</span></div>'
    L = lambda k: _e(_i18n.t("runners.card." + k))
    return ('<div class="rcards">' + card("", t["runners"], L("runners")) + card("run", t["running"], L("running")) + card("idle", t["idle"], L("idle"))
            + card("off", t["disabled"], L("disabled")) + card("bad" if t["offline"] else "", t["offline"], L("offline")) + "</div>")


def _machine_state(mine: list[dict[str, Any]], sw: dict[str, Any]) -> tuple[str, str, bool]:
    """(html of the machine's state line, class, dimmed) from its runners and its switch."""
    online = [x for x in mine if x["state"] != "offline" or x.get("kind") == "restarting"]      # a runner restarting between jobs counts as online, as on the cards
    busy = sum(1 for x in online if x["state"] == "running")
    if mine and all(x.get("retired") for x in mine):
        return f'<span class="offw">{_e(_i18n.t("runners.taken_out"))}</span>', "disabled", True
    if not sw.get("ok"):
        if sw.get("why") == "unreachable":
            return f'<span class="offw">{_e(_i18n.t("runners.m.unreachable"))}</span>', "unreachable", False
        return _e(_i18n.t("runners.m.unread")), "unread", False
    if sw["mode"] == "off":
        if busy:
            return f'<span class="offw">{_e(_i18n.t("runners.m.disabling"))}</span> · {_e(_i18n.t("runners.m.finishing_one" if busy == 1 else "runners.m.finishing_many", n=busy))}', "disabling", False
        import datetime as dt
        since = " " + _e(_i18n.t("runners.m.since", at=dt.datetime.fromtimestamp(sw['since'], _cfg.tz()).strftime('%H:%M'))) if sw.get("since") else ""
        return f'<span class="offw">{_e(_i18n.t("runners.st.disabled"))}</span>{since}', "disabled", True
    if sw.get("none"):                                   # [runners] switch = false: no CI switch here, so the line says only how many are busy
        return (_e(_i18n.t("runners.m.busy", busy=busy, total=len(online))) if online else _e(_i18n.t("runners.m.no_online"))), "on", False
    on = f'<span class="on">{_e(_i18n.t("runners.m.on"))}</span>'
    return (f'{on} · {_e(_i18n.t("runners.m.busy", busy=busy, total=len(online)))}' if online else f'{on} · {_e(_i18n.t("runners.m.no_online"))}'), "on", False


def _buttons(b: str, sw: dict[str, Any], token: Any) -> str:
    """The machine's Disable / Enable form(s): Disable when its switch is on, Enable when it is off, both when the switch could not be read. Only when the server gave a token maker, a pool-mode.sh
    is configured and the machine is one the button acts on (switch_boxes: a fleet machine, or a [runners] boxes entry named in [runners.ssh_hosts])."""
    if token is None or not switch_enabled() or b not in switch_boxes():
        return ""
    if sw.get("ok"):
        acts = ["on"] if sw["mode"] == "off" else ["off"]
    else:
        acts = ["off", "on"]
    from stackshot.web.ui.render import _at      # at the call: render.py imports this module's page
    tk = _e(token(b))
    return "".join(f'<form class="mact" method="post" action="{_at("/runners/switch")}"><input type="hidden" name="box" value="{_e(b)}"><input type="hidden" name="act" value="{a}">'
                   f'<input type="hidden" name="token" value="{tk}"><button type="submit" class="b">{_e(_i18n.t("runners.act." + a))}</button></form>' for a in acts)      # SWITCH_ACTIONS has the English words (and the server's failure line); the button says them in the request's language


def not_used_html(snap: dict[str, Any]) -> str:
    """The one plain line the page shows instead of cards and a table when the board uses no CI runners: none listed in [runners] repos (or no [runners] table), or a clean read that
    found none. "" when there is something to draw."""
    if not enabled():
        return f'<p class="sub rnotused" role="status">{_e(_i18n.t("runners.not_used"))}</p>'
    if unused(snap):
        return f'<p class="sub rnotused" role="status">{_e(_i18n.t("runners.none_listed"))}</p>'
    return ""


def _when(t: float, now: float) -> str:
    """A time in the board's zone: the clock time for today, with the date before it for an older one."""
    import datetime as dt
    d = dt.datetime.fromtimestamp(t, _cfg.tz())
    fmt = "%H:%M" if d.date() == dt.datetime.fromtimestamp(now, _cfg.tz()).date() else "%m-%d %H:%M"
    return f"{d.strftime(fmt)} {_cfg.tz_abbr()}"


def route_html(snap: dict[str, Any], now: float) -> str:
    """One line per repo that [runners] route_var is read for: where its heavy jobs run now (local or GitHub-hosted, with the variable's labels), when the variable last changed and when it was read. The first
    line carries the "?" that says what the variable is. A variable that could not be read is the error line above, not a line here."""
    out = []
    for repo, r in (snap.get("route") or {}).items():
        if not r.get("ok"):
            continue
        where = _i18n.t("runners.route.local" if r["local"] else "runners.route.hosted")
        at = " · " + _i18n.t("runners.route.changed", at=_when(r["changed"], now)) if r.get("changed") else ""
        if r.get("read"):
            at += " · " + _i18n.t("runners.vars.read_at", at=_when(r["read"], now))
        tip = _xp.explain("runners-route", _i18n.t("runners.route.about", var=r["var"]), _i18n.t("runners.route.what")) if not out else ""
        out.append(f'<p class="rroute {"loc" if r["local"] else "host"}"><span>{_e(_i18n.t("runners.route.line", repo=repo, where=where))} <span class="rlab">({_e(", ".join(r["value"]))})</span>{_e(at)}</span>{tip}</p>')
    return "".join(out)


def _kst(t: float) -> str:
    """A time a person reads, always in Korea time: "Wed Dec 16th 22:05 KST"."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    d = dt.datetime.fromtimestamp(t, ZoneInfo("Asia/Seoul"))
    return f"{d.strftime('%a %b')} {d.day}{_datewords.ordinal(d.day)} {d.strftime('%H:%M')} KST"


def vars_html(snap: dict[str, Any], now: float) -> str:
    """The router's four variables per repo, read live (runners.py vars_live): the value and when it was set, "not set" for one that does not exist, the error class for a read that failed.
    A phone stacks each repo's cells under its name (_CSS), where `data-var` names each one in place of the column head."""
    live = snap.get("vars") or {}
    if not live:
        return ""
    names = list(ROUTER_VARS)
    body = []
    for repo, row in live.items():
        cells = []
        for n in names:
            a = row.get(n) or {}
            var = f'data-var="{_e(n)}"'
            if not a.get("ok"):
                cells.append(f'<td class="rverr" {var}>{_e(_i18n.t("runners.vars.error", cls=a.get("error") or "unknown"))}</td>')
            elif not a.get("set"):
                cells.append(f'<td class="rvnone" {var}>{_e(_i18n.t("runners.vars.not_set"))}</td>')
            else:
                when = _i18n.t("runners.vars.set_at", at=_kst(a["changed"])) if a.get("changed") else ""
                cells.append(f'<td {var}><span class="rlab">{_e(a.get("value") or "")}</span><br><span class="sub">{_e(when)}</span></td>')
        reads = [a["read"] for n in names if (a := row.get(n) or {}).get("read")]
        read = f'<br><span class="sub">{_e(_i18n.t("runners.vars.read_at", at=_when(min(reads), now)))}</span>' if reads else ""      # the oldest of the row: a kept answer is older than its neighbours
        body.append(f'<tr><th scope="row">{_e(repo)}{read}</th>{"".join(cells)}</tr>')
    cols = "".join(f'<th scope="col">{_e(n)}</th>' for n in names)
    return (f'<h2>{_e(_i18n.t("runners.vars.heading"))}</h2>'
            f'<table class="rrec rvars"><thead><tr><th scope="col"><span class="sr">{_e(_i18n.t("runners.vars.col.repo"))}</span></th>{cols}</tr></thead><tbody>{"".join(body)}</tbody></table>')


def jobs_note(snap: dict[str, Any], now: float) -> str:
    """The one quiet grey line when a running job shown is the last good read (GitHub did not answer for the jobs): how long ago it was read. The red line comes only after minutes of failed reads."""
    reads = [float(x["job"]["read"]) for x in snap.get("runners") or [] if x.get("job") and x["job"].get("read")]
    if not reads:
        return ""
    line = _e(_i18n.t("runners.jobs.late", ago="\x01")).replace("\x01", with_since("runners.ago", min(reads), now))
    return f'<p class="sub rrecnote" role="status">{line}</p>'


def recent_note(snap: dict[str, Any], now: float) -> str:
    """The one quiet grey line when the recent jobs are not all fresh: a table kept from an earlier read, or one made without a run GitHub did not answer for, or none read yet. It says nothing is
    wrong with the runners; the red error line is for a missing permission only."""
    rs = [r for r in (snap.get("recent") or {}).values() if isinstance(r, dict)]
    old = [r for r in rs if r.get("ok") and r.get("runs") and (r.get("late") or r.get("skipped"))]
    if old:
        at = min(float(r.get("at") or snap.get("ts") or 0) for r in old)
        return f'<p class="sub rrecnote" role="status">{_e(_i18n.t("runners.recent.late", at=_when(at, now)))}</p>'
    if any(not r.get("ok") and r.get("soft") for r in rs):
        return f'<p class="sub rrecnote" role="status">{_e(_i18n.t("runners.recent.none"))}</p>'
    return ""


def recent_html(snap: dict[str, Any], now: float | None = None) -> str:
    """The recent jobs: per repo, a row for the jobs that ran on local runners and one for those on GitHub-hosted ones (runners.py _read_recent): how many, the median and the longest queue
    wait of those that started, and how many wait now. The heading carries the "?" that says what the numbers are."""
    recs = {k: v for k, v in (snap.get("recent") or {}).items() if v.get("ok") and v.get("runs")}      # a repo with no run yet has nothing to split
    now = _now() if now is None else now
    note = recent_note(snap, now)
    if not recs:
        return note
    many = len(recs) > 1
    body = []
    for repo, r in recs.items():
        for side in ("local", "hosted"):
            s = r[side]
            name = _i18n.t("runners.recent." + side)
            lab = f"{repo} · {name}" if many else name
            cells = [str(s["jobs"]), _dur(s["median"]) if s["started"] else "–", _dur(s["longest"]) if s["started"] else "–",
                     _i18n.t("runners.recent.waiting_cell", n=s["waiting"], dur=_dur(s["waiting_longest"])) if s["waiting"] else "0"]
            body.append(f'<tr class="{side}"><th scope="row">{_e(lab)}</th>' + "".join(f"<td>{_e(c)}</td>" for c in cells) + "</tr>")
    runs = max(r["runs"] for r in recs.values())
    tip = _xp.explain("runners-recent", _i18n.t("runners.recent.about", n=runs), _i18n.t("runners.recent.heading"))
    cols = "".join(f'<th scope="col">{_e(_i18n.t("runners.recent.col." + k))}</th>' for k in ("jobs", "median", "longest", "waiting"))
    return (_xp.head(f'<h2>{_e(_i18n.t("runners.recent.heading"))}</h2>', tip)
            + f'<table class="rrec"><thead><tr><th scope="col"><span class="sr">{_e(_i18n.t("runners.recent.col.where"))}</span></th>{cols}</tr></thead><tbody>{"".join(body)}</tbody></table>' + note)


GRAPH_FEW = 3          # a day with fewer items than this is a hollow dot: its median says little
GRAPH_CLIP = 3         # the graph's top is at most this many times the middle day's median; a day above it is drawn at the top edge


def graph_top(series: dict[str, Any]) -> float:
    """The top of the y axis, one for every card so their heights compare: the highest daily median, or GRAPH_CLIP times the middle one when that is lower (one bad day then does not flatten the rest)."""
    xs = [d["median"] for s in series.values() for d in s["days"] if d["n"]]
    return max(1.0, min(max(xs), GRAPH_CLIP * quantile(xs, 0.5))) if xs else 1.0


def _graph(days: list[dict[str, Any]], top: float) -> str:
    """The daily median, one column per day: a day without items is a gap."""
    points = []
    for d in days:
        date = _day(d["date"])
        if not d["n"]:
            points.append((None, _i18n.t("runners.decision.day_none", date=date), ""))
            continue
        tip = _i18n.t("runners.decision.day_one" if d["n"] == 1 else "runners.decision.day_many", date=date, median=duration(d["median"]), n=d["n"])
        cls = " ".join(c for c, on in (("few", d["n"] < GRAPH_FEW), ("clip", d["median"] > top)) if on)
        points.append((min(d["median"] / top, 1.0), tip, cls))
    return _plot(points, _day(days[0]["date"]), _i18n.t("runners.decision.graph_top", top=duration(top)), _day(days[-1]["date"]))


def _day(date: str) -> str:
    return f'{int(date[5:7])}/{int(date[8:])}'


def _plot(points: list[tuple[float | None, str, str]], first: str, top: str, last: str) -> str:
    """The graph itself, one column per (height 0..1 or None for a gap, the day's words, the dot's classes): a line between neighbouring days, a dot per day, the day's words on hover or tap (`title`)."""
    path, pen, cols = [], False, []
    for i, (h, tip, cls) in enumerate(points):
        dot = ""
        if h is None:
            pen = False
        else:
            path.append(f'{"L" if pen else "M"}{i * 10 + 5} {100 - h * 100:.1f}')
            pen = True
            dot = f'<i class="{cls}" style="bottom:{h * 100:.1f}%"></i>'
        cols.append(f'<div role="img" aria-label="{_e(tip)}" title="{_e(tip)}">{dot}</div>')
    return (f'<div class="dg"><div class="dgx"><i>{_e(first)}</i><i>{_e(top)}</i><i>{_e(last)}</i></div>'
            f'<div class="dgp"><svg viewBox="0 0 {len(points) * 10} 100" preserveAspectRatio="none" aria-hidden="true"><path d="{"".join(path)}"/></svg><div class="dgc">{"".join(cols)}</div></div></div>')


def _pace_card(label: str, dates: list[str], counts: list[int], today: dt.date) -> str:
    """One count per day for the days ending `today`, which is not over: its dot is hollow and the figure says "so far". `dates` and `counts` are the last hourly count's and can end before `today` (just after
    midnight): a day it did not reach is a gap, "—", never another day's figure."""
    known = dict(zip(dates, counts, strict=True))
    dates = [(today - dt.timedelta(days=i)).isoformat() for i in range(len(dates) - 1, -1, -1)]
    counts = [known.get(d, "—") for d in dates]
    top = max([1, *(n for n in counts if n != "—")])
    points = []
    for i, (date, n) in enumerate(zip(dates, counts, strict=True)):
        last = i == len(dates) - 1
        tip = _i18n.t("runners.pace.day_today" if last else "runners.pace.day", date=_day(date), n=n)
        points.append((None if n == "—" else n / top, tip, "few" if last else ""))
    figures = (f'<div class="dnum"><b>{counts[-1]}</b><em class="dvs">{_e(_i18n.t("runners.pace.today"))}</em></div>'
               f'<span>{_e(_i18n.t("runners.pace.yesterday", n=counts[-2]))}</span>')
    graph = _plot(points, _day(dates[0]), _i18n.t("runners.decision.graph_top", top=top), _i18n.t("runners.pace.today_end", date=_day(dates[-1])))
    return f'<div class="rcard"><span>{_e(label)}</span>{figures}{graph}</div>'


def pace_html(viewer: str, now: float) -> str:
    """Merged pull requests and completed items per day, under the decision cards, out of the same kept record (service/decision_figure.py) and over the same boards; nothing is counted here.
    The "?" says which repositories and boards are counted. "" when the server counts none, or the viewer is on none of the counted boards."""
    kept = _figure.read()
    if kept is None:
        return ""
    d = _figure.seen_by(kept, viewer)
    p = d and d.get("pace")
    if not p:
        return ""
    said = [_i18n.t("runners.pace.about_repos", repos=", ".join(p["repos"]))] if p["repos"] else []
    if p["no_repos"]:
        said.append(_i18n.t("runners.pace.no_repos", repos=", ".join(p["no_repos"])))
    if p["boards"]:
        said.append(_i18n.t("runners.pace.about_boards", boards=", ".join(p["boards"])))
    if p["unread"]:
        said.append(_i18n.t("runners.pace.unread", boards=", ".join(p["unread"])))
    if p["left_out"]:
        said.append(_i18n.t("runners.decision.left_out", n=p["left_out"]))
    said.append(_i18n.t("runners.pace.counted_at", when=dt.datetime.fromtimestamp(d["generated"], _cfg.tz()).strftime("%Y-%m-%d %H:%M")))
    title = _i18n.t("runners.pace.heading")
    head = _xp.head(f'<h2>{_e(title)}</h2>', _xp.explain("runners-pace", " ".join(said), title))
    if _figure.stale(d, now):
        head += f'<p class="sub rstale" role="status">{_e(_i18n.t("runners.stale", when=dt.datetime.fromtimestamp(d["generated"], _cfg.tz()).strftime("%Y-%m-%d %H:%M")))}</p>'
    today = dt.datetime.fromtimestamp(now, _cfg.tz()).date()
    cards = [_pace_card(_i18n.t("runners.pace." + k), p["dates"], p[k], today) for k in ("merged", "items") if p[k] is not None]
    return head + f'<div class="dcards dpace">{"".join(cards)}</div>'


def _versus(median: float | None, week: float | None) -> str:
    """Whether the card's figure is higher or lower than the median of the last 7 days, as the two read on the page; "" with either missing."""
    if median is None or week is None:
        return ""
    way = "same" if duration(median) == duration(week) else "higher" if median > week else "lower"
    return f'<em class="dvs {way}">{_e(_i18n.t("runners.decision." + way, median=duration(week)))}</em>'


def figure_html(viewer: str, now: float) -> str:
    """The decision-to-live cards at the top of the page, one per repository, from the record the server last counted (service/decision_figure.py), over the boards `viewer` (their sign-in
    address) is a member of; nothing is counted here. "" when the server counts none, or the viewer is on none of the counted boards."""
    kept = _figure.read()
    if kept is None and not _figure.ACTIVE:
        return ""
    d = None
    if kept is not None:
        d = _figure.seen_by(kept, viewer)
        if d is None:
            return ""
    title = _i18n.t("runners.decision.heading_hours", hours=PAGE_HOURS)
    tip = _xp.explain("runners-decision", _i18n.t("runners.decision.about_hours", hours=PAGE_HOURS) + " " + _i18n.t("runners.decision.about_graph"), title)
    head = _xp.head(f'<h2>{_e(title)}</h2>', tip)
    if d is None:
        return head + f'<p class="sub" role="status">{_e(_i18n.t("runners.decision.counting"))}</p>'
    if _figure.stale(d, now):
        when = dt.datetime.fromtimestamp(d["generated"], _cfg.tz()).strftime("%Y-%m-%d %H:%M")
        head += f'<p class="sub rstale" role="status">{_e(_i18n.t("runners.stale", when=when))}</p>'
    cards = []
    top = graph_top(d["series"])
    for r in d["repos"]:
        second = _i18n.t("runners.decision.p90_one", p90=r["p90_text"], n=r["n"]) if r["n"] == 1 else _i18n.t("runners.decision.p90_many", p90=r["p90_text"], n=r["n"])
        series = d["series"][r["repo"]]
        figures = f'<div class="dnum"><b>{_e(r["median_text"])}</b>{_versus(r["median"], series["week"])}</div><span>{_e(second)}</span>' if r["n"] else f'<span>{_e(_i18n.t("runners.decision.card_none", hours=PAGE_HOURS))}</span>'
        cards.append(f'<div class="rcard"><span>{_e(_i18n.t("runners.decision.card_hours", repo=r["name"], hours=PAGE_HOURS))}</span>{figures}{_graph(series["days"], top)}</div>')
    empty = "runners.decision.unreadable" if d["left_out"] or d["unread"] else "runners.decision.none_hours"
    out = [head, f'<div class="dcards">{"".join(cards)}</div>' if cards else f'<p class="sub">{_e(_i18n.t(empty, hours=PAGE_HOURS))}</p>']
    if d["unrecorded"]:
        out.append(f'<p class="sub dref">{_e(_i18n.t("runners.decision.unrecorded", repos=", ".join(d["unrecorded"])))}</p>')
    lines = []
    merged = " · ".join(f"{r['name']} {r['merged']}" for r in d["repos"] if r["merged"] is not None)
    if merged:
        lines.append(_i18n.t("runners.decision.live_hours", hours=PAGE_HOURS, list=merged))
    opened = " · ".join(_i18n.t("runners.decision.open_board", board=o["board"], n=o["n"], median=o["median_text"], oldest=o["oldest_text"]) for o in d["open"])
    if opened:
        lines.append(_i18n.t("runners.decision.open", list=opened))
    if lines:
        ref = _xp.explain("runners-decision-ref", _i18n.t("runners.decision.ref_about_hours", hours=PAGE_HOURS), _i18n.t("runners.decision.ref_what"))
        out.append(f'<div class="dref"><p class="sub">{"<br>".join(_e(x) for x in lines)}</p>{ref}</div>')
    if d["unread"]:     # the names alone: a reason can carry a path of the machine
        out.append(f'<p class="sub dref">{_e(_i18n.t("runners.decision.unread", boards=", ".join(x.split(":")[0] for x in d["unread"])))}</p>')
    if d["left_out"]:
        out.append(f'<p class="sub dref">{_e(_i18n.t("runners.decision.left_out", n=d["left_out"]))}</p>')
    return "".join(out)


def table_html(snap: dict[str, Any], now: float | None = None, token: Any = None, viewer: str | None = None) -> str:
    """Everything the page swaps when it changes: the decision-to-live cards, the as-of line, the errors, the count cards, the machines' table. `token` (server.py) makes a box's form token; None draws no button.
    `viewer` is the sign-in address the cards are drawn for; None draws no cards. Escapes everything it draws."""
    now = _now() if now is None else now
    top = "" if viewer is None else figure_html(viewer, now) + pace_html(viewer, now)
    note = not_used_html(snap)
    if note:
        return top + note
    if snap.get("pending"):
        return top + pending_html()
    cols = _columns(snap)
    boxes = _machines(snap["runners"])
    swm = snap.get("switch") or {}
    out = [top, asof_html(snap, now)]
    for key, msg in snap["errors"].items():
        if key == "held":
            out.append(f'<p class="rhold rstale" role="status">{_e(_i18n.t("runners.held"))}</p>')
            continue
        said = _HELD_AGE.sub(lambda m: since(snap["ts"], now), _e(msg))      # how old the runners shown are (runners.py _keep_last) counts on in the open page
        out.append(f'<p class="rerr" role="alert">{said if key.startswith(("org:", "route:", "recent:")) else _i18n.t("runners.gh_error", msg=said)}</p>')
    out.append(jobs_note(snap, now))
    out.append(_cards(tally(snap)))
    out.append(route_html(snap, now) + vars_html(snap, now) + recent_html(snap, now))
    failed = snap.get("failed") or []
    body = []
    for b in boxes:
        mine = sorted((x for x in snap["runners"] if x["box"] == b), key=lambda x: (cols.index(x["repo"]) if x["repo"] in cols else len(cols), _natural(x["name"])))
        sw = swm.get(b) or {"ok": False, "why": "unread"}
        state, scls, dim = _machine_state(mine, sw)
        lis = [_li(x, now, _tag(x["repo"]) if len(cols) > 1 else "") for x in mine]
        for r in cols:                                   # a list GitHub could not give: its runners on this machine are unknown, said once on the row
            if (r in failed or (r.endswith(ORG_MARK) and "org:" + r[:-len(ORG_MARK)] in failed)) and not any(x["repo"] == r for x in mine):
                lis.append(f'<li class="rnone">{_i18n.t("runners.unknown_gh", repo=_e(_tag(r)))}</li>')
        cell = '<ul class="rl">' + "".join(lis) + "</ul>" if lis else f'<span class="rnone">{_e(_i18n.t("runners.no_runners"))}</span>'
        body.append(f'<tr class="{"isoff" if dim else ""}"><th scope="row"><div class="mname">{_e(b)}</div><div class="mstate {scls}">{state}</div>{"" if retired(snap["runners"], b) else _buttons(b, sw, token)}</th><td>{cell}</td></tr>')
    body.append(_hosted.hosted_rows(snap, now))
    out.append(f'<table class="rtab"><colgroup><col class="m"><col></colgroup><thead><tr><th scope="col">{_e(_i18n.t("runners.col.machine"))}</th><th scope="col">{_e(_i18n.t("runners.col.runners"))}</th></tr></thead><tbody>{"".join(body)}</tbody></table>')
    return "".join(out)


def data(snap: dict[str, Any], now: float | None = None, token: Any = None, viewer: str | None = None) -> dict[str, Any]:
    now = _now() if now is None else now
    rs = [{"name": x["name"], "repo": x["repo"], "box": x["box"], "state": x["state"], "reason": x["reason"], "kind": x["kind"], "disabled": bool(x.get("disabled")),
           "job": None if not x["job"] else {**x["job"], "elapsed_s": int(now - x["job"]["started"]) if x["job"]["started"] else None}} for x in snap["runners"]]
    sw = {b: ({"mode": s["mode"]} if s.get("ok") else {"mode": ""}) for b, s in (snap.get("switch") or {}).items()}
    return {"ts": int(snap["ts"]), "stale": bool(snap.get("stale")), "refreshing": bool(snap.get("refreshing")), "pending": bool(snap.get("pending")), "errors": snap["errors"], "counts": tally(snap), "switch": sw, "runners": rs, "route": snap.get("route") or {}, "vars": snap.get("vars") or {}, "recent": snap.get("recent") or {}, **({"hosted": snap["hosted"]} if snap.get("hosted") else {}), "v": version(snap), "html": table_html(snap, now, token, viewer)}


# What moves on its own in the drawn table: the as-of line, a counted age, an age written into a stored reason or error line. The rest is what a change is told from.
_HELD_AGE = re.compile(r"(?<=\(showing the runners read )[0-9hms ]+(?= ago\))")
_MOVING = (re.compile(r'<p class="sub rasof"[^>]*>.*?</p>', re.S), re.compile(r'(?<=<span class="since" )data-since="\d+">[^<]*(?=</span>)'),
           re.compile(r"(?<=offline for )[0-9hms ]+"), re.compile(r"(?<= read )[0-9hms ]+(?= ago)"))


def version(snap: dict[str, Any]) -> str:
    """A short name for what the table shows: the same while only the clock and the time of the read have moved."""
    s = table_html(snap, snap.get("ts") or 0)      # no viewer: the stream is one for every open page, so the figure is told by its count's time
    kept = _figure.read()
    s += f'{kept["generated"]}{_figure.stale(kept, _now())}' if kept else str(_figure.ACTIVE)
    for rx in _MOVING:
        s = rx.sub("", s)
    return hashlib.sha256((s + ("!" if snap.get("stale") else "")).encode("utf-8", "replace")).hexdigest()[:16]


def live_state(snap: dict[str, Any], now: float | None = None) -> tuple[Any, dict[str, Any]]:
    """What the page's stream compares and sends (web/live.py): the table's version and the as-of line of the read. `refreshing` is left out, a rebuild starting or ending is no change."""
    now = _now() if now is None else now
    d = {"v": version(snap), "ts": int(snap.get("ts") or 0), "stale": bool(snap.get("stale")), "now": int(now),
         "asof": "" if snap.get("pending") or not enabled() else asof_html({**snap, "refreshing": False}, now)}
    return (d["v"], d["ts"], d["stale"]), d


_CSS = """
.rcards{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:12px 0 16px}
.rcard{display:flex;flex-direction:column;min-width:0;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card)}
.rcard b{font-size:24px;line-height:1.1;font-variant-numeric:tabular-nums}.rcard span{font-size:12px;color:var(--mut);margin-top:2px}
.rcard.zero b{color:var(--mut)}.rcard.run b{color:var(--run)}.rcard.idle b{color:var(--ok)}.rcard.off b{color:var(--warn)}.rcard.bad{border-color:var(--p1)}.rcard.bad b,.rcard.bad span{color:var(--p1)}
.dcards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:12px 0 8px}.dcards .rcard b{font-size:32px;margin-top:4px}.dcards span{overflow-wrap:anywhere}
.dnum{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 8px}.dvs{font-size:12px;font-style:normal;color:var(--mut)}.dvs.higher{color:var(--warn);font-weight:600}.dvs.lower{color:var(--ok);font-weight:600}
.dg{margin-top:8px}.dgx{display:flex;justify-content:space-between;font-size:11px;color:var(--mut)}.dgx i{font-style:normal}
.dgp{position:relative;height:56px;margin:5px 0 4px;border-bottom:1px solid var(--line);border-top:1px dashed var(--line)}
.dgp svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}.dgp path{fill:none;stroke:var(--acc);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round}
.dgc{position:absolute;inset:0;display:flex}.dgc>div{position:relative;flex:1;min-width:0}
.dgc i{position:absolute;left:50%;width:7px;height:7px;box-sizing:border-box;border:1.5px solid var(--acc);border-radius:50%;background:var(--acc);transform:translate(-50%,50%)}
.dgc i.few{background:var(--card)}.dgc i.clip{width:9px;height:9px;border-radius:0;background:var(--acc);clip-path:polygon(50% 0,100% 100%,0 100%)}
@media(max-width:600px){.dcards{grid-template-columns:minmax(0,1fr)}}
.dref{display:flex;align-items:flex-start;gap:4px;margin:0 0 8px;overflow-wrap:anywhere}.dref p{margin:0}p.dref{display:block}
.rtab{width:100%;table-layout:fixed;border-collapse:collapse;margin:0 0 12px;font-size:14px}.rtab th,.rtab td{border:1px solid var(--line);padding:10px 12px;text-align:left;vertical-align:top}
.rtab thead th{background:var(--card);font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);font-weight:600}.rtab col.m{width:168px}
.rtab tbody th{background:var(--card);font-weight:400}.mname{font-weight:700;font-size:15px;overflow-wrap:anywhere}
.mstate{font-size:12.5px;color:var(--mut);margin:2px 0 8px}.mstate .on{color:var(--ok);font-weight:600}.mstate .offw{color:var(--warn);font-weight:600}
.mstate.unreachable .offw{color:var(--p1)}form.mact{display:inline-block;margin:0 6px 0 0}form.mact .b{min-width:88px}
.rl{list-style:none;margin:0;padding:0;columns:2 340px;column-gap:24px}
.rl li{break-inside:avoid;margin:0 0 2px;padding:3px 0;line-height:1.4;min-width:0;overflow-wrap:anywhere}.rname{font-weight:600}
.rdot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px;background:var(--mut);vertical-align:1px}
.rn.idle .rdot{background:var(--ok)}.rn.running .rdot{background:var(--run)}.rn.off .rdot,.rn.offline .rdot{background:transparent;border:2px solid var(--mut);box-sizing:border-box}
.rn.fault .rdot{background:var(--p1)}.rn.fault{color:var(--p1)}.rn.fault .rst,.rn.fault .rwhy{font-weight:700}
.rst{color:var(--mut)}.rn.running .rst{color:var(--run)}.rn.idle .rst{color:var(--ok)}.rn.fault .rst{color:var(--p1)}
.rtag{color:var(--mut);font-size:12px;border:1px solid var(--line);border-radius:4px;padding:0 4px}
.rroute{display:flex;flex-wrap:wrap;align-items:center;gap:0 4px;margin:4px 0;font-size:14px;overflow-wrap:anywhere}.rroute.loc>span:first-child{color:var(--ok)}.rlab{color:var(--mut)}
.rrec{width:100%;border-collapse:collapse;margin:0 0 12px;font-size:14px;font-variant-numeric:tabular-nums}.rrec th,.rrec td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
.rrec thead th{background:var(--card);font-size:12px;color:var(--mut);font-weight:600}.rrec tbody th{background:var(--card);font-weight:600;overflow-wrap:anywhere}
tr.isoff td{opacity:.6}#rn-body[data-stale]{opacity:.55}.rstale,.rstale-js{color:var(--warn);font-weight:600;margin:6px 0}.rstale-js{display:none}.rstale-js.on{display:block}
.rjob{display:flex;min-width:0;white-space:nowrap}.rwhat{min-width:0;overflow:hidden;text-overflow:ellipsis}.rtail{flex:none;white-space:pre}
.rwhy,.rjob,.rnone{color:var(--mut)}.rlost{color:var(--warn);font-weight:600}.rjob a{color:var(--acc)}.rnone{font-style:italic}.rerr{color:var(--p1);font-weight:600}.rasof{margin:2px 0 0}
#rn-result{margin:8px 0 0;white-space:pre-line;min-height:0}#rn-result.ok{color:var(--ok);font-weight:600}#rn-result.err{color:var(--p1);font-weight:600}
@media(max-width:600px){.rrec th,.rrec td{padding:5px 6px;font-size:13px}.rcards{grid-template-columns:repeat(3,minmax(0,1fr))}.rtab,.rtab thead,.rtab tbody,.rtab tr,.rtab th,.rtab td{display:block}.rtab thead,.rtab colgroup{display:none}
.rtab tbody th{border-bottom:0;display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px}.mstate{margin:0}.rtab tbody th form.mact{margin:0 0 0 auto}
.rvars,.rvars thead,.rvars tbody,.rvars tr,.rvars th,.rvars td{display:block}.rvars thead{display:none}.rvars tr{margin:0 0 8px}.rvars td{border-top:0;overflow-wrap:anywhere}.rvars td::before{content:attr(data-var);display:block;font-size:12px;font-weight:600;color:var(--mut)}}
"""
_JS = """<script>""" + _live.WATCH_JS.replace("%", "%%") + """
(function(){var box=document.getElementById('rn-body'),note=document.getElementById('rn-note'),res=document.getElementById('rn-result'),TZ=%s,last=+box.getAttribute('data-ts')||0,busy=false,gone=false,shown=null,V=box.getAttribute('data-v')||'',skew=(+box.getAttribute('data-now')||Date.now()/1000)-Date.now()/1000,W=null;
function hm(t){try{return new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:TZ}).format(new Date(t*1000))}catch(e){return new Date(t*1000).toTimeString().slice(0,5)}}
function bad(why){if(why==='login'||!last||Date.now()/1000-last>600)box.setAttribute('data-stale','1');else box.removeAttribute('data-stale');note.textContent=why==='login'?SST('js.runners.stale_login'):SST('js.runners.stale_since',{time:hm(last),tz:%s});note.className='rstale-js on'}
function mark(d){last=d.ts;box.setAttribute('data-ts',d.ts);if(d.stale)box.setAttribute('data-stale','1');else box.removeAttribute('data-stale');note.className='rstale-js'}
function dr(s){s=Math.max(0,Math.floor(s));if(s<60)return SST('js.runners.dur_s',{n:s});var m=Math.floor(s/60);return m<60?SST('js.runners.dur_m',{n:m}):SST('js.runners.dur_hm',{h:Math.floor(m/60),m:('0'+m%%60).slice(-2)})}
function count(){var n=Date.now()/1000+skew;box.querySelectorAll('[data-since]').forEach(function(e){var s=n-e.getAttribute('data-since'),t=dr(s);if(e.textContent!==t)e.textContent=t;if(s>=5&&e.parentNode.className==='rago')e.parentNode.hidden=false})}
function live(d){skew=d.now-Date.now()/1000;if(d.v!==V){load();return}var moved=d.ts!==last;mark(d);var p=box.querySelector('.rasof');if(moved&&p&&d.asof){var x=document.createElement('div');x.innerHTML=d.asof;p.parentNode.replaceChild(x.firstChild,p);count()}}
function load(){if(busy||gone)return;busy=true;var ac=window.AbortController?new AbortController():null,tm=setTimeout(function(){if(ac)ac.abort();busy=false},15000);
fetch('@RUNNERS_JSON@',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'},signal:ac?ac.signal:undefined})
.then(function(r){if(r.status===401)throw 'login';if(!r.ok)throw 'http';if((r.headers.get('content-type')||'').indexOf('json')<0)throw 'login';return r.json()})
.then(function(d){if(d.html!==shown){var y=window.scrollY;box.innerHTML=d.html;shown=d.html;if(window.scrollY!==y)window.scrollTo(0,y)}V=d.v;mark(d);count()})
.catch(function(e){if(e==='login'){gone=true;if(W)W.stop()}bad(e==='login'?'login':'net')}).then(function(){clearTimeout(tm);busy=false})}
function show(t,ok){res.textContent=t;res.className=t?(ok?'ok':'err'):''}
document.addEventListener('submit',function(e){var f=e.target;if(!f.classList||!f.classList.contains('mact'))return;e.preventDefault();
var b=f.querySelector('button'),was=b.textContent,off=f.elements['act'].value==='off',ac=window.AbortController?new AbortController():null,tm=setTimeout(function(){if(ac)ac.abort()},150000);
b.disabled=true;b.textContent=SST(off?'js.runners.disabling':'js.runners.enabling');show('',true);
fetch(f.getAttribute('action'),{method:'POST',credentials:'same-origin',headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(new FormData(f)).toString(),signal:ac?ac.signal:undefined})
.then(function(r){return r.text().then(function(t){var d=null;try{d=JSON.parse(t)}catch(x){}return {ok:!!(r.ok&&d&&d.ok),text:d&&d.text?d.text:(t||SST('js.runners.failed',{status:r.status}))}})})
.catch(function(){return {ok:false,text:SST('js.runners.no_answer')}})
.then(function(o){clearTimeout(tm);show(o.text,o.ok);b.disabled=false;b.textContent=was;busy=false;load()})});
W=ssWatch('@LIVE@',live,function(){load()});count();
setInterval(function(){if(!document.hidden)count()},1000);document.addEventListener('visibilitychange',function(){if(!document.hidden)count()})})();</script>"""


def script(json_at: str, live_at: str) -> str:
    """The refresh script that reads `json_at` and watches `live_at`, with the instance's zone (web/page_assets.py lists the same text as a file)."""
    return _JS.replace("@RUNNERS_JSON@", json_at).replace("@LIVE@", live_at) % (json.dumps(str(_cfg.get("instance", "timezone") or "UTC")), json.dumps(_cfg.tz_abbr()))


def page_html(board: Any, snap: dict[str, Any], token: Any = None, viewer: str | None = None) -> str:
    """The CI runners page in the board's chrome (as the search page draws it): the side panel, the table and the refresh script, under the account's header (title, no board's count cards, no chips: it is an account page that belongs to no board;
    a server with no shell keeps the board's own header)."""
    from stackshot.web.ui import render as R
    font_css = str(_cfg.get("instance", "font_css") or "")
    title = _e(_i18n.t("runners.title", site="\x01")).replace("\x01", board.account_site())      # the site slot is filled after the escape: account_site is escaped already
    heading = f'<h1>{_e(_i18n.t("runners.heading"))}</h1>'
    if not not_used_html(snap):      # a board with no runners has the one line of the body and nothing to explain
        about = _i18n.t("runners.sub", org=_org_phrase(snap)) + " " + _i18n.t("runners.live")
        heading = _xp.head(heading, _xp.explain("runners", about, _i18n.t("runners.heading")))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{title}</title>'
            f'<link rel="icon" href="{R.icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{_e(font_css)}">' if font_css else "")
            + R._THEME_HEAD + R._FOLD_HEAD + R._APP_HEAD + f'<style>{board._css()}{_CSS}{_hosted_css()}</style></head>{R._frame_open()}{board.account_header()}'
            f'{heading}'
            f'<p id="rn-note" class="rstale-js" role="status"></p><p id="rn-result" role="status" aria-live="polite"></p>'
            f'<div id="rn-body" data-v="{version(snap)}" data-now="{int(_now())}" data-ts="{int(snap["ts"])}"{" data-stale=\"1\"" if snap.get("stale") else ""}>{table_html(snap, token=token, viewer=viewer)}</div></main>' + board.panel_tail()
            + script(R._at("/runners.json"), R._at("/runners.json?live=1")) + R._FAB_PAIR + R._THEME_JS + R._RELOAD_JS + R._TOTOP_JS + R._BFCACHE_JS + '</body></html>')


def _hosted_css() -> str:
    return _hosted.CSS


def _org_phrase(snap: dict[str, Any]) -> str:
    """"<login> org" when the runners are an organization's shared ones, else "repos' own list": the subtitle names whose runners these are."""
    orgs = sorted({x["repo"][:-len(ORG_MARK)] for x in snap.get("runners") or [] if x["repo"].endswith(ORG_MARK)})
    return _i18n.t("runners.org_one", login=orgs[0]) if len(orgs) == 1 else _i18n.t("runners.org_own")
