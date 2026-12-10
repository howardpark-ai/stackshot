"""contact.py — an item's contact: the front agent the person the board is for talks to about the item, or the project's lead where there is no front agent.

An item stores it as `metadata.contact`, the session by its permanent id where the fleet registry resolves it (a rename then changes nothing stored), else by the name it was given.
The item page's side column leads with it ("Owner"), linked to its session. It is a filing field: setting it moves no state clock, changes no mover and sends no notice (an update that sets it still moves `updated`, as any write does).

Who is the contact:
  - an item created by a front agent (a user-facing agent: the sessions the person talks to): that agent;
  - an item created by a background agent: the front agent the creator names, one of the project's front agents (the server lists them with their mandates and refuses any other
    name), else the project's -main agent;
  - when the contact retires or turns background, or the item moves to another project, it falls to the project's -main agent, else the configured one front (service/contacts.py `_contact_fall_retired`,
    `_contact_fall_background`, `_contact_after_move` in service/update.py);
  - the configured one front (anchors.sole_front) may be named as the contact of an item of any project;
  - where no front agent can be named (no front agent of the project, no configured or general one), every "else" above ends at the project's lead (anchors.contact_main, which asks anchors.background_lead and passes over an agent that is front on another page).
    A lead is only the contact by that fallback: it cannot be named in `contact`, a stored one is read again each time (a front agent added later takes over), and nothing is sent to it for being the contact
    (anchors.contact_main `front_only`);
  - every open item without one is given one by `tools/backfill_contact.py` (the creator when that was a front agent, else the project's -main, else its lead).

Why `contact` and not `owner`: `owner` is a retired term (tests/retired_terms.toml: it once meant the item's mover, then the keeper of record), `metadata.owner` is still the stored
creator, and the deprecated `owner` parameter of create and update is accepted until [model] owner_param_until. A second meaning for the same key or the same word would make every old
reader and every old session read the wrong thing. `contact` is free, and says what the person does with it.

Pure rules here, no item store: the server (server.py) reads the registry and the sessions and calls these. Imports anchors.py (the page registry) and projects.py (agents only the
record holds), both stdlib only."""
from __future__ import annotations

import re
from typing import Any, Callable

from stackshot.anchors import anchors as _anc

MANDATE_MAX = 160
KEY = "contact"
NONE_WORDS = {"", "none", "clear", "-", "null"}

# the rules the backfill reports its counts by
RULE_HAS = "has_contact"              # an open item that has a live contact, or stores the one it would be given: left as it is
RULE_CREATOR = "creator_front"        # no contact; the creator was a front agent: the creator
RULE_MAIN = "main"                    # no contact; the creator was not a front agent: the project's -main agent, else its lead
RULE_RETIRED = "retired_contact"      # a contact that is no front agent any more: the project's -main agent, else its lead
RULE_NO_MAIN = "no_main"              # the project names no -main agent and no lead: left without a contact
RULE_CLOSED = "closed"                # a closed item is a record: left as it is
RULES = (RULE_CREATOR, RULE_MAIN, RULE_RETIRED, RULE_HAS, RULE_NO_MAIN, RULE_CLOSED)


def _one_line(text: Any, limit: int = MANDATE_MAX) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + " …"


def fronts(project: str, reg: dict[str, dict[str, Any]] | None = None) -> dict[str, str]:
    """The user-facing agents of an item's project → {name: mandate line, one line}. With `reg` None they are the roster's (anchors.roster_fronts), plus the agents only the project record holds (their
    page line still owed, projects.with_pending). Where the roster does not answer, and for a caller that hands in its own registry: the `agents:` entries outside `background:` of the project's page, of its
    top-level page and of its hub, as item_read._hub_sessions reads them, and those record-only agents. {} when the project names none."""
    from stackshot.projects import projects as _prj
    live = reg is None
    reg = _prj.with_pending(_anc.registry() if reg is None else reg, made=True)
    keys = _anc.front_pages(project, reg)
    back: set[str] = set()
    for k in keys:
        back |= {str(x) for x in ((reg.get(k) or {}).get("back_agents") or {})} | set(_anc.surface_agents(reg.get(k) or {}))      # an agent that is not a sala session is no contact an item's person talks to
    out: dict[str, str] = {}
    for k in keys:
        for n, m in ((reg.get(k) or {}).get("agents") or {}).items():
            if str(n) not in back and str(n) not in out:
                out[str(n)] = _one_line(m)
    if not live:
        return out
    names = _anc.roster_fronts(project, reg, lambda: list(out), "contact_fronts")
    owed = [n for k in keys for n in ((reg.get(k) or {}).get("owed_agents") or {}) if n in out]      # the roster does not read these claims yet
    mandates = {str(n): _one_line(m) for k in reversed(keys) for n, m in ((reg.get(k) or {}).get("agents") or {}).items()}
    order = list(out)
    return {n: mandates.get(n, "") for n in sorted(dict.fromkeys([*names, *owed]), key=lambda n: order.index(n) if n in order else len(order))}


def listing(choices: dict[str, str]) -> str:
    """The front agents as a refusal or a reply names them: `name (mandate); name (mandate)`; "none listed" when there are none."""
    return "; ".join(f"{n} ({m})" if m else n for n, m in choices.items()) or "none listed"


def refusal(name: str, project: str, choices: dict[str, str], main: str = "", sole: str = "") -> str:
    """The text of a refused contact: the name is no front agent of the project; the allowed ones, each with its mandate, and the configured one front (`sole`) when there is one: it is accepted for any project."""
    also = f" The configured front agent {sole} is accepted for any project." if sole else ""
    if not choices:
        return (f"Refused: contact={name} is not a front agent of {project}, and the project lists none of its own"
                + (f" (leave contact out and the contact is {main})" if main else "") + "." + also)
    return (f"Refused: contact={name} is not a front agent (a user-facing agent) of {project}. A contact is the front agent the item's person talks to about it; "
            f"{project}'s are: {listing(choices)}." + also + (f" Leave contact out and it is {main}." if main else ""))


def plan(item: dict[str, Any], *, creator_front: bool, main: str, alive: Callable[[str], bool]) -> tuple[str, str]:
    """What the backfill does with one item → (the contact to store, "" for no change; the rule it falls under, one of RULES).
    `creator_front`: the item's creator is a front agent; `main`: the one the item's project's contact falls to, its -main agent or its lead ("" when none); `alive(contact)`: the stored contact is still a front agent."""
    if item.get("status") != "open":
        return "", RULE_CLOSED
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    have = str(meta.get(KEY) or "").strip()
    if have and (have == main or alive(have)):      # `have == main`: a stored lead is no front agent, and writing it again would change nothing
        return "", RULE_HAS
    if have:                                    # stored, but no front agent any more (it retired, or never was one)
        return (main, RULE_RETIRED) if main else ("", RULE_NO_MAIN)
    creator = str(meta.get("owner") or "").strip()
    if creator and creator_front:
        return creator, RULE_CREATOR
    return (main, RULE_MAIN) if main else ("", RULE_NO_MAIN)
