"""releasing.py — which pull requests are in the release script's queue, for the redesigned pages' "Queued for release" label.

The signal is release.sh's own transient unit, and on a server box that release.sh does not run on ([release] deploy_ssh) what the release itself tells this box (core/release_running.py: an entry it writes here while it
runs and marks ended as it exits, which counts for 5 minutes after the last write, so a release that died holds nothing for long). A group release has one unit, and one entry, under its first pull request. `release.sh <pr>` (and each release the queue starts) runs `release.sh --run <pr>` as the user unit
stackshot-release-<pr>.service and it stays until that release ends (a deploy and main's run after it, a failure, a stop): waiting for the update lock,
for its checks, for the deploy lock, for main's run. So "a release for this PR is started and has not ended" is "that unit is active", one `systemctl
--user list-units` call: no GitHub call. (The queue file, <state>/releases/queue, lists PRs that may not have started yet, so it is not the
signal; a PR that is only listed there has no unit and stays where it was.) The units are release.sh's for this repository, so a pull request of another
repository with the same number does not count: an anchor names its repository, and only this checkout's counts (own_repo).

An item is linked to a pull request three ways, any one is enough (Board.queued_release_ids reads the first from the anchors of every project's page, the others from the item):
  1. an anchor scoped to the item that is the PR's URL;
  2. an open step's proof (metadata.step_proof) naming pr_released or pr_merged of the PR;
  3. an open step's words (next or checklist) that link the PR's URL or say "PR #N" / "PR N" / "pull request #N", or the status line of an open step (its work line) that does. Done and dropped steps and the description do not count: they say what was, not what is next.
So a builder's step "release [PR #12](…)" puts its item in the section while PR #12's release runs, with no anchor needed.

A card there says the stage its release is in and the time in that stage (Board.release_stage; core/release_stage.py reads it from the release's log). Where the log does not say, the card says it is in the release queue and counts from
when its release started: the unit's ActiveEnterTimestamp (one `systemctl --user show` call over the active units) or, for a release another box told this one, when that
box first told it (core/release_running.py started()); an item linked to several running releases counts from the earliest; a start that cannot be read leaves the card with the item's own age, as before.

Read once per page render (Board.queued_release_ids); an answer that cannot be had (no systemctl, no user bus, a timeout) is "nothing queued" from the units here, and what a release box told this box is read
from files: a page never fails or waits on it."""
from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

from stackshot import paths as _paths
from stackshot.core import config as _cfg
from stackshot.core import release_running as _told   # the releases another box says it runs
from stackshot.core import release_stage as _rs       # the stage a release is in, from its log
from stackshot.model import step_proof as _sp   # a step's stored proof ("pr_released owner/repo#n") and the kinds of event it names
from stackshot.model import steps as _steps     # the checklist behind an item's next: which steps are open
from stackshot.core import timing as _timing
from stackshot.core import proc as _proc

_UNIT_RX = re.compile(r"\bstackshot-release-(\d+)\.service\b")
_PR_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
_PR_NUM = re.compile(r"(?<![\w/#.-])(?:PR|pull request)\s*#(\d+)(?!\d)", re.I)   # "PR #12", "pull request #12"
_OTHER_PR = re.compile(r"[\w.-]+/[\w.-]+\s+(?:PR|pull request)\s*#\d+", re.I)   # "owner/repo PR #12": that repository's, taken out before the words are read
_PR_NUM_LOOSE = re.compile(r"(?<![\w/#.-])(?:PR|pull request)(?:\s*#|\s+)(\d+)(?!\d)", re.I)   # the same, and "PR 12" (a builder writes its step that way)
_OTHER_PR_LOOSE = re.compile(r"[\w.-]+/[\w.-]+\s+(?:PR|pull request)(?:\s*#|\s+)\d+", re.I)
_OWN: list[str] = []
_ROOT = _paths.ROOT


def _run(argv: list[str]) -> str:
    """Run `argv`, its stdout, no shell. Replaced by a test with a stub."""
    return _proc.run(argv, text=True, timeout=5).stdout


def _unit_prs() -> set[int] | None:
    """The pull request numbers whose release unit is active or activating on this box; None when systemctl cannot be asked."""
    try:
        with _timing.phase("systemctl"):
            out = _run(["systemctl", "--user", "list-units", "--plain", "--no-legend", "--no-pager", "--state=active,activating", "stackshot-release-*.service"])      # i18n: skip  (a systemd unit glob)
    except (OSError, subprocess.SubprocessError):
        return None
    return {int(n) for n in _UNIT_RX.findall(str(out or ""))}


def release_units() -> set[int]:
    """The pull request numbers whose release is running now: its unit is active (started and running) or activating on this box, or the box it runs on told this one (core/release_running.py)."""
    return set(_told.running()) | (_unit_prs() or set())


def _unit_starts(prs: set[int]) -> dict[int, float]:
    """When each unit became active (epoch seconds), by pull request number: one `systemctl --user show` call over the units, unix times. A unit with no time (still activating), or a call that fails, leaves its number out."""
    if not prs:
        return {}
    names = [f"stackshot-release-{n}.service" for n in sorted(prs)]
    try:
        with _timing.phase("systemctl"):
            out = _run(["systemctl", "--user", "show", "--timestamp=unix", "-p", "Id", "-p", "ActiveEnterTimestamp", *names])      # i18n: skip  (a systemctl call)
    except (OSError, subprocess.SubprocessError):
        return {}
    got: dict[int, float] = {}
    n = 0
    for line in str(out or "").splitlines():
        key, _, val = line.partition("=")
        m = _UNIT_RX.search(val) if key == "Id" else None
        if m:
            n = int(m.group(1))
        elif key == "ActiveEnterTimestamp" and n and re.fullmatch(r"@\d{1,12}", val.strip()) and int(val.strip()[1:]) > 0:
            got[n] = float(val.strip()[1:])
    return got


@_timing.timed("releases")
def release_starts() -> dict[int, float]:
    """{pull request number: when its release started (epoch seconds, 0 when unknown)} for every release running now: the unit's start on this box, and the time a release box first told this one of it; the earlier when both are known."""
    told = _told.started()
    units = _unit_prs() or set()
    here = _unit_starts(units)
    out: dict[int, float] = {n: 0.0 for n in set(_told.running()) | units}
    for n in out:
        out[n] = min((x for x in (here.get(n), told.get(n)) if x), default=0.0)
    return out


def own_repo() -> str:
    """This checkout's GitHub repository, "owner/repo" through [github.moved] (config.canon_repo), from its origin remote as release.sh reads it; "" when it cannot be had. Read once per process."""
    if not _OWN:
        try:
            with _timing.phase("gitorigin"):
                url = _proc.git(_ROOT, "remote", "get-url", "origin", text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            url = ""
        m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
        _OWN.append(_cfg.canon_repo(m.group(1)) if m else "")
    return _OWN[0]


def pr_of(url: str) -> int:
    """The number of this repository's pull request a URL names, 0 for any other address (another repository's pull request, an issue, a page)."""
    m = _PR_URL.search(str(url or ""))
    if not m or not own_repo() or _cfg.canon_repo(m.group(1)) != own_repo():
        return 0
    return int(m.group(2))


def stage_of(n: int, started: float, now: float) -> _rs.Stage:
    """The stage of the running release of PR `n` and since when, by the release's events, else by the end of its log; key "" with when the release started if neither says."""
    from stackshot.audit import busy_hold as _bh      # at the call: it reads the events and the log release.sh keeps, or what a release box told this one
    log = _bh.release_log(n)
    return _rs.stage_of(_bh.release_events(n), log[1] if log else "", now) or _rs.Stage("", started)


def queued_stages(scoped: dict[str, list[str]], rows: list[dict] | None = None) -> dict[str, _rs.Stage]:
    """The items linked to a pull request whose release is in the queue, by id, each with its release's stage (release_stage.Stage). `scoped`: item id → the anchor URLs scoped to it (Board.scoped_urls); `rows`: the open items, whose open
    steps link a pull request too (step_prs). An item linked to several running releases shows the one least far along; if any of them cannot be told, the stage is "" and its time is the earliest of their starts (0 when none is known).
    Two systemctl reads (the units, then their start times, the second only when a unit runs); the steps and logs are read only when some release is running."""
    starts = release_starts()
    prs = set(starts)
    if not prs:
        return {}
    with _timing.phase("prlinks"):
        linked = {str(g): {n for n in map(pr_of, urls) if n in prs} for g, urls in scoped.items()}
        out = {g: ns for g, ns in linked.items() if ns}
        for r in rows or []:
            if r.get("status") != "completed" and str(r.get("gid")) not in out and (ns := step_prs(r.get("metadata"), loose=True) & prs):
                out[str(r["gid"])] = ns
    now = time.time()
    with _timing.phase("releaselog"):
        each = {n: stage_of(n, starts[n], now) for n in set().union(*out.values())}

    def one(ns: set[int]) -> _rs.Stage:
        got = [each[n] for n in ns]
        if all(s.key for s in got):
            return min(got, key=lambda s: (_rs.STAGES.index(s.key), s.since))
        return _rs.Stage("", min((starts[n] for n in ns if starts[n]), default=0.0))

    return {g: one(ns) for g, ns in out.items()}


def queued_items(scoped: dict[str, list[str]], rows: list[dict] | None = None) -> set[str]:
    """The ids of the items linked to a pull request whose release is in the queue (queued_stages without the stages)."""
    return set(queued_stages(scoped, rows))


def step_prs(meta: dict | None, keeper: str = "", loose: bool = False) -> set[int]:
    """The numbers of this repository's pull requests an item's open steps are about: a step's stored proof (pr_released or pr_merged of this repository's PR), or its words linking the PR's URL or saying "PR #N". Only open steps count. `loose` (the section's label, where a miss leaves an item under agents while its release runs; the busy hold keeps the strict reading, where a wrong match refuses a write): "PR N" without the # counts too, and so does the status line of an open step (the work line, unless its state is done)."""
    m = meta if isinstance(meta, dict) else {}
    proofs = m.get("step_proof") if isinstance(m.get("step_proof"), dict) else {}
    own = own_repo()
    out: set[int] = set()
    for s in _steps.view(m, keeper=keeper or str(m.get("owner") or "")):
        if s["status"] != _steps.OPEN:
            continue
        text = str(s["text"] or "")
        kind, ref = _sp.read_stored(proofs.get(_steps.key(text)))
        repo, _, num = ref.rpartition("#")
        if kind in _sp.KINDS and num.isdigit() and own and _cfg.canon_repo(repo) == own:
            out.add(int(num))
        out |= _named(text, own, loose)
        t = _steps.tag_of(s) if loose else None
        if t and t["state"] != "done":
            out |= _named(t["text"], own, loose)
    return out


def _named(text: str, own: str, loose: bool) -> set[int]:
    """This repository's pull requests a line names: its URL, or "PR #N" (and "PR N" when `loose`)."""
    out = {n for n in (pr_of(u) for u in re.findall(r"https?://github\.com/[\w.-]+/[\w.-]+/pull/\d+", text, re.I)) if n}
    if own:
        out.update(int(n) for n in (_PR_NUM_LOOSE if loose else _PR_NUM).findall((_OTHER_PR_LOOSE if loose else _OTHER_PR).sub(" ", text)))
    return out
