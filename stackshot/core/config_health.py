"""config_health.py: the [health] settings' accessors (`health_*`), and the check's default limits.

The board health check (stackshot/health/) reads every board every 30 minutes with no model call and starts a model session only for an item a trigger finds. Each setting is declared in config.py and read through the config module
at the call, so a patched `config.get` or `config.CFG` reaches these functions. config.py re-exports the names, so callers read them off the config module. No statement of this module runs anything at import.
"""
from __future__ import annotations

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


def _c() -> Any:
    from stackshot.core import config      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    return config


def health_mode() -> str:
    """[health] mode: "on" (the default), "shadow" (log what it would do, send and write nothing) or "off". A value that is none of them reads as the default."""
    return _c().HEALTH_MODE.value()


def health_judge() -> str:
    """[health] judge: "model" (the default, a tool-less call names who takes the item) or "code" (the deterministic order, no call)."""
    return _c().HEALTH_JUDGE.value()


def health_progress_minutes() -> int:
    """[health] progress_minutes: trigger A, the minutes a session's move may go with no real progress. Default 60; a value below 1 reads as the default."""
    return _c().HEALTH_PROGRESS.value()


def health_unanswered_minutes() -> int:
    """[health] unanswered_minutes: trigger B, the minutes a wake, hand-off or message may go unanswered. Default 30; a value below 1 reads as the default."""
    return _c().HEALTH_UNANSWERED.value()


def health_raise_after_minutes() -> int:
    """[health] raise_after_minutes: the minutes after the check's last action with no move before the item is raised to the owner. Default 60; a value below 1 reads as the default."""
    return _c().HEALTH_RAISE_AFTER.value()


def health_max_calls() -> int:
    """[health] max_calls: the most model calls one run makes. Default 10; a value below 1 reads as the default."""
    return _c().HEALTH_CALLS.value()


def health_max_minutes() -> int:
    """[health] max_minutes: the wall-clock a run may spend on model calls. Default 20; a value below 1 reads as the default."""
    return _c().HEALTH_MINUTES.value()


def health_max_calls_per_day() -> int:
    """[health] max_calls_per_day: the most model calls a board makes in a day. Default 60; a value below 1 reads as the default."""
    return _c().HEALTH_CALLS_PER_DAY.value()


def health_max_raises_per_day() -> int:
    """[health] max_raises_per_day: the most items a board raises to the owner in a day. Default 5; a value below 1 reads as the default."""
    return _c().HEALTH_RAISES_PER_DAY.value()


def health_lane() -> str:
    """[health] lane: the sala lane the calls run on; "" (the default) = the [router] command as it is. A value that is not a lane name (lowercase letters, digits and hyphens) reads as the default."""
    return _c().HEALTH_LANE.value()


def health_model() -> str:
    """[health] model: the model of the calls; "" (the default) = the [router] model."""
    return _c().HEALTH_MODEL.value()


def health_skip_test_items() -> bool:
    """[health] skip_test_items (default true): a test item is never checked."""
    return _c().HEALTH_SKIP_TEST_ITEMS.value()
