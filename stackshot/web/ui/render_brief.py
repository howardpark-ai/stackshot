"""ui/render_brief.py — the brief and board.md text, the page's stylesheet, the audit line and the machine notes. BriefMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import builtins
import datetime
import functools
import io
from stackshot.web.ui.render_css import _ABOX_CSS, _AUDITS_CSS, _BTN_CSS, _CARDS_CSS, _ISTRIP_CSS, _MACH_CSS, _MFILES_CSS, _PORDER_CSS, _RUN_CSS
from stackshot.web.ui.render_js import _AUDIT_GROUPS, _AUDIT_NOTES, _PANEL_DOCK_PX
from stackshot.core.theme import CSS as _THEME_CSS
from stackshot.web.ui import asset
from stackshot.web.ui.render_chrome import _audit_word, _scoped, _view, _viewer_is_machine_admin
from stackshot.web.ui import brief_assets as _brief, search as _search, kit as _ui, explain as _xp
from stackshot.core import config as _cfg, datewords as _datewords, ghbudget as _gb
from stackshot.waits import dated_wait as _dw, waiting as _wt
from stackshot.web import home as _home, whatschanged as _wc
from stackshot.service import machines_panel as _mpanel
from stackshot.model import option_labels as _ol, title_label as _tl, work as _work
from stackshot.web.i18n import t as _t
from stackshot.web.ui.render_state import (one_read, after_of, after_open, anchor, due_of, is_held, is_parked, item_href, machine_columns, needs_kind, needs_sessions, new_holds, num, observers_of,
    open_ask, options_of, outcome_of, outcome_word, proj_top, rid, rid_full, shown_full, shown_ref, wake_key, wake_of)
from stackshot.web.ui.render_text import ago, cli_behind, esc, m_link, next_steps, sentences, when_words
from stackshot.web.ui.render_parts import WATCH, _BODY_PAD_PX, _D2_FACE, _ITEM_PIN_STRIP_PX, _PANEL_PX, _PANEL_RESERVE_PX, _PANEL_TOP_PX, _num_ok


_BOARD_CSS = asset("board.css")      # the main sheet, with the __NAME__ places Board._css fills


class BriefMixin:
    """The brief, board.md and the stylesheet: Board's methods, moved here unchanged (render.py)."""
    def phase_counts(self):
        """The counts board.md's head and the brief draw: {open, your_move, agents, alive, waiting}, plus idle (Nobody on it) when it holds something, from home_pairs. Every open item is alive or waiting; an alive item is the owner's move or an agent's (agents includes the home page's Queued for release),
        so open = your_move + agents + idle + waiting, alive = your_move + agents + idle."""
        p = self.home_pairs()
        ym, ag, wt = (len(p[k]) for k in (_home.YOUR_MOVE, _home.AGENTS, _home.WAITING))
        idle = len(p[_home.IDLE])
        return {"open": ym + ag + idle + wt, "your_move": ym, "agents": ag, "alive": ym + ag + idle, "waiting": wt, **({"idle": idle} if idle else {})}

    @one_read()
    def brief(self) -> str:
        """The few lines a session sees at start."""
        if not self.rows: return "Board: empty.\n"
        T = self.phase_counts(); pairs = self.home_pairs()
        n_basis = sum(1 for r in self.agent if _dw.basis_wait(r, self.now.timestamp(), after_open) is not None)    # the items the board lists as waiting for a wake that states its reason
        stale = sum(1 for r in self.needs + self.agent + self.held if r.get("_fresh") == "stale")   # every open item; a parked one is held and never stale
        nobody = f", {T['idle']} nobody on it" if T.get("idle") else ""
        lines = [f"Board: {T['open']} open ({T['your_move']} your move, {T['agents']} on agents{nobody}, {T['waiting']} waiting), {len(self.done)} completed in 14d"
                 + (f" · {stale} stale" if stale else "")
                 + (f" · {len(self.undelivered)} with an undelivered notice" if self.undelivered else "") + "."]
        lines += _wc.lines()                      # step 4b: what changed in the tools in the last 7 days (whatschanged.py)
        lines += [f"  your move: {rid_full(r)} {self.titled(r)} [{self.lab(r)}]" for r, _m in pairs[_home.YOUR_MOVE][:5]]
        lines += [f"  waiting: {rid_full(r)} {self.titled(r)} [{self.lab(r)}]{' · ' + _home.wait_phrase(m_, 'on', shown_full) if _home.wait_phrase(m_, 'on', shown_full) else ''}" for r, m_ in pairs[_home.WAITING][:5]]
        nh = new_holds(self.held, self.now)       # the holds set in the last 24 hours, with their reason
        lines += [f"  newly parked (24 h): {rid_full(r)} {self.titled(r)} [{self.lab(r)}] · {self.new_hold_words(r)}" for r in nh[:8]]
        if len(nh) > 8: lines.append(f"  … and {len(nh) - 8} more newly parked")
        if T["open"]:
            lines.append(f"  alive {T['alive']} (your move {T['your_move']}, agents {T['agents']}{nobody}) · waiting {T['waiting']}")
            # held doing items that wait for their wake (dated_wait.held_wait) and doing items whose wake stands on a wait_basis (dated_wait.basis_wait) are left out on purpose: the line's advice (park it, or write the step that can run now) does not apply to an item already on hold
            ndated = sum(1 for r in self.needs + self.agent + self.held if _dw.of(r, self.now.timestamp()) is not None and _dw.basis_wait(r, self.now.timestamp(), after_open) is None)      # the other way a stored doing item reads as waiting: every open step is dated for a later day (dated_wait.py)
            if n_basis: lines.append(f"  {n_basis} of the doing items have a date that states its reason (wait_basis): the board lists them as waiting until that date, whatever the stored state says")
            if ndated: lines.append(f"  {ndated} of the doing items have a date more than {_wt.dated_wait_min_hours():g} h out and every open step dated for a later day: the board lists them as waiting; park each (update until=..., wait_kind='time', wait_basis=...; within the wait cap's days a park needs his recorded words) or write the step that can run now")
        if self.basis_waits and self.basis_due():     # the weekly list: long waits that stand on a real-world date, for a person to look at
            lines += [f"  waits on a real-world date: {rid_full(r)} {self.titled(r)} [wake {self.when(wake_of(r))} · {_wt.basis_of(r['metadata'])}]" for r in self.basis_waits[:8]]
            if len(self.basis_waits) > 8: lines.append(f"  and {len(self.basis_waits) - 8} more waits on a real-world date (the board's head lists them)")
        return "\n".join(lines) + "\n"

    @one_read()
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
        print = functools.partial(builtins.print, file=_b)    # never swap sys.stdout: pages are drawn in several threads
        print(f"# {TITLE}"); print()
        _v = self.versions
        _cc = next((x for x in _v if isinstance(x.get("machines"), dict)), {})   # the per-machine package (the CLI): its version lives on each machine
        _cols = machine_columns(PUB, FLEET, _v, PKG_ORDER, self.mfacts.get(PUB) or {})
        def _mver(L):
            v = (_cc.get("machines") or {}).get(L)
            if not v: return L
            ms = str((_cc.get("machine_state") or {}).get(L, "")); off = ms.startswith("offline")
            return f"{L} {v}" + (" ↑" if cli_behind(v, _cc.get("latest")) else "") + (" (offline)" if off else "")
        _T = self.phase_counts()
        _head_cols = _cols + (['c'] if FLEET else [])   # the cloud is listed beside a named fleet only
        _machines = f" · machines: {' · '.join(_mver(L) for L in _head_cols)}" if _head_cols else ""
        _nobody = f" · {_T['idle']} nobody on it" if _T.get("idle") else ""
        print(f"_{_T['open']} open · {_T['your_move']} your move · {_T['agents']} on agents{_nobody} · {_T['waiting']} waiting{_machines} · rendered by stackshot_"); print()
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
        if _cols or rc_line: print("## Machines"); print()     # the recycle line stays under its heading, which a non-admin's copy drops (web/auth/admin.py)
        if _cols:
            print("| package | " + " | ".join(_cols) + " |"); print("|---|" + "---|" * len(_cols))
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
            apart = (_home.IDLE,) if _T.get("idle") else ()
            print("| project | agents | watch | open | your move | on agents |" + (" nobody on it |" if apart else "") + " waiting |"); print("|---|---|---|---|---|---|---|" + ("---|" if apart else ""))
            for k in ks:
                rs = by_proj[k]; u = proj_mirror(k); t = proj_title(k)
                pl = f"[{t}]({u})" if u else (t if k else "_no project_")
                ref = lambda l, u: f"`{l}` · [open](<{u}>)" if u else f"`{l}`"
                _w = self.watch(k); ach = WATCH[_w[0]][0] if _w else ""      # the watch column as a word: ok · waiting · broken · —
                for i, (l, lu, short, is_agent, lrs, flag, _tip) in enumerate(lines(k, rs)):      # the keeper's line carries the project, its anchors and the total
                    sess = ("" if short or not is_agent else "+ ") + ref(short or l, lu) + (f" ({flag})" if flag else "")
                    head = f"| {pl} | {sess} | {ach or '—'} | {len(rs)} |" if i == 0 else f"|  | {sess} |  |  |"
                    cell = lambda w: m_ids([r for r in lrs if lk.get(r["gid"]) == w and not is_parked(r)], held=[r for r in lrs if lk.get(r["gid"]) == w and is_parked(r)])
                    print(f"{head} " + " | ".join(cell(w) for w in (_home.YOUR_MOVE, _home.AGENTS, *apart, _home.WAITING)) + " |")
            print()
        m_section("Your move", [r for r, _m in lists[_home.YOUR_MOVE]], "_nothing waits on you_", lead=pv_line)
        m_section("Waiting", [r for r, _m in lists[_home.WAITING]], "_nothing is waiting_")
        m_section("On agents", [r for r, _m in lists[_home.AGENTS]], "_no agent has an open item_")
        if lists[_home.IDLE]: m_section("Nobody on it", [r for r, _m in lists[_home.IDLE]], "")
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
        css = "\n" + _BOARD_CSS
        css = css.replace("__PTOP__", str(_PANEL_TOP_PX)).replace("__PW__", str(_PANEL_PX)).replace("__PRES__", str(_PANEL_RESERVE_PX)).replace("__HCARDS_OPEN__", str(_PANEL_RESERVE_PX + _BODY_PAD_PX))
        css = css.replace("__ISTRIP_PIN__", _scoped(_ISTRIP_CSS, "body.panel-pin ")).replace("__ISTRIP__", _ISTRIP_CSS)
        css = css.replace("__THEME__", _THEME_CSS).replace("__D2FACE__", _D2_FACE).replace("__DOCK__", str(_PANEL_DOCK_PX)).replace("__DOCKBELOW__", f"{_PANEL_DOCK_PX - 0.02:g}").replace("__ISPIN__", f"{_ITEM_PIN_STRIP_PX - 0.02:g}")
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
        puller is behind, "(offline)" after a box that is off (the fleet tool provisions it when it wakes). Nothing while every box is current, and nothing on the page of a member who is no admin."""
        if not self.provision or not _viewer_is_machine_admin(): return ""
        hs = ", ".join(f'<b class="r-host">{esc(h)}</b>' + ("" if on else f' <span class="r-off">{esc(_t("panel.offline_paren"))}</span>') for h, on in self.provision)
        return f'<p id="provision" class="rnote" role="status"><span class="r-ico" aria-hidden="true">⟳</span> {_t("panel.provision", hosts=hs)}</p>'

    @staticmethod
    def bare(t):
        """The title as every screen and text line shows it: a leading tag an older title still carries ("[work] ") hidden (title_label.bare); the stored subject is never changed. The group is the project's (item_group), never read from the title."""
        return _tl.bare(t)
