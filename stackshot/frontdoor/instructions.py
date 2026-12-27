"""instructions.py: the front door's own instructions text.

A proxy server forwards a backend's instructions only when its own are unset, and the front door has several backends, so it writes the text itself:

    <the preface of the config>

    <for a person on a board: call the `start` tool first>

    You are on: <the caller's backends>. <one line on the board argument, when the caller is on a board>

    --- instructions of board a (verbatim) ---
    <the text board a gave when the front door connected to it>

    --- instructions of boards b, c (the same text, verbatim) ---
    ...

Each backend's text is read live from its own initialize reply, kept five minutes for the caller it was read for (a board answers its members only, so one
caller's text is never handed to another; a backend that does not answer, or gives the caller no text, is asked again at the next request), and put in unchanged. A caller sees the backends it is a member of and no other; with no caller (the server's own start) the text is the preface.
"""
from __future__ import annotations

import asyncio
import time

from stackshot.core import frontdoor_identity as ident
from stackshot.frontdoor.backend import log
from stackshot.frontdoor.provider import Door, caller_of

CACHE_SECONDS = 300.0
# Ahead of the boards' own texts: a chat app may read only the start of the instructions, and a board's text is written for agent sessions.
START_LINE = ("Start of a chat: if you are the chat app a person talks to, call the `start` tool before anything else, when your tool list has it, "
              "once for each board you are on (`board` names it). An agent session with its own role does not.")


class Instructions:
    def __init__(self, door: Door):
        self.door = door
        self._cache: dict[tuple[str, str], tuple[float, str]] = {}      # (backend, caller)

    async def _of(self, name: str, user: str) -> str | None:
        if self.door.backends.by_name[name].personal:
            log.info("personal brain call: caller=%s brain=%s tool=%s", caller_of(user), name, "instructions")
        key = (name, self.door.signed_as(user))      # a held connection is answered as one, so its text is kept apart
        have = self._cache.get(key)
        if have and time.monotonic() - have[0] < CACHE_SECONDS:
            return have[1]

        async def read() -> str:
            async with self.door.backends.client(name, user) as c:
                return (c.initialize_result.instructions or "") if c.initialize_result else ""
        try:
            text = await asyncio.wait_for(read(), self.door.settings.backend_timeout_seconds)      # a backend that never answers costs one wait, not the connection
        except asyncio.TimeoutError:
            log.warning("instructions: %s '%s' did not answer in %g s", self.door.backends.by_name[name].kind, name, self.door.settings.backend_timeout_seconds)
            return None
        except Exception as e:      # noqa: BLE001  (the backend is down or refuses: its text is left out this time)
            log.warning("instructions: %s '%s' did not answer (%s: %s)", self.door.backends.by_name[name].kind, name, type(e).__name__, str(e)[:160])
            return None
        if text:      # a board gives no text to a caller it does not list: not kept, so a caller it lists a moment later gets the text
            self._cache[key] = (time.monotonic(), text)
        return text

    async def compose(self, user: str | None) -> str:
        """The instructions text for the caller `user` (None: no caller)."""
        d = self.door
        mine = d.backends_of(user) if user else []
        parts = [d.settings.preface]
        if mine:
            boards = d.boards_of(user)
            if boards and not ident.agent_of(user):
                parts.append(START_LINE)
            line = "You are on: " + ", ".join(f"{d.backends.by_name[n].kind} {d.name_of(n)}" for n in mine) + "."
            if boards:
                line += " Every board tool takes an optional `board` argument naming the board the call is for, by its name; leave it out when you are on only one board, or when the call names its board itself (an item id written `<board>#N`, a bare id in one board's form, or a `to` that only one of your boards has)."
            parts.append(line)
        texts = await asyncio.gather(*(self._of(n, user or "") for n in mine))
        groups: list[tuple[str, list[str]]] = []
        for n, t in zip(mine, texts):
            if not t:
                continue
            for g in groups:
                if g[0] == t:
                    g[1].append(n)
                    break
            else:
                groups.append((t, [n]))
        for text, names in groups:
            kinds = {d.backends.by_name[n].kind for n in names}
            word = (kinds.pop() if len(kinds) == 1 else "backend") + ("s" if len(names) > 1 else "")
            parts.append(f"--- instructions of {word} {', '.join(d.name_of(n) for n in names)} ({'the same text, ' if len(names) > 1 else ''}verbatim) ---\n{text}")
        return "\n\n".join(parts)
