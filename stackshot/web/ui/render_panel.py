"""ui/render_panel.py — the project page's parts, Projects, the audits, the page header and the summary panel's blocks. PanelMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import datetime
import hashlib
import html as H
import re
from stackshot.web.ui.render_js import (_ANSWER_JS, _APP_HEAD, _AUDIT_GROUPS, _BFCACHE_JS, _CARDS_JS, _COPY_JS, _FOLD_HEAD, _FOLD_JS, _HDR_JS, _HOME_JS, _LACT_JS,
    _PANEL_JS, _PORDER_JS, _RELOAD_JS, _SENDKEY_JS, _STAMP_JS, _THEME_HEAD, _THEME_JS, _TICK_JS, _TOTOP_JS)
from stackshot.web.ui.render_chrome import (_AUDIT_MODES, _AUDIT_PACES, _FAB_PAIR, _audit_js, _audit_word, _frame_open, _panel_btn,
    _panel_frame, _rendered_line, _site_title, _top_fold, _view, _viewer_is_admin, _viewer_is_machine_admin, panel_label)
from stackshot.web import all_boards_view as _abv, i18n as _i18n, plan_steps as _plan, runners as _runners
from stackshot.web.ui import attach as _attach, groups as _grp, open_items as _open, search as _search, kit as _ui, explain as _xp, under
from stackshot.core import board_fields as _bf
from stackshot.core import config as _cfg, datewords as _datewords
from stackshot.core import front_pick as _fp
from stackshot.fleet import fleet as _fleet
from stackshot.web.ui.render_state import _fact_time, machine_alerts, machine_columns, n_apart, one_read, proj_key, receiver_state, receiver_type, shown
from stackshot.github import ghsync as _gh
from stackshot.service import machines_panel as _mpanel
from stackshot.projects import pages as _pgs, projects as _prj
from stackshot.anchors import receiver_health as _rh
from stackshot.router import routing as _routing
from stackshot.web.i18n import t as _t
from stackshot.web.ui import canvas as _ui_canvas, item_words as _words
from stackshot.service import canvas as _canvas, translate as _translate
from stackshot.model.ids import _norm_id
from fastmcp.exceptions import ToolError
from stackshot.web.ui.render_text import _update_word, ago, cli_behind, esc, when_words
from stackshot.web.render import icon_href
from stackshot.web.ui.render_parts import LIST_ORDER, _num_ok, _run_stale_s
from stackshot.core import timing as _timing


class PanelMixin:
    """The project page, Projects and the summary panel: Board's methods, moved here unchanged (render.py)."""
    def project_items(self, k):
        """The project page's Items section → (open count without the verifying ones, completed count, HTML, verifying count): the open items of the row and its sub-pages (the items sessions_html counts:
        sub-pages rolled up as on the index) in the home page's four lists, Your move, On agent, Queued for release and Waiting (home_lists: the same classification, home.classify, and the same sorts), each row
        drawn by the home page's home_row (goal · next step or ask · mover · age, the Waiting fields; a Your move row opens with one top line, number · title · age, and names no mover;
        flags=True keeps the stale ⚠ and the "waits for recycle" badge the project page's lines carried). A list with no item is left out. Then the items completed in the last 14 days, their group folded by default, drawn by done_row, an item on a sub-page carrying the
        sub-page's name on its who line. Each list is a fold (data-fold "project.items.<list>", one choice per viewer for every project page, as the board's folds)."""
        on = (lambda r: self.row_of(proj_key(r)) == k) if k in self.group else (lambda r: proj_key(r) == k or proj_key(r).startswith(k + "/"))
        rows = [r for r in self.rows if r.get("status") != "completed" and on(r)]
        lists = self.home_lists(rows)      # the same four lists as the home page, so the same groups, order and labels
        done = [r for r in self.done if on(r)]
        def sub(r): pk = proj_key(r); return self.sub_title(pk, k) if pk and pk != k else ""
        body = "".join(f'<details class="fold sfold" data-fold="project.items.{which}" open><summary><h3 class="iscope">{esc(t)} <span class="count">{len(lists[which])}</span></h3></summary>'
                       + _ui.rows([self.home_row(r, mod, which, flags=True) for r, mod in lists[which]]) + '</details>'
                       for which, t in ((w, self.list_title(w)) for w in LIST_ORDER) if lists[which])
        if done:
            body += (f'<details class="fold sfold" data-fold="project.items.completed"><summary><h3 class="iscope">{_t("routing.completed_title")} <span class="count">{len(done)}</span></h3></summary>'
                     + _ui.rows([self.done_row(r, sub(r)) for r in done]) + '</details>')
        n_ver = n_apart(rows)[1]     # the verifying items count apart from open
        return len(rows) - n_ver, len(done), ("" if rows else f'<p class="empty">{_t("routing.no_open")}</p>') + body, n_ver

    def plan_state(self, ref):
        """One item's live state beside its plan step, as the home page and the item page say it: the state word (Your move, On agent, Queued for release, Waiting, Done, Dropped, Superseded, Closed) and, for an open item, its mover.
        Read from the item on every draw: no status is stored on the page. "" for an id that is no item of this board."""
        r = self._mids_all().get(_gh.norm(ref))
        if r is None: return ""
        kind = self.state_kind(r)
        who = "" if r.get("status") == "completed" or kind == _ui.YOUR_MOVE else self.mover_name(self.mover_ref(r)[0])      # the agent it sits under (who picks it up, while it waits)
        return f'<span class="pstate"><span class="sr">{esc(_t("plan.state_sr"))}</span>{_ui.tag(kind)}' + (f' <span class="dim">{esc(who)}</span>' if who else "") + '</span>'
    def _mids_all(self):
        self._mention_rx()      # builds the id map
        return self._mids
    def plan_html(self, keys):
        """The Plan section of a project's details page: the plan steps its page names (plan_steps.py), each beside the live state of the item it links (plan_state). → (step count, HTML); (0, "") for a page with no plan.
        The page is read from the pages checkout; a machine without it, or a page it cannot read, draws no section."""
        steps = []
        for k in keys:
            try: steps += _plan.steps(_pgs.ct_now(k))
            except Exception: pass      # a plan is an extra: the page is drawn without it
        if not steps: return 0, ""
        li = "".join(f'<li>{self.md_line(txt)}' + "".join(" " + self.plan_state(r) for r in refs_ if self.plan_state(r)) + '</li>' for txt, refs_ in steps)
        return len(steps), f'<ol class="plan">{li}</ol>'

    @one_read()
    @_timing.timed("draw", cpu=True)
    def routing_html(self, k, chips: str = "") -> str:
        """The project's details page behind a row's watch light: its items, its sessions, its anchors, then every notice
        delivered for it, newest first — time, source, gist, whom it was for, the ruling and reason. Titled by the
        project, with a small link back to the Projects page above the title. Each section is a fold like the board's (data-fold "project.<section>", remembered per viewer by _FOLD_JS,
        one choice for every project page): Notices folded by default, the rest open."""
        from stackshot.anchors import anchors as _anc
        keys = self.group.get(k) or ([k] if k in self.proj else [])
        if not keys and not _routing.read(k): raise KeyError(k)
        keys = keys or [k]
        esc = lambda x: H.escape(str(x), quote=True)
        pilot = bool(_anc.pilot_root(k)); name = self.proj_title(k); c = self.routing_counts(k)
        notes = sorted((n for p in keys for n in _routing.read(p)), key=lambda n: -float(n.get("ts", 0)))[:400]
        when = self.when
        def ruling(n):
            r = n.get("ruling")
            if r: return f'<span class="r-{esc(r)}">{esc(r)}</span>' + (f' → {esc(n["ruled_to"])}' if n.get("ruled_to") else "")
            return f'<span class="r-pending">{_t("routing.pending_ruling")}</span>' if n.get("pilot") else '<span class="dim">—</span>'
        rows = self.mentions("".join(     # who, gist, for, ruling and reason are free text: mentions linked
            f'<tr><td class="t">{when(n["ts"])}</td><td>' + (f'<a href="{esc(n["url"])}" target="_blank" rel="noopener">{esc(n.get("label") or n.get("kind"))}</a>' if n.get("url") else esc(n.get("label") or n.get("kind")))
            + f'</td><td>{esc(n.get("who", ""))}{": " if n.get("who") and n.get("text") else ""}{esc(n.get("text", ""))}</td><td class="f">{esc(n.get("target") or "")}</td><td class="r">{ruling(n)}</td><td class="why">{esc(n.get("reason", ""))}</td></tr>'
            for n in notes))
        groups = [g for p in keys for g in self.proj_anchor_groups(p)] if k in self.group else self.proj_anchor_groups(k)
        seen = set(); alist = ""
        for kind, xs, _hot in groups:
            for nm, u, w, sc, _h in xs:
                if (nm, sc) in seen: continue
                seen.add((nm, sc))
                # the type is the plain bold label, the link is the anchor's title: anchor-hub keeps the two apart
                alist += f'<li><b>{esc(kind)}</b> ' + (f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(nm)}</a>' if u else esc(nm)) + f' <em>· {w} · {esc(sc)}</em></li>'
        alist = self.mentions(alist)      # an anchor's scope is a list of item ids
        font_css = str(_cfg.get("instance", "font_css") or "")
        n_sess, sess_body = self.sessions_html(k)
        n_items, n_done, items_body, n_ver = self.project_items(k)
        def fold(sid, title, n, body, open_=True, more=""):   # one section as the board draws one: the heading with its count is the summary
            return (f'<section id="{sid}"><details class="fold" data-fold="project.{sid}"{" open" if open_ else ""}><summary><h2>{esc(title)} <span class="count">{n}</span>{more}</h2></summary>'
                    f'{body}</details></section>')
        n_plan, plan_body = self.plan_html(keys)      # the page's plan steps with their items' live state (none: no section)
        mirror = self.proj_mirror(k)       # the project's gbrain page on its GitHub mirror
        summary = " · ".join([_t("routing.in", n=c["in"])] + ([f"{c[r]} {r}" for r in _routing.RULINGS if c[r]] if pilot else [])) + (" · " + _t("routing.pending", n=c["pending"]) if c["pending"] else "")      # the ruling words are the router's own vocabulary
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">'
                f'<title>{esc(name)}</title><link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{esc(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}</style><noscript><style>form.hanswer{{display:none}}</style></noscript></head>{_frame_open()}' + self.page_header(chips=chips) +
                f'<p class="pjback"><a href="{_view("/projects")}">{_t("routing.back")}</a></p><h1>{esc(name)}</h1>' + (f'<p class="sub pjgroup">{esc(self.landed_scope(self.row_of(k) or k)[0])}</p>' if len(_prj.scopes()) > 1 and not self.label_scope(k) else "") + (f'<p class="sub"><a href="{esc(mirror)}" target="_blank" rel="noopener">{_t("routing.gbrain_page")}</a></p>' if mirror else "")
                + f'<p class="sub">{_t("routing.sub", summary=esc(summary))}' + ("" if pilot else f' · {_t("routing.no_rulings")}')      # a page the router never rules says so; why is behind the "?"
                + f' {_xp.explain("routing", _t("routing.help_pilot" if pilot else "routing.help_plain"), _t("routing.sec_notices"))}</p>'
                + self.sent_notes_html() + (fold("plan", _t("routing.sec_plan"), n_plan, plan_body) if n_plan else "") + fold("items", _t("routing.sec_items"), n_items, items_body, more=(f' <span class="count dim">{_t("routing.verifying", n=n_ver)}</span>' if n_ver else "") + (f' <span class="count dim">{_t("routing.completed", n=n_done)}</span>' if n_done else ""))
                + fold("sessions", _t("routing.sec_sessions"), n_sess, sess_body or f'<p class="empty">{_t("page.none")}</p>')
                + fold("anchors", _t("routing.sec_anchors"), len(seen), f'<ul class="alist">{alist}</ul>' if alist else f'<p class="empty">{_t("page.none")}</p>')
                + fold("notices", _t("routing.sec_notices"), len(notes), f'<div class="rwrap"><table class="rlog"><thead><tr><th>{_t("routing.th_when", tz=_cfg.tz_abbr())}</th><th>{_t("routing.th_source")}</th><th>{_t("routing.th_what")}</th><th>{_t("routing.th_for")}</th><th>{_t("routing.th_ruling")}</th><th>{_t("routing.th_reason")}</th></tr></thead><tbody>{rows}</tbody></table></div>' if rows else f'<p class="empty">{_t("routing.nothing")}</p>', open_=False)
                + (f'<script>(function(){{{_LACT_JS}}})();</script>' if 'data-at="' in items_body else '') + '</main>' + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _COPY_JS + _CARDS_JS + _attach.bundle() + f'<script>{_HOME_JS}</script>' + _ANSWER_JS + _SENDKEY_JS + _BFCACHE_JS + '</body></html>')

    def canvas_row(self, rec) -> str:
        """One canvas on the list page: number, title and last update, then the item it belongs to; the whole card opens the canvas (kit.py `.cvrow`)."""
        n = rec["number"]
        title = _translate.canvas_title(n, rec["title"]) if _i18n.current() == _translate.LANG else rec["title"]
        item = ""
        if rec["item"]:
            try:
                gid = _norm_id(rec["item"])
            except ToolError:      # a record whose item is not an id
                gid = ""
            if gid:
                r = self._mids_all().get(gid)
                item = shown(gid)
                if r is not None:
                    with _words.drawing(r):
                        item += " " + self.bare(_words.tr(r["subject"]))
        when = self.arrival_when(rec["current"]["modified"])
        return _ui.row(href=_ui_canvas.address(n), rid=_t("canvas.name", n=n), title=title, age_html=f'<span class="ir-age">{esc(when)}</span>' if when else "",
                       who_html=esc(item), li_class="cvrow", new_tab=False)

    @one_read()
    @_timing.timed("draw", cpu=True)
    def canvases_html(self, chips: str = "") -> str:
        """The list of the board's canvases (GET /canvas, behind the board's sign-in), the one updated last first (service/canvas.py `listing`)."""
        e = esc
        font_css = str(_cfg.get("instance", "font_css") or "")
        lis = [self.canvas_row(rec) for rec in _canvas.listing()]
        body = _ui.rows(lis) if lis else f'<p class="empty">{_t("canvas.list_empty")}</p>'
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{_t("canvas.list_title")} · {e(self.title)}</title>'
                f'<link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}</style></head>{_frame_open()}{self.page_header(chips=chips)}'
                f'<h1>{_t("canvas.list_title")}</h1><section id="canvases">{body}</section></main>'
                + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _BFCACHE_JS + '</body></html>')

    @one_read()
    @_timing.timed("draw", cpu=True)
    def projects_html(self, chips: str = "") -> str:
        """The Projects page (GET /projects, behind the board's sign-in): the list of projects and their running agents (projects_table). A project's items and watch are on its own page."""
        e = esc
        font_css = str(_cfg.get("instance", "font_css") or "")
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{_t("projects.title")} · {e(self.title)}</title>'
                f'<link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}</style></head>{_frame_open()}{self.page_header(chips=chips)}'
                f'{_xp.head("<h1>" + _t("projects.title") + "</h1>", _xp.explain("projects", _t("projects.note"), _t("projects.title")))}<section id="by-project">{self.projects_table()}</section></main>'
                + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _BFCACHE_JS + '</body></html>')

    @one_read()
    def open_counts(self) -> dict:
        """The Open items page's counts, and the feed's: {mine, active, release, waiting, total}, from home_lists, the lists the home page and its count cards draw (ui/open_items.py).
        Where the server offers boards by name (a members file) the answer also carries `board`, this server's board's name, which a shell needs for `/projects?board=<name>`."""
        from stackshot.web.routes import my_boards_links as _links      # at the call: the route module reads the sign-in, which reads this one
        own = _links.panel_board()
        return {**_open.counts(self.home_lists()), **({"board": own} if own else {})}

    @one_read()
    @_timing.timed("draw", cpu=True)
    def open_html(self, asked: str = "", chips: str = "") -> str:
        """The Open items page (GET /open, behind the board's sign-in, drawn on request): the home page's four lists as four tabs, each a link with its count (`?state=mine|active|release|waiting`, the board's address kept in the shell).
        `asked` is the address's `state`; none, or a word that is none of the four, draws the default tab (open_items.default: Your move when it holds anything, else In progress). The lists are home_lists and the rows are the
        home's own (home_row, grouped by scope as home draws them), so a tab's count is the count card of its list. The page makes no write."""
        e = esc
        lists = self.home_lists()
        c = _open.counts(lists)
        cur = _open.pick(c, asked)
        base = _view(_open.ROUTE)
        sep = "&" if "?" in base else "?"
        mark = ' aria-current="page"'
        tabs = "".join(f'<a class="otab{" call" if s.key == "mine" and c[s.key] else ""}{"" if c[s.key] else " zero"}" href="{e(base + sep + "state=" + s.key)}" data-state="{s.key}"'
                       f'{mark if s is cur else ""}><span>{e(_ui.title(s.kind))}</span><b>{c[s.key]}</b></a>' for s in _open.STATES)
        pairs = lists[cur.which]
        body = (self.scope_sections(f"open.{cur.key}", pairs, lambda p: self.home_row(p[0], p[1], cur.which, named=True), row=lambda p: p[0]) if pairs
                else f'<p class="empty">{e(_t(cur.empty))}</p>')
        font_css = str(_cfg.get("instance", "font_css") or "")
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{_t("open.title")} · {e(self.title)}</title>'
                f'<link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}{_open.CSS}</style><noscript><style>form.hanswer{{display:none}}</style></noscript></head>{_frame_open()}{self.page_header(chips=chips)}'
                f'<h1>{_t("open.title")}</h1><nav class="otabs" id="open-tabs" aria-label="{e(_t("open.title"))}">{tabs}</nav><section id="open-list" data-state="{cur.key}">{body}</section>'
                + f'<script>(function(){{{_TICK_JS}\n{_LACT_JS if "data-at=" in body else ""}}})();</script></main>' + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _COPY_JS + _CARDS_JS + _attach.bundle()
                + f'<script>{_HOME_JS}</script>' + _ANSWER_JS + _SENDKEY_JS + _BFCACHE_JS + '</body></html>')

    @one_read()
    def audits_html(self, runner=None) -> str:
        """The Audits page (GET /audits, behind the board's sign-in, drawn on request): the three paces the audits run at, the audit groups (each a fold of its audits with their pace and mode, the number
        of audits and the findings of the last 24 hours), the latest findings, and the recent runs, with an Audit now button at the top (the same button as the side panel card's: _AUDIT_JS drives both, and both post
        to /audit/now). The data is audit_overview.overview: the findings log, the run records and, for the ten-minute set's last run, `runner`, the runner's record (service/runner.py status; None draws no "last").
        A group that keeps no findings log shows `not logged`, never a zero; with the findings log off no group has a count. Nothing yet (no run, no finding) draws the same page with plain empty lines, and the audit off
        says so and has no button. The page makes no write and no model call."""
        from stackshot.audit import audit_overview as _ov
        e = esc
        z = _cfg.tz()
        ts = self.now.timestamp()
        rows = _ov.day_rows(ts)      # the findings log, read once for the whole request: the page's counts and rows and the side panel's card below all come from this list
        self._audit_rows = rows
        ov = _ov.overview(ts, runner, rows)
        def at(t):
            try: return datetime.datetime.fromtimestamp(t, z)
            except (OverflowError, OSError, ValueError, TypeError): return None      # an epoch no date can hold (a damaged record) is a dash, never an error page
        def words(t):
            d = at(t)
            return "–" if d is None else when_words(d, today=self.now.astimezone(z))
        def stamp(t):
            """A time as the page says it: the clock for today, the date and clock for another day (the way the card's clock() does)."""
            d = at(t)
            return "–" if d is None else (f"{d:%H:%M}" if d.date() == self.now.astimezone(z).date() else words(t))
        running = ov["running_since"] is not None
        if ov["enabled"]:
            sub = _t("audit.sub_next", n=ov["total"], groups=len(ov["groups"]), at=words(ov["next"])) if _num_ok(ov["next"]) else _t("audit.sub", n=ov["total"], groups=len(ov["groups"]))
            btn = (f'<div class="atbtn"><button type="button" class="b" id="audit-now-page"{" disabled" if running else ""}>{_t("panel.audit.now")}</button>'
                   '<span class="apmsg" id="audit-page-msg" role="status" aria-live="polite"></span></div>')
        else:
            sub, btn = _t("audit.off_note"), ""
        off_tip = "" if ov["enabled"] else " " + _xp.explain("audit-off", _t("audit.off_help"), _t("audit.title"))
        done = [r for r in ov["runs"] if r["finished"] is not None and not r["error"]]
        last = done[0] if done else None
        times = _t("audit.times_join").join(ov["times"]) or _t("audit.scheduled")
        def pace(title, said="", tip=""):      # one schedule card: its name, what its last run left or that there was none (the every-minute pass says neither), and what it looks at behind a "?"
            return f'<div class="apace"><div class="aph"><b>{e(title)}</b>{tip}</div>' + (f'<span>{e(said)}</span>' if said else "") + '</div>'
        paces_html = (pace(_t("audit.pace_min"), tip=_xp.explain("audit-pace-min", _t("audit.pace_min_help"), _t("audit.pace_min")))
                      + pace(_t("audit.pace_ten"), _t("audit.pace_ten_last", at=stamp(ov["ten_last"])) if ov["ten_last"] else _t("audit.no_run_yet"), _xp.explain("audit-pace-ten", _t("audit.pace_ten_help"), _t("audit.pace_ten")))
                      + pace(times, _t("audit.pace_runs_last", at=stamp(last["finished"]), items=last["items"] if last["items"] is not None else 0, found=last["found"]) if last else _t("audit.no_run_yet")))
        def group(g):
            if g["found"] is None:
                num = f'<span class="anum">{_t("audit.not_logged" if not g["log"] else "audit.log_off")}</span>'
            else:
                num = f'<span class="anum{" hit" if g["found"] else ""}">{_t("audit.found", n=g["found"])}</span>'
            word = lambda table, prefix, english: _audit_word(table, english, prefix)      # a pace or a mode in the request's language; an audit's own name stays as the module gives it
            items = "".join(f'<li>{e(a["name"])}<span{"" if a["mode"] == "on" else " class=" + chr(34) + "shadow" + chr(34)}>{e(word(_AUDIT_PACES, "audit.pace.", a["pace"]))}{"" if a["mode"] == "on" else " · " + e(word(_AUDIT_MODES, "audit.mode.", a["mode"]))}</span></li>' for a in g["audits"])
            desc = _t("audit.desc." + g["key"]) if "audit.desc." + g.get("key", "") in _i18n.EN else g["desc"]
            name = _audit_word(_AUDIT_GROUPS, g["name"], "panel.audit.group.")
            about = _xp.explain("audit-group-" + str(g["key"]), desc, name)      # what the group looks at: beside the fold, never inside its <summary>
            return (f'<div class="agw"><details class="audg"><summary><span class="agn"><b>{e(name)}</b></span><span class="anum">{_t("audit.n_audits", n=len(g["audits"]))}</span>{num}</summary>'
                    f'<ul class="aaud">{items}</ul></details>{about}</div>')
        groups_html = "".join(group(g) for g in ov["groups"])
        from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
        def finding(r):
            n = _ov.item_path(r["id"])
            ref = f'<a href="{e(_mbl.item_at(n) if _mbl.enabled() else under(_gh.item_page(n)))}">{e(r["id"])}</a>' if n else e(r["id"])
            return (f'<div class="af">{ref} {e(r["detail"])}<div class="am">{e(stamp(r["at"]))} · {e(_t("audit.source." + r["source"]) if r["source"] in _ov.SOURCES else (r["source"] or _t("audit.source_default")))} · {e(r["agent"])}</div></div>')
        if not ov["log"]:
            feed, fsub = f'<p class="aempty">{_t("audit.feed_off")}</p>', _t("audit.log_off")
        elif ov["recent"]:
            feed, fsub = '<div class="afeed">' + "".join(finding(r) for r in ov["recent"]) + "</div>", _t("audit.found_24h", n=ov["found"])
        else:
            feed, fsub = f'<p class="aempty">{_t("audit.feed_none")}</p>', _t("audit.none_24h")
        def run_row(r):
            unfinished = False
            if r["finished"] is None:
                unfinished = not (running and r["started"] == ov["running_since"])
                took = _t("audit.run_unfinished" if unfinished else "audit.run_running")
            else:
                took = _t("audit.run_secs", n=max(0, round(r["finished"] - (r["started"] or r["finished"]))))
            warn = ' class="warn"' if unfinished or r["error"] else ""
            start = words(r["started"]) if r["started"] is not None else "–"
            dash = lambda v: "–" if v is None else str(v)
            return f'<tr><td>{e(start)}</td><td{warn}>{e(took)}</td><td>{e(dash(r["items"]))}</td><td>{r["found"]}</td><td>{e(dash(r["calls"]))}</td></tr>'
        if ov["runs"]:
            runs = (f'<div class="atw"><table><tr><th>{_t("audit.th_started")}</th><th>{_t("audit.th_took")}</th><th>{_t("audit.th_items")}</th><th>{_t("audit.th_findings")}</th><th>{_t("audit.th_calls")}</th></tr>' + "".join(run_row(r) for r in ov["runs"]) + "</table></div>")
        else:
            runs = f'<p class="aempty">{_t("audit.no_runs")}</p>'
        from stackshot.audit.red_minutes import view as _red_numbers
        try: rm = _red_numbers(ts)["boards"]
        except Exception: rm = {}      # an extra: the page is drawn without it (the no-red-minutes line)
        fmt_min = lambda m: _t("audit.red_min", n=f"{m:.0f}" if m == int(m) else f"{m:.1f}")
        rm_days = sorted({d for v in rm.values() for d in v["days"]}, reverse=True)      # the same days for every board, today first
        red_html = ((f'<div class="atw"><table><tr class="rmhead"><th>{_t("audit.red_board")}</th><th>{_t("audit.red_now")}</th>' + "".join(f"<th>{e(d[5:])}</th>" for d in rm_days) + "</tr>"
                     + "".join(f'<tr class="rmrow"><td>{e(n)}</td><td class="rmnow">{v["red_now"]}</td>' + "".join(f"<td>{e(fmt_min(m))}</td>" for m in v["days"].values()) + "</tr>" for n, v in rm.items())
                     + "</table></div>") if any(v["sampled_at"] for v in rm.values()) else f'<p class="aempty">{_t("audit.red_none")}</p>')
        red_head = _xp.head(f'<h2>{_t("audit.red")}</h2>', _xp.explain("audit-red", _t("audit.red_help"), _t("audit.red")))
        about = _t("audit.groups_help") + (" " + _t("audit.note_logged") if ov["log"] else "")
        note = "" if ov["log"] else f'<p class="anote">{e(_t("audit.note_off"))} {_xp.explain("audit-log-off", _t("audit.note_off_help"), _t("audit.findings"))}</p>'      # a setting that is off is said on the page
        groups_head = _xp.head(f'<h2>{_t("audit.groups")}</h2>', _xp.explain("audit-groups", about, _t("audit.groups")))
        starts = _t("audit.runs_help", times=times, button=_t("panel.audit.now")) if ov["enabled"] else _t("audit.runs_help_off", times=times)      # an audit that is off draws no button, so none is named
        runs_head = _xp.head(f'<h2>{_t("audit.runs")}</h2>', _xp.explain("audit-runs", starts, _t("audit.runs")))
        font_css = str(_cfg.get("instance", "font_css") or "")
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{_t("audit.title")} · {self.account_site()}</title>'
                f'<link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}</style></head>'
                + _frame_open('id="top" class="audits-page"') + f'{self.account_header()}'
                f'<div class="atop"><h1>{_t("audit.title")}</h1>{btn}</div><p class="asub">{e(sub)}{off_tip}</p><div class="apaces">{paces_html}</div>'
                f'{groups_head}<div class="agroups">{groups_html}</div>'
                f'<h2>{_t("audit.findings")} <small>{e(fsub)}</small></h2>{feed}'
                f'{runs_head}{runs}{red_head}{red_html}{note}</main>'
                + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _BFCACHE_JS + '</body></html>')

    @one_read()
    def page_header(self, q: str = "", counts: str | None = None, h1: bool = False, conn: str = "", rstamp: str | None = None, search_page: bool = False, chips: str = "", board_tag: str = "", board_named: bool = False, chips_css: bool = True, account: bool = False) -> str:
        """The header every page of the board starts with, the home page's own: the theme and summary-panel buttons, the site title (a link to "/") with the rendered line beside it (_rendered_line), the five count cards (home_counts) and the search box (taken out again for a person who has the app's search, app.py `_search_box`).
        Home passes its parts in (`counts`: the live block it swaps in place; `h1`: the title is its h1; `conn`: the connection notice; `rstamp`: the rendered line's stamp, "" for the shell fingerprint); every
        other page calls it bare and gets the cards drawn by the same code from the same Board (home_counts with off_home: the four list cards link to home with that list open, Closed to /closed),
        the title a <p> because those pages have their own h1. The panel button is drawn for an open panel, as every page is (apply_panel_open changes it for a person whose panel is stored closed); `q` is the search box's text (the Search page); `chips` (the all-boards page at `/`) is the row of board links drawn under the search box; `search_page=True` (the Search page) makes the box search in place, where every other page's box opens its results in a new tab (_search.box). Cost: one
        classification of the open rows, which the Board holds (home_lists) and the page's own lists may share, and the Closed numbers the Board already computed; no store read, no GitHub call of its own."""
        counts = self.home_counts(off_home=True) if counts is None else counts
        rl = (_rendered_line(self.stamp(self.now), _t("home.drawn_tip", when=self.when(self.now))) if rstamp is None
              else _rendered_line(rstamp))         # a page drawn per request says when it was drawn; home's line is about the published board
        css = f"<style>{_abv.HEADER_CSS}</style>" if chips and chips_css else ""      # the look of the shell's header (chips, account title, log-out dialog): a page that draws the chips carries the rules for them (the all-boards page has them in its head: chips_css=False)
        from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
        noname = bool(chips or account) and _mbl.enabled()      # a page with chips or of an account draws no title: the row keeps the rendered line alone
        return (f'{css}<header class="top">\n{_panel_btn()}\n<div class="hbar{" noname" if noname else ""}">{"" if noname else _site_title(self.title, icon_href("favicon.svg"), h1=h1, board=board_tag, named=board_named)}{rl}</div>\n{conn}{counts}\n{'' if self.no_board else _search.box(q, in_place=search_page)}\n{chips}</header>')

    def account_header(self) -> str:
        """The header of an account page (Runners, Audits): where the `/` shell is offered, the account title (`stackshot: <name>`, as the all-boards page has it) with no board's count cards and no chips, since the page belongs to no board; with no shell, the board's own header."""
        from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
        on = _mbl.enabled()
        self.no_board = on      # the page belongs to no board: no search box over one board, no Projects panel of one board's
        return self.page_header(counts="" if on else None, account=on)

    def account_site(self) -> str:
        """What an account page's tab title names, already escaped: where the `/` shell is offered the account's title as the all-boards page's tab has it, `stackshot: <name>` (the name slot is filled per request, `with_account`), else the board's title."""
        from stackshot.web.routes import my_boards_links as _mbl
        return f"stackshot: {_mbl.acct_slot()}" if _mbl.enabled() else esc(self.title)

    def panel_tail(self, blocks: dict | None = None) -> str:
        """What follows a page's </main> on every page but home: the summary panel as the home page has it (the same frame, the same
        five blocks from panel_blocks), the end of the layout grid (opened before the <main> by _frame_open, with <body class="panel-pin">: every page is drawn with the panel open, and apply_panel_open closes it for a person who has), the panel's scripts and the header's height script (_HDR_JS). The script of
        the Audit card is the home page's; the card's refresh on the page's poll stays the home page's (these pages do not poll). `blocks` draws the panel from blocks the caller gives, in place of this board's (a page for a
        person who is no member of this board gives empty ones, so nothing of it is read). GitHub calls: see panel_blocks (none of its own; at most one throttled background runners refresh per 120 s, shared by all pages)."""
        return _panel_frame(self.panel_blocks() if blocks is None else blocks) + f'</div><script>{_PANEL_JS}</script><script>{_PORDER_JS}</script><script>{_audit_js()}</script><script>{_HDR_JS}</script><script>{_FOLD_JS}</script>' + _STAMP_JS

    def panel_blocks(self) -> dict:
        """The side panel's five blocks (Machines, Runners, Anchor hub, Audit, Projects) as HTML, keyed as the home page swaps them: the one builder the home page and every other page
        draw the panel from, so they cannot drift. Everything it reads is local and already held: the fleet's versions and facts, the last
        runners snapshot (runners.peek), the receivers' status, the audit status and the ledger file (ghbudget.peek). A page view makes no GitHub call of its own: runners.peek returns at once
        and may start at most one throttled background refresh per panel_refresh_s (120 s), one for all pages together, however many are viewed."""
        now, PUB, FLEET, PKG_ORDER, OWNER = self.now, self.pub, self.fleet, self.pkg_order, self.owner
        stamp, sess_of = self.stamp, self.sess_of
        _vers = self.versions
        _PKG = {v.get("name"): v for v in _vers}
        _COLS = machine_columns(PUB, FLEET, _vers, PKG_ORDER, self.mfacts.get(PUB) or {})   # the publisher, then the fleet; no cloud column — never a store letter
        def when_tip(v):
            t = _fact_time(v)
            return f"{ago((now - t).total_seconds())} ({_datewords.numeric_day(t, now)} {t:%H:%M} {_cfg.tz_abbr(t)})" if t else _t("panel.unknown_time")
        def failures(L, who=""):
            """Machine L's failed setup run and failed update attempts, each as (kind, detail, tip): kind is "setup" or "update", detail the step, or the package and the version it tried,
            tip the raw reason for the hover text (prefixed with `who` for a machine that has no card). An empty list when all went well."""
            s, ups = machine_alerts(self.mfacts.get(L) or {}, self.server_commit)
            out = []
            if s:
                tip = _t("panel.mach.setup_tip", step=s.get('step') or '?', when=when_tip(s.get('at')), reason=s.get('reason') or _t("panel.no_reason"))
                out.append(("setup", _t("panel.mach.step", step=s.get('step') or '?'), who + tip))
            for u in ups:
                ver = " → ".join(str(x) for x in (u.get("from"), u.get("to")) if x)
                tip = _t("panel.mach.update_tip", what=u.get('what'), ver=' ' + ver if ver else '', when=when_tip(u.get('at')), reason=u.get('reason') or _t("panel.no_reason"))
                out.append(("update", " ".join(str(x) for x in (u.get("what"), u.get("to")) if x), who + tip))
            return out
        def fail_lines(L):
            """The failure lines at the foot of machine L's card, under its version rows (the receiver-card rule: a short state word inline, the step or the package
            named, the raw reason in the tooltip). Empty when all went well."""
            return "".join(f'<div class="mf" title="{esc(tip)}"><span class="lbl bad">{esc(_t("panel.mach.failed", kind=_t("panel.mach.kind." + kind)))}</span> <span class="val">{esc(detail)}</span></div>' for kind, detail, tip in failures(L))
        def orphan_alert_cards(L):
            """The separate card for a failure of a machine that has no card (a machine view the fleet has no name for), so the failure never vanishes: its tip names the machine by its letter."""
            return [f'<div class="pc alert bad" title="{esc(tip)}"><b class="lbl">{esc(_t("panel.mach.kind." + kind))}</b><span class="lbl st bad">{esc(_t("panel.mach.failed_short"))}</span><span class="val wide">{esc(detail)}</span></div>'
                    for kind, detail, tip in failures(L, _t("panel.mach.orphan_prefix", name=L))]
        def mrow(name, inst, latest, state):
            """One package row inside a machine's card: the package (a link to its owner's view while the owner has a live pane), its
            version, and the state word: `latest ✓` (the same green + check as a healthy receiver), `→ <latest version>` (no word "update", the text colour (bold) says it; one line),
            `offline`, or `latest unknown`. The row's state class colours the word (_MACH_CSS)."""
            own = OWNER.get(name); u = self.sess_href((sess_of(own) or {}).get("name")) if own else ""
            if state == "update": st = f'<span class="st">{_update_word(latest)}</span>'
            elif state == "offline": st = f'<span class="st">{esc(_t("panel.mach.offline"))}</span>'
            elif state == "latest": st = f'<span class="st ok">{esc(_t("panel.mach.latest"))}</span>'
            else: st = f'<span class="st">{esc(_t("panel.mach.unknown"))}</span>'
            lab = (f'<a class="lbl" href="{esc(u)}" target="_blank" rel="noopener">{esc(name)}</a>' if u else f'<span class="lbl">{esc(name)}</span>')
            return f'<div class="mr {state}">{lab}<span class="val">{esc(inst)}</span>{st}</div>'
        def fleet_rows(L, off=None):
            """The package rows of fleet machine L, in the config's order, as (package, html): only the packages that run there (a host-only package
            shows under the publisher; c = cloud sessions carries no versions). `off` is the caller's online reading of the machine (False: offline); None leaves it to the versions file's machine state."""
            out = []
            for name in PKG_ORDER:
                v = _PKG.get(name) or {}
                if not v: continue
                if isinstance(v.get("machines"), dict):
                    inst = (v.get("machines") or {}).get(L); st = str((v.get("machine_state") or {}).get(L, ""))
                    if not inst: continue
                    latest = v.get("latest"); gone = st.startswith("offline") if off is None else off is False
                    state = "offline" if gone else ("update" if cli_behind(inst, latest) else "latest")   # a box whose puller is not checking in is offline
                else:
                    if L != PUB: continue
                    inst, latest, state = v.get("installed", ""), v.get("latest"), v.get("state", "")
                out.append((name, mrow(name, inst, latest, state)))
            return out
        def list_rows(vers, up):
            """The package rows of a machine the machine list read, as (package, html): the packages in `vers` (package -> version text), in the config's order,
            against the same latest as the fleet's. `up` False shows them as offline, or one `offline` row (package "") when there is no version to show."""
            pk = vers if isinstance(vers, dict) else {}
            out = []
            for name in PKG_ORDER:
                inst = str(pk.get(name) or "")
                if not inst: continue
                latest = (_PKG.get(name) or {}).get("latest"); latest = latest if latest and latest != "?" else ""
                state = "offline" if up is False else ("update" if cli_behind(inst, latest) else ("latest" if latest else "unknown"))
                out.append((name, mrow(name, inst, latest, state)))
            if not out and up is False:
                out.append(("", f'<div class="mr offline"><span class="st">{esc(_t("panel.mach.offline"))}</span></div>'))
            return out
        def mcard(name, rows, fails=""):
            """A machine as one card (the machine name sits inside the card, like the anchor hub style): its
            name is the bold first label and a row per package follows. The only hover text on it is a failure line's reason
            (fail_lines, under the rows); a card with a failure line has the alert border."""
            return f'<div class="pc mach{" bad" if fails else ""}"><b class="lbl mh">{esc(name)}</b>{"".join(rows)}{fails}</div>'
        def fleet_card(L, rep=None):
            """Fleet machine L's card. The board's own readings win, field by field (_mpanel.fallback): online from the machine's puller check-in (the publisher is always online; a machine with no puller on record has no reading),
            its versions from the fleet's files; the machine list's reading (`rep`, the entry's `reported`) is used only for what the machine has none of. With neither, the versions file's machine state says if it is offline."""
            name = FLEET.get(L, _t("panel.mach.cloud") if L == "c" else L)
            on = (self.mfacts.get(L) or {}).get("online")
            puller = True if L == PUB else (bool(on.get("ok")) if isinstance(on, dict) and on else None)
            mine = fleet_rows(L)
            fb = _mpanel.fallback({"online": puller, "versions": {n: n for n, _ in mine} or None}, rep)
            up = fb["online"]["value"]
            if fb["versions"]["source"] == "list": rows = [r for _, r in list_rows(fb["versions"]["value"], up)]
            else: rows = [r for _, r in (mine if up is None else fleet_rows(L, up))]
            return mcard(name, rows, fail_lines(L))
        def list_card(name, rep):
            """The card of a listed machine with no fleet machine behind it: what the machine list read of it (`rep`), else its name and one `offline` line."""
            fb = _mpanel.fallback(None, rep); up = fb["online"]["value"]
            rows = [r for _, r in list_rows(fb["versions"]["value"], up)]
            if not rows and up is not True: rows = [r for _, r in list_rows({}, False)]
            return mcard(name, rows)
        _AST = self.hub_status
        _RCV = _AST.get("receivers") or {}
        def delivery(k): return receiver_type(_AST, k)
        def receivers_html():
            """Anchor hub: its own section, a card per receiver in the Machines card style."""
            if not _RCV: return ""
            def card(k, v):
                ok = bool(v.get("ok")); ck = str(v.get("checked", ""))
                t_ck = 0.0
                try:   # relative on the card, the full time on hover; the page script keeps it current between renders
                    t = datetime.datetime.strptime(ck, "%Y-%m-%d %H:%M:%S").replace(tzinfo=now.tzinfo)
                    when = stamp(t, "val"); t_ck = t.timestamp()
                except Exception: when = f'<span class="val">{esc(ck[11:16])}</span>'
                word, cls = receiver_state(v); raw = str(v.get("error") or (_t("js.rcv.healthy") if ok else _t("js.rcv.down")))[:500]
                late = _rh.stale_age(k, ok, t_ck, now.timestamp(), (_AST.get("hold") or {}).get(k, 0))      # a healthy receiver that has not reported for over twice its beat: stale, with the age
                if late: word, cls, raw = _t("js.rcv.stale", age=_rh.age_words(late)), "warn", _rh.stale_note(k, late)
                return (f'<div class="pc rcv {cls}" data-rcv="{esc(k)}" title="{esc(_t("js.rcv.title", raw=raw, checked=v.get("checked", ""), tz=_cfg.tz_abbr()))}">'
                        f'<b class="lbl">{esc(k)}</b><span class="lbl">{esc(_t("panel.rcv.last_checked"))}</span>'   # status on row 2, like a machine card's "latest"
                        f'<span class="lbl st {cls}" title="{esc(raw)}">{word}</span>{when}<span class="lbl">{esc(_t("panel.rcv.type"))}</span><span class="val rtype">{esc(delivery(k))}</span></div>')
            return _top_fold("anchorhub", f'<h2 class="hdr">{esc(panel_label("anchorhub"))}</h2>', '<div class="matrix rcvs">'
                             + "".join(card(k, v) for k, v in _RCV.items()) + '</div>', is_open=True)
        def runners_html():
            """Runners (a sidebar section like Machines): a one-line card per
            machine, linking to /runners: the machine's name (bold, takes the width), the count `busy/online` summed over its repos (runners.card_total: muted at 0 busy, bold
            while some are busy, bold amber when all are) and a muted ↗ that turns accent with the card's border on hover. No link above the cards, no per-repo line (the
            Runners page keeps the split). The heading is plain text. Drawn from runners.peek(), the last snapshot: this render never waits on GitHub or ssh, and a
            missing snapshot reads "not read yet". With no repo listed in [runners] repos the section reads "not used on this board", and once a clean read has found no runner at all "no self-hosted runners" (no cards, no link).
            The hour's GitHub calls are a card in the Audit section (gh_calls_card), no longer a line here."""
            head = f'<h2 class="hdr">{esc(panel_label("runners"))}</h2>'
            if not _runners.enabled():                 # no repo in [runners] repos (or no [runners] table): one plain line, no cards, nothing read (the section stays, so the panel keeps its five sections and their order)
                return _top_fold("runners", head, f'<p class="mnote">{esc(_t("panel.runners.unused"))}</p>', is_open=True)
            snap = _runners.peek()
            if snap is None: return _top_fold("runners", head, f'<p class="mnote">{esc(_t("panel.runners.unread"))}</p>', is_open=True)
            if _runners.unused(snap):                  # a clean read found no runner at all: the same plain line, in its own words
                return _top_fold("runners", head, f'<p class="mnote">{esc(_t("panel.runners.none"))}</p>', is_open=True)
            note = ""
            if now.timestamp() - float(snap.get("ts") or 0) > _run_stale_s():
                note = f'<p class="mnote">{esc(_t("panel.runners.last_read", hm=datetime.datetime.fromtimestamp(float(snap["ts"]), _cfg.tz()).strftime("%H:%M"), tz=_cfg.tz_abbr()))}</p>'
            cards = []
            for c in _runners.counts(snap):
                t = _runners.card_total(c)
                cards.append(f'<a class="pc rc" href="{_view("/runners")}" target="_blank" rel="noopener"><b class="rn">{esc(c["box"])}</b>'
                             f'<span class="rv {t["cls"]}">{esc(t["text"])}</span><span class="go" aria-hidden="true">↗</span></a>')
            route = "".join(f'<p class="mnote">{esc(_t("panel.runners.route", repo=repo, where=_t("runners.route.local" if r["local"] else "runners.route.hosted")))}</p>'
                            for repo, r in (snap.get("route") or {}).items() if r.get("ok"))      # where each repo's heavy jobs run now (runners.py route_view; the /runners page has the rest)
            return _top_fold("runners", head, f'{note}<div class="rlist">{"".join(cards)}</div>{route}', is_open=True)
        def audit_html():
            return _top_fold("audit-panel", f'<h2 class="hdr">{esc(panel_label("audit-panel"))}</h2>', self.audit_line() + self.gh_calls_card(), is_open=True)
        def projects_panel_html():
            """Projects (a sidebar section like Runners): one card per scope, the scopes the Projects page groups its projects under (the board's scopes, in their order, so a new
            scope appears here by itself), in the Runners cards' look: the scope's name and its count of projects, archived ones included (the card's hover text says how many of them are
            archived), and a link to the scope's group on that page (/projects#grp-<name>, the id projects_table writes). A scope with no project shows 0; the same list of projects
            the page's table draws (project_keys), so the two cannot differ."""
            head = f'<h2 class="hdr">{esc(panel_label("projects-panel"))}</h2>'
            if not self.scopes: return _top_fold("projects-panel", head, f'<p class="mnote">{esc(_t("panel.projects.none"))}</p>', is_open=True)
            keys = self.project_keys()
            cards = []
            for sc in self.scopes:
                ks = [k for k in keys if self.proj_scope(k) == sc]
                n, nfin = len(ks), sum(1 for k in ks if self.finished(k))
                tip = f' title="{esc(_t("panel.projects.tip", active=n - nfin, archived=nfin))}"' if nfin else ""
                cards.append(f'<a class="pc rc" href="{_view("/projects")}#{self.scope_anchor(sc)}"{tip}><b class="rn">{esc(sc)}</b>'
                             f'<span class="rv">{esc(_t("panel.projects.one" if n == 1 else "panel.projects.many", n=n))}</span><span class="go" aria-hidden="true">→</span></a>')
            return _top_fold("projects-panel", head, f'<div class="rlist">{"".join(cards)}</div>', is_open=True)
        # one card per machine, its name inside as the card's first label, the cards stacked one to a row in the side
        # panel and side by side as wide as they fit elsewhere, wrapping onto a second band on a narrow screen. A machine's failed
        # setup step or update is a line inside its card, under its version rows (the card's border marks it); only a failure of a machine that has
        # no card gets a separate alert card, in a column of its own at the end. The cards are the fleet's machines (the publisher, then the others by letter), or, while a machine list is drawn, the list's.
        if not _viewer_is_admin():      # the admin's sections (Machines, Runners, Anchor hub, Audit) are empty for everyone else, and nothing behind them is read (the routes that feed them refuse too: web/auth/admin.py)
            return {"machines": "", "runners": "", "anchorhub": "", "audit-panel": "", "projects-panel": "" if self.no_board else projects_panel_html()}
        if not _viewer_is_machine_admin():      # an admin of this board who does not run the instance: the Anchor hub and Audit, no Machines and no Runners (members.is_machine_admin_viewer)
            return {"machines": "", "runners": "", "anchorhub": receivers_html(), "audit-panel": audit_html(), "projects-panel": "" if self.no_board else projects_panel_html()}
        _fleet_cards = [FLEET.get(L, _t("panel.mach.cloud") if L == "c" else L) for L in _COLS]
        _orphans = [c for L in sorted(self.mfacts) if L not in _COLS for c in orphan_alert_cards(L)]       # a failed machine the panel draws no card for
        _lv = _mpanel.view(now.timestamp())      # None: no fleet manager is paired, the panel is what it was
        _head, _foot = self.fleet_list_notes(_lv)
        if _lv and _lv["list"]:
            # The machine list chooses the cards and their order (retired last in it; a retired machine has none); each listed machine has exactly one card: its fleet machine's (the board's own readings first, the list's only
            # where the machine has none: fleet_card), else the list's own reading of it, else its name and one `offline` line. A failure of a machine that got no card keeps its own alert card. A name is drawn once
            # (case-insensitive, the first entry wins; a name blank after strip is nameless).
            # The join is two passes: every entry claims by its NAME first (the fleet's name); only an entry whose name found nothing may then try its hostname; by then every listed name has its machine, so
            # a hostname only ever takes a machine no listed entry names. An entry that reaches a fleet machine another entry already has gets the one `offline` line, never that machine's readings twice.
            _fname = dict(zip(_COLS, _fleet_cards))
            _ren = _fleet.renamed()          # the list may still write a machine under a former name
            _now = lambda n: _fleet.current_name(n, _ren).casefold()
            _by_name = {_now(n): L for L, n in _fname.items()}
            _used_L, _seen, _ents = set(), set(), []
            for m in _lv["machines"]:
                name = m["name"].strip()
                if m["retired"] or not name or name.casefold() in _seen: continue
                _seen.add(name.casefold()); _ents.append([name, m["hostname"].strip().casefold(), None, m.get("reported")])
            def _claim(e, key):
                L = _by_name.get(key)
                if L is None: return
                e[2] = mcard(e[0], [r for _, r in list_rows({}, False)]) if L in _used_L else fleet_card(L, e[3])
                _used_L.add(L)
            for e in _ents: _claim(e, _now(e[0]))
            for e in _ents:
                if e[2] is None and e[1]: _claim(e, _now(e[1]))
            _cols = [e[2] or list_card(e[0], e[3]) for e in _ents]
            _orphans = [c for L in sorted(self.mfacts) if L not in _used_L for c in orphan_alert_cards(L)]
            matrix_html = '<div class="matrix">' + "".join(f'<div class="mcol">{c}</div>' for c in _cols) + (f'<div class="mcol">{"".join(_orphans)}</div>' if _orphans else "") + '</div>'
        else:
            matrix_html = ('<div class="matrix">' + "".join(f'<div class="mcol">{fleet_card(L)}</div>' for L in _COLS)
                           +(f'<div class="mcol">{"".join(_orphans)}</div>' if _orphans else "") + '</div>') if _COLS or _orphans else ""
        _mach = f'{self.recycle_html()}{_head}{matrix_html}{_foot}'
        return {"machines": _top_fold("machines", f'<h2 class="hdr">{esc(panel_label("machines"))}</h2>', f'\n{_mach}', is_open=True) if _mach else "",   # nothing to list: no section
                "runners": runners_html(), "anchorhub": receivers_html(),
                "audit-panel": audit_html(),
                "projects-panel": "" if self.no_board else projects_panel_html()}

    def project_agents(self, k):
        """The agents the Projects page lists for project `k` -> (declared, [(name, what it is for, is_background)]).
        Order: the -main agent, the other front agents (the page's order), then the running background agents. Only agents sala
        lists a running session of are listed (agent_live, as the project page decides it); `declared` is whether the page names
        any agent (or a keeper session) at all, so a project with none can say so. A page without an `agents:` map has its
        keeper session as its one front agent."""
        pair = {n.casefold() for n in _bf.pair() if n}      # the board's own two are drawn once, by board_agents, on no project's row
        own = lambda n: str(n).split("/", 1)[-1].casefold() not in pair
        front, back = self.agent_roles(k)
        if front or back:
            front = {n: w for n, w in front.items() if own(n)}; back = {n: w for n, w in back.items() if own(n)}
            names = _fp.front_sorted(front)          # stable: -main first, the rest in the page's order
            return bool(front or back), [(n, front[n], False) for n in names if self.agent_live(n)] + [(n, back[n], True) for n in back if self.agent_live(n)]
        st, _others = self.keeper_split(k, [])
        if not st or not own(st[0]): return False, []
        name = st[0].split("/", 1)[-1]
        return True, ([(name, "", False)] if self.agent_live(name) else [])
    def board_agents(self) -> "list[tuple[str, str, bool]]":
        """The board's own front and back agents (core/board_fields.py) that are running, as project_agents lists an agent; the front's line is its `front_agent` mandate, when stored."""
        front, back = _bf.pair()
        line = str((_bf.fields().get(_bf.FRONT_AGENT) or {}).get("mandate_line") or "") if front else ""
        return [(n, what, behind) for n, what, behind in ((front, line, False), (back, "", True)) if n and self.agent_live(n)]
    def project_keys(self) -> list:
        """The registered projects, by title: a top-level page of type project, with or without open items (notes and sub-pages roll up). The one list the Projects page's table
        and the side panel's Projects section both count from."""
        is_project = lambda k: str((self.proj.get(k) or {}).get("type") or "").strip().lower() == "project"
        return sorted({x for x in self.group if x and is_project(x)}, key=lambda k: self.proj_title(k).lower())
    @staticmethod
    def _scope_slug(sc) -> str:      # the prefix "grp-", not "scope-"
        return "grp-" + (re.sub(r"[^a-z0-9]+", "-", str(sc).lower()).strip("-") or "x")
    def scope_anchors(self) -> dict:
        """{scope: id} for the board's scopes, in their order: the id of a scope's group on the Projects page and the fragment the side panel's card for it links to. The id is "grp-"
        and the scope's name lower-cased, anything but a letter or digit turned to a dash; two scopes whose names come to the same slug ("Lab Notes" and "lab-notes") would share one id, so
        the first keeps it and a later one gets "-2" (then "-3"…), never an id another scope already has. The scopes' order is the board's own, so the ids are the same on every draw."""
        out, used = {}, set()
        for sc in self.scopes:
            if sc in out: continue
            base = self._scope_slug(sc); a, n = base, 1
            while a in used:
                n += 1; a = f"{base}-{n}"
            used.add(a); out[sc] = a
        return out
    def scope_anchor(self, sc) -> str:
        """The id for scope `sc` (see scope_anchors); a name the board does not list gets its plain slug."""
        return self.scope_anchors().get(sc) or self._scope_slug(sc)
    def projects_table(self) -> str:
        """The Projects page's table: one row per project under its scope, two columns, Project and Agents. A project's agents are a plain
        list (project_agents): its -main agent, the other front agents, then its running background agents, muted and tagged
        "background", what each is for behind its own "?"; a project with no agent of its own says so. The items and the watch are on the project's own page.
        The archived projects (a page status in retired_statuses; a project is archived when its last agent is retired, project_archive.py) sit in a foldable
        Archived group after the active ones, drawn as home's subsections are (groups.fold_block: the heading, its count of projects, a native fold) and
        closed on load; inside it they are listed by scope as above. The table fits its box at every width (fixed layout, names wrap on a phone)."""
        SCOPES = self.scopes
        _cols = ('<colgroup><col class="c-proj"><col class="c-sess"></colgroup><thead><tr><th>' + _t("projects.th_project") + '</th><th>' + _t("projects.th_agents") + '</th></tr></thead><tbody>')   # the head the active table and the Archived group both draw
        def ref(nm):   # a session's name, linked to its view while it has one
            code = esc(nm)
            return self.sess_html(nm, cls="sref", inner=code) if self.sess_href(nm) else code
        def agent_li(k, nm, what, back):
            body = ref(nm) + (f' <span class="rtag" title="{esc(_t("projects.role_background"))}">{_t("projects.background")}</span>' if back else "")
            if what: body += " " + _xp.explain("ag-" + hashlib.sha256(f"{k}\n{nm}".encode()).hexdigest()[:12], what, nm)      # what the agent is for, behind its own "?"
            return f'<li{" class=dimline" if back else ""}>{body}</li>'
        rows = self.project_keys()      # a registered project is a top-level page of type project, with or without open items; notes and sub-pages roll up
        out = {False: [], True: []}     # the table rows of the active projects and of the archived ones
        n_arch = 0
        _anchored = set()      # a scope's id (scope_anchor, the side panel's link) sits on its first group, the active one, or the archived one when that is all it has
        if any(_bf.pair()):          # the board's own agents, members of no project: one row above the scopes
            ags = self.board_agents()
            cell = f'<ul class="pagents">{"".join(agent_li("board", *x) for x in ags)}</ul>' if ags else f'<span class="dim">{_t("projects.none_running")}</span>'
            out[False].append(f'<tr class="scope"><th colspan="2"><span class="sc">{_t("projects.board_agents")}</span></th></tr>'
                              f'<tr><td class="proj"><span class="dim">{_t("projects.no_project")}</span></td><td class="sess">{cell}</td></tr>')
        for sc, fin_pass in [(x, False) for x in SCOPES] + [(x, True) for x in SCOPES]:      # the active projects first, then the archived ones in a closed group of their own
            ks = [k for k in rows if self.proj_scope(k) == sc and self.finished(k) == fin_pass]
            if not ks: continue
            n_arch += len(ks) if fin_pass else 0
            sid = "" if sc in _anchored else f' id="{self.scope_anchor(sc)}"'; _anchored.add(sc)
            out[fin_pass].append(f'<tr class="scope"{sid}><th colspan="2"><span class="sc">{esc(sc)}</span></th></tr>')
            for k in ks:
                t = self.proj_title(k)
                # the name opens the project's details page in a new tab; its items, its watch and its gbrain page are there
                pl = f'<a href="{esc(_view("/" + k))}" target="_blank" rel="noopener" title="{esc(t)}">{esc(t)}</a>'
                declared, ags = self.project_agents(k)
                cell = (f'<ul class="pagents">{"".join(agent_li(k, *x) for x in ags)}</ul>' if ags
                        else f'<span class="dim">{_t("projects.none_running" if declared else "projects.no_agent")}</span>')
                out[fin_pass].append(f'<tr><td class="proj">{pl}</td><td class="sess">{cell}</td></tr>')
        table = lambda trs: '<div class="pwrap"><table class="pidx">' + _cols + "".join(trs) + '</tbody></table></div>'      # .pwrap: the table's box; the table fits it at every width (fixed layout, the agents column takes the rest), no sideways scroll
        return table(out[False]) + (_grp.fold_block("projects.archived", _t("page.archived"), n_arch, table(out[True]), opened=False, cls="fold sfold") if n_arch else "")
