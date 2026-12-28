"""tools/crossing_report.py — the daily line of what crossed a board's boundary, or was refused at it.

Reads the access log of every board of the registry (core/access_log.py: `<paths.state>/access/YYYY-MM.jsonl`) for one calendar day in the instance timezone and, only when that day had a crossing, a request not filed or a refusal of
the board rule, sends ONE line as a message that asks nothing (fyi). A day with none sends nothing. It reads the logs and never writes them.

The line is for `[crossing_report] to` (default: `[audit] summary_to`). A project there (page key or id) means its lead agent: a message to a project that asks nothing is archived by the router and reaches no agent. A front agent
or a member never gets it; with no agent to send to, nothing is sent and the day stays unsent. The line names the first board by `boards.main_name()`, not its id.

    crossing_report.py run [--dry-run] [--force] [--day YYYY-MM-DD]
    audit.py crossings [--dry-run] [--force] [--day YYYY-MM-DD]        the same; the audit's unit runs it once a run, under the main board's config (audit/all_boards.py MAIN_SCANS)

What a log line counts as:
    a request          `cross_board_request` with outcome `ok`: another board's agent filed work here; or `observed`: a hand-off that skipped the front, delivered before the request path starts refusing it
    not filed          `cross_board_request` with outcome `error` (reason `not-filed`): another board's agent asked and no item could be filed
    a refusal          `cross_board_request` with outcome `refused`; `board_refused`; and `agent_key_refused` with a reason of the board rule (BOARD_REASONS). Refusals of a key or a sign-in are not counted
    a write let through    `agent_key_shadow`, rule `other-board`, outcome `refused`: `[agent_keys] mode = "observe"` let a write of another board's agent through
A `message` to another board's agents (`cross-board-message`) is a note, and is not counted.

The message goes through client.py with this machine's token (POST /client/message), as the other daily reports do: that route is no tool call, so the board-rule check does not judge it, and it goes from the main
board to a page of the main board. A day is sent once (`<paths.state>/crossing-report/sent.json`). A board whose log cannot be read is named in the line, which is then sent even with nothing to count: no line must mean
nothing happened. For the same reason a run that fails sends one line saying so.

`[crossing_report]` in stackshot.toml: enabled (default true), to, sender (default "stackshot crossing report"). Stdlib plus the repo's modules."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import collections
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

from stackshot.core import boards as _boards  # noqa: E402
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.core import members as _members  # noqa: E402
from stackshot.tools.catch_report import _read_sent, _write_sent, deliver_client  # noqa: E402
from stackshot.core.text import one_line as _one_line

SENDER = "stackshot crossing report"
BOARD_REASONS = ("other-board", "unknown-sender", "wrong-board")      # service/agent_keys.py: the rules that keep an agent on its own board
REQUEST, NOT_FILED, REFUSED, LET_THROUGH = "request", "not filed", "refused", "let through"
SHOWN = 20          # distinct entries the line lists before "+N more"
Deliver = Callable[[str, str, str], tuple[bool, str]]


def settings() -> dict[str, Any]:
    """[crossing_report] from the instance config, defaults filled in."""
    c = _cfg.get("crossing_report") or {}
    on = c.get("enabled", True)
    return {
        "enabled": on is True or str(on).strip().lower() in ("true", "1", "yes"),
        "to": str(c.get("to") or "").strip() or _cfg.audit_summary_to(),
        "sender": str(c.get("sender") or "").strip() or SENDER,
    }


def state_file() -> Path:
    return _cfg.state("crossing-report") / "sent.json"


def _word(v: Any) -> str:
    """A name out of a log line as the report writes it: one line, short."""
    return _one_line(v)[:60] or "?"


def _board_word(v: Any) -> str:
    """A board as the line names it: the first board by its reader-facing name, never its internal id while it has one."""
    word = _word(v)
    return _word(_boards.main_name() or word) if word == _boards.MAIN else word


def lead_of(to: str) -> str:
    """The agent a line for `to` goes to: a project's lead (autospawn.report_to), a session name as it stands. "" when that is nobody, a front agent or a member."""
    from stackshot.anchors import anchors as _anc  # noqa: PLC0415 — the registry is read only when a line is sent
    from stackshot.projects import projects as _prj  # noqa: PLC0415
    from stackshot.service import autospawn  # noqa: PLC0415
    name = _prj.to_key(to)
    if re.match(_cfg.page_dirs_re() + "/", name):
        name = autospawn.report_to(name.removesuffix(".md"))
    elif (_anc.session_roles().get(name) or {}).get("role") == "front":
        name = ""
    return "" if _members.is_member(name) else name


def deliver_lead(to: str, text: str, sender: str) -> tuple[bool, str]:
    """deliver_client to `lead_of(to)` -> (delivered, who and the server's answer, or why nothing was sent)."""
    agent = lead_of(to)
    if not agent:
        return False, f"not sent: {to} names no lead agent (a front agent and a member never get this line)"
    ok, said = deliver_client(agent, text, sender)
    return ok, f"to {agent}: {said}"


def classify(rec: dict[str, Any], board: str) -> tuple[str, str] | None:
    """(kind, what the report says) of a log line of `board`, or None when it is no crossing, failed filing or refusal of the board rule."""
    event, outcome, reason = rec.get("event"), rec.get("outcome"), rec.get("reason")
    detail = rec.get("detail") if isinstance(rec.get("detail"), dict) else {}
    who = _word(rec.get("actor"))
    if detail.get("from_board"):
        who += f" of {_board_word(detail['from_board'])}"
    where = _board_word(rec.get("board") or board)
    if event == "cross_board_request" and outcome in ("ok", "observed"):
        past = ", not through the front" if outcome == "observed" else ""
        return REQUEST, f"{who} to {_word(detail.get('to'))} on {where}{past}"
    if event == "cross_board_request" and outcome == "error":
        return NOT_FILED, f"{who} to {_word(detail.get('to'))} on {where}"
    if (event == "cross_board_request" and outcome == "refused") or event == "board_refused" or (event == "agent_key_refused" and reason in BOARD_REASONS):
        return REFUSED, f"{who} on {where} ({_word(reason)})"
    if event == "agent_key_shadow" and outcome == "refused" and reason == "other-board":
        return LET_THROUGH, f"{who} on {where}"
    return None


def collect(day: dt.date, boards: list[Any] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """(the (kind, words) of every crossing, failed filing and refusal of `day` on every board, the boards whose log could not be read)."""
    unread: list[str] = []
    if boards is None:
        boards, skipped = _boards.listing()
        unread += [name for name, _why in skipped]
    zone = _cfg.tz()
    ends = [dt.datetime.combine(day, t, zone).astimezone(dt.timezone.utc) for t in (dt.time.min, dt.time.max)]
    months = sorted({e.strftime("%Y-%m") for e in ends})          # the files are one per UTC month: a day at a month's edge is in two
    found: list[tuple[str, str]] = []
    for b in boards:
        if b.state is None:
            continue
        try:
            for month in months:
                try:
                    text = (b.state / "access" / f"{month}.jsonl").read_text(encoding="utf-8", errors="replace")
                except FileNotFoundError:
                    continue
                for line in text.splitlines():
                    try:
                        rec = json.loads(line)
                        at = dt.datetime.strptime(rec["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                    except (ValueError, KeyError, TypeError):
                        continue
                    if at.astimezone(zone).date() == day and (hit := classify(rec, b.name)):
                        found.append(hit)
        except OSError:
            unread.append(b.name)
    return found, unread


def build(day: dt.date, found: list[tuple[str, str]], unread: list[str]) -> str:
    """The one line of `day`."""
    z = _cfg.tz_abbr(dt.datetime.combine(day, dt.time(12, 0)))
    kinds = collections.Counter(k for k, _ in found)
    counts = [f"{kinds[k]} {one if kinds[k] == 1 else many}" for k, one, many in
              ((REQUEST, "request", "requests"), (NOT_FILED, "request not filed", "requests not filed"), (REFUSED, "refusal", "refusals"), (LET_THROUGH, "write let through", "writes let through")) if kinds[k]]
    parts = [f"Cross-board, {day.isoformat()} ({z}): " + (", ".join(counts) or "nothing counted")]
    entries = list(collections.Counter(found).items())
    parts += [f"{kind}: {words}" + (f" x{n}" if n > 1 else "") for (kind, words), n in entries[:SHOWN]]
    if len(entries) > SHOWN:
        parts.append(f"+{len(entries) - SHOWN} more")
    if unread:
        parts.append("could not read the log of " + ", ".join(map(_board_word, unread)))
    return "; ".join(parts)


def run(*, dry: bool = False, force: bool = False, day: dt.date | None = None, now: float | None = None, cfg: dict[str, Any] | None = None,
        deliver: Deliver = deliver_lead, state: Path | None = None) -> dict[str, Any]:
    """-> {"day": the date, "text": the line, "sent": bool, "why": what happened}. Sends the line of yesterday (or `day`) once."""
    cfg = cfg or settings()
    d = day or _yesterday(now)
    sp = state or state_file()
    done = _read_sent(sp)
    key = d.isoformat()
    if key in done["days"] and not force and not dry:
        return {"day": d, "text": "", "sent": False, "why": "already sent"}
    found, unread = collect(d)
    if not found and not unread:
        return {"day": d, "text": "", "sent": False, "why": "nothing crossed"}
    text = build(d, found, unread)
    if dry:
        return {"day": d, "text": text, "sent": False, "why": "dry run"}
    if not cfg["enabled"]:
        return {"day": d, "text": text, "sent": False, "why": "not enabled ([crossing_report] enabled)"}
    return _send(d, key, text, cfg, deliver, sp, done)


def _yesterday(now: float | None = None) -> dt.date:
    return dt.datetime.fromtimestamp(time.time() if now is None else now, _cfg.tz()).date() - dt.timedelta(days=1)


def _send(d: dt.date, key: str, text: str, cfg: dict[str, Any], deliver: Deliver, sp: Path, done: dict[str, Any]) -> dict[str, Any]:
    ok, said = deliver(cfg["to"], text, cfg["sender"])
    if not ok:
        return {"day": d, "text": text, "sent": False, "why": said}
    done["days"] = sorted({*done["days"], key})[-120:]
    try:
        _write_sent(sp, done)
    except OSError as e:
        return {"day": d, "text": text, "sent": True, "why": f"sent to {cfg['to']}, but not recorded ({e}): the next run will send it again until the record can be written"}
    return {"day": d, "text": text, "sent": True, "why": f"sent for {cfg['to']} {said}"}


def report_failure(day: dt.date, error: BaseException, *, cfg: dict[str, Any] | None = None, deliver: Deliver = deliver_lead, state: Path | None = None) -> None:
    """The one line of a run that failed, once a day; `day` stays unsent, so a later run that works still sends its line."""
    cfg = cfg or settings()
    sp = state or state_file()
    done = _read_sent(sp)
    key = f"failed:{day.isoformat()}"
    if cfg["enabled"] and key not in done["days"]:
        _send(day, key, f"Cross-board report for {day.isoformat()} failed ({error.__class__.__name__}): see the audit unit's log", cfg, deliver, sp, done)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    a = list(argv)
    if a and a[0] == "run":
        a = a[1:]
    dry, force, day = False, False, None
    while a:
        k = a.pop(0)
        if k == "--dry-run":
            dry = True
        elif k == "--force":
            force = True
        elif k == "--day" and a:
            try:
                day = dt.date.fromisoformat(a.pop(0))
            except ValueError:
                print("crossing report: --day takes a date, YYYY-MM-DD", file=sys.stderr)
                return 2
        else:
            print("usage: crossing_report.py run [--dry-run] [--force] [--day YYYY-MM-DD]", file=sys.stderr)
            return 2
    try:
        res = run(dry=dry, force=force, day=day)
    except Exception as e:  # noqa: BLE001  — a failed run must not look like a quiet day
        if not dry:
            report_failure(day or _yesterday(), e)
        print(f"crossing report: failed: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    if res["text"]:
        print(res["text"])
    print(f"crossing report: {res['why']} (day {res['day']})")
    return 0 if res["sent"] or res["why"] in ("dry run", "already sent", "nothing crossed") or res["why"].startswith("not enabled") else 1


if __name__ == "__main__":
    sys.exit(main())
