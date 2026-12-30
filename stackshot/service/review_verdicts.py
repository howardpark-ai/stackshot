"""service/review_verdicts.py: the HTTP side of the second review's verdicts (core/review_verdicts.py), and the two messages the server sends about them.

  `POST /client/review-verdict`   `Authorization: Bearer <the token [review_verdicts] key names>`; {repo, pr, head, base, patch_id, result, reasons, run}
  `POST /client/review-verdicts`  `Authorization: Bearer <a delivery key [vm_github] delivery names>`; {repo, pr, head} or {repo, patch_id} → {"on", "verdict", "verdicts"}

web/delivery_gate.py holds each of those two keys to its own routes. No log line, answer or message holds anything the caller wrote but what is checked to a fixed form, and `reasons` is never among it."""
from __future__ import annotations

import os
import re
import sys
import time
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import review_verdicts as _rv
from stackshot.service import vm_github as _vm_github

_SHA = re.compile(r"[0-9a-f]{40}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")


def reviewer_key(name: str) -> bool:
    """Whether the client name `name` is a reviewer's: by the name alone, so it is held to its route whatever the config says."""
    return name.endswith(_rv.SUFFIX)


def _say(line: str) -> None:
    print(f"review verdicts: {line}", file=sys.stderr, flush=True)


def write(who: str, body: Any) -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the client name `who` whose token the request proved ("" = none)."""
    try:
        if not who:
            return 401, {"error": "unauthorized: the reviewer's token is required"}
        key = _rv.key_name()
        if not key:
            return 404, {"error": "no such write"}
        if who != key:
            _say(f"caller={who} refused: not the reviewer's key")
            return 403, {"error": "only the reviewer's key may record a verdict"}
        status, out = _rv.add(body)
    except (_rv.Unreadable, OSError) as e:
        _say(f"not stored: {e.__class__.__name__}")
        return 503, {"error": "the verdict could not be stored"}
    _say(f"caller={who} answered {status}" + (f" {body['result']} pr={body['pr']} head={body['head']}" if status == 200 else ""))
    return status, out


def read(who: str, body: Any) -> tuple[int, dict[str, Any]]:
    try:
        if not who:
            return 401, {"error": "unauthorized: a delivery key is required"}
        if who not in _vm_github.delivery(_vm_github.table()):
            return 403, {"error": "only a delivery key may read these"}
        keys = set(body) if isinstance(body, dict) else set()
        if keys not in ({"repo", "pr", "head"}, {"repo", "patch_id"}):
            return 400, {"error": "the fields are repo, pr and head, or repo and patch_id"}
        sha = body.get("head", body.get("patch_id"))
        if not (isinstance(body["repo"], str) and _REPO.fullmatch(body["repo"]) and isinstance(sha, str) and _SHA.fullmatch(sha) and ("pr" not in body or (type(body["pr"]) is int and body["pr"] > 0))):
            return 400, {"error": "repo = owner/name, pr = a number, head and patch_id = 40 lower-case hex digits"}
        return 200, _rv.lookup(body["repo"], pr=body.get("pr"), head=body.get("head", ""), patch_id=body.get("patch_id", ""), required=True)
    except (_rv.Unreadable, _vm_github.Failed, OSError) as e:
        _say(f"not read: {e.__class__.__name__}")
        return 503, {"error": "the verdicts could not be read"}


def _send(to: str, text: str) -> bool:
    from stackshot.service import messaging as _messaging  # noqa: PLC0415  (as service/recheck.py sends)
    out = _messaging._message(to, text, "review-verdicts", "server", os.uname().nodename, False, name_items=False)
    return not out.lower().startswith("not passed on")


def tick(now: float | None = None) -> None:
    """The runner's ten-minute look: tell [review_verdicts] alert_to of a hit cap or of verdicts that are not arriving. One that could not be sent is tried again. Never raises."""
    now = time.time() if now is None else now
    try:
        to = str(_cfg.REVIEW_VERDICTS_ALERT_TO.of(_cfg.get("review_verdicts", default=None) or {}) or "").strip()
        for kind, text in _rv.due(now).items():
            if not to:
                _say(f"{kind}: not told, [review_verdicts] alert_to is empty")
            elif not _send(to, text):
                _say(f"{kind}: not delivered, the next look tries again")
                continue
            _rv.told(kind, now)
    except Exception as e:  # noqa: BLE001
        _say(f"tick not run: {e.__class__.__name__}")
