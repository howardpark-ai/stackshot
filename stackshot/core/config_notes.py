"""config_notes.py: the settings problems the config tells at a start, a reload and in `doctor` (`notes`), and the stall pause it names first.

Moved out of config.py so that a new rule edits this file and not the one every program reads. config.py keeps the names (`notes`, `stall_notes`,
`stall_auth`, `stall_item_answers`) as plain imports, so every caller still reads them off the config module.

Every read goes through the config module at the call (`from stackshot.core import config as _c` inside each function), so a patched
`config.get` or `config.CFG` reaches these functions as it reached the old ones, and nothing here copies CFG, which a reload rebinds. The import is
inside the functions because config.py imports this module while it is still loading. No statement of this module runs anything at import.
"""
from __future__ import annotations

import math
import os
from typing import Any


def _alias_notes(cfg: dict[str, Any] | None) -> list[str]:
    """The lines for `[board] aliases`: an entry that is no alias and why. A config with no path prefix is judged for the front door's one board of this machine, when it has one."""
    from stackshot.core import board_names as _bn
    own = ""
    if not _bn._own_name() and _c_has_aliases(cfg):
        try:
            from stackshot.core import board_addresses as _ba, frontdoor_config as _fc
            mine = _fc.own_boards(_fc.parse(cfg)[0], cfg)
            own = _ba.resolve(mine[0].name, mine[0].address) if len(mine) == 1 else ""
        except Exception:
            own = ""
    return _bn.alias_notes(cfg, own=own)


def _c_has_aliases(cfg: dict[str, Any] | None) -> bool:
    from stackshot.core import config as _c
    return bool(_c.get("board", "aliases", default=None, cfg=cfg))


def _kind_notes(cfg: dict[str, Any] | None) -> list[str]:
    """The lines for `[board] kind`: a value that is neither word, a board with account-reading settings and no kind (it counts as shared, so the hub and the sent-mail watch skip its Gmail, Drive,
    Slack direct-message and GitHub notification reads), and a personal board with more than one member."""
    from stackshot.core import config as _c
    from stackshot.core import members as _m
    raw = _c.get("board", "kind", default=None, cfg=cfg)
    if raw is not None and (not isinstance(raw, str) or raw.strip().lower() not in _c.BOARD_KINDS):
        return [f'[board] kind = {raw!r} is neither "personal" nor "shared", so this board is read as shared (it never reads a person\'s own accounts): write kind = "personal" or kind = "shared"']
    hub = _c.get("anchor_hub", cfg=cfg)
    if raw is None and isinstance(hub, dict) and hub:
        return ['[board] kind is not set, so this board counts as shared and never reads a person\'s own accounts: the anchor hub drops Gmail, Drive, Slack direct-message and GitHub notification routes to it, '
                'the anchors tool refuses to add them and [anchor_hub] sent_mail_watch is off. If it is one person\'s board, set kind = "personal" under [board]; if several people share it, set kind = "shared" to silence this']
    if _c.kind_of(raw) == "personal" and len(_m.build(cfg)) > 1:
        return ["[board] kind = \"personal\" but the board has more than one member: a personal board is one person's, so this board is treated as shared (it never reads a person's own accounts). Drop the other members or set kind = \"shared\""]
    return []


def _agent_keys_notes(cfg: dict[str, Any] | None) -> list[str]:
    """The lines for `[agent_keys]`: a `mode` that is no word of off, observe, enforce (it reads as off, service/agent_keys.py, so the shadow check does nothing and no agent key signs in), and a key rule's day that is no YYYY-MM-DD date (the rule stays off)."""
    from stackshot.core import config as _c
    tab = _c.get("agent_keys", cfg=cfg)
    if tab is None:
        return []
    out = []
    raw = tab.get("mode") if isinstance(tab, dict) else None
    if not isinstance(tab, dict) or (raw is not None and not (isinstance(raw, str) and raw.strip().casefold() in ("off", "observe", "enforce"))):
        out.append(f"[agent_keys] mode = {raw!r} is not off, observe or enforce, so it reads as off: the sender check does nothing and no agent key signs in")
    for key in ("no_key_log_from", "wrong_key_log_from"):
        day = tab.get(key) if isinstance(tab, dict) else None
        if day is not None and _c.iso_day(day) is None:
            out.append(f"[agent_keys] {key} = {day!r} is not a date (YYYY-MM-DD), so that key rule is off and refuses nothing")
    return out


def _vm_sessions_notes(cfg: dict[str, Any] | None) -> list[str]:
    """The line for `[vm_github] sessions` written as one list while `machine` names several: no name is assigned then (service/member_scope.py `_assigned`)."""
    from stackshot.core import config as _c
    tab = _c.get("vm_github", cfg=cfg)
    if isinstance(tab, dict) and len(_c.VM_GITHUB_MACHINE.of(tab)) > 1 and isinstance(tab.get("sessions"), list) and tab["sessions"]:
        return ["[vm_github] sessions is one list while machine names several, so no machine is assigned a session: write sessions = { <machine> = [names], ... }"]
    return []


def _consent_notes(cfg: dict[str, Any] | None) -> list[str]:
    """The line for `[consent] enforce_from`: a value that is not a real YYYY-MM-DD date (no shared item is asked for consent then, as with the key unset), or a table that is not one."""
    from stackshot.core import config as _c
    tab = _c.get("consent", cfg=cfg)
    if tab is None:
        return []
    if not isinstance(tab, dict):
        return ["[consent] is not a table, so no shared item is asked for consent: write [consent] with enforce_from = \"YYYY-MM-DD\""]
    raw = tab.get("enforce_from")
    if raw is None:
        return []
    import datetime as dt
    try:
        if not isinstance(raw, str) or len(raw.strip()) != 10:
            raise ValueError
        dt.date.fromisoformat(raw.strip())
    except ValueError:
        return [f"[consent] enforce_from = {raw!r} is not a date (YYYY-MM-DD), so no shared item is asked for consent: write the first day an item made on a shared board must ask a member before it waits on that member's own account, or drop the line"]
    return []


def unknown_key_notes(cfg: dict[str, Any] | None) -> list[str]:
    """One line for each key of a table with typed settings (config.SETTINGS) that no declaration holds: it is read by nothing, so a misspelt key would pass for set."""
    from stackshot.core import config as _c
    declared: dict[str, list[str]] = {}
    for s in _c.SETTINGS:
        declared.setdefault(s.table, []).append(s.key)
    out: list[str] = []
    for table, keys in declared.items():
        tab = _c.get(table, cfg=cfg)
        for key in tab if isinstance(tab, dict) else ():
            if key not in keys and (table, key) not in _c.RETIRED_KEYS:
                out.append(f"[{table}] {key} is not read by this version, so it is unused: the keys are {', '.join(sorted(keys))}")
    return out


def instance_note(cfg: dict[str, Any] | None = None) -> str:
    """The line that names what a board's own file holds of the instance config's settings (config.Loaded.ignored), "" when it holds none."""
    from stackshot.core import config as _c
    names = [f"[{t}] {k}".rstrip() for t, _, k in (x.partition(".") for x in getattr(_c.CFG if cfg is None else cfg, "ignored", ()))]
    if not names:
        return ""
    one = len(names) == 1
    said = names[0] if one else f"{', '.join(names[:-1])} and {names[-1]}"
    return (f"{said} in this board's file {'is' if one else 'are'} not read: the instance config ({_c.INSTANCE_CONFIG}) holds "
            f"{'it' if one else 'them'} for every board; remove {'it' if one else 'them'} from the board's file")


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """Settings problems that do not stop the start but change behaviour silently: one line each, [] when the file is fine. The config
    is exactly one file with no defaults merged in (see the head), so a [page_gate] without keeper_currency means the page rules
    are off. the old key steward_currency is no longer read, so a file holding only that one lands here too. a file that still carries the retired [runner] enabled, [model] watchers, [page_rule] mode, [machines_panel] ssh_hosts or [router] page_debt_hour is told it can go; the key changes nothing. a [presence] minutes that is
    not a number above 0 is read as 30 (the default), so it is said here, at the start and on a reload, instead of changing silently. a paused stall pass is named first."""
    from stackshot.core import config as _c      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    out: list[str] = stall_notes(cfg)
    out += _c.keyword_notes(cfg)
    out += unknown_key_notes(cfg)
    out += _c.gmail_names_notes(cfg)
    out += _c.path_prefix_notes(cfg)
    if note := instance_note(cfg):
        out.append(note)
    for t in getattr(_c.CFG if cfg is None else cfg, "base_ignored", ()):
        out.append(f"[{t}] in the included base is not read: only the board's own config file counts")
    out += _alias_notes(cfg)
    out += _kind_notes(cfg)
    out += _consent_notes(cfg)
    out += _agent_keys_notes(cfg)
    out += _vm_sessions_notes(cfg)
    from stackshot.registry import connect as _registry
    if off := _registry.switched_off_note(cfg):
        out.append(off)
    if _c.behind_door_settings(cfg).members:       # the front door's list is the board's members: the keys below name nobody (behind_door.notes says so)
        pass
    elif not _c._members().build(cfg)[0].declared:
        out.append('[instance] has no owner, so the board names its person by a placeholder: set owner = "<first name>" (the example config has it)')
    else:
        out += _c._members().old_key_notes(cfg)
        listed = _c.get("members", cfg=cfg)
        if isinstance(listed, list) and len(listed) > 1 and not any(isinstance(t, dict) and "agents" in t for t in listed):
            out.append('[[members]] names several members and none lists agents, so no row of Home says an agent acts for a person: add agents = ["<session name>"] to the member a session acts as '
                       "(agents = [] on a member says there is none)")
    pg = _c.get("page_gate", cfg=cfg)
    pg = pg if isinstance(pg, dict) else {}
    if "keeper_currency" in pg:
        pass
    elif "steward_currency" in pg:
        out.append('[page_gate] steward_currency is no longer read, so the page rules are off: rename it to keeper_currency = "keepers"')
    else:
        out.append('[page_gate] has no keeper_currency, so the page rules are off: set keeper_currency = "keepers" (the example config has it)')
    rn = _c.get("runner", cfg=cfg)
    if isinstance(rn, dict) and "enabled" in rn:
        out.append("[runner] enabled is retired and read by nothing: the minute set's runner is the only path and always starts; drop the line")
    if isinstance(rn, dict) and str(rn.get("process") or "").strip() and str(rn["process"]).strip().lower() not in _c.RUNNER_PROCESSES:     # an empty value is "not set": the default applies, and there is nothing to say
        out.append(f'[runner] process = {rn["process"]!r} is neither "inline" nor "unit", so it is read as "inline": the server runs the minute set\'s runner itself')
    mo = _c.get("model", cfg=cfg)
    if isinstance(mo, dict) and "watchers" in mo:
        out.append("[model] watchers is retired and read by nothing: the waits' watchers always run (a wait with a stored kind is ended by them, never by the old wake pass); drop the line")
    pr_ = _c.get("page_rule", cfg=cfg)
    if isinstance(pr_, dict) and "mode" in pr_:
        out.append("[page_rule] mode is retired and read by nothing: a board write is never refused or held for a page debt (the reply says the page is still owed); drop the line")
    mp = _c.get("machines_panel", cfg=cfg)
    if isinstance(mp, dict) and "ssh_hosts" in mp:
        out.append("[machines_panel] ssh_hosts is retired and read by nothing: the Machines panel draws a machine with no fleet letter from the machine list a fleet manager posts, never over ssh; drop the line")
    ro = _c.get("router", cfg=cfg)
    if isinstance(ro, dict) and "page_debt_hour" in ro:
        out.append("[router] page_debt_hour is retired and read by nothing: the page-debt call runs with each audit run ([audit] at), no longer from an hour of its own; drop the line")
    if isinstance(ro, dict) and (ro.get("page_debt") is True or str(ro.get("page_debt")).strip().lower() in ("true", "1", "yes", "on")):
        au = _c.get("audit", cfg=cfg)
        au = au if isinstance(au, dict) else {}
        if not (au.get("enabled") is True or str(au.get("enabled")).strip().lower() in ("true", "1", "yes")) or str(au.get("mode") or "").strip().lower() == "agent":
            out.append('[router] page_debt is on, but the page-debt call is made by the audit run\'s pages stage: with [audit] enabled off or mode = "agent" no pass runs and the page debts wait; turn the audit on in script mode')
    sv = _c.get("server", cfg=cfg)
    if isinstance(sv, dict) and "box" in sv and _c.server_box(cfg) is None:
        out.append(f'[server] box = {sv["box"]!r} is neither true nor false, so it is read as unset: a machine that holds the pages checkout is taken for the server box; write box = true or box = false')
    br = _c.get("brains", cfg=cfg)
    if br is not None and not isinstance(br, list):
        out.append("brains is not a list of [[brains]] tables, so no second brain is used: write each one as a [[brains]] table (the example config has one)")
    seen: set[str] = set()
    second_here = False      # a second brain whose CLI this box runs (a client's entry is marked remote: it runs none, so it gets no note; brains.prepare
                             # counts every entry, remote ones too, which is harmless: a client box makes no gbrain CLI call)
    for i, b in enumerate(br if isinstance(br, list) else [], 1):
        if not isinstance(b, dict) or not str(b.get("name") or "").strip() or not str(b.get("path") or "").strip() or str(b.get("name")).strip() == "default":
            out.append(f"[[brains]] entry {i} has no name or path (or is named \"default\"), so it is skipped and its pages are read from the default brain: give it a name and its local copy's path")
            continue
        name = str(b.get("name")).strip()
        if name in seen:
            out.append(f"[[brains]] entry {i} repeats the name {name!r}: a warning and a lookup by that name reach the first entry only; give each brain its own name")
        seen.add(name)
        second_here = second_here or not b.get("remote")
        if not (b.get("slugs") or b.get("prefixes") or b.get("new_prefixes")):
            out.append(f"[[brains]] {name} names no slugs and no prefixes, so no page is read from it: list the page keys it holds")
        pf = b.get("prefixes") or []
        for p in [pf] if isinstance(pf, str) else pf:
            if isinstance(p, str) and p.strip() and not p.strip().endswith(("-", "/")):
                out.append(f"[[brains]] {name} prefix {p.strip()!r} does not end in \"-\" or \"/\", so it also catches longer names (projects/beta also takes projects/betamax): end it with the separator, for example {p.strip() + '-'!r}")
        out.extend(_c._prefix_folder_notes(name, b, pf))
        out.extend(_c._new_page_notes(name, b))
        if "shared" in b and not isinstance(b["shared"], bool):
            out.append(f"[[brains]] {name} shared = {b['shared']!r} is not true or false, so the brain is not marked shared and stackshot still writes its pages: write shared = true or shared = false (no quotes)")
        sf = b.get("secret_file")
        if sf is not None and not isinstance(sf, str):
            out.append(f"[[brains]] {name} secret_file is not a path, so no client secret is passed to its gbrain CLI: set secret_file = \"<path of the file holding the client_secret>\" or remove the key")
        elif isinstance(sf, str) and sf.strip():
            full = os.path.expanduser(sf.strip())
            bad = _c.secret_file_mode_problem(full)
            if bad:
                out.append(f"[[brains]] {name} secret_file {full} {bad}")
        if not str(b.get("home") or "").strip() and not b.get("remote"):
            out.append(f"[[brains]] {name} has no home, so its pages are neither read nor written through the gbrain CLI (the CLI would run on the default brain): set home = \"<its GBRAIN_HOME folder>\" on that entry")
    gb = _c.get("gbrain", cfg=cfg)
    plain = str(_c.PAGES_FLAVOR.raw(cfg) or "plain").strip().lower() != "gbrain"      # the plain flavor never reaches the default brain's CLI
    if second_here and not plain and not str((gb.get("home") if isinstance(gb, dict) else "") or "").strip():
        out.append("[gbrain] home is not set while a second brain is configured, so the default brain's gbrain CLI calls are refused (the CLI would run on whichever brain its own home holds): set home = \"<its GBRAIN_HOME folder>\" under [gbrain]")
    if isinstance(gb, dict) and "shared" in gb and not isinstance(gb["shared"], bool):
        out.append(f"[gbrain] shared = {gb['shared']!r} is not true or false, so the default brain is not marked shared and stackshot still writes its pages: write shared = true or shared = false (no quotes)")
    sf = gb.get("secret_file") if isinstance(gb, dict) else None
    if sf is not None and not isinstance(sf, str):
        out.append("[gbrain] secret_file is not a path, so no client secret is passed to the default brain's gbrain CLI: set secret_file = \"<path of the file holding the client_secret>\" or remove the key")
    elif isinstance(sf, str) and sf.strip():
        full = os.path.expanduser(sf.strip())
        bad = _c.secret_file_mode_problem(full)
        if bad:
            out.append(f"[gbrain] secret_file {full} {bad}")
    pgs = _c.get("pages", cfg=cfg)
    if isinstance(pgs, dict) and "copy_project_lines" in pgs and not isinstance(pgs["copy_project_lines"], bool):
        out.append(f"[pages] copy_project_lines = {pgs['copy_project_lines']!r} is not true or false, so the copy stays on (true): write copy_project_lines = false to stop writing project lines onto pages")
    su = _c.STEPS_SHELL_URL.raw(cfg)
    if su is not None and (not isinstance(su, str) or (su.strip() and not _c.shell_url_ok(su.strip()))):
        out.append(f"[steps] shell_url = {su!r} is not an http(s) URL with a host (no user name or password in it, a port from 1 to 65535 if any) or a path starting with \"/\", so no Open shell link is drawn: write shell_url = \"https://shell.example.com/terminal\" or \"/shell\", or remove the key")
    elif isinstance(su, str) and su.strip() and _c._shell_mode_of(_c.STEPS_OWNER_SHELL.raw(cfg)) != "sala-shell":
        out.append('[steps] shell_url only applies with owner_shell = "sala-shell", so no Open shell link is drawn: set owner_shell = "sala-shell" or remove shell_url')
    out.extend(_c.released_notes(cfg))
    out.extend(_c.report_notes(cfg))
    pm = _c.PRESENCE_MINUTES.raw(cfg)
    if pm is not None:
        try:
            ok = not isinstance(pm, bool) and float(pm) > 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            out.append(f"[presence] minutes = {pm!r} is not a number above 0, so 30 minutes is used: set a number of minutes above 0")
    if _c.get("front", "back", cfg=cfg) is not None:
        out.append("[front] back is retired and read by nothing: the board's record holds the front's back agent; store it with `project.py board-set back NAME` and drop the line")
    fa = _c.get("front", "result_turn_agents", cfg=cfg)
    if fa is not None and not isinstance(fa, list):
        out.append(f"[front] result_turn_agents = {repr(fa)[:60]} is not a list of front agent names, so no agent is listed and nothing changes: write result_turn_agents = [\"my-front-agent\"]")
    elif isinstance(fa, list) and any(not isinstance(x, str) or not x.strip() for x in fa):
        bad_ = [x for x in fa if not isinstance(x, str) or not x.strip()]
        out.append(f"[front] result_turn_agents has {len(bad_)} entr{'y' if len(bad_) == 1 else 'ies'} that {'is' if len(bad_) == 1 else 'are'} no front agent name ({', '.join(repr(x)[:40] for x in bad_[:5])}), ignored: the names that are valid stay listed")
    fh = _c.get("front", "result_turn_hours", cfg=cfg)
    if fh is not None:
        try:
            ok = isinstance(fh, (int, float)) and not isinstance(fh, bool) and math.isfinite(float(fh)) and float(fh) > 0
        except (TypeError, ValueError, ArithmeticError):      # OverflowError: an integer of hundreds of digits
            ok = False
        if not ok:
            out.append(f"[front] result_turn_hours = {repr(fh)[:60]} is not a number above 0, so 24 hours is used: set a number of hours above 0")
    ft = _c.get("front", "to_background_senders", cfg=cfg)
    if ft is not None and not isinstance(ft, list):
        out.append(f"[front] to_background_senders = {repr(ft)[:60]} is not a list of front agent names, so no agent is listed and nothing changes: write to_background_senders = [\"my-front-agent\"]")
    elif isinstance(ft, list) and any(not isinstance(x, str) or not x.strip() for x in ft):
        bad_ = [x for x in ft if not isinstance(x, str) or not x.strip()]
        out.append(f"[front] to_background_senders has {len(bad_)} entr{'y' if len(bad_) == 1 else 'ies'} that {'is' if len(bad_) == 1 else 'are'} no front agent name ({', '.join(repr(x)[:40] for x in bad_[:5])}), ignored: the names that are valid stay listed")
    ri = _c.get("front", "request_item_senders", cfg=cfg)
    if ri is not None and not isinstance(ri, list):
        out.append(f"[front] request_item_senders = {repr(ri)[:60]} is not a list of agent names, so no agent is listed and no message files an item: write request_item_senders = [\"my-front-agent\"]")
    elif isinstance(ri, list) and any(not isinstance(x, str) or not x.strip() for x in ri):
        bad_ = [x for x in ri if not isinstance(x, str) or not x.strip()]
        out.append(f"[front] request_item_senders has {len(bad_)} entr{'y' if len(bad_) == 1 else 'ies'} that {'is' if len(bad_) == 1 else 'are'} no agent name ({', '.join(repr(x)[:40] for x in bad_[:5])}), ignored: the names that are valid stay listed")
    elif ri is None or ri == []:
        out.append("no hand-off request items are filed on this board: [front] request_item_senders is empty (see docs/handoffs.md); list the agents whose hand-off messages should file an item, or leave it empty if this board should file none")
    ts = _c.get("front", "turn_senders", cfg=cfg)
    if ts is not None and not isinstance(ts, list):
        out.append(f"[front] turn_senders = {repr(ts)[:60]} is not a list of script names, so no script is listed and nothing changes: write turn_senders = [\"my-script\"]")
    elif isinstance(ts, list) and any(not isinstance(x, str) or not x.strip() for x in ts):
        bad_ = [x for x in ts if not isinstance(x, str) or not x.strip()]
        out.append(f"[front] turn_senders has {len(bad_)} entr{'y' if len(bad_) == 1 else 'ies'} that {'is' if len(bad_) == 1 else 'are'} no script name ({', '.join(repr(x)[:40] for x in bad_[:5])}), ignored: the names that are valid stay listed")
    tc = _c.get("front", "turn_sender_cap_per_hour", cfg=cfg)
    if tc is not None and (not isinstance(tc, int) or isinstance(tc, bool) or tc < 0):
        out.append(f"[front] turn_sender_cap_per_hour = {repr(tc)[:60]} is not a whole number from 0, so 6 is used: set a whole number (0 turns the case off)")
    fc = _c.get("front", "result_turn_cap_per_hour", cfg=cfg)
    if fc is not None and (not isinstance(fc, int) or isinstance(fc, bool) or fc < 0):
        out.append(f"[front] result_turn_cap_per_hour = {repr(fc)[:60]} is not a whole number from 0, so 6 is used: set a whole number (0 turns the case off)")
    ao = _c.get("anchors", "offers", cfg=cfg)
    if ao is not None and not isinstance(ao, bool):
        out.append(f"[anchors] offers = {repr(ao)[:60]} is not true or false, so the anchor offers stay on (true): write offers = false to stop the replies offering an anchors call")
    out.extend(_c.frontdoor_notes(cfg))
    out.extend(_c.frontdoor_signin_notes(cfg))
    out.extend(_c.frontdoor_splitter_notes(cfg))
    out.extend(_c.sessions_proxy_notes(cfg))
    out.extend(_c.sala_app_notes(cfg))
    out.extend(_c.user_vm_notes(cfg))
    out.extend(_c.behind_door_notes(cfg))
    out.extend(_c.invites_notes(cfg))
    return out


def stall_item_answers(item: str) -> list[dict[str, Any]] | None:
    """The answers (metadata.answers) on the board item `item` names (board#N, #N, a stored id such as g7, an old id), read from the store; None when `item` is no item the store holds.
    Lazy import: ghsync imports this module."""
    from stackshot.core import config as _c      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    import json
    import re
    from stackshot.github import ghsync as _gh
    t = str(item or "").strip().lower()
    g = _gh.norm(t) or (t if re.fullmatch(r"[a-z][1-9]\d*", t) else "")
    if not g:
        return None
    g = _gh.resolve(g)
    try:
        it = json.loads(_c.path("paths", "store").joinpath(g[0], f"{g[1:]}.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    v = (it.get("metadata") or {}).get("answers") if isinstance(it, dict) else None
    return [a for a in v if isinstance(a, dict)] if isinstance(v, list) else []


def stall_auth(st: dict[str, Any] | None):
    """the rule for a pause of the stall pass, as `stall.pause` takes it: `auth(since)` → "" when [stall] pause_item names a board item that carries the owner's own answer approving a pause (stall.authorize) dated within
    stall.ANSWER_HOURS of `since` (when the server first saw the pause), else why not. Never raises: a failure reads as no answer, so the pause is refused and the pass runs."""
    from stackshot.waits import stall as _stall
    item = str((st or {}).get("pause_item") or "").strip()

    def auth(since: float) -> str:
        try:
            return _stall.authorize(item, stall_item_answers(item) if item else None, since)
        except Exception as e:
            return f"[stall] pause_item {item or '(none)'} could not be read ({e.__class__.__name__}): the pause is not honored"
    return auth


def stall_notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """a pause of the stall pass ([stall] enabled = false, or a paused_until still ahead) is a setting that changes behaviour, so doctor, the server's start and a reload name it with its end time.
    The end is the one the server keeps (<state>/stall_pause.json, from when it first saw the pause); a pause it has not read yet counts from now. A paused_until that is not a time is named and ignored.
    a pause the owner has not answered for (`stall_auth`) is named as refused, with the reason: the pass keeps running.
    [] when nothing is paused or the end cannot be told."""
    from stackshot.core import config as _c      # at the call: config imports this module, and a patched config.get or config.CFG must reach these reads
    try:
        st = _c.get("stall", cfg=cfg)
        if not isinstance(st, dict) or (st.get("enabled", True) and st.get("paused_until") in (None, "")):
            return []
        import datetime
        import json
        import time
        from stackshot.waits import stall as _stall
        now = time.time()
        bad = []
        if st.get("paused_until") not in (None, "") and _stall.parse_until(st.get("paused_until"), _c.tz()) is None:
            bad = [f'[stall] paused_until = {str(st.get("paused_until"))!r} is not an ISO-8601 time (like "2099-03-14T21:00+00:00"): ignored']
        rec = None
        if cfg is None or cfg is _c.CFG:                    # the running config (a reload's notes(new) is called with it, after CFG is swapped): the server's record of the pause is the truth; any other dict is a what-if
            try:
                d = json.loads(_c.state("stall_pause.json").read_text(encoding="utf-8"))
                rec = d if isinstance(d, dict) else None
            except Exception:
                rec = None
        hours = _stall.pause_hours(st.get("max_pause_hours", _stall.PAUSE_HOURS))
        new, end, why, _ev = _stall.pause(st.get("enabled", True), st.get("paused_until", ""), _c.tz(), hours, rec, now, stall_auth(st))
        if "refuse" in _ev:
            return bad + [f"{why}; the pause setting is refused and the stall pass keeps running"]
        if end is None:
            return bad
        t = datetime.datetime.fromtimestamp(end, _c.tz())
        d = t.day
        shown = f"{t:%a %b} {d}{'th' if 11 <= d % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')} {t:%H:%M} {t:%Z}"
        seen = bool(rec) and rec.get("sig") == new.get("sig") if new else False
        return bad + [f"[stall] the stall pass is paused ({why}) and takes no step until {shown}"
                      + ("" if seen else " (counted from now: the server has not read this pause yet)") + "; it runs again on its own then, with no edit"]
    except Exception:
        return []
