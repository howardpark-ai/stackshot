"""ui/render_brief.py — the brief and board.md text, the page's stylesheet, the audit line and the machine notes. BriefMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import contextlib
import datetime
import io
from stackshot.web.ui.render_css import _ABOX_CSS, _AUDITS_CSS, _BTN_CSS, _CARDS_CSS, _ISTRIP_CSS, _MACH_CSS, _MFILES_CSS, _PORDER_CSS, _RUN_CSS
from stackshot.web.ui.render_js import _AUDIT_GROUPS, _AUDIT_NOTES, _PANEL_DOCK_PX
from stackshot.core.theme import CSS as _THEME_CSS
from stackshot.web.ui.render_chrome import _audit_word, _scoped, _view
from stackshot.web.ui import brief_assets as _brief, search as _search, kit as _ui, explain as _xp
from stackshot.core import config as _cfg, datewords as _datewords, ghbudget as _gb
from stackshot.waits import dated_wait as _dw, waiting as _wt
from stackshot.web import home as _home, whatschanged as _wc
from stackshot.service import machines_panel as _mpanel
from stackshot.model import option_labels as _ol, title_label as _tl, work as _work
from stackshot.web.i18n import t as _t
from stackshot.web.ui.render_state import (after_of, after_open, anchor, due_of, is_held, is_parked, item_href, needs_kind, needs_sessions, new_holds, num, observers_of,
    open_ask, options_of, outcome_of, outcome_word, proj_top, rid, rid_full, shown_full, shown_ref, wake_key, wake_of)
from stackshot.web.ui.render_text import ago, cli_behind, esc, m_link, next_steps, sentences, when_words
from stackshot.web.ui.render_parts import WATCH, _BODY_PAD_PX, _D2_FACE, _ITEM_PIN_STRIP_PX, _PANEL_PX, _PANEL_RESERVE_PX, _PANEL_TOP_PX, _num_ok


class BriefMixin:
    """The brief, board.md and the stylesheet: Board's methods, moved here unchanged (render.py)."""
    def phase_counts(self):
        """The counts board.md's head and the brief draw: {open, your_move, agents, alive, waiting}, from home_pairs. Every open item is alive or waiting; an alive item is the owner's move or an agent's (agents includes the home page's Queued for release),
        so open = your_move + agents + waiting, alive = your_move + agents."""
        p = self.home_pairs()
        ym, ag, wt = (len(p[k]) for k in (_home.YOUR_MOVE, _home.AGENTS, _home.WAITING))
        return {"open": ym + ag + wt, "your_move": ym, "agents": ag, "alive": ym + ag, "waiting": wt}

    def brief(self) -> str:
        """The few lines a session sees at start."""
        if not self.rows: return "Board: empty.\n"
        T = self.phase_counts(); pairs = self.home_pairs()
        n_basis = sum(1 for r in self.agent if _dw.basis_wait(r, self.now.timestamp(), after_open) is not None)    # the items the board lists as waiting for a wake that states its reason
        stale = sum(1 for r in self.needs + self.agent + self.held if r.get("_fresh") == "stale")   # every open item; a parked one is held and never stale
        lines = [f"Board: {T['open']} open ({T['your_move']} your move, {T['agents']} on agents, {T['waiting']} waiting), {len(self.done)} completed in 14d"
                 + (f" · {stale} stale" if stale else "")
                 + (f" · {len(self.undelivered)} with an undelivered notice" if self.undelivered else "") + "."]
        lines += _wc.lines()                      # step 4b: what changed in the tools in the last 7 days (whatschanged.py)
        lines += [f"  your move: {rid_full(r)} {self.titled(r)} [{self.lab(r)}]" for r, _m in pairs[_home.YOUR_MOVE][:5]]
        lines += [f"  waiting: {rid_full(r)} {self.titled(r)} [{self.lab(r)}]{' · ' + _home.wait_phrase(m_, 'on', shown_full) if _home.wait_phrase(m_, 'on', shown_full) else ''}" for r, m_ in pairs[_home.WAITING][:5]]
        nh = new_holds(self.held, self.now)       # the holds set in the last 24 hours, with their reason
        lines += [f"  newly parked (24 h): {rid_full(r)} {self.titled(r)} [{self.lab(r)}] · {self.new_hold_words(r)}" for r in nh[:8]]
        if len(nh) > 8: lines.append(f"  … and {len(nh) - 8} more newly parked")
        if T["open"]:
            lines.append(f"  alive {T['alive']} (your move {T['your_move']}, agents {T['agents']}) · waiting {T['waiting']}")
            # held doing items that wait for their wake (dated_wait.held_wait) and doing items whose wake stands on a wait_basis (dated_wait.basis_wait) are left out on purpose: the line's advice (park it, or write the step that can run now) does not apply to an item already on hold
            ndated = sum(1 for r in self.needs + self.agent + self.held if _dw.of(r, self.now.timestamp()) is not None and _dw.basis_wait(r, self.now.timestamp(), after_open) is None)      # the other way a stored doing item reads as waiting: every open step is dated for a later day (dated_wait.py)
            if n_basis: lines.append(f"  {n_basis} of the doing items have a date that states its reason (wait_basis): the board lists them as waiting until that date, whatever the stored state says")
            if ndated: lines.append(f"  {ndated} of the doing items have a date more than {_wt.dated_wait_min_hours():g} h out and every open step dated for a later day: the board lists them as waiting; park each (update until=..., wait_kind='time', wait_basis=...; within the wait cap's days a park needs his recorded words) or write the step that can run now")
        if self.basis_waits and self.basis_due():     # the weekly list: long waits that stand on a real-world date, for a person to look at
            lines += [f"  waits on a real-world date: {rid_full(r)} {self.titled(r)} [wake {self.when(wake_of(r))} · {_wt.basis_of(r['metadata'])}]" for r in self.basis_waits[:8]]
            if len(self.basis_waits) > 8: lines.append(f"  and {len(self.basis_waits) - 8} more waits on a real-world date (the board's head lists them)")
        return "\n".join(lines) + "\n"

    def markdown(self) -> str:
        """The board as markdown (board.md in git)."""
        now, TITLE, PUB, FLEET, PKG_ORDER, SCOPES = self.now, self.title, self.pub, self.fleet, self.pkg_order, self.scopes
        n_open, n_call, n_relay, agent, done, by_proj = self.n_open, self.n_call, self.n_relay, self.agent, self.done, self.by_proj
        url, lab, proj_state, proj_title, proj_scope, proj_mirror = self.url, self.lab, self.proj_state, self.proj_title, self.proj_scope, self.proj_mirror
        lines, proj_anchor_groups = self.lines, self.proj_anchor_groups
        def m_sref(r):
            u = url(r); l = lab(r)
            if not l: return ""     # a closed item with no session names no one
            return f"`{l}` · [open](<{u}>)" if u else f"`{l}`"
        def m_ids(xs, per=4, held=()):
            links = ([f"[{rid_full(r)}](#{anchor(r)})" for r in sorted(xs, key=lambda r: (r["L"], num(r)))]
                     + [f"[{rid_full(r)}](#{anchor(r)}) ({'parked' if is_held(r) else self.after_words(r)})" for r in sorted(held, key=lambda r: (wake_key(r), r["L"], num(r)))])   # parked: after the active ones
            return "<br>".join(", ".join(links[i:i+per]) for i in range(0, len(links), per)) or "—"
        def m_item(r):
            m = r["metadata"]; out = [f"<a id=\"{anchor(r)}\"></a>**{rid_full(r)} · {self.titled(r)}**" + (f" ({self.md_hold(r)})" if is_parked(r) else "")]
            k = "" if is_parked(r) else needs_kind(r)   # parked: its needs field waits with it
            meta = ([f"**Due in {(due_of(r) - now.date()).days} d ({_datewords.numeric_day(due_of(r), now)} {due_of(r):%a})**"] if due_of(r) else []) + [m.get("priority") or "p2"]
            if _home.wait_phrase(self.mod_of(r), "waiting on", shown_full): meta.append(_home.wait_phrase(self.mod_of(r), "waiting on", shown_full))      # the kind of its wait, in the model's words
            if r.get("_fresh") == "stale": meta.append("stale")                       # before the ask, whose own " · " would swallow it
            if k == "call" and open_ask(r): meta.append("ask: " + open_ask(r))
            out.append("- " + " · ".join(meta))
            if k == "call" and options_of(r):        # the options under the ask, the recommended one marked
                out.append("- options:\n" + "\n".join(f'  - **{_ol.listed(o["label"], i)}**{" (recommended)" if o["recommended"] else ""}: {m_link(o["line"])}' for i, o in enumerate(options_of(r))))
            out.append("- mover: " + m_sref(r))      # step 4b: board.md names the mover
            if needs_sessions(r): out.append("- needs: " + ", ".join(f"`{shown_ref(s)}`" for s in needs_sessions(r)))   # the sessions whose move it is
            if after_of(r): out.append("- after: " + ", ".join(f"[{shown_full(g)}](#task-{g[0]}-{g[1:]})" + ("" if g in after_open(r) else " (closed)") for g in after_of(r)))
            if observers_of(r): out.append("- observers: " + ", ".join(f"`{shown_ref(s)}`" for s in observers_of(r)))
            if r.get("status") != "completed" and _work.lines_of(m): out.append("- step status: " + _work.words(m))   # what is in motion on it
            pk, pinfo = proj_state(r)
            tk = proj_top(r) or pk                         # the project it shows is the top-level one; the link stays the page the item is filed on (its own page's mirror, else the project's)
            pinfo = pinfo or (self.proj.get(tk) if tk else None)
            if pinfo: out.append(f"- project: [{tk}]({pinfo['mirror']})" if pinfo.get("mirror") else f"- project: `{tk}`")   # no mirror configured: no link
            elif tk: out.append(f"- project: `{tk}`" + (f" · `{pk}`" if pk and pk != tk else "") + " (page missing)")      # the flag follows the page that is missing, the one the item is filed on
            else: out.append("- project: _none_")
            if m.get("next"):
                parts = next_steps(m["next"])
                if len(parts) == 1: out.append("- next: " + m_link(parts[0][1]))
                else:
                    lines, n = [], 0
                    for lvl, x in parts:
                        if lvl == 0: n += 1; lines.append(f"  {n}. {m_link(x)}")
                        else: lines.append(f"     - {m_link(x)}")
                    out.append("- next:\n" + "\n".join(lines))
            desc = (r.get("description") or "").strip()
            if desc and desc != r["subject"]:
                out.extend(("  - " if lvl else "- ") + m_link(x) for lvl, x in sentences(desc))
            return "\n".join(out)
        def m_section(title, items, empty, lead=""):
            print(); print(f"## {title}"); print()
            if lead: print(lead); print()
            print("\n\n".join(m_item(r) for r in items) if items else empty)
        lists = self.home_pairs(); lk = {r["gid"]: w for w, ps in lists.items() for r, _m in ps}      # the home page's three lists: the sections, and the project table's cells
        _rc = self.recycle      # the pane-recycle status line, under the Machines table, only while an item waits for one (recycle_due).
        # Informational since the fleet tool runs a flagged recycle itself (a flagged recycle needs no one
        # to act on it), so it is no longer at the top of the waiting part
        rc_line = (f"Pane recycle pending for {', '.join(f'[{rid_full(r)}](#{anchor(r)})' for r in _rc)} ({_cfg.fleet_tool() or 'the fleet tool'} runs it)") if _rc else ""
        pv_line = (f"Provision needed for {', '.join(h + ('' if on else ' (offline)') for h, on in self.provision)}") if self.provision else ""   
        _b = io.StringIO()
        with contextlib.redirect_stdout(_b):
            print(f"# {TITLE}"); print()
            _v = self.versions
            _cc = next((x for x in _v if isinstance(x.get("machines"), dict)), {})   # the per-machine package (the CLI): its version lives on each machine
            _cols = [PUB] + sorted(x for x in FLEET if x != PUB)
            def _mver(L):
                v = (_cc.get("machines") or {}).get(L)
                if not v: return L
                ms = str((_cc.get("machine_state") or {}).get(L, "")); off = ms.startswith("offline")
                return f"{L} {v}" + (" ↑" if cli_behind(v, _cc.get("latest")) else "") + (" (offline)" if off else "")
            _T = self.phase_counts()
            print(f"_{_T['open']} open · {_T['your_move']} your move · {_T['agents']} on agents · {_T['waiting']} waiting · machines: {' · '.join(_mver(L) for L in _cols + ['c'])} · rendered by stackshot_"); print()
            _pk = {x.get("name"): x for x in _v}
            def _cell(name, L):
                v = _pk.get(name) or {}
                if isinstance(v.get("machines"), dict):
                    inst = (v.get("machines") or {}).get(L)
                    if not inst: return "—"
                    off = str((v.get("machine_state") or {}).get(L, "")).startswith("offline")
                    return inst + (" (offline)" if off else f" → **{v.get('latest')}**" if cli_behind(inst, v.get("latest")) else "")
                if L != PUB or not v: return "—"
                return v.get("installed", "") + (f" → **{v.get('latest')} update available**" if v.get("state") == "update" else " (latest)" if v.get("state") == "latest" else "")
            if self.undelivered:    # notices nobody got
                print("## Undelivered notices"); print()
                print(f"- Undelivered notices: {', '.join(f'[{rid_full(r)}](#{anchor(r)})' for r in self.undelivered)}")
                print()
            if self.basis_waits and self.basis_due():     # once a week: the waits the 7-day cap lets stand on a real-world date, for a person to read the dates
                print("## Waits on a real-world date (weekly)"); print()
                print("These waits run past the cap on a date outside the board, which the session that parked each one gave. Check that the date still holds.")
                print()
                for r in self.basis_waits:
                    wb = r["metadata"].get("wait_basis") or {}
                    print(f"- [{rid_full(r)}](#{anchor(r)}) · {self.titled(r)} — wake {self.when(wake_of(r))} · {_wt.basis_of(r['metadata'])} · set by {wb.get('by') or 'unknown'}")
                print()
            print("## Machines"); print(); print("| package | " + " | ".join(_cols) + " |"); print("|---|" + "---|" * len(_cols))
            for name in PKG_ORDER: print(f"| {name} | " + " | ".join(_cell(name, L) for L in _cols) + " |")
            print()
            if rc_line: print(rc_line); print()
            _rcv = self.hub_status.get("receivers") or {}
            if _rcv:
                print("## Anchor hub"); print(); print("| receiver | state |"); print("|---|---|")   # no check stamp here: it moves every minute and made every timer publish a commit
                for k, v in _rcv.items(): print(f"| {k} | {'healthy' if v.get('ok') else 'DOWN: ' + str(v.get('error') or '')} |")
                print()
            _newh = new_holds(self.held, now)    # the morning briefing's data: the holds set in the last 24 hours and why; left out when none
            if _newh:
                print("## Newly parked (last 24 hours)"); print()
                for r in _newh: print(f"- [{rid_full(r)}](#{anchor(r)}) · {self.mover_word()} `{self.lab(r)}` · {self.new_hold_words(r)}")
                print()
            print("Shared by every Claude session on every machine. Items are human-level: deliverables, decisions, blockers, handoffs. Ask any session to add, complete or reprioritise; every write publishes at once.")
            print(); print("## Task board"); print()
            for sc in SCOPES + sorted({proj_scope(k) for k in by_proj} - set(SCOPES)):      # a scope the order does not list still has its table: the head counts every open item
                ks = [k for k in sorted(by_proj, key=lambda k: (k == "", proj_title(k).lower())) if proj_scope(k) == sc]
                if not ks: continue
                print(f"### {sc}"); print()
                print("| project | agents | watch | open | your move | on agents | waiting |"); print("|---|---|---|---|---|---|---|")
                for k in ks:
                    rs = by_proj[k]; u = proj_mirror(k); t = proj_title(k)
                    pl = f"[{t}]({u})" if u else (t if k else "_no project_")
                    ref = lambda l, u: f"`{l}` · [open](<{u}>)" if u else f"`{l}`"
                    _w = self.watch(k); ach = WATCH[_w[0]][0] if _w else ""      # the watch column as a word: ok · waiting · broken · —
                    for i, (l, lu, short, is_agent, lrs, flag, _tip) in enumerate(lines(k, rs)):      # the keeper's line carries the project, its anchors and the total
                        sess = ("" if short or not is_agent else "+ ") + ref(short or l, lu) + (f" ({flag})" if flag else "")
                        head = f"| {pl} | {sess} | {ach or '—'} | {len(rs)} |" if i == 0 else f"|  | {sess} |  |  |"
                        cell = lambda w: m_ids([r for r in lrs if lk.get(r["gid"]) == w and not is_parked(r)], held=[r for r in lrs if lk.get(r["gid"]) == w and is_parked(r)])
                        print(f"{head} {cell(_home.YOUR_MOVE)} | {cell(_home.AGENTS)} | {cell(_home.WAITING)} |")
                print()
            m_section("Your move", [r for r, _m in lists[_home.YOUR_MOVE]], "_nothing waits on you_", lead=pv_line)
            m_section("Waiting", [r for r, _m in lists[_home.WAITING]], "_nothing is waiting_")
            m_section("On agents", [r for r, _m in lists[_home.AGENTS]], "_no agent has an open item_")
            print(); print("## Completed (last 14 days)"); print()
            if done:
                for r in done:
                    oc, why, by = outcome_of(r)   # how it ended
                    print(f"- <a id=\"{anchor(r)}\"></a>**{rid_full(r)}** {self.titled(r)}" + (f" · **{outcome_word(oc)}**" + (f" by {shown_full(by)}" if by else "") + (f": {why}" if why else "") if oc else "")
                          + (f" · {m_sref(r)}" if lab(r) else "") + f" · {_datewords.numeric_day(r['_updated'], self.now)} {r['_updated']:%H:%M} {_cfg.tz_abbr(r['_updated'])}")
            else: print("_none_")
        return _b.getvalue()

    def _css(self):
        """The site's stylesheet (the board and the routing pages share it). Every .badge is a GitHub-style label: a pill tinted 16% with its colour, 1px border in it, text
        in it too; a value sets only --bc to a theme token. --ink is how much of that colour the text keeps: 65% (the rest --fg)
        in light, where the raw tokens on their tint fall under 4.5:1 at 12px, all of it in dark, where they clear it. Priority runs
        red-yellow-green: p1 --p1, p2 --yellow, p3 --ok. --yellow is its own token because --warn
        (an amber, darker in light than in dark; the colors are in core/theme.css) is amber, and in light its text keeps only 45% of it (--yellow-ink) to reach 5.5:1 on its tint. --relay is
        the purple, so "on others" is one colour on the badge, the on-others tile, its column header and the id links.
        On a phone (360 to 430 px) every page is the screen's width: the Task board table fits the screen (the agents
        column takes what the others leave, the ids wrap in their cells), Machines is a card per machine that wraps (one to a row), the
        Anchor hub cards two to a row, long ids and links break (tests/phone_width_check.py measures it). The root itself paints
        --bg, so the overscroll and the gesture-bar area of a phone take the theme too, and the page runs edge to edge
        (viewport-fit=cover) with the safe-area insets as padding."""
        # in the Landed rows below, Clear and Undo swap in place: one fixed width (64px, the span.lgone width) so the text
        # beside them never moves, and no colour fade on the new button. Kept here, outside the shipped CSS, so no page carries it.
        css = """
__D2FACE__
__THEME__
@media(prefers-color-scheme:dark){:root:not([data-theme=light]) .badge.call,:root:not([data-theme=light]) .badge.rec{background:var(--lab-bg);color:var(--lab-fg);border-color:var(--lab-bd)}:root:not([data-theme=light]) .tag.t-you{background:var(--lab-bg);color:var(--lab-fg);box-shadow:inset 0 0 0 1px var(--lab-bd)}:root:not([data-theme=light]) .b:disabled:not(.busy,.on,[aria-busy=true],form[aria-busy] .b){opacity:1;background:var(--dis-bg);border-color:var(--dis-bg);color:var(--dis-fg)}}
:root[data-theme=dark] .badge.call,:root[data-theme=dark] .badge.rec{background:var(--lab-bg);color:var(--lab-fg);border-color:var(--lab-bd)}:root[data-theme=dark] .tag.t-you{background:var(--lab-bg);color:var(--lab-fg);box-shadow:inset 0 0 0 1px var(--lab-bd)}:root[data-theme=dark] .b:disabled:not(.busy,.on,[aria-busy=true],form[aria-busy] .b){opacity:1;background:var(--dis-bg);border-color:var(--dis-bg);color:var(--dis-fg)}
:root{color-scheme:light}.theme{flex:none}.theme svg{display:none}html:not([data-pref]) .theme .i-system,html[data-pref=system] .theme .i-system,html[data-pref=light] .theme .i-light,html[data-pref=dark] .theme .i-dark{display:block}header.top{--ico:32px}@media(pointer:coarse){header.top{--ico:44px}}header.top .theme{position:absolute;top:12px;right:16px}header.top .pbtn{position:absolute;top:12px;right:calc(24px + var(--ico))}header.top .lbtn{position:absolute;z-index:1;top:12px;right:calc(32px + 2 * var(--ico))}header.top .sbtn{position:absolute;z-index:1;top:12px;right:calc(40px + 3 * var(--ico))}header.top:has(.sbtn) .hbar,header.top:has(.sbtn) .hbar:has(.acct-n){padding-right:calc(48px + 4 * var(--ico))}header.top h1,header.top p.site{display:flex;align-items:center;min-height:var(--ico);padding-right:calc(24px + 2 * var(--ico))}header.top .site{min-width:0;overflow-wrap:anywhere}
.site{font-size:18px;font-weight:700;margin:0}.site a{color:inherit;text-decoration:none}.site a:hover,.site a:focus-visible{text-decoration:underline}
*{box-sizing:border-box}html{background:var(--bg);scrollbar-gutter:stable}body{margin:0;padding:0 max(16px,env(safe-area-inset-right)) calc(64px + env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left));background:var(--bg);color:var(--fg);font:15px/1.5 __FONT__}
main{max-width:920px;margin:0 auto}h1{font-size:22px;margin:0 0 4px}.sub{color:var(--mut);margin:0 0 20px}h2{font-size:18px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;color:var(--fg);margin:32px 0 12px;border-bottom:1px solid var(--line);padding-bottom:6px}
.count{font-weight:400;color:var(--mut);font-size:14px}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--mut);font-weight:600}
article.task{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:10px 0}article.task h3{font-size:15px;margin:0 0 6px;line-height:1.35}
.idl{color:var(--mut);text-decoration:none}.meta{margin:0 0 6px}
.badge{--bc:var(--mut);display:inline-block;font-size:12px;font-weight:500;line-height:18px;padding:0 7px;border-radius:2em;border:1px solid var(--bc);color:color-mix(in srgb,var(--bc) var(--ink),var(--fg));background:color-mix(in srgb,var(--bc) 16%,transparent);margin-right:4px;vertical-align:baseline}
.badge.call,.badge.rec{--bc:var(--call)}.badge.agent,.badge.due,.badge.done,.badge.w-assigned{--bc:var(--run)}.badge.relay,.badge.oc-superseded{--bc:var(--relay)}.badge.prio-p1{--bc:var(--p1)}.badge.open,.badge.oc-done,.badge.said,.badge.w-in-progress,.badge.prio-p3{--bc:var(--ok)}.badge.hold,.badge.recycle,.badge.wait,.badge.said.unchecked{--bc:var(--warn)}.badge.prio-p2{--bc:var(--yellow);--ink:var(--yellow-ink)}.badge.w-defined,.badge.w-done,.badge.oc-dropped{--bc:var(--mut)}.badge.oc-dropped,.badge.said.unchecked{border-style:dashed}.badge.said{margin-right:0}
.row{font-size:14px;margin:2px 0}.next{margin:8px 0 4px;padding:8px 10px;border-left:3px solid var(--acc);background:var(--bg);border-radius:0 8px 8px 0}.next b{display:block;font-size:12px;color:var(--acc);font-weight:600;margin-bottom:2px}.next ol{margin:0;padding-left:20px}.next li{font-size:14px;line-height:1.5;margin:3px 0}.next ol ul{margin:2px 0 0;padding-left:18px;list-style:disc}.next ol ul li{margin:1px 0}.next p{margin:0;font-size:14px;line-height:1.5}.row b{color:var(--mut);font-weight:600;margin-right:6px}.desc{font-size:14px;color:var(--fg);opacity:.85;margin:8px 0 2px;padding-left:20px}.desc li{margin:0 0 4px;line-height:1.5}.desc ul{margin:2px 0 0;padding-left:18px}.desc ul li{margin:0 0 2px}.desc p{margin:0 0 5px;line-height:1.5}
code{font:13px "D2Coding",ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--bg);border:1px solid var(--line);border-radius:4px;padding:0 4px}a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}a.sref{text-decoration:none}a.sref code{color:var(--acc);border-color:var(--acc)}a.sref:hover,a.sref:hover code{text-decoration:none}a.sref:hover code{border-color:var(--fg)}
.empty{color:var(--mut)}ul.done{padding-left:18px}ul.done li{margin:6px 0;font-size:14px}


.dim{color:var(--mut)}
h2.hdr{margin:10px 0 12px}#machines,#anchorhub,#by-project{margin:0 0 4px}#machines h2.hdr,#anchorhub h2.hdr,#by-project h2.hdr{margin:32px 0 12px}td.sess{font-size:13px;white-space:nowrap}ul.pagents{list-style:none;margin:0;padding:0}ul.pagents li{padding:1px 0}table.pidx{table-layout:fixed;width:100%;border-collapse:separate;border-spacing:0}.pwrap{max-width:100%}table.pidx col.c-proj{width:30%}@media(max-width:600px){table.pidx td,table.pidx th{padding-left:4px;padding-right:4px}table.pidx th{font-size:11px;overflow-wrap:anywhere}table.pidx col.c-proj{width:36%}table.pidx td.sess{white-space:normal}table.pidx td.sess a,table.pidx td.sess code{display:inline;max-width:none;overflow:visible;text-overflow:clip;white-space:normal;overflow-wrap:anywhere}}td.sess{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}td.sess:has(ul.pagents){overflow:visible;white-space:normal}td.proj{white-space:normal;overflow-wrap:break-word}td.sess a,td.sess code{display:inline-block;max-width:100%;overflow:hidden;text-overflow:ellipsis;vertical-align:bottom;white-space:nowrap}tr.scope th{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--fg);padding-top:14px;border-bottom:1px solid var(--mut)}.matrix{display:grid;gap:8px;margin:0 0 6px}#machines .matrix{grid-template-columns:repeat(auto-fit,minmax(128px,1fr))}.mcol{display:grid;gap:8px;align-content:start;min-width:0}.mcol .pc.none{padding:6px 10px;border:1px solid transparent}.matrix.rcvs{grid-template-columns:repeat(4,minmax(0,1fr))}@media(max-width:600px){.matrix.rcvs{grid-template-columns:repeat(2,minmax(0,1fr))}}.matrix .mh{display:flex;flex-direction:column;padding:4px 6px 2px;min-width:0}.matrix .mh .name{font-size:12px;color:var(--fg);font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.matrix .mh .hi{font-style:normal;font-size:12px;font-weight:600;color:var(--mut)}.pc{display:grid;grid-template-columns:max-content max-content;column-gap:8px;row-gap:2px;align-items:baseline;padding:6px 10px;border:1px solid var(--line);border-radius:10px;background:var(--card)}.pc .lbl{font-size:12px;color:var(--mut)}.pc b.lbl{font-weight:600;color:var(--fg)}.pc .val{font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}.pc.update{border-color:var(--call)}.pc.update .lbl:not(b){color:var(--call);font-weight:600}.pc.update .val:nth-of-type(n+3){color:var(--call)}.pc.offline{opacity:.6}.pc.none{visibility:hidden;border:0;background:none;padding:0;min-height:0}.pc.bad{border-color:var(--p1)}.tip{position:relative;cursor:default}.tip:hover::after{content:attr(data-tip);position:absolute;left:0;top:calc(100% + 3px);z-index:40;white-space:nowrap;padding:2px 7px;border-radius:6px;background:var(--fg);color:var(--bg);font-size:11px;font-weight:400;font-style:normal;line-height:1.5;pointer-events:none}.pc .val.ok,.pc .lbl.ok{color:var(--ok);font-weight:600}.pc .val.bad,.pc .lbl.bad{color:var(--p1);font-weight:600}a.pc{text-decoration:none;color:inherit}a.pc:hover{border-color:var(--fg);text-decoration:none}a.pc:hover *{text-decoration:none}
header.top{position:sticky;top:0;z-index:9;background:var(--bg);margin:0 -16px 32px;padding:14px 16px 8px;border-bottom:2px solid var(--mut);box-shadow:0 6px 14px -8px var(--shadow-top)}header.top h1,header.top p.site{font-size:18px;margin:0 0 6px}h1 .logo,.site .logo{width:1.2em;height:1.2em;vertical-align:-.2em;margin-right:.4em;border-radius:.25em}header.top .hbar{display:flex;align-items:center;gap:12px;margin:0 0 6px;padding-right:calc(24px + 2 * var(--ico))}@media(max-width:600px){header.top .hbar{position:relative}header.top .theme,header.top .pbtn{z-index:1}}header.top .hbar>h1,header.top .hbar>p.site{margin:0;padding-right:0;min-width:0;flex:0 1 auto}header.top .rline{margin:0;flex:none;white-space:nowrap;color:var(--mut);font-size:12px}header.top .rline:has(#rendered.old){color:var(--warn)}section,article.task,li.iline,details.said,details.fold{scroll-margin-top:calc(var(--hdr,0px) + 12px)}@media(max-width:600px){header.top .rline .rw{display:none}header.top{position:relative;margin:0 0 32px;padding:16px 0 0;border:0;box-shadow:none}header.top .theme{top:16px;right:0}header.top .pbtn{top:16px;right:calc(8px + var(--ico))}header.top .lbtn{top:16px;right:calc(16px + 2 * var(--ico))}header.top .sbtn{top:16px;right:calc(24px + 3 * var(--ico))}header.top:has(.sbtn) .hbar,header.top:has(.sbtn) .hbar:has(.acct-n){padding-right:calc(32px + 4 * var(--ico));flex-wrap:wrap;row-gap:0}header.top:has(.sbtn) .hbar>.site{overflow:hidden}header.top:has(.sbtn) .hbar>.site>a{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}section,article.task,li.iline,details.said,details.fold{scroll-margin-top:0}}
#totop,.fab{position:fixed;right:calc(20px + env(safe-area-inset-right));bottom:calc(20px + env(safe-area-inset-bottom));width:44px;height:44px;border-radius:50%;background:var(--card);border:1.5px solid var(--mut);color:var(--fg);display:flex;align-items:center;justify-content:center;text-decoration:none;box-shadow:0 2px 12px var(--shadow-fab);z-index:10;transition:background-color .12s,border-color .12s}#totop:hover,.fab:hover{border-color:var(--acc);background:color-mix(in srgb,var(--acc) 10%,var(--card));text-decoration:none}.fab{bottom:calc(74px + env(safe-area-inset-bottom));padding:0;cursor:pointer;font:inherit}.fab:focus-visible,#totop:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.fab .fab-d,.fab .fab-l{display:none}.fab.new{width:auto;padding:0 16px 0 14px;gap:7px;border-radius:22px;border-color:var(--acc);background:var(--acc);color:var(--on-acc);font-size:13px;font-weight:600}.fab.new:hover{border-color:var(--acc);background:color-mix(in srgb,var(--fg) 14%,var(--acc))}.fab.new svg{display:none}.fab.new .fab-d,.fab.new .fab-l{display:block}.fab-d{width:8px;height:8px;border-radius:50%;background:var(--on-acc)}.fab-l{white-space:nowrap}
a.rt{color:var(--fg);font-size:13px;white-space:normal;overflow-wrap:anywhere}a.rt:hover{color:var(--acc)}.aflag{color:var(--call);font-size:11px;font-weight:600;white-space:nowrap;cursor:help}table.rlog{table-layout:auto;font-size:13px}table.rlog td{vertical-align:top}table.rlog td.t{white-space:nowrap;color:var(--mut)}table.rlog td.r,table.rlog td.f{white-space:nowrap}table.rlog td.why{min-width:24ch}table.rlog th{white-space:nowrap}.r-pending{color:var(--call);font-weight:600}.r-dropped,.r-merged{color:var(--mut)}.r-passed{color:var(--ok)}ul.alist{padding-left:18px;font-size:14px;overflow-wrap:anywhere}ol.plan{padding-left:24px;font-size:14px;overflow-wrap:anywhere}ol.plan li{margin:4px 0;line-height:1.5}ol.plan .pstate{white-space:nowrap;margin-left:4px}ul.alist em{font-style:normal;color:var(--mut)}.rwrap{overflow-x:auto;max-width:100%}details.archived{margin-top:12px}details.archived>summary{cursor:pointer;color:var(--mut);font-size:13px}
.dimline,.dimline code{color:var(--mut)}.dimline code{opacity:.75}.dimline a.sref code{color:var(--mut);border-color:var(--line)}.rtag{display:inline-block;font-size:10px;font-weight:600;letter-spacing:.02em;color:var(--mut);border:1px solid var(--line);border-radius:999px;padding:0 6px;line-height:1.5;vertical-align:1px;cursor:help}
ul.ilines{list-style:none;margin:0;padding:0}h3.iscope{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--fg);margin:14px 0 0;padding:0 4px 3px;border-bottom:1px solid var(--mut);line-height:1.4}h3.iscope .count{font-size:12px;letter-spacing:0}li.iline{display:grid;grid-template-columns:minmax(2.8em,max-content) minmax(0,1fr);align-items:baseline;column-gap:8px;row-gap:2px;padding:6px 4px;border-bottom:1px solid var(--line);font-size:14px;line-height:1.4;min-width:0}li.iline:target{background:color-mix(in srgb,var(--acc) 12%,transparent)}li.iline .iid{font-weight:600}li.iline .iidw{white-space:nowrap}li.iline .iidw .iid{min-width:0}.iwarn{color:var(--warn);font-size:11px;margin-left:2px;cursor:help}.istat .iwarn.stw{font-size:13px;margin-left:0;font-weight:600}li.iline .isubj{grid-column:2;color:var(--fg);min-width:0;overflow-wrap:anywhere}li.iline .imeta{grid-column:2;display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 6px;min-width:0;font-size:12px;line-height:1.35;color:var(--mut)}li.iline .imeta .badge{margin:0}.iown{font:12px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mut)}a.iown:hover{color:var(--acc)}.iage{white-space:nowrap}
nav.hcards{display:grid;grid-template-columns:repeat(5,minmax(0,148px));gap:8px;margin:10px 0 4px;container:hcards/inline-size}@media(max-width:600px){nav.hcards{grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;margin:8px 0 2px}a.hcard{padding:6px 10px}a.hcard b{font-size:22px}}@media(max-width:480px){nav.hcards{grid-template-columns:repeat(auto-fit,minmax(96px,1fr))}}a.hcard{container:hcard/inline-size;position:relative;display:grid;grid-template-columns:auto minmax(0,1fr);align-content:center;justify-items:start;height:60px;overflow:hidden;min-width:0;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg);text-decoration:none}a.hcard:hover{text-decoration:none;border-color:var(--fg)}a.hcard:focus-visible{outline:2px solid var(--acc);outline-offset:2px}a.hcard b{grid-area:1/1;font-size:22px;line-height:1.1;font-variant-numeric:tabular-nums}a.hcard span{grid-area:2/1/3/3;justify-self:stretch;font-size:12px;color:var(--mut);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}a.hcard i.hnew{margin-left:2px;font-size:12px;font-style:normal;font-weight:600;color:var(--ok);white-space:nowrap}a.hcard i.hnew em{font-style:normal}@container hcards (max-width:680px){a.hcard span .more{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}}a.hcard.call{border-color:var(--call)}a.hcard.call b,a.hcard.call span{color:var(--call)}a.hcard.zero b{color:var(--mut)}.hsep{color:var(--mut)}.hscope h3.iscope{overflow-wrap:anywhere}h2.lsec{font-size:17px;line-height:1.3;margin:28px 0 4px;overflow-wrap:anywhere}h2.lsec .count{font-size:14px;font-weight:400;color:var(--mut)}section.lnew+section.lcompleted{margin-top:36px}form.lmark{margin:8px 0 4px}form.lmark[hidden]{display:none}li.lrow{display:flex;align-items:flex-start;gap:10px;padding:8px 4px}li.lrow .lbody{flex:1 1 auto;min-width:0}li.lrow .lhead{display:flex;align-items:baseline;gap:2px 10px;min-width:0}li.lrow .lhead .isubj{flex:1 1 auto;font-weight:600}li.lrow .lago{flex:none;margin-left:auto;font-size:13px;color:var(--fg)}li.lrow .lago:hover::after{left:auto;right:0}li.lrow .imeta{margin-top:3px}form.lclear,form.lundo,span.lgone{margin:0;flex:none}li.lrow form.lclear .b,li.lrow form.lundo .b{width:64px;min-width:64px;padding-left:0;padding-right:0}li.lrow .b{transition:none}span.lgone{min-height:32px;min-width:64px;display:inline-flex;align-items:center;font-size:12px;color:var(--mut)}li.lrow.lcleared .lbody{opacity:.45}li.iline .lwhy{display:block;margin-top:2px;min-width:0;overflow-wrap:anywhere;font-size:14px;color:var(--fg)}p.lnote{margin:6px 0 4px;color:var(--mut);font-size:14px}
#status{margin:0}#status:empty{display:none}
li.hrow{padding:10px 12px;min-width:0;font-size:14px;line-height:1.4;scroll-margin-top:calc(var(--hdr,0px) + 12px)}
.hmeta{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 8px;min-width:0;font-size:12px;line-height:1.4;color:var(--mut);overflow-wrap:anywhere}.hmeta .iwarn,.hmeta .badge{margin:0}.hl1{min-width:0;margin-top:4px}.hg{display:block;min-width:0}a.hnum{flex:none;max-width:100%;overflow:hidden;text-overflow:ellipsis;font:12px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mut);white-space:nowrap}a.hnum:hover{color:var(--acc)}a.hgoal{display:block;min-width:0;font-weight:600;color:var(--fg);overflow-wrap:anywhere}a.hgoal:hover{color:var(--acc)}
.hnote .badge{margin:0}.hage{flex:none;font-size:12px;color:var(--mut);white-space:nowrap}.hage.amber{color:var(--warn);font-weight:600}.hage.red{color:var(--p1);font-weight:600}.hage.hnot{color:var(--call);font-weight:600;white-space:normal;flex:0 1 auto;min-width:0;overflow-wrap:anywhere}
.hl2 .hthen,.hl2 .hby{font-size:12px;color:var(--fg);min-width:0;margin-left:12px}.hl2 .hlab{color:var(--mut)}.hl2.hind .hwait{display:inline}.hbody{margin:6px 0 0 6px;padding-left:10px;border-left:1px solid var(--mut);min-width:0}.hbody>:first-child{margin-top:0}.hnote.hnstep{margin-left:16px}
.hl2{margin-top:4px;min-width:0;font-size:13px;color:var(--mut)}.hnext,.hwait{display:block;min-width:0;overflow-wrap:anywhere;color:var(--fg)}.hwait{color:var(--mut)}.hwait .hon{color:var(--fg)}.hnext.hq{font-weight:500}a.mockup{white-space:nowrap;font-weight:500}.reflinks{display:inline}a.reflink{display:inline-flex;align-items:center;min-height:24px;margin:2px 0 2px 6px;padding:0 10px;border:1px solid var(--line);border-radius:999px;font-size:13px;font-weight:500;line-height:1.3;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis;vertical-align:baseline}a.reflink:hover{border-color:var(--acc);text-decoration:none}.imain .iask a.reflink{white-space:normal;overflow-wrap:anywhere;padding-block:3px}@media(pointer:coarse){a.reflink{min-height:32px;padding:0 12px}}
.hwho{font:12px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mut)}.hwho.own{font-family:inherit;font-weight:600;font-size:12px;color:var(--call)}a.hwho:hover{color:var(--acc)}
.iask .istepbody>b.osub{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--call);font-weight:600;margin:10px 0 4px}.draft{margin:6px 0 4px}.draft .dhead{margin:0 0 4px}.draft .dlab{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--call);font-weight:600}.draft button.copy{margin-left:8px;vertical-align:baseline}.draft .dmeta{margin:0 0 6px;font-size:13px}.draft .dmrow{display:flex;gap:8px;margin:0}.draft .dmeta dt{flex:none;min-width:5.5em;color:var(--mut)}.draft .dmeta dd{margin:0;min-width:0;overflow-wrap:anywhere;color:var(--fg)}.draft .dmnote{margin:2px 0 0;font-size:12px;color:var(--mut)}.draft pre{margin:0;padding:8px 10px;background:var(--card);border:1px solid var(--line);border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.5;color:var(--fg)}.draft pre code{font:inherit;border:0;padding:0;background:none;color:var(--fg)}.hdraft{margin:4px 0 2px;font-size:13px}.hdraft summary{cursor:pointer;color:var(--mut);font-size:12px}.hdraft .dlab{font-size:12px;letter-spacing:0;text-transform:none;font-weight:400;color:var(--mut)}.hdraft pre{margin:4px 0 0;background:var(--bg);font-size:13px;line-height:1.45}.hnote{margin-top:4px;font-size:12px;color:var(--mut);overflow-wrap:anywhere}.hnote .hwho{font-size:12px}li.hrow .cmd{margin:6px 0 2px;color:var(--fg)}ol.stepol{margin:4px 0 6px;padding-left:22px}ol.stepol>li{margin:6px 0;line-height:1.5}ol.stepol ul.stepsub{list-style:disc;margin:3px 0 2px;padding-left:20px}ol.stepol ul.stepsub>li{margin:2px 0}p.sp{margin:4px 0}.stepol .cmd{margin:6px 0 2px}
.hask{margin-top:6px}form.hanswer{margin:0;padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg)}form.hanswer[hidden]{display:none}form.hanswer .abtns{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}form.hanswer .abtns-opt{margin-top:0}form.hanswer textarea{display:block;box-sizing:border-box;width:100%;min-height:3.2em;margin-top:8px;padding:6px 8px;font:inherit;font-size:14px;color:var(--fg);background:var(--ifill);border:1px solid var(--ibd);border-radius:6px;resize:none}form.hanswer textarea:focus-visible{outline:2px solid var(--acc);outline-offset:1px}ul.hdones li.hdone{display:block;min-width:0}.hdl1{display:flex;flex-wrap:nowrap;align-items:baseline;gap:2px 8px;min-width:0}ul.hdones .isubj{flex:1 1 0;grid-column:auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}ul.hdones .badge{flex:none;margin:0;white-space:nowrap}ul.hdones .iage{flex:none;margin-left:auto;font-size:12px;color:var(--mut);white-space:nowrap}.hdl2{margin-top:2px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;color:var(--mut)}ul.hdones a.hnum{flex:none}
.hl1.hytop{display:flex;flex-wrap:nowrap;align-items:baseline;gap:8px;margin-top:0}.hytop a.hnum{flex:none;max-width:none;overflow:visible;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:inherit;font-weight:600;color:var(--fg)}.hytop a.hnum:hover{color:var(--acc)}.hytop a.hgoal{display:block;flex:1 1 auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.hytop .hage{flex:none;white-space:nowrap}.hytop+.hmeta{margin-top:4px}
details.fold>summary{list-style:none;cursor:pointer}details.fold>summary::-webkit-details-marker{display:none}details.fold>summary h2::before{content:'▸ ';color:var(--mut)}details.fold[open]>summary h2::before{content:'▾ '}details.fold>summary h3::before{content:'▸ ';color:var(--mut)}details.fold[open]>summary h3::before{content:'▾ '}details.fold>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.rnote{margin:0 0 10px;padding:5px 12px;border:1px solid color-mix(in srgb,var(--warn) 45%,var(--line));border-left:3px solid var(--warn);border-radius:8px;background:color-mix(in srgb,var(--warn) 7%,var(--card));color:var(--fg);font-size:13px;line-height:1.45;overflow-wrap:anywhere}.rnote .r-ico{color:var(--warn);font-weight:700}.rnote b.r-host{font-weight:600}.rnote .r-off{color:var(--mut)}
.mnote{margin:-4px 0 8px;font-size:12px;line-height:1.4;color:var(--mut);overflow-wrap:anywhere}.mnote a.r-id{color:var(--fg);font-weight:600;white-space:nowrap}.mnote a.r-id:hover{color:var(--acc)}
.imain>.bcanvas{display:flex;flex-direction:column;margin:0 0 14px}.imain .bcanvas>iframe{width:100%;height:360px;border:0;border-radius:8px;box-shadow:0 0 0 1px var(--line);background:transparent}.imain .bcanvas-open{align-self:flex-end;margin-top:4px;font-size:13px;color:var(--mut)}
.imain>.bcanvas-older{margin:0 0 14px;font-size:13px}.imain .bcanvas-older>summary{cursor:pointer;color:var(--mut);min-height:28px}.imain .bcanvas-older>.bcanvas{display:flex;flex-direction:column;margin:8px 0 0}
@media(pointer:coarse){.imain .bcanvas-open{display:inline-flex;align-items:center;min-height:44px}}
main.itempage{overflow-wrap:anywhere}main.itempage h1{font-size:22px;line-height:1.3;margin:6px 0 8px}.istat{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0 0 14px;font-size:13px}.istat .badge{margin:0}main.itempage h1 .hid{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-weight:600;color:var(--mut);white-space:nowrap}main.itempage h1 .hsep{color:var(--mut);font-weight:400}.ilayout{display:grid;grid-template-columns:minmax(0,1fr) 256px;column-gap:32px;align-items:start;margin-top:8px}.imain{grid-column:1;grid-row:1;min-width:0}.iside{grid-column:2;grid-row:1;min-width:0;font-size:13px;line-height:1.45}.iside dl.sgrp{margin:0;padding:14px 0;border-top:1px solid var(--line)}.iside dl.sgrp:first-child{border-top:0;padding-top:2px}.iside dt{font-size:12px;font-weight:600;color:var(--mut);margin:0 0 6px}.iside dt .count{font-size:12px}.iside dd{margin:0 0 12px;min-width:0}.iside dd:last-child{margin-bottom:0}.iside .badge{margin:0 4px 0 0}.iside .sneeds{display:block;margin-top:4px;color:var(--fg)}.iside .iwarn.stw{font-size:12px;margin-left:0;font-weight:600}.iside ul.iwork{font-size:13px;margin:0}.iside ul.iwork li{gap:2px 6px;margin:0 0 8px}.iside ul.iwork li:last-child{margin-bottom:0}.iside ul.iwork .wtext{flex:1 1 100%}.iside ul.alist{margin:0;padding-left:16px;font-size:13px}.iside ul.alist li{margin:0 0 4px}.iside a.hgh{white-space:nowrap}@media(max-width:767px){__ISTRIP__}@media(min-width:__DOCK__px) and (max-width:__ISPIN__px){__ISTRIP_PIN__}.iask{margin:0 0 16px;padding:8px 12px;border-left:3px solid var(--call);background:var(--card);border-radius:0 8px 8px 0;font-size:14px}.iask>b{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--call);font-weight:600;margin-bottom:4px}.iask dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:3px 14px;margin:0}.iask dt{color:var(--mut);font-weight:600}.iask dd{margin:0;min-width:0}.iask p{margin:0;line-height:1.5}.iask b.osub{margin-top:10px}ol.iopts{margin:0;padding-left:22px}ol.iopts li{margin:3px 0;line-height:1.5}ol.iopts li.rec::marker{color:var(--call);font-weight:600}ol.iopts .oline{display:block}ol.inext{margin:0;padding-left:22px;font-size:14px}ol.inext li{margin:3px 0;line-height:1.5}ol.inext ul{padding-left:18px;list-style:disc}.cplace{margin:6px 0 -2px;font-size:12px;color:var(--mut)}.cplace span+a.cshell{margin-left:10px}.cplace+.cmd{margin-top:2px}.cmd{position:relative;margin:6px 0 4px}.cmd pre{margin:0;padding:8px 78px 8px 10px;background:var(--card);border:1px solid var(--line);border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.45}.cmd pre code{border:0;padding:0;background:none;color:var(--fg)}.cmd button.copy{position:absolute;top:5px;right:5px}main.itempage .desc{opacity:1;margin-top:0}ul.hist{list-style:none;margin:0 0 0 5px;padding:0 0 0 16px;border-left:2px solid var(--line);font-size:14px}ul.hist li{position:relative;margin:0 0 12px;line-height:1.45}ul.hist>li::before{content:'';position:absolute;left:-23px;top:5px;width:8px;height:8px;border-radius:50%;background:var(--bg);border:2px solid var(--mut)}ul.hist li.ev-completed::before{background:var(--run);border-color:var(--run)}ul.hist li.ev-created::before{background:var(--ok);border-color:var(--ok)}ul.hist li.ev-needs::before{border-color:var(--call)}ul.hist li.ev-hold::before{border-color:var(--warn)}ul.hist li.ev-answer::before{background:var(--call);border-color:var(--call)}.ianswer{margin:0 0 16px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);font-size:14px}.ianswer>b{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--call);font-weight:600;margin-bottom:6px}.ianswer label{display:block;color:var(--mut);font-size:13px;margin:8px 0 4px}.ianswer textarea{display:block;box-sizing:border-box;width:100%;min-height:4.5em;padding:8px 10px;font:inherit;font-size:15px;color:var(--fg);background:var(--ifill);border:1px solid var(--ibd);border-radius:6px;resize:none}.ianswer textarea:focus-visible{outline:2px solid var(--acc);outline-offset:1px}.abtns{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}.abtns-opt{margin-top:0}.isent{margin:0 0 12px;padding:6px 10px;border-radius:6px;font-size:14px;border:1px solid var(--line);background:var(--card)}.isent.ok{border-color:var(--ok);color:var(--ok)}.isent.warn{border-color:var(--warn);color:var(--warn)}.isent a.isentl{display:block;margin:-6px -10px;padding:6px 10px;border-radius:6px;color:inherit;cursor:pointer}.isent a.isentl:hover,.isent a.isentl:focus-visible{text-decoration:underline}.ianswer .aerr{margin:8px 0 0}ul.hist .eh{font-size:13px;margin:0 0 2px}ul.hist .t{color:var(--mut);font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}ul.hist .eb{position:relative;padding-left:14px;margin:1px 0 0;font-size:14px}ul.hist .eb::before{content:"•";position:absolute;left:3px;color:var(--mut)}ul.hist .eb.osub{padding-left:30px}ul.hist .eb.osub::before{left:19px}ul.hist .ehold{margin:2px 0 0;font-size:13px}ul.hist .ehold summary{cursor:pointer;color:var(--mut)}ul.hist .ehold .md{margin:4px 0 0;padding-left:10px;border-left:2px solid var(--line)}ul.hist .w{min-width:0}ul.hist b{font-weight:600}ul.hist .body{display:block;white-space:pre-wrap;margin:2px 0 0;font-size:13px;line-height:1.45;opacity:.92}ul.hist .ed{color:var(--mut);font-size:12px}ul.hist li.ev-comment::before{border-color:var(--call)}ul.hist li.ev-reopened::before{border-color:var(--run)}
h3.sgrp{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);margin:16px 0 6px}ul.slist{list-style:none;padding-left:0;margin:0 0 4px}ul.slist li{margin:0 0 9px;line-height:1.45}ul.slist .sn{font-weight:600}ul.slist .own{color:var(--mut);font-size:13px}ul.slist .mand{display:block;color:var(--mut);font-size:13px}
.pc{grid-template-columns:minmax(0,max-content) minmax(0,1fr);min-width:0}.pc>*{min-width:0;white-space:nowrap}.pc>:not(.tip){overflow:hidden;text-overflow:ellipsis}.pc.rcv{grid-template-columns:minmax(0,max-content) minmax(min-content,1fr)}.pc.rcv>:nth-child(2){contain:inline-size}.pc.warn{border-color:var(--warn)}.pc .val.warn,.pc .lbl.warn{color:var(--warn);font-weight:600}.pc .st{cursor:help}.pc.alert>.val{white-space:normal;overflow-wrap:anywhere}.pc.alert>.wide{grid-column:1/-1}.conn{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;margin:0 0 8px;padding:6px 12px;border:0;border-bottom:1px solid var(--line);border-radius:0;background:var(--card);color:var(--fg);font-size:13px;line-height:1.4;overflow-wrap:anywhere}.conn[hidden]{display:none}body:has(#reload) .conn.new{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0,0,0,0);border:0}.conn.down,.conn.out{color:var(--warn)}.conn>span{display:none}.conn.down .c-down,.conn.new .c-new,.conn.out .c-out{display:inline}#rendered.old{color:var(--warn);font-weight:600}
.audit{margin:0;font-size:12px}.audit[hidden]{display:none}.audit .a-txt{display:contents}.audit .lbl,.audit .val{min-width:0}.audit .val{white-space:normal;overflow-wrap:anywhere}.audit .a-run,.audit .a-msg{grid-column:1/-1;white-space:normal;overflow-wrap:anywhere}.audit .a-run{color:var(--mut)}.audit .a-f[title]:not([title='']){justify-self:start;cursor:help;border-bottom:1px dotted var(--mut)}.audit .a-bad,.audit .a-msg.warn{color:var(--warn);font-weight:600}.audit .a-msg{color:var(--fg)}.audit .a-msg:empty{display:none}
li.iline .imeta .iwork{color:var(--fg);cursor:default}.iwork b{font-weight:600}ul.iwork{list-style:none;margin:0 0 4px;padding:0;font-size:14px}ul.iwork li{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 8px;margin:0 0 6px;line-height:1.45}ul.iwork .badge{margin:0}ul.iwork li.w-done .wtext{color:var(--mut);text-decoration:line-through}ul.iwork .wagent{font:12px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mut)}ul.hist li.ev-work::before{border-color:var(--ok)}
ul.hist details.said{display:inline-block;vertical-align:baseline;max-width:100%}ul.hist details.said>summary{list-style:none;cursor:pointer;display:inline}ul.hist details.said>summary::-webkit-details-marker{display:none}ul.hist details.said>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:999px}ul.hist details.said[open]>summary .badge{background:color-mix(in srgb,var(--bc) 30%,transparent)}ul.hist details.said .sbody{display:block;margin:4px 0 2px;padding:6px 10px;border-left:3px solid var(--line);background:var(--card);border-radius:0 8px 8px 0;font-size:13px;line-height:1.45;white-space:normal}ul.hist details.said blockquote{margin:0 0 4px;white-space:pre-wrap;color:var(--fg)}ul.hist details.said .smeta{color:var(--mut);font-size:12px}ul.hist details.said:target{background:color-mix(in srgb,var(--acc) 12%,transparent);border-radius:8px}ul.hist li.ev-said::before{border-color:var(--ok)}
main.itempage .istate{margin:0;font-size:15px;line-height:1.5;min-width:0}.istate .st{display:inline-block;padding:0 10px;border:1px solid transparent;border-radius:999px;font-size:13px;font-weight:600;line-height:1.55;vertical-align:1px}.istate .st-alive{background:var(--live-bg);color:var(--live);border-color:var(--live)}.istate .st-wait{background:transparent;color:var(--mut);border-color:var(--mut)}.istate .st-dead{background:transparent;color:var(--mut);border-color:var(--line);font-weight:500}.istate .iwarn{font-size:13px;margin-left:0}
main.itempage details.fold[id]>summary~*{margin-left:18px}main.itempage details.fold[id]>summary h2{margin-bottom:6px}
.wl{display:grid;gap:5px;font-size:13px;min-width:0}.wlh{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.wmode{font-size:11px;font-weight:600;padding:1px 8px;border-radius:999px;background:color-mix(in srgb,var(--mut) 16%,var(--card));color:var(--fg);white-space:nowrap}.wll{display:grid;grid-template-columns:16px minmax(0,1fr);gap:8px;align-items:start}.wbox{width:14px;height:14px;border:1.5px solid var(--mut);border-radius:3px;margin-top:2px;box-sizing:border-box;display:grid;place-items:center;font-size:10px;line-height:1;color:transparent}.wbox.on{background:var(--ok);border-color:var(--ok);color:var(--on-acc)}.wlt{min-width:0;overflow-wrap:anywhere;color:var(--fg)}.wkind{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11px;color:var(--mut);margin-right:6px;text-transform:uppercase;letter-spacing:.03em}.warr{color:var(--ok);font-size:12px;margin-left:4px}.wsub{display:block;font-size:12px;color:var(--mut)}
.iwait{margin:0 0 14px}.iwait h2{margin:0 0 6px}dl.iwl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 14px;margin:0;font-size:14px;line-height:1.45}dl.iwl dt{color:var(--mut)}dl.iwl dd{margin:0;min-width:0}ul.ichases{list-style:none;margin:4px 0 0;padding:0;font-size:13px}ul.ichases li{margin:0 0 3px}
main.itempage details.fold>summary h2{margin-top:18px}#queued-release{position:relative}#queued-release>.xp{position:absolute;top:0;right:0}@media(pointer:coarse){#queued-release>.xp{top:-6px}}.imore{margin-top:10px;border-top:1px solid var(--line);padding-top:6px}.imore>summary h3{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);margin:6px 0}.imore dl.sgrp:first-of-type{border-top:0}
ul.inext{list-style:none;margin:0 0 4px;padding:0;font-size:14px;line-height:1.5}ul.inext>li{display:flex;align-items:flex-start;gap:9px;margin:0 0 7px;min-width:0}ul.inext .cb{flex:none;display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;width:17px;height:17px;margin-top:3px;border:1.5px solid var(--fg);border-radius:4px;font-size:13px;font-weight:700;line-height:1;color:var(--mut)}ul.inext .cl-b{flex:1 1 auto;min-width:0;overflow-wrap:anywhere}ul.inext .cl-b ul{list-style:disc;margin:2px 0 0;padding-left:18px}ul.inext .cl-by{display:block;font-size:12px;line-height:1.4;color:var(--mut)}ul.inext li.cl-done .cb{border-color:var(--ok);background:var(--ok);color:var(--bg)}ul.inext li.cl-done .cl-by b{color:var(--ok);font-weight:600}ul.inext li.cl-decided .cb{border-color:var(--ok);background:var(--ok);color:var(--bg)}ul.inext li.cl-decided .cl-by b{color:var(--ok);font-weight:600}ul.inext li.cl-dropped{color:var(--mut);opacity:.75}ul.inext li.cl-dropped a{color:inherit;text-decoration:underline}ul.inext li.cl-dropped code{color:inherit}ul.inext li.cl-dropped .cb{border-color:var(--mut);color:var(--mut)}ul.inext li.cl-dropped .cl-t{text-decoration:line-through}ul.inext li.cl-dropped .cl-by b{font-weight:600}ul.inext li.icode{list-style:none;margin:4px 0 4px -14px}ul.inext li.icode .md pre{margin:0}.sr{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}ul.hist li.ev-step::before{border-color:var(--ok)}.istep .istepnext{margin:8px 0 0}.istep .istepnext ol.stepol{margin-top:0}details.istephowto{margin:6px 0 0}details.istephowto>summary{cursor:pointer;font-size:13px;color:var(--mut)}details.istephowto>ul{list-style:disc;margin:4px 0 0;padding-left:20px;font-size:13px;line-height:1.45;color:var(--mut)}details.istephowto>ul>li{margin:2px 0}li.hrow .istepnext{margin:6px 0 0}li.hrow .istepnext ol.stepol{margin-top:0}ul.inext .cl-tag{display:block;font-size:12px;line-height:1.4;color:var(--mut)}ul.inext .cl-tag::before{content:"status: "}details.iearlier .sh-hide{display:none}details.iearlier[open] .sh-show{display:none}details.iearlier[open] .sh-hide{display:inline}ul.hist ul.estat{list-style:none;margin:2px 0 0;padding:0}ul.hist ul.estat li{margin:0 0 2px;line-height:1.4}ul.hist li.ev-work::before{border-color:var(--run)}
.md{min-width:0;overflow-wrap:anywhere}.md>:first-child{margin-top:0}.md>:last-child{margin-bottom:0}.md p{margin:0 0 8px;line-height:1.5}.md ul,.md ol{margin:0 0 8px;padding-left:22px}.md ul ul,.md ul ol,.md ol ul,.md ol ol{margin:2px 0}.md ul{list-style:disc}.md ul ul{list-style:circle}.md li{margin:0 0 3px;line-height:1.5}.md li>p{margin:0 0 4px}.md li>:last-child{margin-bottom:0}.md blockquote{margin:0 0 8px;padding:2px 12px;border-left:3px solid var(--line);color:var(--mut)}.md blockquote>:last-child{margin-bottom:0}.md pre{margin:0 0 8px;padding:8px 10px;background:var(--card);border:1px solid var(--line);border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;overflow-x:auto;max-width:100%;line-height:1.45}.md pre code{border:0;padding:0;background:none;color:var(--fg)}main.itempage .desc.md{padding-left:0;margin:0;font-size:14px}ul.hist .w{min-width:0;max-width:100%}ul.hist .body.md{display:block;white-space:normal;margin:2px 0 0;font-size:13px;line-height:1.45;opacity:.92}ul.hist .body.md p{line-height:1.45}
#for-you h2{margin-top:20px}ul.fy-list{list-style:none;margin:0;padding:0;border:1px solid var(--ibd);border-radius:10px;background:var(--bg)}
li.fy-row{display:flex;align-items:center;gap:10px;padding:6px 12px;border-top:1px solid var(--ibd);font-size:14px;line-height:1.35;min-width:0}li.fy-row:first-child{border-top:0}li.fy-row.urgent{border-left:3px solid var(--call)}
.fy-main{flex:1 1 auto;min-width:0;display:flex;flex-wrap:wrap;gap:2px 8px;align-items:baseline;overflow-wrap:anywhere}.fy-id{font:600 13px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;white-space:nowrap}.fy-what .badge{margin:0 0 0 4px}
.fy-when{flex:none;color:var(--mut);font-size:12px;white-space:nowrap}form.fy-seen{margin:0;flex:none}form.fy-all{margin:8px 0 0}
@media(max-width:520px){li.fy-row{flex-wrap:wrap}.fy-main{flex-basis:100%}}
.b.pbtn{font-size:20px;line-height:1;flex:none}body.panel-open #panel-open{color:var(--acc);border-color:var(--acc)}.pbtn svg{display:block}
#panel{position:fixed;z-index:30;top:0;right:0;height:100dvh;width:min(300px,88vw);overflow-y:auto;overscroll-behavior:contain;padding:calc(12px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) calc(24px + env(safe-area-inset-bottom)) 16px;background:var(--bg);border-left:1px solid var(--line);box-shadow:-4px 0 24px var(--shadow-panel);font-size:13px;line-height:1.45;transform:translateX(100%);visibility:hidden;transition:transform .18s ease,visibility 0s .18s;overflow-wrap:anywhere}
body.panel-open #panel{transform:none;visibility:visible;transition:transform .18s ease,visibility 0s}
.phead{display:flex;align-items:center;justify-content:space-between;margin:0 0 8px}.ptitle{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mut)}
#panel-lang{display:flex;gap:6px;margin:14px 0 0;padding-top:14px;border-top:1px solid var(--line)}#panel-lang .plg{min-width:44px;padding:0 10px;font-weight:600}#panel-lang .plg[aria-pressed=true]{color:var(--acc);border-color:var(--acc)}
nav.lpager{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:12px 0 0}nav.lpager .pg{display:inline-block;min-width:80px;padding:8px 14px;text-align:center;border:1px solid var(--ibd);border-radius:8px;background:var(--card);color:var(--acc);font-weight:600;text-decoration:none}nav.lpager a.pg:hover{border-color:var(--acc)}nav.lpager .pg.off{color:var(--mut);background:none;font-weight:400}nav.lpager .lpos{font-size:13px;color:var(--mut);text-align:center}
p.lpgnote{margin:8px 0 0;font-size:13px;color:var(--mut)}section.lcompleted{margin-top:8px}section.lcompleted ul.ir-rows{margin-top:8px}p.pjnote{margin:0 0 12px;font-size:13px;color:var(--mut)}p.pjback{margin:0 0 4px;font-size:13px;color:var(--mut)}p.pjback a{display:inline-block;padding:4px 0}p.pjback a:hover{color:var(--acc)}
#panel-edge{display:none}#panel-scrim{display:none;position:fixed;inset:0;z-index:29;background:var(--scrim)}body.panel-open #panel-scrim{display:block}
#panel section{margin:0;padding:14px 0;border-top:1px solid var(--line)}#panel>section{--pt:2px;position:relative;padding-top:var(--pt);border-top:0}#panel>section:not([hidden],#audit-panel:has(#audit[hidden]):not(:has(#ghcalls)))~section:not([hidden],#audit-panel:has(#audit[hidden]):not(:has(#ghcalls))){--pt:14px;border-top:1px solid var(--line)}
#panel section h2,#panel section h2.hdr{font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--fg);margin:0;padding:0;border:0}#panel #tasks h2{margin-bottom:8px}#panel details.fold>summary+*{margin-top:8px}

#panel #machines .matrix,#panel .matrix.rcvs{grid-template-columns:minmax(0,1fr);margin-bottom:0}#panel .mcol .pc.none{display:none}#panel .mnote{margin:0 0 8px}#panel .tip:hover::after{left:auto;right:0;width:max-content;max-width:min(200px,70vw);white-space:normal;overflow-wrap:anywhere}
@media(prefers-reduced-motion:reduce){#panel{transition:none}}
@media(min-width:__DOCK__px){
body::before{content:"";position:fixed;top:0;right:0;width:104px;height:__PTOP__px;background:var(--bg);z-index:8;pointer-events:none}
header.top .theme,header.top .pbtn{position:fixed;z-index:10}header.top .lbtn{position:fixed;z-index:10}body:has(.lbtn)::before{width:152px}
#panel-edge{display:block;position:fixed;z-index:29;top:__PTOP__px;right:0;bottom:0;width:8px}
#panel{top:__PTOP__px;height:calc(100dvh - __PTOP__px);width:__PW__px;padding-top:14px}
body.panel-peek #panel{transform:none;visibility:visible;transition:transform .18s ease,visibility 0s}
body.panel-pin #panel{z-index:9;padding-bottom:calc(126px + env(safe-area-inset-bottom));box-shadow:none;transform:none;visibility:visible;transition:none}
body.panel-pin #panel-edge,#panel-scrim,body.panel-open #panel-scrim{display:none}body.panel-pin #panel-open{color:var(--acc);border-color:var(--acc)}
body.panel-pin #layout{padding-right:__PRES__px}
html{container:page/inline-size}nav.hcards{max-width:calc(100cqw - __HCARDS_OPEN__px)}
body::after{content:"";display:none;position:fixed;top:0;right:calc(__PW__px - 1px);width:1px;height:__PTOP__px;background:var(--line);z-index:31;pointer-events:none}body.panel-pin::after,body.panel-peek::after{display:block}
.phead{display:none}}
"""
        css = css.replace("__PTOP__", str(_PANEL_TOP_PX)).replace("__PW__", str(_PANEL_PX)).replace("__PRES__", str(_PANEL_RESERVE_PX)).replace("__HCARDS_OPEN__", str(_PANEL_RESERVE_PX + _BODY_PAD_PX))
        css = css.replace("__ISTRIP_PIN__", _scoped(_ISTRIP_CSS, "body.panel-pin ")).replace("__ISTRIP__", _ISTRIP_CSS)
        css = css.replace("__THEME__", _THEME_CSS).replace("__D2FACE__", _D2_FACE).replace("__DOCK__", str(_PANEL_DOCK_PX)).replace("__ISPIN__", f"{_ITEM_PIN_STRIP_PX - 0.02:g}")
        css = css.replace("__FONT__", str(_cfg.get("instance", "font_stack") or "system-ui,sans-serif"))
        ts = _ui.type_scale      # the page's own rules on the five-size scale; the panel's cards, the machine cards and the Runners page keep theirs
        return ts(css) + ts(_BTN_CSS) + ts(_ABOX_CSS) + _MFILES_CSS + ts(_CARDS_CSS) + _MACH_CSS + _RUN_CSS + ts(_PORDER_CSS) + ts(_search.CSS) + ts(_AUDITS_CSS) + _ui.CSS + _xp.CSS + ts(_brief.CSS)

    def audit_line(self):
        """HTML: the audit card, the body of the side panel's Audit section. The name row is `Audits ↗`, a link to the Audits page (/audits), with the Audit now text link at its right; under it the shortlist
        (audit_overview.card): one row per audit group with its number of audits and its findings in the last 24 hours, `–` for a group that keeps no findings log (never a zero), that dash carrying what it means
        (a tap or the mouse on it shows it); with the findings log off, a line under the list says so. Drawn at render time with the rows, classes and button _AUDIT_JS draws from GET /audit/status, character for character, so the page script's first refresh changes
        nothing. A run in progress is a line above the list (`Audit running since 03:00…`), a last run that did not finish a warn line. The status is the endpoint's own (audit.status, imported here:
        audit.py needs only config). Hidden only when the audit is not enabled; a status that cannot be read leaves the card hidden and empty for the script to fill."""
        z = _cfg.tz()
        head = f'<div id="audit" class="pc audit" data-tz="{esc(str(z))}"'
        name = f'<b class="lbl mh"><a class="nm" href="{_view("/audits")}">{esc(_t("panel.audit.name"))}</a><button type="button" id="audit-now"{{dis}}>{esc(_t("panel.audit.now"))}</button></b>'      # the card's name row: the link to the page, and the text link beside it (a real button, styled as a link in _RUN_CSS: no .b)
        tail = ' <span class="a-msg" role="status" aria-live="polite"></span></div>'
        try:
            from stackshot.audit import audit as _audit
            from stackshot.audit import audit_overview as _ov
            d = _audit.status(self.now.timestamp())
            c = _ov.card(self.now.timestamp(), getattr(self, "_audit_rows", None))      # set by audits_html: the page's own read of the findings log, so the card and the page agree
        except Exception:
            d = c = None
        if not d or not d.get("enabled"):
            return f'{head} hidden>' + name.format(dis="") + '<span class="a-txt"></span>' + tail
        def clock(ts):
            try: t, n = datetime.datetime.fromtimestamp(ts, z), self.now.astimezone(z)
            except (OverflowError, OSError, ValueError, TypeError): return "–"      # an epoch no date can hold is a dash
            return f"{t:%H:%M}" if t.date() == n.date() else when_words(t, today=n)
        def cell(cls, text): return f'<span class="{cls}">{esc(text)}</span>'
        L, run = d.get("last"), bool(d.get("running"))
        if run:
            txt = cell("a-run", _t("panel.audit.running_since", at=clock(d['running_since'])) if _num_ok(d.get("running_since")) else _t("panel.audit.running"))
        elif L and L.get("finished") is None:
            txt = cell("a-run a-bad", _t("panel.audit.unfinished"))
        else:
            txt = ""
        txt += cell("a-h", "") + cell("a-h", _t("panel.audit.h_audits")) + cell("a-h", _t("panel.audit.h_found"))
        why = _t("panel.audit.dash_help") if c["note"] == _ov.NOTE_UNLOGGED else ""      # what a dash means is its explanation; any other note is a state and stays on the card
        for g in c["groups"]:
            txt += cell("lbl", _audit_word(_AUDIT_GROUPS, g["name"], "panel.audit.group.")) + cell("val a-n", str(g["audits"]))
            txt += f'<span class="val a-n a-none" title="{esc(why)}">–</span>' if g["found"] is None and why else cell("val a-n" + (" hit" if g["found"] else ""), "–" if g["found"] is None else str(g["found"]))
        if c["note"] and c["note"] != _ov.NOTE_UNLOGGED:
            txt += cell("a-cn", _audit_word(_AUDIT_NOTES, c["note"], "panel.audit.note."))
        return f'{head}>' + name.format(dis=" disabled" if run else "") + f'<span class="a-txt">{txt}</span>' + tail

    def gh_calls_card(self):
        """HTML: the hour's GitHub calls as a card after the audit card in the side panel's Audit section
        (it replaces a loose line under the Runners cards): the name `GitHub calls`, then label / value rows in the audit card's layout:
        `writes` and `reads` as `n / cap` (the cap muted, a thousands separator), `counted` the 60-minute window the counts cover, `HH:MM – HH:MM` in the
        board's zone: GitHub's limit is the calls of the past 60 minutes, rolling, so the end is when the numbers were read (this render) and the start an
        hour before. Read lock-free from the ledger file (ghbudget.peek), never waits on a lock; nothing at all before the ledger exists."""
        b = _gb.peek(self.now.timestamp())
        if b is None: return ""
        end = self.now.astimezone(_cfg.tz()); start = end - datetime.timedelta(minutes=60)
        def row(lab, n, cap): return f'<span class="lbl">{lab}</span><span class="val">{n:,} <span class="cap">/ {cap:,}</span></span>'
        return (f'<div id="ghcalls" class="pc ghc"><b class="lbl mh">{esc(_t("panel.gh.title"))}</b>' + row(esc(_t("panel.gh.writes")), b["writes"], b["write_cap"]) + row(esc(_t("panel.gh.reads")), b["reads"], b["read_cap"])
                + f'<span class="lbl">{esc(_t("panel.gh.counted"))}</span><span class="val">{start:%H:%M} – {end:%H:%M}</span></div>')

    def fleet_list_notes(self, v):
        """HTML (head, foot): the two notes the machine list puts around the Machines panel's cards, from `v`, the view of service/machines_panel.view. The list draws no card of its own: it chooses which machines get a card
        (the machine card, see panel_blocks) and in what order. ("", "") for a board that is not paired (v is None), so its panel is what it was. Paired with no readable list: one muted line saying none has arrived, as the head.
        Paired with a list: the head is empty while the list is fresh, and one amber line (the age is the server's clock at the post, older than the view's STALE_S) once it is stale; the foot names the files the sender could
        not read. Every stored value is text only: each is escaped where it is written, and no link, command or markup is built from one."""
        if v is None: return "", ""
        if not v["list"]: return f'<p class="mnote">{esc(_t("panel.mach.list_none"))}</p>\n', ""
        head = f'<p class="mnote fl-age fl-stale">{esc(_t("panel.mach.list_stale", age=ago(v["age"])))}</p>\n' if v["stale"] else ""
        nr = v["not_read"]
        if not nr: return head, ""
        names = ", ".join(nr[:_mpanel.NOT_READ_SHOWN])
        if len(nr) > _mpanel.NOT_READ_SHOWN: names = _t("panel.mach.not_read_more", names=names, n=len(nr) - _mpanel.NOT_READ_SHOWN)
        return head, f'\n<p class="mnote fl-nr">{esc(_t("panel.mach.not_read", names=names))}</p>\n'

    def recycle_html(self):
        """HTML: the one "Pane recycle pending for … (<the fleet tool> runs it)" status line, listing the
        open items whose metadata.recycle is set and that are not on hold or held for the recycle alone (self.recycle, the same
        test as the server's recycle-wanted: recycle_due; oldest update first), each id linking to its item page
        in a new tab with its subject as the tooltip. Nothing at all while no such item exists. A plain, muted line under the
        Machines heading, styled as the audit line, not a notice under "Need your call (agents)": the fleet tool runs a flagged recycle itself, so it
        is nothing the owner acts on (a flagged recycle is the fleet tool's to run,
        not his). Inside the machines block, so the block's fingerprint covers it and the in-place update shows or drops it."""
        rs = self.recycle
        if not rs: return ""
        ids = ", ".join(f'<a class="r-id" href="{item_href(r)}" target="_blank" rel="noopener" title="{esc(self.titled(r))}">{esc(rid(r))}</a>' for r in rs)
        return f'<p id="recycle" class="mnote" role="status">{_t("panel.recycle", ids=ids, tool=esc(_cfg.fleet_tool() or _t("panel.fleet_tool")))}</p>\n'

    def provision_html(self):
        """HTML: the "Provision needed for …" line under "Need your call (agents)", in the notice style the recycle line had before it became a status line, naming the boxes whose
        puller is behind, "(offline)" after a box that is off (the fleet tool provisions it when it wakes). Nothing while every box is current."""
        if not self.provision: return ""
        hs = ", ".join(f'<b class="r-host">{esc(h)}</b>' + ("" if on else f' <span class="r-off">{esc(_t("panel.offline_paren"))}</span>') for h, on in self.provision)
        return f'<p id="provision" class="rnote" role="status"><span class="r-ico" aria-hidden="true">⟳</span> {_t("panel.provision", hosts=hs)}</p>'

    @staticmethod
    def bare(t):
        """The title as every screen and text line shows it: a leading tag an older title still carries ("[work] ") hidden (title_label.bare); the stored subject is never changed. The group is the project's (item_group), never read from the title."""
        return _tl.bare(t)
