"""config_health.py: the [health] settings, read one by one (`health_*`), and the check's default limits.

The board health check (stackshot/health/) reads every board every 30 minutes with no model call and starts a model session only for an item a trigger finds. Every read goes through the config module
at the call (`_get`), so a patched `config.get` or `config.CFG` reaches these functions. config.py re-exports the names, so callers read them off the config module. No statement of this module runs anything at import.
"""
from __future__ import annotations

import re
from typing import Any

HEALTH_MODES = ("on", "shadow", "off")
HEALTH_JUDGES = ("model", "code")
HEALTH_PROGRESS_MINUTES = 60
HEALTH_UNANSWERED_MINUTES = 30
HEALTH_RAISE_AFTER_MINUTES = 60
HEALTH_MAX_CALLS = 10
HEALTH_MAX_MINUTES = 20
HEALTH_MAX_CALLS_PER_DAY = 60
HEALTH_MAX_RAISES_PER_DAY = 5
HEALTH_SENDER = "stackshot health"      # the label the check's writes and messages carry


def _get(*keys: str, **kw: Any) -> Any:
    from stackshot.core import config as _c      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    return _c.get(*keys, **kw)


def _int(key: str, default: int, low: int = 1) -> int:
    v = _get("health", key)
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        return default
    try:
        n = int(v)
    except ValueError:
        return default
    return n if n >= low else default


def health_mode() -> str:
    """[health] mode: "on" (the default), "shadow" (log what it would do, send and write nothing) or "off". A value that is none of them reads as the default."""
    v = str(_get("health", "mode") or "").strip().lower()
    return v if v in HEALTH_MODES else "on"


def health_judge() -> str:
    """[health] judge: "model" (the default, a tool-less call names who takes the item) or "code" (the deterministic order, no call)."""
    v = str(_get("health", "judge") or "").strip().lower()
    return v if v in HEALTH_JUDGES else "model"


def health_progress_minutes() -> int:
    """[health] progress_minutes: trigger A, the minutes a session's move may go with no real progress. Default 60; a value below 1 reads as the default."""
    return _int("progress_minutes", HEALTH_PROGRESS_MINUTES)


def health_unanswered_minutes() -> int:
    """[health] unanswered_minutes: trigger B, the minutes a wake, hand-off or message may go unanswered. Default 30; a value below 1 reads as the default."""
    return _int("unanswered_minutes", HEALTH_UNANSWERED_MINUTES)


def health_raise_after_minutes() -> int:
    """[health] raise_after_minutes: the minutes after the check's last action with no move before the item is raised to the owner. Default 60; a value below 1 reads as the default."""
    return _int("raise_after_minutes", HEALTH_RAISE_AFTER_MINUTES)


def health_max_calls() -> int:
    """[health] max_calls: the most model calls one run makes. Default 10; a value below 1 reads as the default."""
    return _int("max_calls", HEALTH_MAX_CALLS)


def health_max_minutes() -> int:
    """[health] max_minutes: the wall-clock a run may spend on model calls. Default 20; a value below 1 reads as the default."""
    return _int("max_minutes", HEALTH_MAX_MINUTES)


def health_max_calls_per_day() -> int:
    """[health] max_calls_per_day: the most model calls a board makes in a day. Default 60; a value below 1 reads as the default."""
    return _int("max_calls_per_day", HEALTH_MAX_CALLS_PER_DAY)


def health_max_raises_per_day() -> int:
    """[health] max_raises_per_day: the most items a board raises to the owner in a day. Default 5; a value below 1 reads as the default."""
    return _int("max_raises_per_day", HEALTH_MAX_RAISES_PER_DAY)


def health_lane() -> str:
    """[health] lane: the sala lane the calls run on; "" (the default) = the [router] command as it is. A value that is not a lane name (lowercase letters, digits and hyphens) reads as the default."""
    v = str(_get("health", "lane") or "").strip()
    return v if re.fullmatch(r"[a-z][a-z0-9-]*", v) else ""


def health_model() -> str:
    """[health] model: the model of the calls; "" (the default) = the [router] model."""
    return str(_get("health", "model") or "").strip()


def health_skip_test_items() -> bool:
    """[health] skip_test_items (default true): a test item is never checked."""
    return _get("health", "skip_test_items") is not False
