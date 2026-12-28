"""event_waits.py — a wait on a fleet event (wait_kind=event), and how its event is read and matched.

The item model's waits name what they wait on (model.py: time | anchor | item | relay | event). An item whose mover is waiting on something that happens in the fleet (a release running, a
fleet op finishing, a recycle, a scheduled job's next run) used to be stored as work, and so read as idle after ten minutes with no turn running, got nagged by the stall pass and,
at its last step, raised to the owner. An event wait is the honest store: the wait names the event, the server watches for it, and the idle and stall clocks do not run while it is open.

The event is a short phrase kept in the item's `wait_event` (the field an anchor or relay wait already uses for its own event), canonical form below. The kinds, each an event the server
is told of once, by code:

    pr_released <owner/repo#n>        the pull request is merged AND live: release.sh saw main's full run pass on its merge (client.py released), checked against the checkout (a [released.repos] repository's: its HEAD).
                                      Only this repository's and those of [released.repos] are released
    pr_merged <owner/repo#n>          the pull request is merged (GitHub says so; the server reads it at the done check's own pace)
    recycle [<machine>]               a recycle (or a reboot) of the fleet's panes finished: sala's end-of-recycle hook (client.py recycled). With a machine, only that machine's. A recycle
                                      wait never asks for a recycle (it is not metadata.recycle, which /client/recycle-wanted counts): it waits for the next one
    fleet_op <verb|any|many> [<machine>]   a fleet op ended: sala's result (client.py event --kind fleet_op). `verb` is the op (lane, provision, update …), `any` every op, `many` every op over
                                      more than one session (the event carries its session count)
    job_ok <name>                     a failing scheduled job's next run succeeded: the job-ok report that closes its failure alert (client.py job-ok <unit> <host> <time>). The name is the job's unit with or
                                      without `.service`. Wait on this one to come back when a job's alert closes
    job_run <name>                    NOT REPORTED: nothing posts a run of a job, so this wait turns only on its backstop day. Still read, for the waits already stored; wait on `job_ok <name>` instead
    box_online <machine>              the machine is online: its puller checked in within [client] online_minutes (liveness.puller_online), not proof ssh reaches it. A state the server reads for itself, like the PR kinds
    item_answered <item>              the owner answered the decision item (a pick or his words on its ask): the server tells itself of it when the answer is saved (service/answer.py), so no machine reports it. The item must
                                      ask a decision now. This is how a wait on a decision is stored: a relay wait in free words ("he approves the design") is refused, since nothing could end it

A bare #n or n names a pull request of this repository. A box_online wait names a machine of the fleet (an unknown name is refused with the known ones) and, like a wait on a PR already merged, is refused while that machine is
online now: there would be nothing to wait for. It turns on the first pass after the machine's puller checks in again. The wait needs a backstop date beside the event (ask_by or a wake) that is after now (a day falls due at 00:00 in the instance timezone): the day the item comes back anyway if the event never came.
Live today (`live`): the PR kinds, box_online, recycle, every fleet_op form (any verb, `any`, `many`: the fleet tool reports the end of every op with `client.py event --kind fleet_op`) and job_ok (the job-ok report of a failed job's next green run). A job_run wait is not live: nothing reports a job's run, so it turns only on its backstop; `job_ok <name>` is the one to wait on.

Functions of strings and dicts: no server import, no clock read, so the server, the guards, the renderer and the tests share one copy of what an event is. The one file read is the names table's ids
(core/machine_names.renamed), so a renamed machine is the same machine under either name."""
from __future__ import annotations

import re
from typing import Any, NamedTuple
from stackshot.core import machine_names as _mn
from stackshot.core.text import one_line

PR_RELEASED, PR_MERGED, RECYCLE, FLEET_OP, JOB_RUN, BOX_ONLINE, JOB_OK, ITEM_ANSWERED = "pr_released", "pr_merged", "recycle", "fleet_op", "job_run", "box_online", "job_ok", "item_answered"
KINDS = (PR_RELEASED, PR_MERGED, RECYCLE, FLEET_OP, JOB_RUN, BOX_ONLINE, JOB_OK, ITEM_ANSWERED)
PR_KINDS = (PR_RELEASED, PR_MERGED)
REPORTED = (RECYCLE, FLEET_OP, JOB_RUN)             # the kinds a machine may report with client.py event (the PR kinds and box_online the server verifies for itself)
FLOORED = REPORTED + (JOB_OK, ITEM_ANSWERED)         # the events that count only when newer than the wait (job_ok arrives with the job-ok report, not with client.py event; an answer older than the wait answered something else)
FORMS = "pr_released <owner/repo#n> | pr_merged <owner/repo#n> | recycle [<machine>] | fleet_op <verb | any | many> [<machine>] | job_ok <name> | box_online <machine> | item_answered <item id> (the decision item whose answer ends the wait)"
JOB_RUN_NOTE = "job_run is not reported by anything, so such a wait turns only on its backstop day; wait on `job_ok <name>` to come back when a failing job's next run succeeds"
ANY, MANY = "any", "many"

_NAME = re.compile(r"[A-Za-z0-9][\w.@:-]{0,79}")
_VERB = re.compile(r"[a-z][a-z0-9_-]{0,39}")
_ITEM = re.compile(r"[A-Za-z0-9][\w.@:#-]{0,79}")      # an item id as the store keeps it (g12) or as a session writes it
_PR = re.compile(r"(?:(?:PR|pull request)\s*)?(?:(?P<repo>[\w.-]+/[\w.-]+)#|#)?(?P<n>\d+)", re.I)
_URL = re.compile(r"https?://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/pull/(?P<n>\d+)", re.I)


class EventWaitError(ValueError):
    """An event phrase the server refuses; the message says what to pass instead."""


class Spec(NamedTuple):
    """What a wait waits for. `key`: the pull request ("owner/repo#n", or "#n" while the repository is not yet resolved), the fleet op's verb, or the job's name; `machine`: "" for any."""
    kind: str
    key: str = ""
    machine: str = ""


def parse(text: Any) -> Spec:
    """A phrase ("pr_released #7", "recycle box-1", "fleet_op many", "job_ok nightly") → the Spec; EventWaitError with the forms otherwise."""
    s = one_line(text)
    if not s:
        raise EventWaitError(f"an event wait names its event in wait_event: {FORMS}")
    kind, _, arg = s.partition(" ")
    kind, arg = kind.lower(), arg.strip()
    kind = FLEET_OP if kind == "sala_op" else kind          # the first name of the kind, still accepted
    if kind not in KINDS:
        raise EventWaitError(f"wait_event {s[:80]!r} is not an event the server watches. Pass one of: {FORMS}")
    if kind in PR_KINDS:
        m = _URL.fullmatch(arg) or _PR.fullmatch(arg)
        if not m:
            raise EventWaitError(f"{kind} names a pull request: {kind} <owner/repo#n> (a bare #n is this repository's, a PR URL works too); got {arg[:60]!r}")
        repo = (m.group("repo") or "").lower()
        return Spec(kind, f"{repo}#{int(m.group('n'))}")
    parts = arg.split()
    if kind == ITEM_ANSWERED:
        if len(parts) != 1 or not _ITEM.fullmatch(parts[0]):
            raise EventWaitError(f"item_answered names the decision item whose answer ends the wait: item_answered <item id>; got {arg[:60]!r}")
        return Spec(kind, parts[0].lower())
    if kind == BOX_ONLINE:
        if len(parts) != 1 or not _NAME.fullmatch(parts[0]):
            raise EventWaitError(f"box_online names the machine to wait for: box_online <machine>; got {arg[:60]!r}")
        return Spec(kind, "", _mn.current_name(parts[0]))
    if kind == RECYCLE:
        if len(parts) > 1 or (parts and not _NAME.fullmatch(parts[0])):
            raise EventWaitError(f"recycle takes at most a machine: recycle [<machine>]; got {arg[:60]!r}")
        return Spec(kind, "", _mn.current_name(parts[0]) if parts else "")
    if kind == FLEET_OP:
        if not 1 <= len(parts) <= 2 or not _VERB.fullmatch(parts[0].lower()) or (len(parts) == 2 and not _NAME.fullmatch(parts[1])):
            raise EventWaitError(f"fleet_op takes the op and at most a machine: fleet_op <verb | any | many> [<machine>] (any = every op, many = every op over more than one session); got {arg[:60]!r}")
        return Spec(kind, parts[0].lower(), _mn.current_name(parts[1]) if len(parts) == 2 else "")
    if len(parts) != 1 or not _NAME.fullmatch(parts[0]):         # job_ok, job_run
        raise EventWaitError(f"{kind} takes the job's name: {kind} <name>; got {arg[:60]!r}" + (f". {JOB_RUN_NOTE}" if kind == JOB_RUN else ""))
    return Spec(kind, parts[0])


def problem(text: Any) -> str:
    """Why a phrase is no event, "" when it is one (the write guard's test)."""
    try:
        parse(text)
        return ""
    except EventWaitError as e:
        return str(e)


def resolved(spec: Spec, own_repo: str, canon: Any = None) -> Spec:
    """A pull-request spec with its repository filled in (a bare #n is `own_repo`'s) and run through `canon` (the server's [github.moved] table); the others come back as they are."""
    if spec.kind not in PR_KINDS:
        return spec
    repo, _, n = spec.key.partition("#")
    repo = repo or own_repo
    if not repo:
        raise EventWaitError(f"{spec.kind} #{n}: this server has no GitHub repository of its own to read a bare #{n} against; name the pull request as <owner/repo>#{n}")
    return Spec(spec.kind, f"{canon(repo) if canon else repo.lower()}#{n}")


def text(spec: Spec) -> str:
    """The canonical phrase, as it is stored."""
    return " ".join(x for x in (spec.kind, spec.key, spec.machine) if x)


def live(spec: Spec) -> bool:
    """Does something tell the server of this event today? The PR kinds and box_online (the server reads them), a recycle (the fleet tool's end-of-recycle hook), every fleet op (the fleet tool reports the end of each
    with `client.py event --kind fleet_op`: any verb, `any`, `many`) and job_ok (the job-ok report). `job_run` is reported by nothing: such a wait turns only on its backstop."""
    return spec.kind in PR_KINDS or spec.kind in (RECYCLE, FLEET_OP, BOX_ONLINE, JOB_OK, ITEM_ANSWERED)


def pr_number(spec: Spec) -> int:
    return int(spec.key.rpartition("#")[2]) if spec.kind in PR_KINDS else 0


def words(phrase: Any) -> str:
    """The event as a person reads it, for the item page, get and the brief ("PR #7 live", "the next recycle of box-1"); a phrase that is no event comes back as written."""
    try:
        sp = parse(phrase)
    except EventWaitError:
        return one_line(phrase)
    if sp.kind in PR_KINDS:
        return f"PR {sp.key if sp.key.startswith('#') else '#' + sp.key.rpartition('#')[2]} " + ("live" if sp.kind == PR_RELEASED else "merged") + ("" if sp.key.startswith("#") else f" ({sp.key.rpartition('#')[0]})")
    if sp.kind == RECYCLE:
        return "the next recycle" + (f" of {sp.machine}" if sp.machine else "")
    if sp.kind == FLEET_OP:
        what = {ANY: "the next fleet op", MANY: "the next fleet op over more than one session"}.get(sp.key, f"the next fleet {sp.key}")
        return what + (f" on {sp.machine}" if sp.machine else "")
    if sp.kind == BOX_ONLINE:
        return f"{sp.machine} coming online"
    if sp.kind == ITEM_ANSWERED:
        return f"the answer to the decision on {sp.key}"
    if sp.kind == JOB_OK:
        return f"the next successful run of job {sp.key}, once it has failed"
    return f"the next run of job {sp.key} (not reported: only its backstop day ends this wait)"


# ------------------------------------------------------------------------------------------------------ the events
def event(kind: str, key: str = "", machine: str = "", verb: str = "", name: str = "", sessions: int | None = None, result: str = "", what: str = "") -> dict[str, Any]:
    """An event the server was told of, in the form `matches` reads. `what` is its words for the mover ("PR #7 is live …")."""
    return {"kind": kind, "key": key, "machine": machine, "verb": verb.lower(), "name": name, "sessions": sessions, "result": result, "what": what}


def matches(spec: Spec, ev: dict[str, Any]) -> bool:
    """Does the event end a wait for `spec`? A pull request's key must be the same; a recycle matches any machine unless the spec names one; a fleet op by its verb (`any` every op, `many` every op
    reported over more than one session) and its machine when the spec names one; a job by its name."""
    if ev.get("kind") != spec.kind:
        return False
    if spec.kind in PR_KINDS:
        return ev.get("key") == spec.key
    if spec.kind == BOX_ONLINE:
        return _mn.current_name(str(ev.get("machine") or "")).lower() == spec.machine.lower()
    if spec.kind == ITEM_ANSWERED:
        return ev.get("key") == spec.key
    if spec.machine and _mn.current_name(ev.get("machine") or "") != spec.machine:
        return False
    if spec.kind == RECYCLE:
        return True
    if spec.kind == FLEET_OP:
        if spec.key == ANY:
            return True
        if spec.key == MANY:
            n = ev.get("sessions")
            return isinstance(n, int) and n > 1
        return ev.get("verb") == spec.key
    if spec.kind == JOB_OK:
        return unit_stem(str(ev.get("name") or "")) == unit_stem(spec.key)
    return ev.get("name") == spec.key


def unit_stem(name: str) -> str:
    """A job's name without a trailing `.service`: the job-ok report carries the systemd unit, a wait may name the bare job."""
    return name.removesuffix(".service")


def arrival(ev: dict[str, Any]) -> str:
    """What the mover is told arrived: the event's own words when it carries them, else a plain line built from it."""
    if ev.get("what"):
        return one_line(str(ev["what"]))
    k = ev.get("kind")
    if k in PR_KINDS:
        n = str(ev.get("key") or "").rpartition("#")[2]
        return f"PR #{n} is " + ("live" if k == PR_RELEASED else "merged")
    if k == RECYCLE:
        return "a recycle finished" + (f" on {ev['machine']}" if ev.get("machine") else "") + (f" ({ev['result']})" if ev.get("result") else "")
    if k == FLEET_OP:
        n = ev.get("sessions")
        return f"fleet op {ev.get('verb') or ''} finished" + (f" on {ev['machine']}" if ev.get("machine") else "") + (f", {n} sessions" if isinstance(n, int) else "") + (f" ({ev['result']})" if ev.get("result") else "")
    if k == BOX_ONLINE:
        return f"{ev.get('machine') or 'the machine'} is online"
    if k == ITEM_ANSWERED:
        return f"the decision on {ev.get('key') or 'the item'} was answered"
    if k == JOB_OK:
        return f"job {ev.get('name') or ''} ran successfully after a failure"
    return f"job {ev.get('name') or ''} ran" + (f" ({ev['result']})" if ev.get("result") else "")


def event_from_report(body: dict[str, Any]) -> dict[str, Any]:
    """A machine's report (client.py event) → the event, or EventWaitError. kind recycle | fleet_op | job_run; fleet_op needs a verb, job_run a name; sessions a whole number when given."""
    kind = str(body.get("kind") or "").strip().lower()
    kind = FLEET_OP if kind == "sala_op" else kind          # the first name of the kind, still accepted
    if kind not in REPORTED:
        raise EventWaitError(f"kind is one of {' | '.join(REPORTED)} (a pull request's merge and release, and a machine coming online, the server sees for itself); got {kind[:40]!r}")
    machine = str(body.get("machine") or "").strip()
    verb, name = str(body.get("verb") or "").strip().lower(), str(body.get("name") or "").strip()
    if machine and not _NAME.fullmatch(machine):
        raise EventWaitError(f"machine {machine[:40]!r} is not a machine name")
    if kind == FLEET_OP and not _VERB.fullmatch(verb):
        raise EventWaitError("a fleet_op report names the op: verb (lane, provision, update …)")
    if kind == JOB_RUN and not _NAME.fullmatch(name):
        raise EventWaitError("a job_run report names the job: name")
    raw = body.get("sessions")
    sessions: int | None = None
    if raw not in (None, ""):
        try:
            sessions = int(raw)
        except (TypeError, ValueError):
            raise EventWaitError("sessions is a whole number")
        if sessions < 0:
            raise EventWaitError("sessions is a whole number")
    return event(kind, "", machine, verb if kind == FLEET_OP else "", name if kind == JOB_RUN else "", sessions, one_line(body.get("result"))[:80], one_line(body.get("text"))[:240])
