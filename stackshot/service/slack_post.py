"""slack_post.py: what the `slack_post` tool does. One agent, signed in by its own key, posts to the one Slack direct message the board's `[slack_post]` table lists, with a token only the server reads, so an
agent that runs where no token may be (a VM) can still post. Off until `agent` is set, `channels` holds exactly one entry whose id is a direct message's (it begins with D), and `token_file` holds a token.

Nothing a caller sends, and no part of the token, is in any reply, error or log line made here: a refusal says which rule, and names at most the one channel the settings list. Each send and each refusal is
one `slack_post` line of the access log (the agent, the channel's name, the outcome and the reason), and a send has an `attempt` line written before it: nothing is sent when that line cannot be written. A send is tried once: after a timeout nobody knows whether Slack took it, and the reply says so.

`post_from_server` is the same send for the server's own use (the For you list with `slack_command = "slack_post"`): it needs no `agent`."""
from __future__ import annotations

import collections
import http.client
import json
import logging
import os
import re
import socket
import stat
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NoReturn

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import access_log as _access
from stackshot.core import config as _cfg

TOOL = EVENT = "slack_post"
URL = "https://slack.com/api/chat.postMessage"
MAX_CHARS = 4000            # of one message as the caller wrote it
RATE, WINDOW = 10, 60.0     # at most RATE sends in WINDOW seconds, counted in this process
TIMEOUT = 10.0
_PARAMS = ("channel", "text", "thread_ts")
_DM_ID = re.compile(r"D[A-Z0-9]{6,}")      # a direct message: a channel (C) and a private one (G) are never posted to
_TOKEN = re.compile(r"xoxb-[!-~]+")     # a Slack bot token, one word of printable ASCII: nothing else is ever sent, so a path set to another service's token file gives that token to nobody
_TS = re.compile(r"\d{1,12}\.\d{1,8}")
_CODE = re.compile(r"[a-z0-9_]{1,60}")
_SENT: "collections.deque[float]" = collections.deque()
_LOCK = threading.Lock()
_LOG = logging.getLogger("stackshot.slack_post")
_BAD_CHANNELS = {   # reason of the record → what [slack_post] channels lacks
    "no-channel": "[slack_post] channels is empty",
    "not-one-channel": "[slack_post] channels holds more than one entry",
    "not-a-direct-message": "the id in [slack_post] channels is not a direct message's (it begins with D)",
}


def agent() -> str:
    """The one agent that may post, "" when the tool is off."""
    return _cfg.SLACK_POST_AGENT.value()


def _channel() -> tuple[str, str, str]:
    """(the name a caller gives, the direct message's id, "") or ("", "", why posting is off: the reason of the record). The whole table is judged: a second entry turns posting off, good or not."""
    table = _cfg.SLACK_POST_CHANNELS.value()
    if not isinstance(table, dict) or not table:
        return "", "", "no-channel"
    if len(table) != 1:
        return "", "", "not-one-channel"
    (name, ident), = table.items()
    if not (isinstance(ident, str) and _DM_ID.fullmatch(ident)):
        return "", "", "not-a-direct-message"
    return str(name), ident, ""


def _token() -> tuple[str, str]:
    """(the bot token of the token file, "") or ("", why there is none: the reason of the record). Read at each call, so adding or removing the file needs no restart."""
    path = _cfg.SLACK_POST_TOKEN_FILE.value()
    word = ""
    try:
        if path:
            fd = os.open(Path(path).expanduser(), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))     # O_NONBLOCK: a FIFO opens without waiting for a writer
            try:
                mode = os.fstat(fd).st_mode      # of the file that is open, so of the one that is read
                if not stat.S_ISREG(mode):
                    return "", "not-a-file"
                if _cfg.secret_mode_text(mode):
                    return "", "open-mode"
                with os.fdopen(fd, "rb", closefd=False) as f:
                    word = f.read().decode("ascii").strip()
            finally:
                os.close(fd)
    except (OSError, RuntimeError):
        word = ""
    except ValueError:          # not ASCII: something is there, and it is no bot token
        return "", "not-a-bot-token"
    if not word:
        return "", "off"
    return (word, "") if _TOKEN.fullmatch(word) else ("", "not-a-bot-token")


def _record(outcome: str, who: str, reason: str = "", channel: str = "") -> bool:
    """One line of the access log; False when it did not reach the file."""
    return _access.event(EVENT, outcome, actor=who or "?", board=str(_cfg.get("behind_frontdoor", "board_name") or ""), reason=reason, tool=TOOL, detail={"channel": channel} if channel else None)


def _refuse(who: str, reason: str, text: str, channel: str = "") -> NoReturn:
    _record("refused", who, reason, channel)
    raise ToolError(f"Refused: {text}")


def check_at_start() -> None:
    """Say once, as the server starts, that posting is off because of `channels`. Each call judges the table again."""
    why = _channel()[2]
    if why:
        _LOG.warning("slack_post: posting is off: %s", _BAD_CHANNELS[why])
        _record("refused", "", why)


def check_shape(who: str, args: Any) -> None:
    """Refuse arguments that are not the tool's three strings, before anything validates them: a schema error quotes the value it was given, and here that is a message."""
    a = {} if args is None else args
    if not (isinstance(a, dict) and set(a) <= set(_PARAMS) and {"channel", "text"} <= set(a) and all(isinstance(v, str) for v in a.values())):
        _refuse(who, "arguments", "slack_post takes channel and text, and thread_ts for a reply in a thread, each of them a string, and nothing else.")


def _escape(text: str) -> str:
    """As Slack asks: with these three escaped a text makes no mention (`<!channel>`, `<@U…>`) and no link of its own wording."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:      # a followed redirect would carry the token to another address
        return None


def _send(token: str, payload: dict[str, Any]) -> tuple[str, str, str]:
    """(outcome, reason, message ts). The outcome is ok, failed (not posted) or unknown (it may have been). No text of an exception or of Slack's answer is passed on, except an error code that looks like one."""
    request = urllib.request.Request(URL, data=json.dumps(payload).encode("ascii"), headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as response:
            answer = json.loads(response.read(1_000_000))
    except urllib.error.HTTPError as e:
        e.close()
        return ("unknown" if e.code >= 500 else "failed"), f"http_{e.code}", ""
    except urllib.error.URLError as e:
        if isinstance(e.reason, (ConnectionRefusedError, socket.gaierror)):
            return "failed", "not_reached", ""
        return "unknown", "no_answer", ""
    except (OSError, ValueError, http.client.HTTPException):
        return "unknown", "no_answer", ""
    if not isinstance(answer, dict):
        return "unknown", "no_answer", ""
    if answer.get("ok") is not True:
        code = answer.get("error")
        return "failed", code if isinstance(code, str) and _CODE.fullmatch(code) else "error", ""
    ts = answer.get("ts")
    return "ok", "", ts if isinstance(ts, str) and _TS.fullmatch(ts) else ""


def _payload(ident: str, text: str) -> dict[str, Any]:
    return {"channel": ident, "text": _escape(text), "unfurl_links": False, "unfurl_media": False}


def post_from_server(who: str, text: str) -> tuple[str, str]:
    """Send `text` for a part of the server itself, named `who` in the access log. There is no caller, so `agent`, the channel argument and the tool's limits do not apply; the channel and token checks, the
    escaping and the access-log lines are the tool's. → (outcome, reason): ok, failed (not posted) or unknown (it may have been)."""
    name, ident, why = _channel()
    token = ""
    if not why:
        token, why = _token()
    if why:
        _record("refused", who, why)
        return "failed", why
    if not _record("attempt", who, channel=name):
        return "failed", "no-log"
    outcome, reason, _ts = _send(token, _payload(ident, text))
    _record(outcome, who, reason, name)
    return outcome, reason


def post(who: str, channel: str, text: str, thread_ts: str = "") -> str:
    """Send `text` for `who`, the agent signed in by its key ("" for any other caller); the reply line, or a ToolError."""
    allowed = agent()
    if not allowed:
        _refuse(who, "off", "Slack posting is off on this server.")
    if not who or not _anc.same_session(who, allowed):
        _refuse(who, "caller", "this caller may not post to Slack.")
    name, ident, why = _channel()
    if why:
        _refuse(who, why, f"Slack posting is off on this server: {_BAD_CHANNELS[why]}.")
    token, why = _token()
    if why:
        _refuse(who, why, "Slack posting is off on this server.")
    if channel != name:
        _refuse(who, "channel", f"channel is not on the list. Allowed: {name}.")
    if thread_ts and not _TS.fullmatch(thread_ts):
        _refuse(who, "thread", "thread_ts is the ts of a message, as a reply of this tool gives it.", channel)
    if not text.strip():
        _refuse(who, "text", "text is empty.", channel)
    if len(text) > MAX_CHARS:
        _refuse(who, "too-long", f"text is longer than {MAX_CHARS} characters. Shorten it.", channel)
    with _LOCK:
        now = time.monotonic()
        while _SENT and now - _SENT[0] >= WINDOW:
            _SENT.popleft()
        full = len(_SENT) >= RATE
        if not full:
            _SENT.append(now)
    if full:
        _refuse(who, "rate", f"no more than {RATE} messages in {int(WINDOW)} seconds. Wait, then send.", channel)
    payload = _payload(ident, text)
    if thread_ts:
        payload["thread_ts"] = thread_ts
    if not _record("attempt", who, channel=channel):      # before the send: a process that stops in it still leaves a line
        _refuse(who, "no-log", "the access log cannot be written, so nothing was sent.", channel)
    outcome, reason, ts = _send(token, payload)
    _record(outcome, who, reason, channel)
    if outcome == "failed":
        raise ToolError(f"Failed: Slack did not post it ({reason}).")
    if outcome == "unknown":
        raise ToolError(f"Unknown: no clear answer from Slack ({reason}), so it may have posted. Look in the channel before sending again.")
    return f"posted to {channel}" + (f", ts {ts}" if ts else "")
