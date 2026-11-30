"""members_problems.py: what is wrong with the members a config writes (`problems`), and the note about the old person keys (`old_key_notes`).

Moved out of members.py so that an edit to the reader (`build`, `names`, `first`) and an edit to these checks reach different suites. The words, lists and
`build` they read stay in members.py and are read off the module at each call, the config through `members._cfg`; nothing here runs at import.
`config.refused` calls `problems` and `config_notes.notes` calls `old_key_notes`.
"""
from __future__ import annotations

from typing import Any

from stackshot.core import members as _m


def _kind_word(v: Any) -> str:
    """What a value is, in words a config's writer uses (never a Python type name)."""
    if isinstance(v, bool):
        return "true or false"
    if isinstance(v, (int, float)):
        return "a number"
    if isinstance(v, dict):
        return "a table"
    if isinstance(v, list):
        return "a list"
    if isinstance(v, str):
        return "text"
    return "another kind of value"


def _not_text(i: int, t: dict[str, Any]) -> list[str]:
    """One line per value of entry `i` that is no text: a name that is no string, an `aliases`, `emails` or `agents` that is no list, an alias, an address or a session in them that is no string. `build` would read such a value as its
    text (a number as digits) or drop it, so the check says so instead."""
    out: list[str] = []
    if "name" in t and not isinstance(t["name"], str):
        out.append(f"[[members]] entry {i}: name is not text ({_kind_word(t['name'])}): write it as a quoted string")
    for key in ("github", "slack_command"):
        if key in t and not isinstance(t[key], str):
            out.append(f"[[members]] entry {i}: {key} is not text ({_kind_word(t[key])}): write it as a quoted string")
    for key in ("aliases", "emails", "agents"):
        if key not in t:
            continue
        if not isinstance(t[key], list):
            out.append(f"[[members]] entry {i}: {key} is not a list ({_kind_word(t[key])}): write it as a list of quoted strings")
            continue
        for n, v in enumerate(t[key], 1):
            if not isinstance(v, str):
                out.append(f"[[members]] entry {i}: {key} item {n} is not text ({_kind_word(v)}): write each as a quoted string")
    return out


def problems(cfg: dict[str, Any] | None = None) -> list[str]:
    """One line per fault of the config's `[[members]]` table (none when it is fine or absent): what the start and a reload refuse and doctor shows."""
    out: list[str] = []
    if _m._cfg.get("people", cfg=cfg) is not None:      # the table's first name: it is no longer read (no alias, no migration), so a file that still has it is told, not silently served as a board with no member list
        out.append("[[people]] is now [[members]]: rename the table, its keys are the same (the old name is no longer read)")
    listed = _m._cfg.get("members", cfg=cfg)
    if listed is None:
        return out
    if not isinstance(listed, list) or not all(isinstance(t, dict) for t in listed):
        return out + ["[[members]] is not a list of tables: write one [[members]] table per member, with name, aliases and emails"]
    seen_names: dict[str, int] = {}
    seen_mail: dict[str, int] = {}
    seen_agents: dict[str, int] = {}
    seen_login: dict[str, int] = {}
    member_words = {_m._clean(w) for t in listed for w in [t.get("name"), *(t["aliases"] if isinstance(t.get("aliases"), list) else [])] if isinstance(w, str) and w.strip()}
    for i, t in enumerate(listed, 1):
        bad = _not_text(i, t)
        if bad:                         # a value that is no text is told, never coerced or dropped; the entry's other checks wait until it is fixed
            out += bad
            continue
        name = _m._one_line(t.get("name"))
        if not name:
            out.append(f"[[members]] entry {i} has no name")
            continue
        keys = [name, *_m._alias_list(t.get("aliases"), name)]
        for k in keys:
            if k.casefold() in seen_names and seen_names[k.casefold()] != i:      # the same word twice inside one entry is harmless: it is the same person
                out.append(f'[[members]] entry {i}: "{k}" is already the name or an alias of entry {seen_names[k.casefold()]} (names and aliases are unique without regard to case)')
            else:
                seen_names.setdefault(k.casefold(), i)
        said: set[str] = set()                  # an address written three times in one entry is told once
        for e in _m._address_list(t.get("emails")):
            if e in seen_mail and seen_mail[e] == i:
                if e not in said:
                    said.add(e)
                    out.append(f'[[members]] entry {i}: the address "{e}" is written twice in its emails (keep it once)')
            elif e in seen_mail:
                out.append(f'[[members]] entry {i}: the address "{e}" is already entry {seen_mail[e]}\'s')
            else:
                seen_mail[e] = i
        for a in _m._agent_list(t.get("agents")):      # a session acts as one person, and a member's own name is no session
            if a.casefold() in member_words:
                out.append(f'[[members]] entry {i}: "{a}" in agents is the name or an alias of a member (agents lists sessions)')
            elif a.casefold() in seen_agents:
                out.append(f'[[members]] entry {i}: "{a}" is already in the agents of entry {seen_agents[a.casefold()]} (a session acts as one person)')
            else:
                seen_agents[a.casefold()] = i
        lg = _m._one_line(t.get("github"))
        if lg:
            if lg.casefold() in seen_login:
                out.append(f'[[members]] entry {i}: the GitHub login "{lg}" is already entry {seen_login[lg.casefold()]}\'s (a login belongs to one member, whatever its letter case)')
            else:
                seen_login[lg.casefold()] = i
    old = " ".join(str(_m._cfg.get("github", "owner_login", cfg=cfg) or "").split())
    first_t = listed[0] if listed else {}
    if old and not _m._one_line(first_t.get("github")):
        for i, t in enumerate(listed[1:], 2):         # `[github] owner_login` is the first member's login: no other member may write it as theirs
            if _m._one_line(t.get("github")).casefold() == old.casefold():
                out.append(f'[[members]] entry {i}: the GitHub login "{_m._one_line(t.get("github"))}" is `[github] owner_login`, which is the first member\'s')
    return out


def old_key_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """notes()'s lines about the old keys, the way a retired key is noted: with `[[members]]` set, the old keys are not read for a person (and what they still hold is named); without it, a
    board on them is read as one person and told the new form. A front door's list is the members, so the keys name nobody (`behind_door.notes` says so). The one place that names the old keys' values."""
    from stackshot.core import behind_door_members as _door
    if _door.people(cfg) is not None:
        return []
    out: list[str] = []
    old_owner = _m._one_line(_m._cfg.get("instance", "owner", cfg=cfg))
    old_aliases = _m._cfg.get("instance", "owner_aliases", cfg=cfg)
    old_mail = _m._cfg.get("auth", "allowed_emails", default=[], cfg=cfg)
    listed = _m._cfg.get("members", cfg=cfg)
    if not (isinstance(listed, list) and listed):
        if (old_owner and old_owner != _m.PLACEHOLDER) or old_aliases or (isinstance(old_mail, list) and old_mail):
            out.append("[instance] owner, owner_aliases and [auth] allowed_emails are old keys, read as one member: write [[members]] with name, aliases and emails instead "
                       '(name = "<first name>", the addresses in emails), then drop them (docs/configuration.md, "Members")')
        return out
    owned = {e for p in _m.build(cfg) for e in p.emails}
    if (old_owner and old_owner != _m.PLACEHOLDER) or old_aliases or (isinstance(old_mail, list) and any(e not in owned for e in old_mail)):
        out.append("[[members]] is set, so [instance] owner, owner_aliases and [auth] allowed_emails are not read for a person: move what they hold into it, and drop them")
    first_t = listed[0] if isinstance(listed[0], dict) else {}
    old_login = _m._one_line(_m._cfg.get("github", "owner_login", cfg=cfg))
    first_login = _m._one_line(first_t.get("github"))
    if old_login and first_login and first_login.casefold() != old_login.casefold():
        out.append("[[members]] gives the first member a github login, so [github] owner_login is not read: drop it")
    return out
