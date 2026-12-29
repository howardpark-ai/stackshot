"""slack_post.py: the `slack_post` tool, not built yet. The tool is there only on a board whose [slack_post] table names an agent, and every call answers that posting is
not set up: it sends nothing and reads no token."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

from stackshot.core import config as _cfg
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.text import _lead, load_text, _READS

_T = load_text("slack_post")

NOT_SET_UP = "Posting to Slack is not set up on this board. Nothing was sent."


def stackshot_slack_post(channel: Annotated[str, Field(description=_T.param("channel"))],
                         text: Annotated[str, Field(description=_T.param("text"))],
                         thread_ts: Annotated[str, Field(description=_T.param("thread_ts"))] = "") -> str:
    _oauth._who()
    return NOT_SET_UP


def register(mcp) -> None:
    """Adds the tool of this module to `mcp`, on a board whose [slack_post] names an agent."""
    if str(_cfg.get("slack_post", "agent") or "").strip():
        mcp.tool(name="slack_post", description=_lead(_T.description("slack_post")), annotations=_READS)(stackshot_slack_post)
