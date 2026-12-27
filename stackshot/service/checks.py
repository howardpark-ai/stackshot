"""checks.py: the done check, an item's `metadata.check`, and the pass that reads it.

A check is one of a fixed list the server reads itself on its minute pass (a pull request merged, an item closed, a session on a lane, a systemd user unit active): when it passes the server closes the
item, when it can no longer pass (a pull request closed unmerged) it records the wait as failed and tells the keeper at once. This module holds the forms and their parse (`parse_check`, `check_label`, `check_changed`), the readers
of each kind (`pr_merged`, `unit_active`, `lane_on`), the pass's own state in <state>/checks.json (`checks_load`) and the pass itself (`check_tick`, with `check_close`, `check_fail` and `check_wait`). The readers of
a pull request's merged state are shared with the step proofs (service/proofs.py) and the event waits (service/event_waits.py): one record per pull request, one GitHub read.

What it still reaches in web/ (the page publish, the session ids and the renderer's answer for whose move it is) comes through `Hooks` in service/checks_hooks.py, looked up when it runs, so a suite that replaces one on its owner module is the one called. A suite that replaces a function or a
clock of this module sets it here (and `time` here, since this module reads its own).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import ghbudget as _gb
from stackshot.core import lanes as _lanes
from stackshot.core import members as _members
from stackshot.core import proc as _proc
from stackshot.core.instance import NAME
from stackshot.core.store import _item_files
from stackshot.github import ghsync as _gh
from stackshot.github import pr_state as _prs
from stackshot.model import activity as _activity
from stackshot.model import field_gates as _fg
from stackshot.model import live_read as _live_read
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model import states as _states
from stackshot.model import steps as _steps
from stackshot.model.ids import _norm_id
from stackshot.service import telling as _telling
from stackshot.service import wakes as _wakes
from stackshot.service import writes as _writes
from stackshot.service.checks_hooks import hooks as _hooks
from stackshot.service.store import _load, _load_open, _path
from stackshot.waits import watchers as _watch


# ----------------------------------------------------------------------------- the done check
# An item whose mover handed its work to another session (its next named that session, or its needs did) stayed open after the
# work was done: nothing triggered the mover's check-and-close step, and a session turn spent on asking is what he wants least
#. So a hand-off carries one of two things. A wake: the mover is told at the date, as any wake
# tells. Or a done check, metadata.check, one of a fixed list the server reads itself on its minute pass (never free shell):
#   pr_merged <owner>/<repo>#<n>   the pull request is merged: one GET of the PR through ghsync's client, at most one per PR
#                                  every [check] github_minutes, shared by the items that name it, backing off while GitHub is down
#   item_closed <id>               that board item is completed (the store)
#   lane <session> <lane>          the fleet tool's lane record puts that pane on that lane: its row in [client] lanes_file, else
#                                  the default lane (lane-default beside it; lanes.DEFAULT_CODE when that file is absent), as the fleet tool
#                                  reads them; the lane a running claude is on is in its environment, which the server never reads.
#                                  Off while lanes_file is unset (refused at the write). `sala_lane`, its former name,
#                                  is still read on a stored item and taken on a write, stored as `lane`. A lane's old code and its current one
#                                  are one lane in every comparison (lane_name, lanes.code), as is
#                                  any other lane's old code and its current one (sala's lane-names file lists the aliases); shown as the current code
#   unit_active <unit>             the systemd user unit is loaded and active on the server box (one `systemctl --user show`)
#   delivered <session> <m-id>     an item that came from a request (metadata.request: the sending front agent and the id of its message) and whose reply, the one that carried the result, is drawn on the owner's
#                                  screen: sala's read-only call `sala chat delivered --session <session> --json <m-id>` says `drawn` (anchors.sala_delivered; unknown, waiting, answered and held keep the item open; held is a reply kept back on purpose: no notice, and the wait counts from the end of the hold).
#                                  The server sets it itself: the mover's close (outcome done) of such an item does not close it, it keeps the item open with this check and the mover's words (metadata.delivered),
#                                  and the pass closes it with those words once the reply is drawn (delivered_hold). A close by the sending agent or by a person, a dropped or superseded close, a close with a check of its
#                                  own and any close while no fleet tool is configured are as for every item. Not drawn after DELIVERED_AGAIN_S, the sending front agent is told again (delivered_again: the notice path
#                                  every item notice takes, no message kind of its own), at most DELIVERED_AGAIN_MAX times; the item then waits for the pass, or for the sender's own close.
# When a check passes the server closes the item itself: outcome done, the reason naming the check, as the server's own act (no
# page owed, like a wake or a release). The rule: a close nobody was told of is a wait that ended
# unseen, so the keeper of the item's page is told in one line (a close with his own words on the item is a row on his For you list,
# not a message to the mover); the sessions in its needs and the observers are not, so no session turn is spent checking. With the mirror on
# the server's note goes to the History, and the items that waited on it (after) are released and told as any close releases them.
# A check that passes while the item waits on the owner's decision (needs holds decision, so an ask is open) closes nothing: closing would
# drop the ask he has not answered (a past defect). The item stays open, one note says the check is met and waits for the
# decision (check_wait, once per check: the pass's record items[gid]["met"] keeps it), and the first pass after the decision is cleared closes
# the item as for any passed check. Every other needs (external, a session) closes as before.
# The same rule makes the other end fail at once: a pr_merged whose pull request was closed without being merged can never pass,
# so the wait is recorded as failed (metadata.wait_failed) and the keeper told at once (check_fail). A check the server cannot read (GitHub down, a unit name not found, no lane
# data) never closes: it is logged once per error and tried again each pass. The gate: an update that creates the hand-off is
# refused unless the item carries a check or a wake (a front agent's hand-off is not asked for either, and its own wake or check on an item another
# session moves is refused: gates.gate_sender_watch). A hand-off is a line of next in its form `<session>: <action>`: a session
# other than the mover and the writer, one a page or the fleet knows, at the start of a line (after a list marker, "- " or
# "1. ", at most), followed by a colon. A name anywhere else in next is not one: inside a page slug (projects/my-project), a
# `#s=<name>` link or a sentence that mentions the session ("other-engineer merged it; verify") hands nothing over
# (a review of the first cut: the plain-word match fired on all three). A write that leaves an
# existing hand-off as it was is not asked again, and an item already in that state before this rule is never retro-refused. A
# session named in needs alone is not a gated hand-off: it is asked about the item at each of its turn ends and told to close it
# or hand it back (tell_needed). A check alone is a filing edit: no page owed, the state clock unmoved. The pass's own state
# (the last error per item, the GitHub answers and backoff) lives in <state>/checks.json, out of the store, so a pass that
# reads touches no item file.
CHECK_FORMS = ("pr_merged <owner>/<repo>#<n> (or the PR's URL)", "item_closed <item id>", "lane <session> <lane>",
                "unit_active <unit>.service (a systemd user unit on the server box; .timer, .socket, .path, .target, .mount too)",
                "delivered <session> <message id> (only an item that came from a request: its sender and the id of its message; the server sets it when the mover closes the item, and closes it once the reply that carried the result is drawn on the person's screen)")
CHECK_HOW = "one of: " + " | ".join(CHECK_FORMS) + "; check=\"none\" clears it"
PR_RX = re.compile(r"^(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:/pull/|#)(\d+)/?$")   # an owner or repo of dots alone (., ..) is refused after the match
PANE_RX = re.compile(r"^[A-Za-z0-9][\w.-]{0,63}$")
LANE_RX = re.compile(r"^(?=.{1,20}$)[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")   # one lowercase word, hyphens inside allowed (aws-platform)
# A lane may be renamed on the fleet tool's side, so either word may be in lanes.tsv, lane-default, limit.json, lane-signin.state or a stored check.
# Every comparison and every shown name goes through lane_name: the two words are one lane, in both directions. Stored data is never rewritten.
# The words are lanes.py's: the fleet tool's lane-names file (a lane's aliases) over a fixed floor of old codes; stackshot never spells a lane's plan name, its display name comes from the file (lanes.display_name).


def lane_name(lane: Any) -> str:
    """A lane name as stackshot compares and shows it: the current code of the lane a word names (an old code or alias reads as the current one), else the name as it is."""
    return _lanes.code(lane)


def lane_codes_hint() -> str:
    """`; the tool's lanes: a, b (Name)` with the lane codes (and display names) the fleet tool's lane-names file lists, for a refusal. With no file (or none listed)
    `; lanes such as a, b`: the floor's codes and the plain ones (lanes.FALLBACK_CODES), so the refusal always names valid lanes."""
    cs = _lanes.codes()
    if cs:
        return "; the tool's lanes: " + ", ".join(_lanes.shown(c) for c in cs)
    return "; lanes such as " + ", ".join(_lanes.FALLBACK_CODES)


def check_changed(new: Any, old: Any) -> bool:
    """A write changed an item's check: the two stored strings differ once each lane word is read by its code (a re-sent old word over a stored one is no change)."""
    return check_lane_shown(new or "") != check_lane_shown(old or "")


def check_lane_shown(check: str) -> str:
    """A stored lane check with its lane name in the current word (an old code in `lane box-a <old>` reads as the current one); any
    other text as it is."""
    parts = str(check or "").split(" ")
    if len(parts) == 3 and parts[0] in ("lane", "sala_lane"):
        parts[2] = lane_name(parts[2])
    return " ".join(parts)
# A unit name starts with a letter or a digit: one starting with "-" would read as an option to systemctl (-Hhost.service reaches
# another host), and the argv puts "--" before it besides (the review of the first cut).
DELIVERED_RX = re.compile(r"^m-[0-9a-f]{8}$")          # the id a message to a peer returns (sala chat delivered takes no other shape)
DELIVERED_AGAIN_S = 1800.0      # how long a reply may stay undrawn before the sending front agent is told again, and between two such notices
DELIVERED_AGAIN_MAX = 3         # how many times it is told again
DELIVERED_UNKNOWN_MAX = 1       # …when sala reads the send as unknown (it finds no such message in the sender's transcript: waiting never changes that), once, and the sender closes the item itself
UNIT_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.\\@-]{0,199}\.(?:service|timer|socket|path|target|mount|slice|scope)$")
CHECK_EVERY = 60.0            # seconds between passes; the runner calls it every 60 s
CHECK_GH_BACKOFF_MAX = 3600.0  # while GitHub is down: the wait doubles from [check] github_minutes up to this
CHECK_LAST = [0.0]
CHECK_LOGGED: dict[str, str] = {}   # gid → the error last logged for it: one stderr line per new error, not one per pass
CHECK_GH: dict[str, Any] = {}       # "<api> <owner/repo>" → the ghsync client that reads that repo's pull requests


def parse_check(text: str, gid: str = "") -> str:
    """A done check as a session writes it → its stored form (the kind, then its argument, normalised); refused, with the valid
    forms, when it is none of them. `gid` = the item it is written on (item_closed may not name the item itself)."""
    s = " ".join(str(text or "").split())
    kind, _, arg = s.partition(" ")
    kind = kind.lower()
    bad = lambda why: ToolError(f"Refused: check {text!r}: {why}. check is {CHECK_HOW}")
    if kind == "pr_merged":
        m = PR_RX.match(arg)
        if not m or not m.group(1).strip(".") or not m.group(2).strip("."):   # ./x, ../.., a/..: not a repo, a path
            raise bad("pr_merged names the pull request as <owner>/<repo>#<n> or by its URL")
        return f"pr_merged {m.group(1)}/{m.group(2)}#{m.group(3)}"
    if kind == "item_closed":
        try:
            g = _norm_id(arg, bare=True)
        except ToolError:
            raise bad("item_closed names a board item by its id (or <letter><n> for an older item)")
        if not _path(g).exists():
            raise bad(f"item_closed names {_gh.shown(g)}, which does not exist")
        if gid and g == gid:
            raise bad("item_closed cannot name the item itself")
        return f"item_closed {g}"
    if kind in ("lane", "sala_lane"):        # sala_lane: the kind's former name, stored as lane
        parts = arg.split()
        if len(parts) != 2 or not PANE_RX.match(parts[0]) or not LANE_RX.match(parts[1]):
            raise bad(f"lane takes a session name and a lane (a short lowercase word: a lane code, or an old word of one{lane_codes_hint()})")
        if lanes_file() is None:
            raise bad("lane needs a lane record, and none is configured ([client] lanes_file is empty), so it could never pass")
        return f"lane {parts[0]} {lane_name(parts[1])}"
    if kind == "unit_active":
        if not arg or " " in arg or not UNIT_RX.match(arg):
            raise bad("unit_active takes one systemd user unit name with its type suffix (stackshot.service, backup.timer)")
        return f"unit_active {arg}"
    if kind == "delivered":
        parts = arg.split()
        if len(parts) != 2 or not PANE_RX.match(parts[0]) or not DELIVERED_RX.match(parts[1]):
            raise bad("delivered takes the session that sent the request and the id of its message (m- and eight hex digits)")
        rec: Any = {}
        if gid:
            try:
                rec = (_load(gid).get("metadata") or {}).get("request")
            except ToolError:
                rec = {}
        if not isinstance(rec, dict) or not rec:
            raise bad("delivered is for an item that came from a request (it carries the sender and the message id); this one did not")
        if not _anc.same_session(rec.get("by"), parts[0]) or str(rec.get("message") or "") != parts[1]:
            raise bad(f"delivered names the request's own sender and message ({rec.get('by')} and {rec.get('message')})")
        return f"delivered {rec.get('by')} {parts[1]}"
    raise bad("not a check the server knows")


def check_label(check: str) -> str:
    """A stored check as a session reads it: an item_closed's id as shown (never the store id)."""
    kind, _, arg = str(check or "").partition(" ")
    return f"item_closed {_gh.shown(arg)}" if kind == "item_closed" and arg else check_lane_shown(check)


def check_shown(check: str) -> str:
    """The check in the words of a line a person reads (a close reason, the History): a delivered check carries the sender's message id, which is for the server's records, so it reads as what it waits for."""
    return "the reply that carried the result is shown on the screen" if str(check or "").startswith("delivered ") else check_label(check)


def unit_run(argv: list[str]) -> str:
    """Run `argv` (systemctl's), its stdout: no shell. Replaced by a test with a stub that records the argv."""
    r = _proc.run(argv, text=True, timeout=20)
    return r.stdout


def unit_show(unit: str) -> str:
    """`systemctl --user show -p LoadState -p ActiveState -- <unit>`, its stdout: the unit name an argument the gate has matched
    against UNIT_RX (a letter or digit first), behind `--` so that systemctl never reads it as an option."""
    return unit_run(["systemctl", "--user", "show", "-p", "LoadState", "-p", "ActiveState", "--", unit])


def unit_active(unit: str) -> tuple[bool, str]:
    """→ (the unit is loaded and active, the error): a unit systemd does not know (LoadState not-found) or an answer with no
    state is an error, never a fail, so a mistyped or removed unit never closes an item."""
    try:
        out = str(unit_show(unit) or "")
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"systemctl did not answer: {e}"
    kv = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
    load, active = kv.get("LoadState", "").strip(), kv.get("ActiveState", "").strip()
    if not load or not active:
        return False, f"systemctl gave no state for {unit}"
    if load != "loaded":
        return False, f"unit {unit} is {load}"
    return active == "active", ""


def lanes_file() -> Path | None:
    """[client] lanes_file, read at use (a reload is live): the fleet tool's lane record, one row per session, `<session>\\t<lane>`;
    None when unset or empty (no lane data: the lane check is off)."""
    v = str(_cfg.get("client", "lanes_file") or "").strip()
    return _ab.mirror_file(Path(os.path.expanduser(v)), "lane-default") if v else None      # with [agents_box] ssh set: the copy of the record and its default, not kept: past stale_seconds of a silent box it is dropped (core/agentbox.py)


def lane_record(pane: str) -> tuple[str, str]:
    """→ (the lane the fleet tool's record puts `pane` on, the error). The record, as the tool reads it (the stackshot–sala
    contracts): the session's row in lanes_file, else the first line of lane-default beside it, else lanes.DEFAULT_CODE. No lanes_file at all
    is an error (the path may be wrong, and a pass that cannot read never closes); no lane-default is the tool's own fallback."""
    p = lanes_file()
    if p is None:
        return "", "no lane data: [client] lanes_file is empty"
    try:
        rows = p.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        return "", f"lane data not readable: {p} ({e.strerror or e})" + ("; with the agents box set, the copy of the record is dropped when the box has not answered for stale_seconds, so the lane cannot be checked now" if _ab.enabled() else "")
    rec = ""
    for ln in rows:
        parts = ln.rstrip("\r").split("\t")
        if len(parts) >= 2 and parts[0] == pane:
            rec = parts[1].strip(); break
    if not rec:
        try:
            rec = (p.with_name("lane-default").read_text(encoding="utf-8").splitlines() or [""])[0].strip()
        except OSError:
            rec = ""
        rec = rec or _lanes.DEFAULT_CODE
    return lane_name(rec), ""


def lane_on(pane: str, lane: str) -> tuple[bool, str]:
    """→ (the lane record puts `pane` on `lane`, the error): lane_record against the lane asked."""
    rec, err = lane_record(pane)
    return (False, err) if err else (rec == lane_name(lane), "")


def check_gh_every() -> float:
    """[check] github_minutes, in seconds: how often one pull request is read at most (5 min when unset; 0 = every pass)."""
    v = _cfg.get("check", "github_minutes")
    try:
        return max(0.0, 60.0 * (5.0 if v is None or v == "" else float(v)))
    except (TypeError, ValueError):
        return 300.0


def check_gh(repo: str) -> Any:
    """ghsync's client for the PR's repo (the mirror's own when it is that repo, else one of its own on the same token and
    API base), kept for the process. Reads are not paced by the client; the pass's cadence is the pace."""
    if _cfg.canon_name(repo) == _cfg.canon_name(_gh.repo()):
        return _gh.client()       # not kept here: ghsync keeps it, keyed by the current [github] issues_repo and issues_repo_id
    key = f"{_gh.api_url()} {repo}"
    c = CHECK_GH.get(key)
    if c is None:
        c = CHECK_GH[key] = _gh.GitHub(repo, _gh.api_url(), shared=True)
    return c


def check_ref(ref: str) -> str:
    """A pr_merged check's argument "owner/repo#n" with its repo through [github.moved] (config.canon_name: a name the table does not know is
    left exactly as written), the key its answer is kept under in checks.json. Read at each call."""
    repo, sep, n = str(ref or "").partition("#")
    return _cfg.canon_name(repo) + sep + n


def pr_merged(ref: str, now: float, gh_st: dict[str, Any]) -> tuple[bool, str]:
    """→ (the PR `ref` (owner/repo#n) is merged, the error). One GET per PR every [check] github_minutes, its answer kept in the one shared record
    store of pr_state.py (read by the done check, the step proof and the event wait alike) and in `gh_st` (the caller's own dict: checks.json, the
    step proof's file, the event waits' memory) for the items that name the same PR and for the passes in between; GitHub down or rate-limited
    backs off (doubling, at most an hour, or what GitHub asked for), a refusal (a PR that is not there, a token that cannot read the repo) is an
    error tried again at the normal cadence. The reader itself is pr_state.merged."""
    ref = check_ref(ref)       # [github.moved]: the PR by its current name, so the old and the new name of one PR share one read and one kept answer
    return _prs.merged(ref, now, gh_st, check_gh, check_gh_every(), CHECK_GH_BACKOFF_MAX)


def check_dead(check: str, gh_st: dict[str, Any]) -> str:
    """Why a check can no longer pass, "" while it can: a pr_merged whose pull request was closed without being merged. Read
    from the answer pr_merged kept for the PR (the same read, no second GET)."""
    kind, _, arg = str(check or "").partition(" ")
    arg = check_ref(arg) if kind == "pr_merged" else arg
    rec = gh_st.get(arg) if kind == "pr_merged" and isinstance(gh_st.get(arg), dict) else {}
    return str(rec.get("dead") or "")


DELIVERED_SEEN: dict[str, str] = {}      # "<session> <m-id>" → the state sala gave at the last read (the pass keeps it in checks.json for get)


def delivered_drawn(arg: str) -> tuple[bool, str]:
    """→ (the reply that carried the result is drawn on the person's screen, the error), for a delivered check's argument "<session> <m-id>". One read of sala's call per pass and item. Only `drawn` passes: unknown (a
    send sala cannot find, or one older than the part of a large transcript it reads), waiting, answered and held (kept back on purpose) leave the item open with no error; a call sala cannot answer is an error, tried again next pass."""
    parts = str(arg or "").split()
    if len(parts) != 2:
        return False, "delivered needs a session and a message id"
    rows, err = _anc.sala_delivered(parts[0], [parts[1]])
    if rows is None:
        return False, err or "sala did not answer"
    state = str((rows.get(parts[1]) or {}).get("state") or "")
    if state not in ("unknown", "waiting", "answered", "held", "drawn"):
        return False, f"sala gave the state {state!r} for {parts[1]}"
    DELIVERED_SEEN[" ".join(parts)] = state
    return state == "drawn", ""


def delivered_hold(item: dict[str, Any], closer: str, outcome: str, superseded_by: str = "", has_check: bool = False) -> str:
    """The check a close of this item turns into, "" when the close is plain. A request item (metadata.request: the sending front agent and its message id) whose mover closes it as done does not close: it
    stays open with `delivered <sender> <message id>` until the reply that carried the result is drawn. Plain closes: an item that came from no request, a close that is not a plain done (dropped, superseded), a close
    by the sending agent or by a person (it has seen the result), an item that carries a check of its own, and any close while no fleet tool is configured (nothing could ever say drawn)."""
    meta = item.get("metadata") or {}
    rec = meta.get("request")
    if item.get("status") != "open" or not isinstance(rec, dict) or rec.get("board") or has_check or superseded_by or outcome not in ("", "done"):      # another board's request: no person is shown a reply here
        return ""
    by, mid = str(rec.get("by") or "").strip(), str(rec.get("message") or "").strip()
    who = str(closer or "").strip()
    if not by or not DELIVERED_RX.match(mid) or not who or str(meta.get("check") or "").strip():
        return ""
    if _anc.same_session(who, by) or _anc.same_session(who, meta.get("owner")) or _members.person_of(who) or not _anc.sala_on():
        return ""
    return f"delivered {by} {mid}"


def delivered_again(gid: str, it: dict[str, Any], arg: str, state: str, minutes: int) -> None:
    """The reply is not drawn after a wait: the sending front agent is told again, through the notice path every item notice takes (tell_woken: a front agent's gate, the push, the record of a failed one), no
    message kind of its own and nothing for the person. State `unknown` (sala finds no such send in the sender's transcript: the answer of the send had no `message id` line, or it is older than the part read) gets
    its own words: there is no reply to give again, only the item to close."""
    session, _, mid = str(arg or "").partition(" ")
    sid = _hooks().session_id(session) or session
    if state == "unknown":
        note = (f"[stackshot] {_gh.shown(gid)}: its mover finished what you handed on ({it.get('subject')}), but sala cannot find your message {mid} in your transcript after {minutes} min, so it cannot say whether the reply was drawn "
                f"(the answer of the send carries a line `message id m-…`; a send whose answer was cut loses it). This is the last notice. If the person has the result, or the request was no ask of his, close it yourself with complete → {_telling.notice_link(gid)}")
        _telling.tell_woken(gid, sid, note, tag="check")
        return
    note = (f"[stackshot] {_gh.shown(gid)}: its mover finished what you handed on ({it.get('subject')}), but the reply that carried the result (your message {mid}) is not drawn on the person's screen after {minutes} min "
            f"(sala reads it as {state or 'not readable'}). Give him the result again in your next reply, in your own words. The item stays open until it is drawn; once you have seen it shown, close it yourself with complete → {_telling.notice_link(gid)}")
    _telling.tell_woken(gid, sid, note, tag="check")


def delivered_tick(gid: str, it: dict[str, Any], check: str, now: float, prev: dict[str, Any], err: str) -> dict[str, Any]:
    """The pass's record for a delivered check that has not passed: the state sala gave, and the notices told again so far (`told_n`, `told_at`: carried from the last pass). The front agent is told again when the
    reply has not been drawn DELIVERED_AGAIN_S after the close (or after the last notice), at most DELIVERED_AGAIN_MAX times, and at most DELIVERED_UNKNOWN_MAX in all once sala reads the send as `unknown` (no wait makes it findable); never on a pass that could not read sala (the reply may be drawn)."""
    arg = check.partition(" ")[2]
    n, last = int(prev.get("told_n") or 0), float(prev.get("told_at") or 0)
    state = DELIVERED_SEEN.get(arg, "") if not err else str(prev.get("state") or "")
    if not err and state == "held":      # kept back on purpose, the sender can do nothing: no notice, and the wait restarts from the last held pass
        return {"state": state, "told_n": n, "told_at": now}
    if not err and n < (DELIVERED_UNKNOWN_MAX if state == "unknown" else DELIVERED_AGAIN_MAX):
        held = float(((it.get("metadata") or {}).get("delivered") or {}).get("at") or it.get("state_updated") or it.get("updated") or now)
        if now >= (last or held) + DELIVERED_AGAIN_S:
            try:
                delivered_again(gid, it, arg, state, int((now - held) / 60))
            except Exception as e:  # noqa: BLE001  — a notice that fails is logged; the next interval tries again
                print(f"check: {gid} not drawn, the sender was not told again: {e}", file=sys.stderr, flush=True)
            n, last = n + 1, now
    return {"state": state, "told_n": n, "told_at": last}


UNREAD_UNKNOWN = ("sala cannot find the message in the sender's transcript (it was sent before the part sala reads, or its answer carried no message id), "
                  "so the reply can never read as drawn however long the item waits")


def unread_tick(check: str, now: float, prev: dict[str, Any], err: str, more: dict[str, Any]) -> dict[str, Any]:
    """The pass's record of a check it cannot evaluate: `unread` (why, in plain words), `since` (when this stretch began), `n` (the passes in it) and `check` (the text it was read for, so a changed check starts nothing from
    the old one). An error (a kind the server does not know, a source it cannot read, an exception) or a delivered check that sala reads as `unknown` is unreadable; waiting, answered and held are readings, not failures. {} once
    the check reads again, which ends the stretch. The filing pass (audit_checks.check_unread) tells the item's mover from this record."""
    why = err or (UNREAD_UNKNOWN if check.startswith("delivered ") and more.get("state") == "unknown" else "")
    if not why:
        return {}
    same = prev.get("unread") and prev.get("check") == check
    return {"unread": why, "check": check, "since": float(prev.get("since") or now) if same else now, "n": int(prev.get("n") or 0) + 1 if same else 1}


def check_eval(check: str, now: float, gh_st: dict[str, Any]) -> tuple[bool, str]:
    """One stored check → (passed, error). An error is a condition the server could not read this pass; (False, "") is a check
    that has not passed yet."""
    kind, _, arg = str(check or "").partition(" ")
    if kind == "item_closed":
        try:
            return _load(arg).get("status") == "completed", ""
        except ToolError:
            return False, f"no item {arg}"
    if kind == "unit_active":
        return unit_active(arg)
    if kind in ("lane", "sala_lane"):        # sala_lane: an item stored before the rename
        parts = arg.split()
        return lane_on(parts[0], parts[1]) if len(parts) == 2 else (False, f"{kind} needs a session and a lane")
    if kind == "pr_merged":
        with _gb.tag("done_check"):
            return pr_merged(arg, now, gh_st)
    if kind == "delivered":
        return delivered_drawn(arg)
    return False, f"not a check the server knows: {kind}"


def checks_path() -> Path:
    return _cfg.state("checks.json")


def checks_load() -> dict[str, Any]:
    try:
        d = json.load(open(checks_path(), encoding="utf-8"))
    except Exception:
        d = {}
    return {"items": d.get("items") if isinstance(d.get("items"), dict) else {}, "github": d.get("github") if isinstance(d.get("github"), dict) else {}}


def check_words(gid: str, item: dict[str, Any] | None = None) -> str:
    """The item's check line's tail for get and the replies: what the pass found last."""
    rec = checks_load()["items"].get(gid) or {}
    err = str(rec.get("err") or "")
    cur = " ".join(str(((item or {}).get("metadata") or {}).get("check") or "").split())      # the note is true only of the check now on the item, while his decision is still open
    met = f"; met, and waiting for {_mgates.asked_word((item.get('metadata') or {}) if item else None)}'s decision before it closes the item" if item and rec.get("met") and rec.get("met") == cur and _hooks().rmod_needs_kind(item) == "call" else ""
    seen = f"; the reply read as {rec['state']} at the last pass" if rec.get("state") and cur.startswith("delivered ") else ""
    return " (the server closes the item when it passes" + met + seen + (f"; not readable at the last pass: {err}" if err else "") + ")"


def check_close(gid: str, it: dict[str, Any], check: str, now: float) -> None:
    """Close `gid` on its check, the server's own act: outcome done, the reason naming the check, the live fields cleared as a
    session's close clears them, the description as it stands (the reason says how it ended). No page owed; the History
    and the after releases are the record. The owner's one rule: a close that nobody was told of is a wait that ended unseen, so the
    item's mover is told (tell_check_closed); a close with his words on the item is a row on his For you list (_foryou_on_save)."""
    label, held = _close_write(gid, it, check, now)
    _held_after(gid, it, label) if held else _close_after(gid, it, label)


def _live_read_held(gid: str, it: dict[str, Any], check: str, now: float) -> str | None:
    """A done check that passes on an item marked `State handling:` never closes it by itself: the close would carry no read of the live data (model/live_read.py). The check is cleared (it has passed; a pass
    that stayed would write this every minute), the item stays open with its steps, and its mover is told once to read the live data and complete with a `Live data read:` line. The one close the check may still make is
    a delivered one whose held outcome_text already has that line (the mover's own close passed the gate). → the check's label when the item is held open, None when the close may go on.
    The write is made under the item lock (re-entered when the pass holds it); the mover's notice is not sent here: `_held_after` sends it once the lock is let go, as `_close_after` does for a close."""
    held = (it.get("metadata") or {}).get("delivered") if check.startswith("delivered ") and isinstance((it.get("metadata") or {}).get("delivered"), dict) else {}
    if not _live_read.fault(gid, it, "done", str((held or {}).get("outcome_text") or "")):
        return None
    meta = dict(it.get("metadata") or {})
    for k in ("check", "idle", "waiting", "watch_reason"):
        meta.pop(k, None)
    label = check_label(check)
    it["metadata"] = meta
    it["updated"] = it["state_updated"] = now
    with _writes.ITEM_LOCK:
        _writes.save(gid, it, note=f"done check passed: {check_shown(check)}; the item stays open because it is marked `{_live_read.MARK}`: it closes with a complete that carries a `{_live_read.PROOF}` line", activity=_activity.EVENT)
    print(f"check: {gid} not closed, {label} passed but the item is marked {_live_read.MARK} — {it.get('subject')}", file=sys.stderr, flush=True)
    return label


def _held_after(gid: str, it: dict[str, Any], label: str) -> None:
    """What follows a check held open by `_live_read_held`, after the item lock is let go: the mover is told once to read the live data and complete with the line."""
    mover = _telling.holder(it)
    if mover:
        try:
            _telling.tell_woken(gid, _hooks().session_id(mover), f"[stackshot] {_gh.shown(gid)}: the check {label} passed, but the item is marked `{_live_read.MARK}`, so the server does not close it. Read the live data behind the screen, "
                                f"then complete it with a `{_live_read.PROOF}` line in outcome_text ({_live_read.hint()}). {_anc.notice_title(it)} → {_telling.notice_link(gid)}", tag="check")
        except Exception as e:  # noqa: BLE001
            print(f"check: {gid} held open but its mover was not told: {e}", file=sys.stderr, flush=True)


def _close_write(gid: str, it: dict[str, Any], check: str, now: float) -> tuple[str, bool]:
    """The write of check_close: the item changed and saved under the item lock (a pass that read the item again, `check_unchanged`, holds the lock already and it is re-entered). → (the check's label, whether the item was held open instead of closed: it is marked State handling, `_live_read_held`)."""
    held_label = _live_read_held(gid, it, check, now)
    if held_label is not None:
        return held_label, True
    _telling.CLOSE_WAS.item = json.loads(json.dumps(it))      # the close is told to the mover, which the close drops
    meta = dict(it.get("metadata") or {})
    held = meta.get("delivered") if check.startswith("delivered ") and isinstance(meta.get("delivered"), dict) else {}      # the mover's close, kept while the reply was not drawn
    _steps.close_meta(meta, "done", NAME, now)       # a close marks the open steps, the server's own close included
    for k in ("next", "next_by", "owner_step", "ask", "needs", "options", "after", "hold", "hold_set", "wake", "recycle", "recycle_at", "idle", "check", "watch_reason", "waiting", "wait_failed", "wait_basis", "wait_reason", "delivered", *_states.DROP_ON_CLOSE, *_states.CLOSE_EXTRA, *_model.DROP_ON_CLOSE, *_watch.DROP_ON_CLOSE):
        meta.pop(k, None)
    label = check_label(check)
    said = str(held.get("reason") or "").strip().rstrip(".;")
    meta["outcome"], meta["reason"] = "done", _fg._fit((f"{said}; " if said else "") + f"done check passed: {check_shown(check)}", _fg._close_reason_max())     # kept to the reason limit a session's close is held to
    if str(held.get("outcome_text") or "").strip():
        meta["outcome_text"] = str(held["outcome_text"]).strip()      # the mover's own end state, as its close gave it
    it["status"] = "completed"; it["metadata"] = meta
    it["updated"] = it["state_updated"] = it["confirmed"] = now
    with _writes.ITEM_LOCK:
        _writes.save(gid, it, activity=_activity.EVENT)      # no writer, no note: the History line is the change itself ("completed · done — done check passed: …"); the event the check waited for is activity
    print(f"check: {gid} closed, {label} — {it.get('subject')}", file=sys.stderr, flush=True)
    return label, False


def _close_after(gid: str, it: dict[str, Any], label: str) -> None:
    """What follows the close, after the item lock is let go: the mover is told, the items that waited on it are released."""
    try:
        _telling.tell_check_closed(gid, it, label)
    except Exception as e:  # noqa: BLE001
        print(f"check: {gid} closed but its keeper was not told: {e}", file=sys.stderr, flush=True)
    _telling.CLOSE_WAS.item = None
    try:
        _wakes.release_after(gid, "done", "", "")
    except Exception as e:  # noqa: BLE001
        print(f"check: {gid} closed but its after releases failed: {e}", file=sys.stderr, flush=True)


def check_fail(gid: str, it: dict[str, Any], check: str, why: str, now: float) -> None:
    """A done check that can no longer pass (a pr_merged whose pull request was closed unmerged, the owner's one rule) fails at once
    instead of reading "not yet" for ever: the check goes, the failure is recorded on the item (metadata.wait_failed),
    the item stays open and both clocks move, as a wait ending does. The server's own act:
    no page owed, the History says it. The item's mover is told at once (tell_wait_failed)."""
    label = _fail_write(gid, it, check, why, now)
    _telling.tell_wait_failed(gid, it, f"check {label}", why)


def _fail_write(gid: str, it: dict[str, Any], check: str, why: str, now: float) -> str:
    """The write of check_fail, under the item lock (a pass that read the item again holds it already). → the check's label."""
    meta = dict(it.get("metadata") or {})
    meta.pop("check", None); meta.pop("idle", None); meta.pop("waiting", None); meta.pop("watch_reason", None)
    label = check_label(check)
    meta["wait_failed"] = {"what": f"check {check_shown(check)}", "why": why, "at": now}
    it["metadata"] = meta
    it["updated"] = it["state_updated"] = now
    with _writes.ITEM_LOCK:
        _writes.save(gid, it, note=f"check failed: {check_shown(check)}: {why}; the item stays open")
    print(f"check: {gid} failed, {label}: {why} — {it.get('subject')}", file=sys.stderr, flush=True)
    return label


def check_wait(gid: str, it: dict[str, Any], check: str) -> None:
    """A done check that is met while the item waits on the owner's decision (needs holds decision) does not close it: closing would drop
    the ask he has not answered. The item stays open, as it was (no clock moves, nothing cleared), and one line says the check is met and
    waits for the decision: the server's own note and the History. The pass calls this once per check (its record,
    items[gid]["met"], keeps the check text); the first pass after the decision is cleared closes the item as any passed check does."""
    label = check_label(check)
    with _writes.ITEM_LOCK:
        _writes.save(gid, it, note=f"done check met: {check_shown(check)}; the item needs {_mgates.asked_word(it.get('metadata') or {})}'s decision, so it stays open and the server closes it once the decision is cleared", activity=_activity.EVENT)
    print(f"check: {gid} met, {label}: waits for the decision before it closes — {it.get('subject')}", file=sys.stderr, flush=True)


def check_unchanged(gid: str, it: dict[str, Any]) -> dict[str, Any] | None:
    """The item read again after its check passed → the fresh record when it is still open and as it was at the load (the store
    keeps no revision counter: `updated` moves on every write, and the whole record is compared, which catches a re-key or a
    write that left the clock alone too), else None. The check's call (a GET of up to 20 s) runs between the load and the
    close; a session's write in that window (a new next, a cleared check, a close of its own) would be overwritten by the
    loaded copy, so such a pass skips the item and the next pass reads it afresh (the review of the first cut)."""
    try:
        again = _load(gid)
    except Exception:
        return None
    if again.get("status") != "open" or again.get("updated") != it.get("updated") or again != it:
        return None
    return again


def check_tick(now: float | None = None) -> list[str]:
    """One pass over the open items' done checks (at most once a minute; the runner calls it every 60 s). → the gids closed."""
    now = time.time() if now is None else now
    if now - CHECK_LAST[0] < CHECK_EVERY:
        return []
    CHECK_LAST[0] = now
    st = checks_load()
    items: dict[str, Any] = {}
    closed: list[str] = []
    failed = 0
    seen_refs: set[str] = set()
    for gid, _p in _item_files():
        try:
            it = _load_open(gid)
        except Exception:
            continue
        if it is None:
            continue
        meta = it.get("metadata") or {}
        check = " ".join(str(meta.get("check") or "").split())
        if not check:
            continue
        keep = {"met": check} if (st["items"].get(gid) or {}).get("met") == check else {}     # the waiting note was written for this check: a pass that cannot tell (an error, a race) keeps the record, only a clean "not met" resets it
        try:
            ok, err = check_eval(check, now, st["github"])
        except Exception as e:  # noqa: BLE001  — a check that raises is an error like any other: logged, tried again
            ok, err = False, f"{type(e).__name__}: {e}"
        if not err and ok and _hooks().rmod_needs_kind(it) == "call":     # met while his decision is open: the item waits (one line, once), and the check closes it on a later pass
            with _writes.ITEM_LOCK:         # the recheck and the write are one step: nothing writes the item between them
                fresh = check_unchanged(gid, it)
                if fresh is not None and _hooks().rmod_needs_kind(fresh) == "call" and not keep:
                    check_wait(gid, fresh, check)
            if fresh is not None and _hooks().rmod_needs_kind(fresh) == "call":
                items[gid] = {"err": "", "at": now, "met": check}
                CHECK_LOGGED.pop(gid, None)
            else:
                print(f"check: {gid} changed while its check ran, left for the next pass", file=sys.stderr, flush=True)
                if keep:
                    items[gid] = {"err": "", "at": now, **keep}
            if check.startswith("pr_merged "):
                seen_refs.add(check_ref(check[len("pr_merged "):]))
            continue
        if not err and ok:
            with _writes.ITEM_LOCK:         # the recheck and the write are one step: nothing writes the item between them
                fresh = check_unchanged(gid, it)
                label, was_held = _close_write(gid, fresh, check, now) if fresh is not None else ("", False)
            if fresh is not None and was_held:      # held open: the item is marked State handling (live_read.py); its mover is told with the lock let go
                _held_after(gid, fresh, label)
                CHECK_LOGGED.pop(gid, None)
                continue
            if fresh is not None:
                _close_after(gid, fresh, label)
                closed.append(gid)
                CHECK_LOGGED.pop(gid, None)
                continue
            # written or closed while the check ran: this pass leaves it (its GitHub answer kept, no error recorded), the next reads it afresh
            print(f"check: {gid} changed while its check ran, left for the next pass", file=sys.stderr, flush=True)
            if check.startswith("pr_merged "):
                seen_refs.add(check_ref(check[len("pr_merged "):]))
            continue
        dead = "" if (err or ok) else check_dead(check, st["github"])     # The owner's one rule: a check that can never pass fails now, never "not yet" for ever
        if dead:
            with _writes.ITEM_LOCK:         # the recheck and the write are one step: nothing writes the item between them
                fresh = check_unchanged(gid, it)
                label = _fail_write(gid, fresh, check, dead, now) if fresh is not None else ""
            if fresh is not None:
                _telling.tell_wait_failed(gid, fresh, f"check {label}", dead)
                failed += 1
                CHECK_LOGGED.pop(gid, None)
                continue
            print(f"check: {gid} changed while its check ran, left for the next pass", file=sys.stderr, flush=True)
            seen_refs.add(check_ref(check[len("pr_merged "):]))
            continue
        if check.startswith("pr_merged "):   # the PR's answer is kept while an item still open names it
            seen_refs.add(check_ref(check[len("pr_merged "):]))
        if err and CHECK_LOGGED.get(gid) != err:
            CHECK_LOGGED[gid] = err
            print(f"check: {gid} {check}: not readable, tried again next pass: {err}", file=sys.stderr, flush=True)
        elif not err:
            CHECK_LOGGED.pop(gid, None)
        more = delivered_tick(gid, it, check, now, st["items"].get(gid) or {}, err) if check.startswith("delivered ") else {}      # the state sala gave, and the sender told again after a wait
        items[gid] = {"err": err, "at": now, **(keep if err else {}), **more, **unread_tick(check, now, st["items"].get(gid) or {}, err, more)}
    st["items"] = items
    st["github"] = {k: v for k, v in st["github"].items() if k in seen_refs}
    try:
        p = checks_path(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8"); os.replace(tmp, p)
    except Exception as e:
        print(f"check: state not saved: {e}", file=sys.stderr, flush=True)
    if closed or failed:
        _hooks().publish()
    return closed
