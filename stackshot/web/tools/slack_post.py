"""slack_post.py: the `slack_post` tool, on a board whose [slack_post] names an agent: that agent, signed in by its key, posts to the one listed Slack direct message with the server's token (service/slack_post.py)."""
from __future__ import annotations

from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import Field

from stackshot.service import slack_post as _slack
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.text import _lead, load_text

_T = load_text("slack_post", values={"MAX_CHARS": str(_slack.MAX_CHARS)})
_SENDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)      # it only adds, outside the board


def stackshot_slack_post(channel: Annotated[str, Field(description=_T.param("channel"))],
                         text: Annotated[str, Field(description=_T.param("text"))],
                         thread_ts: Annotated[str, Field(description=_T.param("thread_ts"))] = "") -> str:
    return _slack.post(_oauth._agent(), channel, text, thread_ts)      # the caller is the key's agent and nothing the call says


def register(mcp) -> None:
    """Adds the tool of this module to `mcp`, when the board names an agent. Restart-only."""
    if _slack.agent():
        _slack.check_at_start()
        mcp.tool(name="slack_post", description=_lead(_T.description("slack_post")), annotations=_SENDS)(stackshot_slack_post)
