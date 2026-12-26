"""shell_links.py: the owner's Shell has one address, [steps] shell_url, and a write that holds another one is rewritten to it.

A writer that types a Shell address from memory gets it wrong (an old session name, another front of the same pages), and the member then opens the wrong page. So
the item write (service/create.py create_item, service/update.py update_item) passes its text arguments through here. The words of a member (`said`) are not read.

A link counts as a Shell link when all three hold, each read from the config (no host or session name is written here):
- its host is one this instance serves pages on ([steps] shell_url, [instance] board_url, [auth] base_url, [client] url, session_view, mockup_hosts, [sessions_proxy] url and host);
- its path is a page of one session or of a terminal (/s/<name>, /terminal, /tty, /chat, under /sessions or not), or the path of shell_url;
- the session it names is the shell's kind: the last `-` part of the name shell_url holds (a shell_url ending `=<x>-shell` gives `shell`), alone or as a name's ending.
  The shell_url path with no name at all is a Shell link too.
Every other link stands as written, a session's own page (/s/<another session>) included."""
from __future__ import annotations

import dataclasses
import functools
import inspect
import re
import sys
from typing import Any, Callable
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from stackshot.core import config as _cfg
from stackshot.core import sessions_proxy_config as _spc

# The parameters of the item write that hold text a writer composed.
FIELDS = frozenset({"subject", "description", "next", "ask", "options", "draft", "draft_head", "brief", "happened", "step", "work", "goal", "check", "reason", "outcome_text",
                    "supplies", "wait_reason", "wait_basis", "watch_reason", "expected_reason", "step_proof", "links", "contact", "reword", "waits", "busy_note", "route_record"})
_PAGE = re.compile(r"(?:/sessions)?/(?:s/(?P<name>[^/]+)|terminal|tty(?:/.*)?|chat)")
_TAIL = ".,;:!?*_~&"      # punctuation of the sentence or the markup around a link, not of the link


def _name_of(u: Any) -> str:
    """The session a page address names: its last query value, else its last path segment."""
    values = [v for _, v in parse_qsl(u.query)]
    return values[-1] if values else unquote(u.path.rstrip("/").rsplit("/", 1)[-1])


def _rules() -> "tuple[str, re.Pattern[str], Callable[[str], bool]] | None":
    """(the address to write, the pattern of a link on one of the instance's hosts, is this link a wrong Shell link), or None when no Shell link is configured."""
    url = _cfg.shell_url()
    if not url or _cfg.owner_shell_mode() != "sala-shell":
        return None
    conf = urlsplit(url)
    word = _name_of(conf).rsplit("-", 1)[-1].casefold()
    proxy = _spc.settings()
    bases = [url, _cfg.get("instance", "board_url"), _cfg.get("auth", "base_url"), _cfg.get("client", "url"), _cfg.get("client", "session_view"), proxy.url]
    hosts = {urlsplit(b).hostname for b in bases if isinstance(b, str) and b.startswith(("http://", "https://"))}
    mockups = _cfg.get("client", "mockup_hosts")
    hosts |= {proxy.host, *(mockups if isinstance(mockups, list) else [])}
    hosts = {h.casefold() for h in hosts if isinstance(h, str) and h}
    if not word or not hosts:
        return None
    target = url
    if url.startswith("/"):      # a path: written into text it needs the board's host to open
        base = str(_cfg.get("instance", "board_url") or "")
        target = urljoin(base, url) if base.startswith(("http://", "https://")) else url
    goal = urlsplit(target)
    pattern = re.compile(r"(?<![A-Za-z0-9.@/_-])(?:https?://)?(?:" + "|".join(re.escape(h) for h in sorted(hosts, key=len, reverse=True)) +
                         r")(?![A-Za-z0-9-]|\.[A-Za-z0-9])(?::\d+)?(?:[/?#][A-Za-z0-9\-._~:/?#@!$&*+,;=%]*)?", re.I)

    def wrong(link: str) -> bool:
        u = urlsplit(link if "://" in link else "https://" + link)
        path = u.path.rstrip("/")
        if (u.netloc.casefold(), path, u.query) == (goal.netloc.casefold(), goal.path.rstrip("/"), goal.query):
            return False
        same_page = path == conf.path.rstrip("/") and bool(path)
        page = _PAGE.fullmatch(path)
        if not (same_page or page):
            return False
        if same_page and conf.query and not u.query:
            return True
        name = unquote(page["name"]) if page and page["name"] else _name_of(u)
        name = name.casefold()
        return name == word or name.endswith("-" + word)

    return target, pattern, wrong


def _rewrite(value: Any, fix: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return fix(value)
    if isinstance(value, list):
        return [_rewrite(v, fix) for v in value]
    if isinstance(value, dict):
        return {k: _rewrite(v, fix) for k, v in value.items()}
    return value


def apply(arguments: dict[str, Any], what: str) -> tuple[dict[str, Any], str]:
    """(`arguments` with every wrong Shell link in FIELDS replaced, the note for the reply, "" when nothing was). Each replacement is one log line naming `what`."""
    rules = _rules()
    if rules is None:
        return arguments, ""
    target, pattern, wrong = rules
    out, changed = dict(arguments), []
    for field in FIELDS & arguments.keys():
        def fix(text: str, field: str = field) -> str:
            def one(m: "re.Match[str]") -> str:
                link = m[0].rstrip(_TAIL)
                if not wrong(link):
                    return m[0]
                changed.append(field)
                print(f"shell link: {what}: {field}: {link[:200]} rewritten to [steps] shell_url", file=sys.stderr, flush=True)
                return target + m[0][len(link):]
            return pattern.sub(one, text)
        out[field] = _rewrite(arguments[field], fix)
    if not changed:
        return arguments, ""
    return out, f"\nShell link: the address written in {', '.join(sorted(set(changed)))} is not the Shell's; it was saved as {target} (the one configured address; write no other)."


def on_write(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Wraps a write that takes its arguments by name and returns (id, reply) or the reply (create_item): its text arguments are rewritten first and the reply says so."""
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def write(*args: Any, **kwargs: Any) -> Any:
        bound = signature.bind(*args, **kwargs)
        arguments, note = apply(dict(bound.arguments), f"{fn.__name__} {bound.arguments.get('item_id') or '(new item)'}")
        if not note:
            return fn(*args, **kwargs)
        bound.arguments.update(arguments)
        reply = fn(*bound.args, **bound.kwargs)
        return (reply[0], reply[1] + note) if isinstance(reply, tuple) else reply + note

    return write


def on_update(fn: Callable[[Any], str]) -> Callable[[Any], str]:
    """`on_write` for the update write, which takes the one object of its call (service/update_args.py): the object is made again with the rewritten text."""

    @functools.wraps(fn)
    def write(call: Any) -> str:
        arguments, note = apply(call.named(), f"{fn.__name__} {call.item_id or '(new item)'}")
        if not note:
            return fn(call)
        return fn(dataclasses.replace(call, **arguments)) + note

    return write
