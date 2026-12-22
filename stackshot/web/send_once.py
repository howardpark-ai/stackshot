"""send_once.py: an answer sent again after its reply was lost is recorded once.

The page gives each thing it sends an id (the header X-Send-Once, ui/send_js.py) and keeps the id until a reply comes. A second `POST /items/{key}/answer` with the same id, item, person and words gets the first one's code and writes
nothing; one that arrives while the first still runs waits for it. A send that raised keeps no code, so it runs again. The codes are held in memory (the newest KEEP): a restart forgets them."""
from __future__ import annotations

import asyncio
import re
from collections import OrderedDict
from typing import Any, Awaitable, Callable

KEEP = 512
_ID = re.compile(r"[a-z0-9]{8,32}")
_SENT: OrderedDict[tuple[Any, ...], list[Any]] = OrderedDict()      # (item, person, id, what was said) → [lock, code]


async def once(key: tuple[Any, ...], work: Callable[[], Awaitable[str]]) -> str:
    """`work()`'s code, run one time for `key` (its third part the id; a send with none, a plain form's, is run as it is)."""
    if not _ID.fullmatch(key[2]):
        return await work()
    slot = _SENT.setdefault(key, [asyncio.Lock(), None])
    while len(_SENT) > KEEP:
        _SENT.popitem(last=False)
    async with slot[0]:
        if slot[1] is None:
            slot[1] = await work()
        return slot[1]
