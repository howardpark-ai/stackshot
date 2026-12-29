"""The board's two text views, board.md and the brief, and the helpers only they or the text renderer word them with. web/render.py loads the model
and builds its Board on TextViews; it imports the moved names back. Stdlib only, like render.py: publish.py draws these on the system python."""
import builtins
import functools
import io
import re
from stackshot.core import config as _cfg
from stackshot.core import datewords as _datewords   # a date in words, and when it says its year
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.model.ask_shape import mockup_hit, options_of
from stackshot.model import work as _work   # an item's work lines, what is in motion on it (a row's "engineer: migrating", the item page's list, the History)
from stackshot.waits import waiting as _wt   # what an item waits on and whose move it is (waiting.py)
from stackshot.waits import dated_wait as _dw   # a stored doing item whose open steps are all dated for a later day reads as waiting (dated_wait.py)
from stackshot.web.ui.text_shared import next_steps, sentences, cli_behind
from stackshot.web import home as _home   # the home page's three lists on that model: Your move, On agent, Waiting (home.py); board.md and the brief count from them
from stackshot.web import whatschanged as _wc
from stackshot.web.ui.state_shared import num, due_of, needs_sessions, needs_kind, shown_ref, after_of, observers_of, after_open, is_parked, anchor, is_held, wake_of, wake_key, new_holds, ask_of, shown_full, rid_full, proj_top, outcome_word, outcome_of


def link_label(u):
    """Short label for a bare URL (never show a raw URL on the board)."""
    from urllib.parse import urlparse
    try: p = urlparse(u)
    except ValueError: return u      # "http://[x" (an invalid IPv6 host): anyone can write one in a comment; the raw text, never a 500 for the page
    h = p.netloc.lower().replace("www.", ""); path = p.path
    m = re.search(r"github\.com/([^/]+/[^/]+)/(issues|pull)/(\d+)", u)
    if m: return f"{m.group(1).split('/')[1]}#{m.group(3)}" if m.group(2) == "issues" else f"{m.group(1).split('/')[1]} PR #{m.group(3)}"
    m = re.search(r"github\.com/[^/]+/([^/]+)/releases(?:/latest)?/?$", u)
    if m: return f"{m.group(1)} releases"
    m = re.search(r"github\.com/[^/]+/([^/]+)/blob/[^/]+/(.+)", u)
    if m: return m.group(2).split("/")[-1]
    if "github.com" in h: return "GitHub"
    if "notion" in h: return "Notion"
    if "docs.google.com" in h: return {"/document": "Google Doc", "/spreadsheets": "Google Sheet", "/presentation": "Google Slides"}.get(next((k for k in ("/document", "/spreadsheets", "/presentation") if path.startswith(k)), ""), "Google Docs")
    if "drive.google.com" in h: return "Drive"
    if "claude.ai" not in h and mockup_hit(u) == u: return "mockup"   # a fleet tool's mockup page: a plain link, never embedded (its pages share the terminal's address)
    if h == "claude.ai" and path.startswith(("/code/session_", "/chat/")): return "session"   # the two addresses core/cloud.py gives a session
    if "slack.com" in h: return "Slack"
    return h
def m_link(text):
    text = str(text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s<>\)]+)\)", r"[\1](\2)", text)
    def _l(m):
        u = m.group(1); tail = ""
        while u and u[-1] in ".,;:!?": tail = u[-1] + tail; u = u[:-1]
        return f"[{link_label(u)}]({u}){tail}"
    return re.sub(r"(?<!\()(https?://[^\s<>\)]+)", _l, text)
def open_ask(r):
    """The ask line while it is an open question, as open_options for the options: an open item that still needs his
    decision (an item whose decision had left its needs still showed its ask on its page and in
    get, and read as waiting on him). "" otherwise; the stored line stays (a decision put back brings it back), and the item
    page's History names it on the line where the decision left the needs."""
    return ask_of(r) if r.get("status") != "completed" and needs_kind(r) == "call" else ""
WATCH = {"bad": ("broken", "needs a person"), "wait": ("waiting", "a notice is waiting for its ruling"), "ok": ("ok", "all heard"),
         "none": ("—", "nothing watched")}


class TextViews:
    """board.md and the brief, drawn from the model the Board that inherits this loaded."""

    def phase_counts(self):
        """The counts board.md's head and the brief draw: {open, your_move, agents, alive, waiting}, plus idle (Nobody on it) when it holds something, from home_pairs. Every open item is alive or waiting; an alive item is the owner's move or an agent's (agents includes the home page's Queued for release),
        so open = your_move + agents + idle + waiting, alive = your_move + agents + idle."""
        p = self.home_pairs()
        ym, ag, wt = (len(p[k]) for k in (_home.YOUR_MOVE, _home.AGENTS, _home.WAITING))
        idle = len(p[_home.IDLE])
        return {"open": ym + ag + idle + wt, "your_move": ym, "agents": ag, "alive": ym + ag + idle, "waiting": wt, **({"idle": idle} if idle else {})}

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

    def markdown(self) -> str:
        """The board as markdown (board.md in git)."""
        now, TITLE, PUB, FLEET, PKG_ORDER, SCOPES = self.now, self.title, self.pub, self.fleet, self.pkg_order, self.scopes
        done, by_proj = self.done, self.by_proj
        url, lab, proj_state, proj_title, proj_scope, proj_mirror = self.url, self.lab, self.proj_state, self.proj_title, self.proj_scope, self.proj_mirror
        lines = self.lines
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
        from stackshot.web.ui.render_state import machine_columns   # at the call: render_state imports this module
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
                    cell = lambda w, lrs=lrs: m_ids([r for r in lrs if lk.get(r["gid"]) == w and not is_parked(r)], held=[r for r in lrs if lk.get(r["gid"]) == w and is_parked(r)])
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
