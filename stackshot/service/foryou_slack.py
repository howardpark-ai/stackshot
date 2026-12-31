"""foryou_slack.py: the For you list's one Slack hook, the part of the list that needs nothing of server.py: whether a Slack path is configured (`[for_you] slack_command`), the queue and the worker thread
that post an urgent row (so no write waits on a command), and `_for_you_slack_post`, the hook itself.

The words of a post (the line a row makes, the reasons and log lines of a post that failed) are notify/slack.py's. The rows a change of an item makes (whether an item is watched, the row a save makes, the due-date pass) are
service/foryou_events.py's, and they are what call `_foryou_slack` here; what service/telling.py keeps of the list is the close fallback (`tell_close_owner` and the notices after it, with `_FORYOU_FELL`), which reads
service/foryou_events.py's `_FORYOU_FAILED`. A suite that stubs the hook (`_for_you_slack_post`, `_for_you_slack_on`) or shortens the command's timeout (`_FORYOU_SLACK_TIMEOUT`) sets it on
this module (`foryou_slack._for_you_slack_post = ...`), the one place the readers look it up: the due-date pass's read of `_for_you_slack_on` goes through the module as well."""
from __future__ import annotations

import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
from typing import Any

from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.notify import slack as _slack
from stackshot.service import foryou as _fysvc
from stackshot.service import slack_post as _slack_post

# The Slack post never runs on a thread that does other work (the runner, the /client/message pool): _foryou_slack only queues the
# row, and a worker thread of its own posts it. A post that failed or timed out is tried again by the due-date pass (_foryou_tick), at most
# _fy.SLACK_TRIES times in all and only while the row is under 24 h old; every failure is a stderr line.
_FORYOU_Q: "queue.Queue[int]" = queue.Queue()
_FORYOU_INFLIGHT: set[int] = set()       # row ids queued or being posted: a row is never queued twice
_FORYOU_WLOCK = threading.Lock()
_FORYOU_WORKER: list[threading.Thread] = []
_FORYOU_SLACK_TIMEOUT = 30.0             # seconds a Slack command may run before its whole process group is killed
_SERVER_POST = "slack_post"              # a slack_command of exactly this word runs nothing: the server posts, through [slack_post]


def _for_you_slack_on() -> bool:
    """Is there a Slack path at all ([for_you] slack_command set, or a member's own slack_command)? The scenario suite replaces this with the hook."""
    return bool(_cfg.FOR_YOU_SLACK_COMMAND.value()) or any(p.slack_command for p in _members.members())


def _foryou_slack(row: dict[str, Any]) -> None:
    """An urgent row is also posted to Slack, from the worker thread (this only queues it, so no write waits on a command). → nothing."""
    if not _for_you_slack_on():
        return
    rid = int(row["id"])
    with _FORYOU_WLOCK:
        if rid in _FORYOU_INFLIGHT:
            return
        _FORYOU_INFLIGHT.add(rid)
        if not _FORYOU_WORKER or not _FORYOU_WORKER[0].is_alive():
            t = threading.Thread(target=_foryou_slack_work, name="for-you-slack", daemon=True)
            _FORYOU_WORKER[:] = [t]
            t.start()
    _FORYOU_Q.put(rid)


def _foryou_slack_work() -> None:
    while True:
        rid = _FORYOU_Q.get()
        try:
            _foryou_slack_one(rid)
        except Exception as e:  # noqa: BLE001  — the worker never dies on one row
            print(f"for-you: row {rid} Slack worker error: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        finally:
            with _FORYOU_WLOCK:
                _FORYOU_INFLIGHT.discard(rid)
            _FORYOU_Q.task_done()


def _foryou_slack_wait() -> None:
    """Block until the queue is posted (the scenario suite's join; the server never calls it)."""
    _FORYOU_Q.join()


def _foryou_slack_one(rid: int) -> None:
    row = _fysvc.row_by_id(rid)
    if row is None or row.get("slacked"):
        return                             # marked seen meanwhile, or already posted
    own = (_members.person_of(row.get("member")) if row.get("member") else None) or _members.first()      # a row with no member is the first member's; each posts through its own command, when it has one
    cmd = own.slack_command
    if not cmd and not _cfg.FOR_YOU_SLACK_COMMAND.value() and any(p.slack_command for p in _members.members()):
        return                             # another member has a command but this row's member has none and no shared one is set: no post and no log, as before members had commands of their own
    try:
        err = _for_you_slack_post(_slack.message(row), cmd) if cmd else _for_you_slack_post(_slack.message(row))
    except Exception as e:  # noqa: BLE001
        err = f"{e.__class__.__name__}: {e}"
    tries = _fysvc.slack_result(rid, not err)
    if err:
        print(_slack.not_posted(rid, tries, err), file=sys.stderr, flush=True)


def _for_you_slack_post(text: str, command: str = "") -> str:
    """THE SLACK HOOK of the For you list. It holds no posting credential of its own: the word `slack_post` sends through service/slack_post.py
    (the `[slack_post]` table's direct message and token), and otherwise `[for_you] slack_command` names an argv (a script that already posts, such as the
    one a briefing already uses) that gets the text on its standard input; empty (the default) = no Slack path, the row is on the list only.
    `command` is a member's own `[[members]] slack_command`, which a row of that member posts through instead of the shared one (the caller passes it only when the member has one).
    The command runs in a session of its own and its output goes to a file, so a child it leaves behind holds no pipe of ours; past
    _FORYOU_SLACK_TIMEOUT the whole process group is killed. → "" when posted, else why not. The scenario suite replaces this function."""
    import shlex
    cmd = command.strip() or _cfg.FOR_YOU_SLACK_COMMAND.value()
    if cmd == _SERVER_POST:      # before the agents-machine check: nothing runs there
        # An unknown outcome is a failed try like a command killed at its timeout: retried, so it can post twice, never more than SLACK_TRIES times.
        outcome, reason = _slack_post.post_from_server("for-you", text)
        if outcome == "ok":
            return ""
        return f"slack_post: {'no clear answer, it may have posted' if outcome == 'unknown' else 'not posted'} ({reason})"
    if not cmd or _ab.closed():      # the command would run on a machine that is not this board's
        return _slack.NO_PATH
    with tempfile.TemporaryFile() as err:
        try:
            p = subprocess.Popen(_ab.argv(shlex.split(cmd), remote_timeout=_FORYOU_SLACK_TIMEOUT + 5), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)      # [agents_box] ssh set: the command runs on that box, the text on its standard input
        except (OSError, ValueError) as e:
            return f"{e.__class__.__name__}: {e}"
        try:
            p.stdin.write(text.encode("utf-8"))
            p.stdin.close()
        except (BrokenPipeError, OSError):
            pass                          # it did not read its input; its exit status says how it went
        try:
            p.wait(timeout=_FORYOU_SLACK_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)      # the group is the command and whatever it started: none outlives the post
            except (ProcessLookupError, PermissionError, OSError):
                pass
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            return _slack.timed_out(cmd, _FORYOU_SLACK_TIMEOUT)
        if p.returncode == 0:
            _ab.answered()
            return ""
        err.seek(0)
        tail = err.read(300).decode("utf-8", "replace").strip().splitlines()
        if (why := _ab.unreachable(p.returncode, "\n".join(tail))):
            return why                    # the box did not answer over ssh: the post is retried by the queue's own tries, and logged
        return _slack.exited(cmd, p.returncode, tail)
