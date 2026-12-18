"""android_link.py: the session links of a page, as an Android phone is given them.

A session name on the board's pages links to the session's view ([client] session_view) with `target="_blank" rel="noopener"`. In the installed app on Android (a Chrome WebAPK) that opens a Custom
Tab, not the installed sala app. A tap test on an Android phone (Chrome 158) showed the same link with no target (a plain `<a href>`) opens the installed app. So a page answered to an Android
request has `target="_blank" rel="noopener"` taken off every link whose address starts with the session view's address; every other client, and every other link, is served as drawn.
Android is read from the request's User-Agent: its token `Android` (Chrome on Android writes it, also in an installed app; a phone asking for the desktop site writes none and is served as a desktop).
Stdlib only: the caller passes the User-Agent and the template."""
from __future__ import annotations

import html
import re

_NEW_TAB = ' target="_blank" rel="noopener"'


def is_android(user_agent: str | None) -> bool:
    """Does this User-Agent say an Android phone or tablet?"""
    return "Android" in (user_agent or "")


def plain_session_links(page: str, template: str) -> str:
    """`page` with `target="_blank" rel="noopener"` taken off each `<a>` whose href starts with the part of `template` ([client] session_view) before `{id}` or `{name}`, as the board writes it (HTML-escaped).
    A template with no address, or one that starts with `{id}` or `{name}`, changes nothing: no link could be told from another."""
    prefix = re.split(r"\{(?:id|name)\}", template or "", maxsplit=1)[0]
    if not prefix or _NEW_TAB not in page:
        return page
    rx = re.compile(r'(<a\b[^>]*?\shref="' + re.escape(html.escape(prefix, quote=True)) + r'[^"]*")' + re.escape(_NEW_TAB))
    return rx.sub(r"\1", page)
