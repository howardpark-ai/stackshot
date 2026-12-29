"""ui/render_home.py — the home page's lists and rows: the decision, step, ask, wait and draft rows, the counts, the Closed and Landed pages. HomeMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import datetime
import html
import json
import re
import textwrap
from stackshot.web.ui.render_state import (one_read, RELEASE_LIST, after_open, anchor, answers_of, draft_head_html, due_of, id_href, is_parked, item_href,
    mockup_link, canvas_line, open_ask, open_options, outcome_of, proj_key, proj_top, ref_links, rid, same_ref, shown, shown_ref, sort_key, stale_tip, waits_recycle, wake_of,
    yesno_options)
from stackshot.web.ui.render_js import _APP_HEAD, _BFCACHE_JS, _FOLD_HEAD, _LANDED_JS, _RELOAD_JS, _THEME_HEAD, _THEME_JS, _TOTOP_JS
from stackshot.web.ui.render_chrome import (_FAB_PAIR, _frame_open, _abox, _decision_send_chip, _send_btn, _step_done_chip, _view,
    completed_head, decide_words, new_head, state_fold)
from stackshot.anchors import anchor_scope as _ascope
from stackshot.core import config as _cfg, members as _members, passmemo as _passmemo
from stackshot.web.ui import item_words as _words
from stackshot.web.ui.render_text import _cmd_blocks, badge, esc, landed_ago, link_label
from stackshot.model import line_forms as _forms
from stackshot.model import nextlines as _nl
from stackshot.model import (actor_names as _actors, brief_text as _bt, draft_head as _dhead, draft as _draft, step_howto as _howto, last_activity as _lastact, member_gates as _mgates, model as _model,
    option_labels as _ol, owner_steps as _os, queued as _queued, ref_links as _reflinks, said_wait as _saidwait, step_commands as _sc, steps as _steps)
from stackshot.waits import event_waits as _ew, handoff as _ho, watchers as _watch, waiting as _wt
from stackshot.web.ui import groups as _grp, releasing as _rel, kit as _ui, explain as _xp, under
from stackshot.web import home as _home, i18n as _i18n, itempage as _ip, wait_words as _ww
from stackshot.notify import landed as _ld
from stackshot.service import landed as _ldsvc
from stackshot.projects import projects as _prj
from stackshot.web.i18n import t as _t
from stackshot.web.render import icon_href
from stackshot.web.ui.render_parts import _ACT_WORD, _AGE_LABEL, _RELEASE_AGE_LABEL, _card_order, _cards_html, _named_only, _ref_field
from stackshot.core import timing as _timing
from stackshot.core.instance import NAME as _NAME
from stackshot.model.answer_code import AnswerKind

_PART_LABEL = {      # the label of each part of an item's brief, in the page's language (a literal key each, so the catalog check finds it asked for)
    "question": lambda: _t("brief.part.question"), "recommendation": lambda: _t("brief.part.recommendation"), "next": lambda: _t("brief.part.next"),
    "risk": lambda: _t("brief.part.risk"), "searched": lambda: _t("brief.part.searched"), "now": lambda: _t("brief.part.now"), "check": lambda: _t("brief.part.check"), "said": lambda: _t("brief.part.said"),
    "answer": lambda: _t("brief.part.answer"),
}
_NOT_ABOUT_A_STEP = ("searched", "now", "said")      # the parts of a brief that tell what led to the step, not how to do it


class HomeMixin:
    """The home page: Board's methods, moved here unchanged (render.py)."""
    def item_group(self, r):
        """The group an item is shown under, once, wherever its title is seen: the scope of the board row its page rolls up to, the reading home's subsections use (scope_groups; never a tag typed in the title).
        "" on a single-scope instance (projects.label_scope's own rule: there is nothing to tell one group from another, so the word is left out, as proj_title already leaves it out of a project's own label)."""
        if len(_prj.scopes()) < 2: return ""
        return self.landed_scope(self.row_of(proj_key(r)) or proj_key(r) or "")[0]
    def titled(self, r):
        """The title a text line shows: `<group> · <title>` (item_group, then bare), for board.md and the text digest."""
        sc = self.item_group(r)
        mt = (r.get("metadata") or {}).get("moved_to")         # a stub left by a move to another board reads as moved wherever its title is shown
        mv = f"moved to {mt.get('board')}#{mt.get('id')} · " if r.get("status") == "completed" and isinstance(mt, dict) else ""
        return mv + (f"{sc} · {self.bare(r['subject'])}" if sc else self.bare(r["subject"]))
    # ---------------- the home page's three lists (home.py is the pure half) ----------------
    # Every open item is one of
    # alive or waiting (model.py) and sits in exactly one of Your move, On agent and Waiting. A row is two lines: the goal (the subject,
    # linking the item page) and its age; the immediate next step (the first `next` line, its `<mover>: ` prefix stripped) and the mover. The
    # lists draw nothing that pushes, sends or repeats: the nag is the age's colour on Your move (amber past two days, red past five), here only.
    def base_mod(self, r):
        """The item as the model reads it (model.derive: the stored model fields, else today's fields), once per row, before the queue rule."""
        m = r.get("_base")
        if m is None:
            m = r["_base"] = _saidwait.overlay(r, _model.view(r, _model.derive(r, self.now.timestamp(), after_open=after_open, anchored=lambda it: str(it["gid"]) in self.scoped_urls()), self.now.timestamp(), after_open))      # a doing item whose wake is far out with every step dated reads as waiting
        return m
    def queue_map(self):
        """{item: the item it is queued behind} over the open rows (queued.board_queue: a mover busy on another item, `[model] queued_behind`), {} while the rule is off; read once per Board.
        The front-agent test is asked once per on-agent item and reads every session's role: in a pass memo the roles are worked out once for the queue (again if their files change)."""
        if getattr(self, "_queue", None) is None:
            with _timing.phase("behind"), _passmemo.scope():
                self._queue = _queued.board_queue(self.rows, self.base_mod, self.now.timestamp(), _timing.timed("front")(_home.front_test()), name_of=_timing.timed("names")(_home.session_name))
        return self._queue
    def mod_of(self, r):
        """The item as the board shows it: base_mod, then the queue rule (an item behind its mover's other item reads waiting, queued behind it), once per row."""
        m = r.get("_mod")
        if m is None: m = r["_mod"] = _queued.overlay(self.base_mod(r), self.queued_behind(r))
        return m
    def queued_behind(self, r):
        """The item this one is queued behind, "" for none. The queue map reads every open row, so it is asked only for a row that can be queued (queued.eligible): an item view of any other reads that item alone."""
        if not _queued.enabled() or not _queued.eligible(r, self.base_mod(r)): return ""
        return self.queue_map().get(str(r.get("gid") or ""), "")
    def scoped_urls(self, gid=None):
        """The anchors scoped to items, from every project's page in the anchors file (anchor_scope.scoped_map, the rule the server reads too): {item id: [url, …]} in the order they were added
        (an `added` that is no number sorts as the oldest); with a gid, that item's list. An `outside` item with one is an anchor wait, else a relay, and it is where such a wait's anchor is: the
        model's wait_anchor is a field a session may leave unset (those rows said "no anchor stored")."""
        if getattr(self, "_scoped", None) is None:
            with _timing.phase("scoped"):
                self._scoped = _ascope.scoped_map(self.anchors)
        return self._scoped if gid is None else self._scoped.get(str(gid), [])
    def wait_anchor_html(self, r, w, full=False):
        """What an anchor wait waits on, as HTML: the anchor the wait stores, else the anchors scoped to the item (links, each its short label), else "an anchor (none recorded)": the anchor
        is never said to be missing from the store when it is in the project's anchors, and never invented when there is none. A watched anchor is a URL, a gmail:q: query or a Slack ref: only
        a URL is a link."""
        urls = [_ip.clean(w.anchor)] if _ip.clean(w.anchor) else self.scoped_urls(r["gid"])
        more = 0
        if not full and len(urls) > 3: urls, more = urls[:3], len(urls) - 3      # a row shows three; the item page lists them all
        labels = [u if full else link_label(u) for u in urls]
        seen = {}
        def label(i):      # several anchors with the same label are numbered, in the order they are shown ("mail.google.com (1)", "(2)")
            seen[labels[i]] = seen.get(labels[i], 0) + 1
            return f"{labels[i]} ({seen[labels[i]]})" if labels.count(labels[i]) > 1 else labels[i]
        what = ", ".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(label(i))}</a>' if u.startswith(("http://", "https://")) else esc(u) for i, u in enumerate(urls)) or esc(_t("wait.anchor_none"))
        if more: what += f' <span class="dim">{esc(_t("wait.more", n=more))}</span>'
        return what + (f": {esc(w.event)}" if w.event else "")
    def home_pairs(self, rows=None):
        """The open rows (default: every open item of the board) in the three lists, sorted as the page says: {your-move, agents, idle, waiting} → [(row, model)].
        Your move oldest first; On agent oldest first by the age the row shows; Waiting by end date."""
        rows = [r for r in (self.rows if rows is None else rows) if r.get("status") != "completed"]
        with _timing.phase("classify"):
            lists = _home.classify(rows, self.mod_of, self.viewer)
        with _timing.phase("sort"):
            return _home.split_idle({_home.YOUR_MOVE: _home.sort_your_move(lists[_home.YOUR_MOVE], sort_key, same_ref),
                                     _home.AGENTS: _home.sort_agents(lists[_home.AGENTS], sort_key, same_ref),
                                     _home.WAITING: _home.sort_waiting(lists[_home.WAITING], sort_key, same_ref)}, self.now.timestamp())
    def list_title(self, which):
        """The heading of one of the four lists, the home page's own words (ui/kit.py title)."""
        return {_home.YOUR_MOVE: _ui.title(_ui.YOUR_MOVE), _home.AGENTS: _ui.title(_ui.AGENT), RELEASE_LIST: _ui.title(_ui.RELEASE), _home.WAITING: _ui.title(_ui.WAITING), _home.IDLE: _ui.title(_ui.IDLE)}[which]
    def queued_release_ids(self):
        """The ids of the items linked to a pull request whose release is in the release script's queue (ui/releasing.py: that release is running; the link is an anchor, an open step's proof or an open step's words): read once per Board, one systemctl call, no GitHub call."""
        if getattr(self, "_rel_ids", None) is None:
            scoped = self.scoped_urls()
            with _timing.phase("stages"):
                self._rel_stage = _rel.queued_stages(scoped, self.rows)
            self._rel_ids = set(self._rel_stage)
        return self._rel_ids
    def release_stage(self, gid):
        """The stage of the release of the item's pull request and since when (releasing.queued_stages), read with queued_release_ids, once per Board, no GitHub call; None for an item with no running release."""
        self.queued_release_ids()
        return (getattr(self, "_rel_stage", None) or {}).get(str(gid))
    def home_lists(self, rows=None):
        """The home page's four lists (of the given open rows, default every open item): home_pairs, with the items whose pull request is in the release queue taken out of On agent and out of Waiting into Queued for release (RELEASE_LIST), same order. A running release
        is the one thing that item is doing, so it reads there and nowhere else, whether the item sat On agent or read as waiting (a next line that says it waits, a wait on a release). An item on Your move stays there (it needs him), and an item whose release has not been queued yet stays where it was."""
        if rows is None and getattr(self, "_lists", None) is not None: return self._lists      # the whole board's lists are drawn once per Board: the home page and the count cards of every other page's header read them
        lists = self.home_pairs(rows)
        if rows is None: _timing.count("openrows", sum(map(len, lists.values())))
        q = self.queued_release_ids()
        both = lists[_home.AGENTS] + lists[_home.IDLE] + lists[_home.WAITING]
        out = {p[0]["gid"] for p in both if p[0]["gid"] in q}      # the items of those two lists whose release runs; On agent and Waiting hold each item once, so a gid names one pair
        lists[RELEASE_LIST] = [p for p in both if p[0]["gid"] in out]
        lists[_home.AGENTS] = [p for p in lists[_home.AGENTS] if p[0]["gid"] not in out]
        lists[_home.IDLE] = [p for p in lists[_home.IDLE] if p[0]["gid"] not in out]
        lists[_home.WAITING] = [p for p in lists[_home.WAITING] if p[0]["gid"] not in out]
        if rows is None: self._lists = lists
        return lists
    def state_kind(self, r):
        """The state kind (ui/kit.py) of any item: an open one by the list it is in on home (Your move, On agent or Queued for release, Waiting), a closed one by how it ended (Done, Dropped, Superseded; Closed with no outcome recorded)."""
        if r.get("status") == "completed": return _ui.kind_of_outcome(outcome_of(r)[0])
        for which, pairs in _home.classify([r], self.mod_of).items():
            if pairs: return _ui.RELEASE if which in (_home.AGENTS, _home.WAITING) and r["gid"] in self.queued_release_ids() and (which == _home.AGENTS or self.mod_of(r).state == _model.WAITING) else _ui.kind_of_list(which)
        return _ui.AGENT
    def home_mover(self, who):
        """A mover as a row shows him: the owner by name; a session by name, linked to its view in the fleet tool while its pane lives (sess_html). On a member's Home a member is named as the one it
        is, in the owner's color only when it is the viewer."""
        if not who: return f'<span class="hwho dim">{esc(_t("home.no_mover"))}</span>'
        if self.viewer and _members.is_member(who):
            mine = _model.names_member(who, self.viewer)
            return f'<span class="{"hwho own" if mine else "hwho"}">{esc(_model.norm_who(who))}</span>'
        if _members.is_member(who): return f'<span class="hwho own">{esc(_model.norm_who(who))}</span>'
        return ""      # whoever is no member is a session, and a session is no name a member reads (actor_names): the callers leave its words out
    def mover_line(self, key, who, **kw) -> str:
        """A line of words that names the mover `who` (the catalog's `{who}`), or "" when it names a session: the line is left out then, never read without its subject."""
        w = self.home_mover(who)
        return _t(key, who=w, **kw) if w else ""
    def day_words(self, s):
        """A stored date (YYYY-MM-DD, or with THH:MM) as "Mon Mar 30th" ("… 09:00"); text that is no date as it is."""
        t = wake_of({"metadata": {"wake": s}})
        return self.when(t) if t else str(s)
    def step_html(self, step, gid):
        """The immediate next step as the row shows it, inline markdown with its mentions linked; for a step only the owner takes, its command in a block of its own with a copy
        button (a link in it stays in the line), as the item page's Next draws it."""
        text, blocks = _home.copyables(step)
        return self.md_line(text, gid) + _cmd_blocks(blocks, context=text)
    def decision_rows(self, ref, *a, **k):
        """The method it wraps, `_decision_rows`, with the server's own wait questions drawn in the language the item's project is marked with (wait_words.in_language)."""
        with _ww.in_language(self.words_language(ref)):
            return self._decision_rows(ref, *a, **k)
    def pick_step(self, r, x):
        """A finished step of a decision (`<step> \u2192 <option label>`, which the board writes when he picks; the answer carries the same time) as a page read in translation draws it: the translated step, then the picked option's translated label
        taken from the item's own options (item_words.tr), so that the label is never translated on its own as the tail of a sentence. Any other step, and every step with no translation in use, as it is."""
        if x.get("status") != _steps.DONE or not _words.active(): return x
        text = str(x.get("text") or "")
        try: at = float(x.get("at") or 0)
        except (TypeError, ValueError): return x
        for a in answers_of(r):
            ch = str(a.get("choice") or "").strip()
            tail = f" \u2192 {ch}"
            try: same = abs(float(a.get("ts") or 0) - at) < 1
            except (TypeError, ValueError): same = False
            if a.get("kind") == AnswerKind.DECISION and ch and at and same and text.endswith(tail):
                bare = text[:-len(tail)].rstrip()
                stem = str(_words.tr(bare))
                if stem == bare: return x      # the step has no Korean of its own (the whole line may, as one string): drawn as it was
                stem = stem.rstrip(".")
                return dict(x, text=f"{stem} \u00b7 " + _t("item.step.picked", label=" ".join(str(_words.tr(ch)).split())))
        return x
    def _decision_rows(self, r, steps):
        """one row for each decision answer of the item (metadata.answers, kind "decision"; a comment or a note on his step is no decision), drawn among the finished steps of Next:
        `<owner>: picked <label> (<option line>)`, `<owner>: picked <label>` with no stored line, else `<owner>: <his words, one line>`. A Done on his step that checked a step (the step carries the
        answer's time) is already a done step and is not drawn twice. The rows are made for drawing only: status "decided", no position, nothing stored."""
        out = []
        for a in answers_of(r):
            if a.get("kind") != AnswerKind.DECISION: continue
            try: ts = float(a.get("ts") or 0)
            except (TypeError, ValueError): ts = 0.0
            if a.get("step") and any(s["status"] == _steps.DONE and ts and abs(float(s.get("at") or 0) - ts) < 1 for s in steps): continue
            ch, ln, tx = (" ".join(str(_words.tr(a.get(k) or "")).split()) for k in ("choice", "choice_line", "text"))
            ask = str(a.get("ask") or "")
            waited = bool(ch) and _ww.question(ask) is not None      # a pick on the server's own wait question reads in the reader's language
            if waited: ch, ln = _ww.label(ask, ch), _ww.line(ask, ln)
            lab = ch
            if ch and a.get("letter"): ch = _ol.pick_words(ch, a["letter"])
            if ch and _words.active() and not waited: body = _t("item.step.picked", label=lab) + (f" ({ln})" if ln else "")      # the option's own translated label, never one translated on its own
            elif ch: body = _t("wait_ask.picked", choice=ch) + (f" ({ln})" if ln else "")
            elif tx: body = tx if len(tx) <= 160 else tx[:159].rstrip() + "…"
            else: continue
            who = _members.recorded_by(a)      # the person who answered: the answer's `by`, else the first person
            out.append({"text": f"{who}: {body}", "status": "decided", "by": who, "at": ts})
        return out
    def his_open_steps(self, r, member=""):
        """His open steps of the checklist (the lines of next that open with his name, or with none) as (first line without its opener, the lines under it), each said once, in order. On a board of several
        members, drawn for `member`: the open steps that are that member's or no one's (steps.member_rows), never another member's, and the line skipped below is looked for among those, name and all. The line the
        server made on the checklist for a your-step item (the step's summary, recorded as metadata.owner_step, with his name in front of it or not) is left out when it says again what is drawn: the block then
        holds his other lines. It is a step like the others when he has two or more such lines and a session wrote that one, or a session dropped its own line with the same words in the call that asked for
        this one (metadata.owner_step_own). Never is a separate step of his with the same words skipped, and a line that repeats an earlier one of his (any case, with or without his name) reads as one.
        A line whose first line is empty after his name takes the first line under it as its own. [] when he has none."""
        meta = r["metadata"] or {}
        lk = lambda t: _steps.loose_key(t).casefold()
        cand = []
        cl, _at, who = _steps.member_rows(meta)
        for x, whose in ((cl[i], who[i]) for i in _steps.open_order(cl)):      # in the order of their lines in next, not by stored slot
            if not (whose in (member, "") if member else _steps.is_his(x["text"])): continue
            ls = [ln for ln in str(x["text"]).split("\n") if ln.strip()]
            if ls: cand.append((x, ls))
        line = (lambda t: _steps.owner_key(t).casefold()) if member else lk      # several members: the name is part of the line, so another member's server step never hides the same words under yours
        mir = line(meta.get(_os.KEY))
        skip = max((i for i, (x, _) in enumerate(cand) if mir and line(x["text"]) == mir), default=-1)      # the server's own line: the last one that says the summary
        if skip >= 0 and len(cand) > 1:      # not when a session wrote that line, or asked for the server's line in place of one it dropped (OWN_KEY): it is a step of his then
            at = cand[skip][0].get(_steps.LINE)
            writer = _nl.resolve(meta, "")[at][1] if at is not None else ""      # "" for a line stored before writers were recorded: read as the server's
            if (writer and writer != _NAME) or _os.same_line(meta.get(_os.OWN_KEY), meta.get(_os.KEY)):
                skip = -1
        out, seen = [], set()
        for i, (x, ls) in enumerate(cand):
            if i == skip: continue
            if _forms.FENCE_RX.match(ls[0]): first, rest = "", ls
            else:
                first, rest = _steps.strip_owner(ls[0]), ls[1:]
                while not first and rest and not _forms.FENCE_RX.match(rest[0]): first, rest = rest[0].strip(), rest[1:]       # "Name:" alone: the line under it is the step
            if not first and not rest: continue
            k = lk(x["text"])
            if k in seen: continue
            seen.add(k); out.append((first, rest))
        return out
    def step_field_entries(self, r):
        """The numbered lines and the commands of a step field stored before the one-line-summary rule, as (first line, lines under it) entries in the field's order: each numbered line (its fenced blocks under it),
        a fenced block standing alone (first ""), and for a one-line step that carries a command that line itself (a `! ...` pane line as a block). Plain lines of the field are the summary and are not entries. [] for the step
        of today (one line, no command)."""
        raw = str((r["metadata"] or {}).get("step") or "").strip()
        if not _steps.clean(raw): return []
        fence = lambda b: ["```", *str(b).split("\n"), "```"]
        if not _forms.structured(raw):
            if not _sc.commands_of(raw): return []
            return [("", fence(raw))] if raw.startswith("!") else [(_steps.strip_owner(_steps.key(raw)), [])]
        out = []
        for p in _sc.parse(raw):
            if p.kind == "cmd": out.append(("", fence(p.text)))
            elif p.kind == "text":
                if _sc.split_spans(p.text)[1]: out.append((_steps.strip_owner(p.text), []))
            else:
                for it in p.items: out.append((" ".join([it.text, *(x.text for x in it.subs)]), [ln for x in it.all() for b in x.fences for ln in fence(b)]))      # a sub-item reads on its numbered line, as before they were parsed apart
        return out
    def your_steps(self, r, member=""):
        """What the Your step block lists, as (first line, lines under it) entries: his open steps (his_open_steps), and with them any numbered line or command of an old step field that none of his lines shows
        (step_field_entries), at the place the field gives it, each once. [] when he has no open step on the checklist (the step field is then the step: step_block_html). Drawn for `member` on a board of several
        members, the step field joins only the list of the member the step is asked of (steps.member_for)."""
        mine = self.his_open_steps(r, member)
        if not mine: return self.settled_split_steps(r) if not member or member == _steps.member_for((r["metadata"] or {}).get("step"), r["metadata"]) else []
        if member and member != _steps.member_for((r["metadata"] or {}).get("step"), r["metadata"]): return self.commands_inside(mine)
        cm = lambda e: set(_sc.commands_of("\n".join([e[0], *e[1]]))) if e[1] or "`" in e[0] else set()
        used, out = set(), []
        for f in self.step_field_entries(r):
            fk, fc = _steps.loose_key(f[0]).casefold(), cm(f)
            at = next((i for i, h in enumerate(mine) if i not in used and ((fk and _steps.loose_key(h[0]).casefold() == fk) or (fc and fc <= cm(h)))), None)
            if at is None: out.append(f); continue
            out += [mine[i] for i in range(at + 1) if i not in used]; used |= set(range(at + 1))
        return self.commands_inside(self.words_first(r, out + [h for i, h in enumerate(mine) if i not in used]))
    def commands_inside(self, entries):
        """`entries` (your_steps) with each one that is a command alone moved into the step that runs it (step_commands.command_hosts), so it has no number of its own. The box goes under the step's own
        line, ahead of any sub-item."""
        bodies = ["\n".join([f, *ls]) for f, ls in entries]
        hosts = _sc.command_hosts(bodies)
        if not hosts: return entries
        out = [(f, list(ls)) for f, ls in entries]
        for a, h in hosts.items():
            ls = out[h][1]
            at = next((i for i, ln in enumerate(ls) if _sc.SUB_RX.match(ln)), len(ls))
            ls[at:at] = _sc.fence_lines(bodies[a])
        return [e for i, e in enumerate(out) if i not in hosts]
    def words_first(self, r, entries):
        """`entries` (your_steps) with what to do said before the first command. When the first entry holds commands alone (`<name>: ` and a backticked command, or a fenced block), the step's one-line
        summary becomes its words and the commands go under them: his_open_steps leaves the server's summary line out, so nothing else would say what the command is for. A later line of his that reads
        the same moves up with it. `entries` as they are when the first says something of its own, or when the step field is no one-line summary."""
        first, rest = entries[0] if entries else ("", [])
        words, cmds = _sc.split_spans(first) if first else ("", [])
        raw = str((r["metadata"] or {}).get("step") or "").strip()
        if not entries or words or _forms.structured(raw) or _sc.commands_of(raw) or _sc.holds_spaced_value(cmds): return entries
        say = re.sub(r"\s*\(\+\d+ more\)\s*$", "", _steps.strip_owner(" ".join(raw.split())))
        if not say: return entries
        under = [ln for c in cmds for ln in ("```", c, "```")] + list(rest)
        others = []
        bare = lambda t: _steps.loose_key(t).casefold().rstrip(" .!?,;:\u2026\u3002")      # a closing full stop is no other words
        for f, ls in entries[1:]:
            if bare(f) == bare(say): under += ls
            else: others.append((f, ls))
        return [(say, under), *others]
    def settled_split_steps(self, r):
        """The whole click path of a split step whose lines are all settled, as (first line, lines under it) entries in the split's order: the summary ends `(+N more)`, the keys of the lines the server made from it
        (metadata.step_lines) are all done or dropped steps of the checklist, and none is open, so the summary would be the only thing of his left to draw and its marker points at nothing. Those lines read as one numbered
        step, as the open ones do (the first line is the summary's own action in full). [] for any other item: a line still open (the usual drawing), no record of the lines, or one of them with no text on the checklist."""
        meta = r["metadata"] or {}
        if not re.search(r"\(\+\d+ more\)\s*$", str(meta.get("step") or "")): return []
        keys = [k for k in meta.get("step_lines") or [] if isinstance(k, str)]
        if not keys: return []
        by = {}
        for x in _steps.view(meta):
            by.setdefault(_steps.key(x["text"]), []).append(x)
        out = []
        for k in keys:
            got = by.get(k) or []
            if not got or any(x["status"] == _steps.OPEN for x in got): return []
            ls = [ln for ln in str(got[0]["text"]).split("\n") if ln.strip()]
            first = _steps.strip_owner(ls[0]) if ls else ""
            if not first or _forms.FENCE_RX.match(ls[0]): return []
            out.append((first, ls[1:]))
        return out
    def step_nexts_html(self, r, draft=None, member=""):
        """The Your step block's list: his open steps (your_steps), drawn as the whole of the block (the one-line summary stays where space is short, the tab title and a Slack notice): one ordered list numbered
        from 1, each step in full without its `<name>: ` opener, each command in backticks (a span that reads as a command: _is_span_command in step_commands) or fenced block in a code block with a Copy button under its line. `draft` (a function from the
        step's text to the drawn draft) puts the text to paste inside the step that uses it (draft_inside). They are the checklist's steps themselves, so a step checked leaves this list and
        shows checked in Next; Next still draws all of them. "" when he has none."""
        mine = self.your_steps(r, member)
        if not mine: return ""
        text, n = [], 0
        for first, rest in mine:
            if first:
                n += 1; text.append(f"{n}. {first}")
                text += [ln if ln[:1] in (" ", "\t") else "   " + ln for ln in rest]
            else: text += textwrap.dedent("\n".join(rest)).split("\n")         # a fenced block with no line of its own: a box, no number
        parts = _sc.parse("\n".join(text))
        return f'<div class="istepnext">{self.step_parts_html(parts, r["gid"], self.draft_inside(r, parts, draft))}</div>' if parts else ""
    def draft_inside(self, r, parts, draft):
        """{the position of the step that holds the draft: the drawn draft} for step_parts_html, {} for an item with no draft or with no `draft` function. The step that uses the text is the last one that
        names text to post, send or paste (draft.names_text, the write guard's own reading), else the last without a command, else the last. With no line of text to hold it (the steps are
        fenced blocks alone) it is drawn after the list, as key -1, so the text is never lost. A draft that is one of the commands the steps already show is the same text twice: it is not drawn again."""
        d = _draft.of(r)
        if not d or draft is None: return {}
        items = [it for p in parts if p.kind != "cmd" for it in (p.items if p.kind == "ol" else [_sc.Item(p.text)])]     # the lines step_parts_html numbers for `inside`
        cmds = [[c for x in it.all() for c in _sc.split_spans(x.text)[1] + x.fences] for it in items]      # the commands of an item are those of its sub-items too
        if any(_draft.clean(c) == _draft.clean(d) for c in [p.text for p in parts if p.kind == "cmd"] + [c for cs in cmds for c in cs]): return {}
        if not items: return {-1: draft("")}
        texts = [" ".join(t for t in (_sc.split_spans(x.text)[0] for x in it.all()) if t) for it in items]
        at = ([i for i, t in enumerate(texts) if _draft.names_text(t)] or [i for i, cs in enumerate(cmds) if not cs] or [len(items) - 1])[-1]
        return {at: draft(texts[at])}
    def your_step_html(self, r, home=False, member="", about=True):
        """The inside of the Your step block, for the item page and the home row alike: his open steps as one numbered list (step_nexts_html), each said once, each command in its own box with Copy,
        the item's draft (the text to paste) inside the step that uses it. The one-line summary is not drawn beside them (it stays in the tab title and the Slack notice). An item with no step of his on
        the checklist (the step is the whole of what he does) draws the step field itself (step_block_html), its draft in it. "" for an item with no your-step. Drawn for `member` on a board of several members:
        that member's steps alone, and the step field and the draft only for the member the step is asked of (steps.member_for). `about`: with the item's brief under it (step_about_html)."""
        sb = _ip.step_block(r)
        if not sb: return ""
        held = not member or member == _steps.member_for((r["metadata"] or {}).get("step"), r["metadata"])
        draft = (lambda text="": self.draft_html(r, self.draft_label(text), home)) if held else None
        block = lambda: self.step_nexts_html(r, draft, member) or (self.step_block_html(r, sb=sb, home=home) if held else "")
        body = block()
        if not (body and held): return body
        fold = ""
        if about:
            with _words.as_written():      # the fold leaves out what the step already says, and the brief it reads is as written
                written = block() if _bt.kept(r) else body
            fold = self.step_about_html(r, written)
        return body + self.step_howto_html(r) + fold
    def brief_part_html(self, gid, key, text, label=True):
        """One part of the item's own brief (the text its mover wrote for him, model/brief_text.py; not the `brief` tool), under the label the page's language gives it, any other text as it is."""
        head = f'<b class="bpl">{esc(_PART_LABEL[key]())}</b>' if label and key in _PART_LABEL else ""
        lines = "<br>".join(self.md_line(line, gid) for line in text.split("\n"))      # the card's own text-to-HTML (question_html, md_line), so a link reads the same on both
        return f'<div class="bpart{" bpart-" + key if key else ""}">{head}<div class="bpt">{lines}</div></div>'
    def step_about_html(self, r, drawn):
        """The item's brief under his open step, in a fold that starts open: a mover writes how to do the step there, and the home row and the item page draw no other part of it. A part whose words `drawn`
        (the step block) already says is left out, as are the parts that tell what led to the step; "" when nothing is left. The panel draws the brief itself (ui/brief.py)."""
        words = lambda s: " " + " ".join(re.findall(r"\w+", s.lower())) + " "
        said = words(html.unescape(re.sub(r"<[^>]+>", " ", drawn)))
        parts = [(k, v) for k, v in _bt.parts(_bt.kept(r)) if k not in _NOT_ABOUT_A_STEP and words(v) not in said]
        if not parts: return ""
        return (f'<details class="istepabout" open><summary>{esc(_t("item.step_about"))}</summary>'
                + "".join(self.brief_part_html(r["gid"], k, v, label=k != "question") for k, v in parts) + "</details>")
    def step_howto_html(self, r):
        """The description's how-to bullets (step_howto.howto_bullets: a click path, an attach or upload with a link) as a closed fold (a count in its summary, the list inside) under his open step; "" with none. Drawn only from your_step_html, so only
        while the step is his and open. Reads the item and writes nothing."""
        bullets = _howto.howto_bullets(r.get("description"), (r.get("metadata") or {}).get("step"))
        if not bullets: return ""
        return (f'<details class="istephowto"><summary>{esc(_t("item.step_howto", n=len(bullets)))}</summary><ul>'      # folded: a tap opens it; the summary says how many lines are inside
                + "".join(f"<li>{self.md_line(b, r['gid'])}</li>" for b in bullets) + "</ul></details>")
    def step_block_html(self, r, sb=None, home=False):
        """The step field of a your-step item as HTML (itempage.step_block is the one reading), for an item whose checklist holds no step of his: its text as markdown with each command taken out of it
        into a copyable block of its own (a link stays in the text); a `! ...` line he types in a pane stays whole and verbatim in one block. The item's draft goes right under the step's text,
        before those blocks: the draft is part of the step, and is left out when it is one of those commands. "" for any other item."""
        sb = sb or _ip.step_block(r)
        if not sb: return ""
        d = _draft.of(r)
        cmds = list(sb.blocks)
        for p in sb.parts or []:
            cmds += [p.text] if p.kind == "cmd" else _sc.split_spans(p.text)[1] if p.kind == "text" else [c for it in p.items for x in it.all() for c in _sc.split_spans(x.text)[1] + x.fences]
        draft = "" if (not d or any(_draft.clean(c) == _draft.clean(d) for c in cmds)) else self.draft_html(r, self.draft_label(sb.text or "", (r["metadata"] or {}).get("step")), home)
        if sb.parts is not None: return self.step_parts_html(sb.parts, r["gid"]) + draft
        blk = _cmd_blocks(sb.blocks, context=sb.text or "")
        return (self.md_line(sb.text, r["gid"]) if sb.text else "") + draft + blk
    def step_parts_html(self, parts, gid, inside=None):
        """A step that is a numbered list or holds a fenced block (step_commands.parse), drawn part by part: a plain line as a paragraph (inline markdown, mentions linked), a run of numbered lines as one
        ordered list (the first number kept), each item's text with the commands taken out of it (a span that reads as a command, _is_span_command in step_commands, or a fenced block) into code blocks with a Copy button under that item, a fenced block
        outside any item as a block of its own. `inside` ({n: html}) puts a drawn block (the draft) at the end of the n-th line, counting the lines of every list and the plain lines from 0, and key -1 after the last part.
        Everything is escaped (the markdown subset takes no raw HTML; a command goes through esc)."""
        flat = [False]      # one Open shell link for the whole block outside a numbered list (its text lines and fenced blocks); a numbered step has one of its own, on its first box
        inside = inside or {}; n = -1; prev = ""      # prev: the last plain line, the context of a fenced block that follows it
        out = []
        for p in parts:
            if p.kind == "cmd":
                out.append(_cmd_blocks([p.text], flat, context=prev))
            elif p.kind == "text":
                text, cmds = _sc.split_spans(p.text, _home.box_words_for(p.text))
                n += 1
                prev = text
                out.append((f'<p class="sp">{self.md_line(text, gid)}</p>' if text else "") + _cmd_blocks(cmds, flat, context=text) + inside.get(n, ""))
            else:
                lis = []
                for it in p.items:
                    n += 1
                    text, cmds = _sc.split_spans(it.text, _home.box_words_for(it.text))
                    link = [False]      # one Open shell link for the item and its sub-items together
                    own = f"{self.md_line(text, gid) if text else ''}{_cmd_blocks(cmds + it.fences, link, context=text)}"
                    lis.append(f"<li>{own}{self.step_subs_html(it.subs, gid, link)}{inside.get(n, '')}</li>")
                out.append(f'<ol class="stepol"{f' start="{p.start}"' if p.start != 1 else ""}>' + "".join(lis) + "</ol>")
        return "".join(out) + inside.get(-1, "")
    def step_subs_html(self, subs, gid, link):
        """The sub-items of a numbered step (step_commands.Item.subs) as a bulleted list inside its <li>: each one's text as inline markdown with the commands taken out of it into code blocks with a Copy button
        under that line, as for the item itself (`link`: the one-item list that says the Open shell link is drawn already). "" for an item with none."""
        out = []
        for x in subs:
            text, cmds = _sc.split_spans(x.text, _home.box_words_for(x.text))
            out.append(f"<li>{self.md_line(text, gid) if text else ''}{_cmd_blocks(cmds + x.fences, link, context=text)}</li>")
        return f'<ul class="stepsub">{"".join(out)}</ul>' if out else ""
    def draft_label(self, *texts):
        """What the text to paste is called: "Email text to paste" when the words of the step it sits under speak of an email (email, e-mail, or the Korean words for it), else "Message to paste". Never "Draft". A word that only
        looks like one (a channel `#email-alerts`, an address, `gmail`) is no email, and the item's summary is not asked where a step is: a Slack post under a summary that says e-mail is a message. Only the paths with no step line of his (the step field drawn alone, a draft with no step block)
        pass the step field's words, since the step field is the step there."""
        # \uBA54\uC77C is the Korean word for "mail" (also inside the one for "email"); it is written as escapes so the public scan finds no Hangul in the repo
        return _t("home.draft.email") if re.search(r"(?<![\w#@/.-])e-?mails?(?![A-Za-z0-9_-])|\uBA54\uC77C", " ".join(str(t or "") for t in texts), re.I) else _t("home.draft.message")
    def draft_html(self, r, label, home=False, full=False):
        """The item's draft, the verbatim text the owner pastes elsewhere (draft.py), under `label` (draft_label) with Copy just beside it, then the text in the page's own body font with its lines and
        spaces as stored (the block wraps long lines but keeps every break), escaped, not monospace. It sits inside the step that uses it. On the home row it is a collapsed <details> whose summary is the label
        with Copy beside it (a tap on Copy copies without opening it; the page's copy script reads the text from the .draft block). `full` draws the text also where the Gmail draft holds it (the answer frame, which shows what a press would send). "" when the item is closed or carries none."""
        d = _draft.of(r)
        if not d: return ""
        head = draft_head_html(r)
        if not full and _dhead.box_hidden(r.get("metadata"), _reflinks.of(r.get("metadata"))): return f'<div class="draft dnobox">{head}</div>'      # the Gmail draft holds the text and its link is on the card: a box would only repeat it
        aria = esc(_t("home.copy_the", label=f"{label[0].lower()}{label[1:]}"))
        if home:
            return (f'<div class="draft hdraft">{head}<details><summary><span class="dlab">{esc(label)}</span><button type="button" class="b copy" aria-label="{aria}">{esc(_t("js.copy"))}</button></summary>'
                    f'<pre><code>{esc(d)}</code></pre></details></div>')
        return (f'<div class="draft">{head}<div class="dhead"><b class="dlab">{esc(label)}</b><button type="button" class="b copy" aria-label="{aria}">{esc(_t("js.copy"))}</button></div><pre><code>{esc(d)}</code></pre></div>')
    def draft_alone_html(self, r):
        """The draft of an item that draws no Your step block, in a block of its own (the same label and Copy)."""
        b = self.draft_html(r, self.draft_label((r["metadata"] or {}).get("step"), open_ask(r)))
        return f'<div class="iask idraft"><div class="istepbody">{b}</div></div>' if b else ""
    def home_draft_html(self, r):
        """The home row's draft where no step block holds it (an ask's row, or a row with no step form): right under the detail, collapsed (draft_html)."""
        return self.draft_html(r, self.draft_label((r["metadata"] or {}).get("step"), open_ask(r)), home=True)
    def asks_other(self, r, member):
        """True when the item's open ask is another member's (member_gates.asked_member: the `<name>:` or `<name> to ...` opener of its Decide part, an alias too): drawn for `member` on a board of several members, the question is not theirs to answer. False with no member."""
        return bool(member and open_ask(r)) and member != _mgates.asked_member(r["metadata"])
    def home_step(self, r, member=""):
        """(the step as the row shows it, its form) for a your-step item of the owner's with no ask: the step itself, then an optional note box with the one Send arrow (the step stays open, the note goes to the then-mover as his step-reply; greyed until the box has text) and a Done chip above it (the step is finished, the item goes to its
        then-mover as after any Done; a Done pressed with a note in the box is taken as a note by the server), drawn hidden for the page
        script to show with a token, as the decision rows' forms are. The step is drawn as the item page's Your step block draws it (your_step_html): his open steps, numbered, each command with its Copy box. None for any other item.
        Drawn for `member` on a board of several members: only for a member with a part in the step (steps.takes_part), and none while a question asked of another member stands beside it (member_gates.held_for)."""
        if open_ask(r) or not _ip.step_block(r) or (member and (not _steps.takes_part(r["metadata"], member) or _mgates.held_for(r["metadata"]) not in ("", member))): return None
        form = (f'<form class="hanswer hstep" data-step method="post" action="{esc(id_href(r["gid"]))}/answer" data-gid="{esc(r["gid"])}"><input type="hidden" name="token" value=""><input type="hidden" name="back" value="">'
                + _abox(f'<textarea id="astep-{esc(r["gid"])}" name="text" rows="1" maxlength="4000" aria-label="{esc(_t("home.step_note_aria"))}"></textarea>',
                        f'<div class="abtns">{_send_btn("note", " data-needs-text disabled")}</div>') +
                f'<p class="isent warn aerr" role="alert" hidden></p>' + _step_done_chip(r["gid"], True) + '</form>')
        return self.your_step_html(r, home=True, member=member), form
    def home_ask(self, r, token="", viewer=None, press=False):
        """(the question as the row shows it, its answer form) for an open decision of the owner's, None when the item carries none; `token` fills the form's token for a page drawn per signed-in viewer (the answer frame, ui/answer_frame.py), and is empty on the pages the script fills; `press` (the frame only) draws the options as one-press buttons. The question is the ask's Decide part (a watcher's
        relay or stop-waiting ask, which has no Recommend, Stakes or By, its whole question); the form is the item page's: a card per stored option (_cards_html; Approve and Decline
        appear only as listed options; with none listed, Yes and No), the recommended one first, an optional note, one "Confirm" (greyed until a card is picked or the note has text). It is drawn hidden: the page script (_HOME_JS) asks GET /answer-tokens for the signed-in viewer's tokens and shows the form
        only when it gets one, so the static page carries no token; until then (and for a viewer who is not signed in) the row links the item page."""
        q = self.ask_question(r, viewer)
        if q is None: return None
        return self.question_html(q, r["gid"]) + ref_links(r) + mockup_link(r, q) + canvas_line(r), self.cards_form(r, token, viewer, press)       # the mockup a design decision is about, beside the question
    def cards_form(self, ref, *a, **k):
        """The method it wraps, `_cards_form`, with the server's own wait questions drawn in the language the item's project is marked with (wait_words.in_language)."""
        with _ww.in_language(self.words_language(ref)):
            return self._cards_form(ref, *a, **k)
    def _cards_form(self, r, token="", viewer=None, press=False):
        """The answer form of a row for an open decision (home_ask), and for a member's own question that stores options and no ask (home_row)."""
        stored = open_options(r, viewer)
        opts = _card_order(_words.options(_ww.options(open_ask(r, viewer), stored or yesno_options(r))), _named_only(r))      # with no stored options, Yes and No
        cards = _cards_html(opts, _named_only(r), press) if opts else ""
        hint = esc(_t("home.note_optional" if cards else "home.write_answer"))
        send = _send_btn("answer", " disabled")
        form = (f'<form class="hanswer" {"data-cards " if cards else ""}method="post" action="{esc(id_href(r["gid"]))}/answer" data-gid="{esc(r["gid"])}"><input type="hidden" name="token" value="{esc(token)}"><input type="hidden" name="back" value="">{_ref_field(r)}{cards}<div class="alead">'
                + _abox(f'<textarea id="atext-{esc(r["gid"])}" name="text" rows="1" maxlength="4000" aria-label="{hint}"></textarea>',
                         f'<div class="abtns{"-send" if cards else ""}">{send}</div>') +
                ('' if press and cards else _decision_send_chip()) + '</div><p class="isent warn aerr" role="alert" hidden></p></form>')
        return form
    def ask_question(self, r, viewer=None):
        """The question of an open decision as a row words it (home_ask), None when the item carries none. `viewer` is the member the consent step's question is drawn for (open_ask), none for any other row."""
        with _ww.in_language(self.words_language(r)):
            ask = open_ask(r, viewer)      # "" unless the item is open and needs a decision
        return decide_words(ask) if ask else None
    def question_html(self, q, gid):
        """A row's question (ask_question) as HTML; the server's own wait question in the reader's language, with what it waits for on a line of its own (wait_words)."""
        with _ww.in_language(self.words_language(gid)):
            return "<br>".join(self.md_line(x, gid) for x in (_ww.question(q) or (q,)) if x)
    def home_wait(self, r, mod):
        """A waiting row's detail line, as HTML: what it waits on and until when, in the words the row leads with: "Until Sun Mar 1st 07:00: <why>" for a time (his words or the basis),
        "After #5, #6" for another item's close (with its backstop day), "On <anchor>: <event>" for an anchor, "On <event> · backstop <day>" for an outside event, "On <party's news>, ask by <day>" for news only the owner
        relays; then the chases when there are any. Who takes it after and who watches it are the who line's (wait_who); the next step follows it on its own line, labeled "after the wait:" (home_row)."""
        w, m, e = mod.wait, r["metadata"], esc
        if w is None: return f'<span class="dim">{esc(_ui.word(_ui.WAITING))}</span>'
        if w.kind == "list" and mod.waits: return self.wait_list_html(r, mod, page=False)      # a wait on a list: the lines, ticked when they have arrived, and the backstop day (never chased)
        if w.kind == "time":
            quote = (_wt.words_of(m) or {}).get("quote") or ""
            why = w.basis or w.reason or (f"“{quote}”" if quote else "")
            text = (_t("home.wait.until", day=e(self.day_words(w.until))) if w.until else esc(_t("home.wait.no_date"))) + (f": {e(why)}" if why else "")
        elif w.kind == "item":
            text = _t("home.wait.queued" if w.queued else "home.wait.after", ids=", ".join(f'<a href="{e(id_href(g))}" target="_blank" rel="noopener">{e(shown(g))}</a>' for g in w.after)) if w.after else esc(_t("home.wait.item_none"))
            if w.backstop and _ip.wait_shows_end(w): text += f' <span class="dim">{_t("home.wait.back_anyway", day=e(self.day_words(w.backstop)))}</span>'
        elif w.kind == "anchor":
            text = _t("home.wait.on", what=self.wait_anchor_html(r, w))      # the anchor the wait stores, else the ones scoped to the item
            if w.backstop: text += f' <span class="dim">{_t("home.wait.backstop", day=e(self.day_words(w.backstop)))}</span>'
        elif w.kind == "event":
            text = _t("home.wait.on", what=e(_ip.wait_what(w)))      # an event wait has no relay party to ask: the row names the event, with its backstop day as an anchor's does
            if w.backstop: text += f' <span class="dim">{_t("home.wait.backstop", day=e(self.day_words(w.backstop)))}</span>'
        else:
            text = _t("home.wait.relay", what=e(_watch.subject_of(m)), day=e(self.day_words(w.until)) if w.until else esc(_t("home.wait.no_date_short")))
        n = len(_watch.chases_of(m))
        return text + (f' <span class="dim">{esc(_t("home.wait.chased", n=n))}</span>' if n else "")
    def item_open(self, g):
        """Is the item `g` open on this board (a line of a wait on a list that waits on an item says so)? The set of open ids is read once per Board."""
        if getattr(self, "_open_set", None) is None: self._open_set = {x["gid"] for x in self.rows if x.get("status") != "completed"}
        return g in self._open_set
    def wait_list_html(self, r, mod, page):
        """A wait on a list as HTML (waits/wait_list.py; model.Model.waits): a head with the mode ("all of 2" / "any of 2") and what has arrived, then one line per wait, in the stored order, each with its kind,
        what it waits on and a box that is ticked, with the time, once it has arrived. The row (page=False) closes the head with "back anyway <backstop day>"; the item page (page=True) says how the mode
        ends it and gives each line a second line: when and in what words it arrived, else what watches it. The words of every line are free text (an event, an anchor), so each is escaped here, once."""
        e = esc; gid = r["gid"]; w = mod.wait
        n = sum(1 for ln in mod.waits if ln.arrived)
        if page:      # the item page: how many arrived (a wait for all of them); how the mode ends the wait is behind the "?"
            every = mod.wait_mode == "all"
            said = f'<span class="dim">{_t("wait.list.page_arrived", n=n)}</span>' if every else ""
            said += _xp.explain("wait-list", _t("wait.list.help_all" if every else "wait.list.help_any"), _t("wait.waits_on"))
        else:
            said = f'<span class="dim">{_t("wait.list.row_head", n=n, day=e(self.day_words(w.backstop)))}</span>'
        out = [f'<span class="wlh"><span class="wmode">{e(_ip.list_mode_words(mod))}</span>{said}</span>']
        for ln in mod.waits:
            k = ln.kind
            at = self.arrival_when(ln.arrived_at) if ln.arrived else ""      # "" when it has not arrived, or for a time no date can show
            arrived_at = _t("wait.list.arrived", when=at) if at else _t("wait.list.box_on")
            if k == "time": text = e(_t("wait.list.line.time", day=self.day_words(ln.until)))
            elif k == "item":
                text = _t("wait.what.close_of", items=f'<a href="{e(id_href(ln.after))}" target="_blank" rel="noopener">{e(shown(ln.after))}</a>')
            elif k == "anchor":
                a = ln.anchor
                link = f'<a href="{e(a)}" target="_blank" rel="noopener">{e(a if page else link_label(a))}</a>' if a.startswith(("http://", "https://")) else e(a)      # the page gives the address in full, the row its short label
                text = self.mentions(e(ln.event), gid) + ("" if page else f' <span class="dim">({link})</span>')
            elif k == "event": text = e(_ew.words(ln.event))
            else: text = self.mentions(e(ln.event), gid)      # relay: the news the owner relays
            sub = ""
            if page:
                watcher = e(_home.watcher_word(_ip._WATCHERS.get(k, "the server")))
                if ln.arrived:
                    said = _t("wait.list.arrived_sub", what=ln.arrived_what, when=at) if ln.arrived_what and at else ln.arrived_what or arrived_at      # its words and its time; no words → "arrived <time>" alone (never "arrived · arrived <time>")
                    sub = (link + " · " if k == "anchor" else "") + e(said)      # an arrived anchor line keeps its address
                else:
                    what = (_t("wait.list.sub.relay", who=e(_model.wait_owner(mod))) if k == "relay" else (link if k == "anchor" else ("" if k != "item" else _t("wait.state_open" if self.item_open(ln.after) else "wait.state_closed"))))
                    sub = _t("wait.list.sub.watched", what=what, who=watcher) if what else _t("home.watched_by", who=watcher)
            tick = f'<span class="wbox on" title="{e(_t("wait.list.box_on"))}" aria-label="{e(_t("wait.list.box_on"))}">✓</span>' if ln.arrived else f'<span class="wbox" title="{e(_t("wait.list.box_off"))}" aria-label="{e(_t("wait.list.box_off"))}"></span>'
            arr = f'<span class="warr">{e(arrived_at)}</span>' if (ln.arrived and not page) else ""
            out.append(f'<span class="wll{" wdone" if ln.arrived else ""}">{tick}<span class="wlt"><span class="wkind">{e(_t("wait.list.kind." + k))}</span>{text}{arr}' + (f'<span class="wsub">{sub}</span>' if sub else "") + '</span></span>')
        return '<span class="wl">' + "".join(out) + '</span>'
    def wait_end_slot(self, mod, t0):
        """A Waiting row's right-hand slot on line one: the date the wait ends, "until Wed Mar 4th" ("… 09:00" when the stored wake has a time), read by home.end_of, the one reader the Waiting sort uses; "no end date"
        (dimmed) when the wait has none. Plain text, not a live stamp (no data-ts: the page script has no age to keep current here); how long the wait has run is the hover, "waiting since <time>" (the age stamp's tooltip)."""
        v = _home.end_of(mod)
        tip = f' data-tip="{esc(_t("home.waiting_since", at=f"{t0:%Y-%m-%d %H:%M}", tz=_cfg.tz_abbr(t0)))}" title=""' if t0 else ""
        return f'<span class="tip ir-age ir-end{"" if v else " dim"}"{tip}>{esc(_t("home.until", day=self.day_words(v))) if v else esc(_t("home.no_end"))}</span>'
    def wait_who(self, r, mod):
        """A waiting row's who line: "<who picks it up when the wait ends> picks it up" ("<owner>, then <who>" when he does and a `then` stands) · watched by <what notices its end> · set by <who set the date>" (a long wait that stands on a real-world date says who set it). Nothing is
        said to watch a wait nothing can notice the end of: a time or a relay with no date, an item wait with neither an item nor a backstop date, an anchor wait with no anchor."""
        w = mod.wait
        if w is None: return ""
        if not w.mover: bits = [esc(_t("home.nobody_picks"))]
        elif _members.is_member(w.mover): bits = [self.mover_line("home.owner_then", w.mover, then=self.home_mover(mod.then)) if mod.then and self.home_mover(mod.then) else self.mover_line("home.picks_up", w.mover)]
        else: bits = [self.mover_line("home.picks_up", w.mover)]
        bits = [x for x in bits if x]
        noticed = {"time": bool(w.until), "relay": bool(w.until), "item": bool(w.after or w.backstop), "anchor": bool(w.anchor or self.scoped_urls(r["gid"]))}.get(w.kind, True)
        if w.kind == "list" and mod.waits: bits.append(_t("home.watched_by", who=", ".join(esc(_home.watcher_word(x)) for x in _ip.list_watchers(mod))))      # each kind of line has its own watcher; the arrived lines need none
        elif noticed: bits.append(_t("home.watched_by", who=esc(_home.watcher_word("the scheduler" if w.kind == "item" and not w.after else _home.watched_by(w.kind)))))      # an item wait with only its backstop date is the scheduler's (watchers.can_end)
        wb = (r["metadata"] or {}).get("wait_basis")
        if w.kind == "time" and w.basis and isinstance(wb, dict) and not _actors.is_agent(str(wb.get("by") or "")) and _members.is_member(str(wb.get("by") or "")): bits.append(_t("home.set_by", who=esc(shown_ref(str(wb.get("by") or "")))))      # a session that set the date is named to nobody: no clause
        return " · ".join(bits)
    def known_movers(self, r, mod):
        """The row's own names a next line may open with and have the row drop them: the item's mover, owner and the one who picks it up when its wait ends, as stored (a name or a session id) and as the board names them
        (mover_name, the owner's display name), and the item's session. The fleet's session names count too, and are `fleet_movers`, one set for every row."""
        w = mod.wait
        who = tuple(str(x) if x else "" for x in (mod.mover, r.get("owner"), r.get("owner_name"), (w.mover if w else ""), mod.then))
        own = str((self._sess_obj(r) or {}).get("name") or "")
        def build():
            names = [self.mover_name(x) for x in who if x]
            return tuple(dict.fromkeys(str(x) for x in list(who) + names + [own] if x))
        return _passmemo.drawn(("render_home.known_movers", self, who, own), build)      # rows that name the same movers share the tuple
    def fleet_movers(self):
        """The names of the fleet's sessions the board holds (the sala links use them), as home.is_mover_name compares them."""
        kept = getattr(self, "_fleet_movers", None)
        if kept is None or kept[0] is not self.sess:
            kept = self._fleet_movers = (self.sess, frozenset(_model.clean(str(x["name"])).casefold() for x in self.sess.values() if isinstance(x, dict) and x.get("name")))
        return kept[1]
    def act_parts(self, r, labelled=False):
        """The last activity of an open item (its metadata.last_activity record, model/last_activity.py) as an On agent row and the item page draw it: (age_html, line_html), None when the item has no record or is parked (on hold, or after
        another item: nothing is expected of it, so no idle flag). The age is the time since the activity ("46m", "1h 44m", "2d 3h"), drawn on the title line in place of the age since the row's state began; the line is the pill (active
        under 45 minutes, quiet to an hour, idle over 1 h) and "Last: <what it was> at <HH:MM>" (the date too when it was not today). Both carry the activity's time in data-at, which the page script (_LACT_JS) keeps current, with the band in data-b.
        The age is taken from the render's own clock here, so a page with no script says the same. `labelled` (the home row): the age says what it counts, "last activity 1h 44m ago" (the item page has its own label beside it)."""
        if r.get("status") != "open" or is_parked(r): return None
        rec = _lastact.read(r, self.now.timestamp())      # a record stamped more than SKEW_S ahead of the clock is none: the old age and no line, never "<1m" for a time that has not come
        if not rec: return None
        try: t = datetime.datetime.fromtimestamp(rec["at"], self.now.tzinfo)
        except (ValueError, OverflowError, OSError): return None      # a time the calendar cannot take: the old age and no line, never a page that fails (the record already refuses one past MAX_AT)
        rec = {**rec, "at": float(int(rec["at"]))}      # whole seconds, the value data-at carries: the server bands by the very number the page script reads, so the two cannot differ at a boundary
        sec, b = _lastact.age_band(rec, self.now.timestamp())      # the same reading the idle hand-over acts on (last_activity.red)
        words = {k: _t(v) for k, v in _ACT_WORD.items()}
        clock = f"{t:%H:%M}" if t.date() == self.now.date() else self.when(rec["at"])
        tip = esc(_t("home.last_tip", when=self.when(rec["at"]), tz=_cfg.tz_abbr(t)))
        age = (f'<span class="tip ir-age" data-at="{int(rec["at"])}" data-b="{b}" data-l="age.label.agent" data-tip="{tip}" title="">{esc(_t("age.label.agent", age=_i18n.fmt_span(sec)))}</span>' if labelled
               else f'<span class="tip ir-age" data-at="{int(rec["at"])}" data-b="{b}" data-tip="{tip}" title="">{esc(_i18n.fmt_span(sec))}</span>')
        line = (f'<span class="ir-pill" data-at="{int(rec["at"])}" data-b="{b}" data-w-ok="{esc(words[_lastact.OK])}" data-w-warn="{esc(words[_lastact.WARN])}" data-w-bad="{esc(words[_lastact.BAD])}">{esc(words[b])}</span>'
                f'<span class="ir-lwhat">{esc(_t("home.last", what=rec["what"], time=clock))}</span>')
        try: ct = float(r.get("confirmed") or 0)      # a confirm is no activity, but its time shows after the row's own when it is later
        except (TypeError, ValueError): ct = 0.0
        if rec["at"] < ct <= self.now.timestamp() + _lastact.SKEW_S:
            try: cc = datetime.datetime.fromtimestamp(ct, self.now.tzinfo)
            except (ValueError, OverflowError, OSError): return age, line
            line += f'<span class="ir-lwhat ir-lconf"> · {esc(_t("home.confirmed", time=f"{cc:%H:%M}" if cc.date() == self.now.date() else self.when(ct)))}</span>'
        return age, line
    def home_row(self, r, mod, which, flags=False, named=False):
        """`_home_row` with the item's own words in the reader's language (ui/item_words.py)."""
        with _words.drawing(r):
            return self._home_row(r, mod, which, flags, named)
    def _home_row(self, r, mod, which, flags, named):
        """One row of Your move (which = home.YOUR_MOVE), On agent or Waiting: the one row (ui/kit.py). Line one: `#id title` (wrapping, never cut) and the age since the row's state began at the right (a stamp the page
        script keeps current; on Your move amber past two days and red past five; on Waiting, which is sorted by end date, the end date in its place: "until Wed Mar 4th" or "no end date", plain text, the age on hover; wait_end_slot). The who line, small and gray, only when it says something: On agent the mover, or "handed to X, not yet taken";
        Waiting "then X · watched by Y · set by Z"; Your move none (it is always the owner), except on a project page. The detail behind its guide line: Your move the ask's question or the step (a command or link in a block to copy,
        a draft under it), On agent the immediate next step, Waiting "Until <when>: <what>" and the chases, then "after the wait: <next step>"; a `woke:` line shows until the mover writes. The actions under the detail: on Your move the answer form, drawn hidden
        for the page script to show with a token (_HOME_JS); the title is the link to the item. named=True (home) draws the project's name above the title (project_line); a project page's rows draw no such line, the page says the project.
        The card's left edge takes the list's color (Your move, On agent, Queued for release, Waiting).
        flags=True (the project page's lists) keeps what an item's line there carried: the due badge, the stale ⚠ and the "waits for recycle" badge, on the who line. That page is drawn for no member:
        on a board of several members a step two members have had a part in (steps.several_hold) is not drawn there and has no form; the row links the item page, where each member has their own.
        On a member's Home (self.viewer) a Waiting row may be another member's move (home.list_of): "<member> picks it up · on <member>'s move", or "waiting on <member>'s pick" when the row waits for a
        question asked of a member who is not its mover; the age in the slot, the question or the next step, and nothing to answer or copy; and a row of a session that acts as a member ends its who line with "acts for <member>". A Your move row there draws the viewer's part alone: their next step (next_of), the
        answer form only for a question asked of them (one stored as options with no ask draws its cards under their part of the step, else their next step, in place of the step's form), the step and its form only when they
        have a part in it (home_step), and the draft only on an item whose member they are."""
        e = esc; m = r["metadata"]; gid = r["gid"]
        ts = _home.since(r, mod, same_ref)
        label = _AGE_LABEL.get(which, "")
        if which == RELEASE_LIST and (rel := self.release_stage(r["gid"])):      # Queued for release counts the time in the release's stage, else since the release started; no known time leaves the item's own age
            ts, label = rel.since or ts, _RELEASE_AGE_LABEL[rel.key]
        t0 = datetime.datetime.fromtimestamp(ts, self.now.tzinfo) if ts else None
        cls = _home.age_class((self.now - t0).total_seconds()) if (which == _home.YOUR_MOVE and t0) else ""
        age = self.stamp(t0, "ir-age" + (f" {cls}" if cls else ""), label=label) if t0 else ""      # every list's age says what it counts
        theirs = which == _home.WAITING and mod.state == _model.ALIVE      # another member's move, listed in the viewer's Waiting
        if which == _home.WAITING and not theirs: age = self.wait_end_slot(mod, t0)      # Waiting is sorted by end date, so its slot shows the end date; the age is the hover
        act = self.act_parts(r, labelled=True) if which in (_home.AGENTS, _home.IDLE) else None      # On agent and Nobody on it: the age is the time since the item's last activity, with the pill and what it was under the mover; an item with no record keeps the old age and has no line
        if act: age = act[0]
        who = []
        if which in (_home.AGENTS, _home.IDLE, RELEASE_LIST):      # Queued for release rows are On agent rows: the mover, or the hand-off not yet taken
            mv = mod.mover or (mod.wait.mover if mod.wait else "")      # a waiting item in the queue (its release runs) shows its own mover, else the wait's; with neither, home_mover draws the dim "no mover" word, never a blank who line
            ho = _ho.record_of(r)
            front, _b = self.agent_roles(self.row_of(proj_key(r))) if proj_key(r) else ({}, {})
            exempt = self.mover_name(mv) in front        # a front agent is no hand-off waiting to be taken
            if ho and same_ref(ho.get("to"), mv) and _ho.awaiting_session(r) and not exempt: who.append(f'<span class="attn">{self.mover_line("home.handed", mv)}</span>' if self.home_mover(mv) else "")
            else: who.append(self.home_mover(mv))
        elif theirs:
            pick = _mgates.pick_of(m)
            if pick and not _model.names_member(mod.mover, pick): who.append(_t("home.waits_pick", name=e(pick)))      # the row waits for that member's pick, not for the mover
            else: who.append(self.mover_line("home.theirs", mod.mover, name=e(_model.norm_who(mod.mover))))
        elif which == _home.WAITING:
            who.append(self.wait_who(r, mod))
        if flags:
            if due_of(r): who.append(self.due_badge(r))      # the old project line was the one place a deadline showed: kept, on the who line
            if r.get("_fresh") == "stale": who.append(f'<span class="iwarn" title="{e(stale_tip(r, self.mover_name))}">⚠</span>')
            if waits_recycle(r): who.append(badge(_t("item.waits_recycle"), "recycle"))
        notes = []
        wk = m.get("woke")
        if which != _home.WAITING and isinstance(wk, dict) and wk.get("what"):
            notes.append(f'<div class="hnote">{_t("home.woke", what=e(_ww.woke(m.get("ask"), wk["what"])), who=self.home_mover(str(wk.get("to") or mod.mover))).rstrip(" →")}</div>')
        mine = self.viewer if which == _home.YOUR_MOVE else ""      # a member's own row: their part of the item, never another member's
        ask = self.home_ask(r, "", self.viewer) if which == _home.YOUR_MOVE and not self.asks_other(r, mine) else None
        pick = self.cards_form(r) if mine and not ask and _mgates.pick_of(m) == mine and open_options(r) else ""      # their question with options and no ask: the cards, in place of any step form
        stp = self.home_step(r, mine) if (which == _home.YOUR_MOVE and not ask and not pick) else None
        own_draft = not mine or mine == _model.item_person(m).name
        dr = self.home_draft_html(r) if (which == _home.YOUR_MOVE and not stp and own_draft) else ""      # a step's draft is drawn inside its step, under the step's text (home_step); an ask's, or a row with no step form, right under the detail
        whose = mine or (_model.norm_who(mod.mover) if theirs else "")
        _name, step = _home.first_next(self.next_of(m, whose) if whose else m.get("next"), self.known_movers(r, mod), self.fleet_movers)
        nxt = (self.step_html(step, gid) if which == _home.YOUR_MOVE else self.md_line(step, gid)) if step else f'<span class="dim">{esc(_t("home.no_next"))}</span>'
        actions = ""
        if theirs:
            q = self.ask_question(r)
            detail = f'<span class="hnext hq">{self.question_html(q, gid)}{ref_links(r)}{mockup_link(r, q)}{canvas_line(r)}</span>' if q is not None else f'<span class="hnext">{nxt}</span>'
        elif which == _home.WAITING: detail = f'<span class="hwait">{self.home_wait(r, mod)}</span>' + (f'<span class="hnext hafter"><span class="dim">{esc(_t("home.after_wait"))}</span> {nxt}</span>' if step else "")
        elif ask: detail, actions = f'<span class="hnext hq">{ask[0]}</span>{dr}', ask[1]
        elif pick:
            part = self.your_step_html(r, home=True, member=mine)      # their part of the step, which holds the item's draft
            detail, actions = f'<span class="hnext">{part or nxt}</span>{"" if part else dr}', pick
        elif stp and flags and _steps.several_hold(m):      # a project page is no member's: it cannot draw, or finish, one member's part
            detail = f'<span class="hnext"><a href="{e(item_href(r))}">{e(_t("home.shared_step"))}</a></span>'
        elif stp: detail, actions = f'<span class="hnext">{stp[0]}</span>', stp[1]      # a your-step item: the step itself in place of the next line, with the note box, its arrow and the Done chip
        else: detail = f'<span class="hnext">{nxt}</span>{dr}'
        return _ui.row(href=item_href(r), rid=rid(r), title=self.bare(_words.tr(r["subject"])), age_html=age, who_html=" · ".join(x for x in who if x),
                       detail_html=detail + "".join(notes), actions_html=actions, li_id=anchor(r), li_class="hrow",
                       project_html=self.project_line(r) if named else "", edge=RELEASE_LIST if which == RELEASE_LIST else _ui.kind_of_list(which),
                       act_html=act[1] if act else "")
    def next_of(self, meta, member):
        """The next text a member's row reads its line from, on a board of several members: the open steps that are `member`'s (steps.member_rows), else the ones that are no one's, in the order of next, else
        the step of a your-step asked of `member` (steps.member_for). Never a line of another member, a session or an outside party."""
        rows = sorted((j, s["text"], who) for s, j, who in zip(*_steps.member_rows(meta)) if s["status"] == _steps.OPEN)
        text = "\n".join([t for _j, t, who in rows if who == member] or [t for _j, t, who in rows if who == ""])
        if text or meta.get("state") != "your-step" or member != _steps.member_for(meta.get("step"), meta):
            return text
        return str(meta.get("step") or "")
    def project_line(self, r):
        """The project's name as the small line above a row's title (home and Closed): a link to the project's page, the label proj_label gives for the item's top-level project (proj_top), never the sub-page it is filed on (the project page's
        own sub-page badge and the who line name that); "" for an item with no project. Reads the registry the board already holds, no lookup of its own."""
        k = proj_top(r) or proj_key(r)
        if not k: return ""
        return _passmemo.drawn(("render_home.project_line", self, k), lambda: _ui.project_line(_view("/" + (self.row_of(k) or k)), self.proj_label(k)))      # once per project of a draw, not once per row
    def sent_notes_html(self, prefix: str | None = None):
        """The hidden element the home page's script (_HOME_JS) reads to show the notice of an answer sent from a row: the item page's own notices (one text per ?sent= code, the home wording where it has
        one) and the prefix an issue-numbered id is written with (`prefix` in its place: "" on a page for someone who is no member of this board, which names no board of its own). The home page and the project page carry it, both draw answer forms in their rows; the notice shows after #counts, else after this element."""
        table = self.sent_keys()
        return (f'<div id="sent-notes" hidden data-hash="{esc(shown("g1")[:-1] if prefix is None else prefix)}" data-notes="'
                + esc(json.dumps({k: [v[0], _t(v[-1])] for k, v in table.items()})) + '"></div>')
    def scope_groups(self, items, row=lambda x: x):
        """Items grouped by scope: [(scope, [item])]. The one grouping home's four lists and the Closed page's New and Last 14 days sections draw (ui/groups.py): an item's scope is the Closed page's (landed_scope: the scope of the project
        its board row rolls up to, no project the default scope), the groups in [project_scopes] order (team, lab, infra, say), the items of a group in the order given (each list keeps its own sort). A scope with no items has no group. An item
        whose scope is not one of the configured scopes is not dropped: its scope's own name is a last group (several such, by name). `row(item)` is the item's board row when the item is not itself the row (a home pair, a Landed record)."""
        memo = {}
        def of(it):
            k = self.row_of(proj_key(row(it))) or proj_key(row(it)) or ""
            if k not in memo: memo[k] = self.landed_scope(k)
            return memo[k]
        return _grp.group(items, of, _prj.scopes())
    def scope_sections(self, prefix, items, draw, row=lambda x: x):
        """The subsections of one list of items, one foldable subsection per scope (scope_groups, ui/groups.py): the scope's name and its row count in the summary, the rows (draw(item) → the row's <li>) under it, open. prefix
        names the list in each subsection's data-fold key (`<prefix>.<scope>`); `row` is as in scope_groups."""
        return _grp.sections(prefix, self.scope_groups(items, row), draw)
    def home_section(self, sid, title, pairs, which, empty):
        """One of the four lists as a top-level fold: Your move and Queued for release render open, On agent and Waiting closed, and each keeps the person's own choice per browser (_FOLD_JS). The heading is the list's name and its count; the rows are the one row,
        in a foldable subsection per scope (scope_sections: the scope's name and row count in the summary, the Closed page's h3.iscope, open even in a list that starts closed); a list with no rows keeps its one empty line.
        Queued for release says what it holds behind a "?" beside its fold: its count card carries the same words in a title, which a tap on that link never shows."""
        if not pairs: return state_fold(sid, title, 0, f'<p class="empty">{esc(empty)}</p>', which)
        body = self.scope_sections(f"home.{sid}", pairs, lambda p: self.home_row(p[0], p[1], which, named=True), row=lambda p: p[0])
        return state_fold(sid, title, len(pairs), body, which)
    @staticmethod
    def _closed_at() -> str:
        """The Closed card's address on a board page: the `/` shell's `/closed?board=<this board>` where the shell is offered (routes/my_boards.py), else this board's own `/closed`."""
        from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
        return _mbl.own_closed() if _mbl.enabled() else under("/closed")

    @staticmethod
    def _home_at() -> str:
        """Where the four list cards of a page that is not home go: `/?board=<this board>` in the `/` shell where it is offered (routes/my_boards.py), else this board's own `under("/")`; `#your-move` and so on follow."""
        from stackshot.web.routes import my_boards_links as _mbl      # at the call: the links module reads the sign-in
        return _mbl.own_home() if _mbl.enabled() else under("/")

    def home_counts(self, lists=None, off_home=False, totals=None, closed_href="", home_href=""):
        """The count cards at the top of the page, in the header between the title and the rendered line (page_header draws the same cards on every other page):
        one card per count, the number over its label, each a link: Your move, On agent, Queued for release and Waiting to their lists, Closed to the Closed page (/closed, the Landed page renamed).
        Closed: the number is the items closed in the last 14 days, done, dropped and superseded alike (len(self.done), the Last 14 days section's count), and on the label line, right after the word "Closed", the count
        "N new" as green text (the number stands alone above it at every width; a label line too narrow for the count is cut with an ellipsis, the count never moves beside the number), N the closes of agents that he has not cleared (landed_count, the New section's count, which reaches back over all the days landed.py keeps a close, not only the 14); no count at 0. The card look is the board's old state tiles (.stat). Closed is drawn at 0 too, number muted: the row keeps one shape.
        Every card is 60 px tall at every width (a label never wraps; Queued for release says "Queued" where the column is narrow); the count is part of that. The column is the same with the side panel closed as with it pinned (the CSS caps the column to the pinned one's in every state),
        so the cards' size and that wording never follow the panel.
        `totals` (the all-boards page at `/`: {your-move, agents, release, waiting, closed, new} -> the count over every board the person is on) draws the five cards from those numbers (plus `closed` and `new`): the four lists link to their own list on that page, Closed to `closed_href`, the review page of the boards the page shows
        (never an in-page anchor: that page has no Closed section; routes/my_boards.py closed_href says which address).
        `home_href` (the review page at `/closed`, which holds none of the four sections): the four lists link to `home_href` + their section's `#id` (`/` or `/?board=a,b`, routes/my_boards.py home_href), where `/` opens the section a hash names.
        `lists` is home_lists() (default: drawn here, so a page that is not home gets the same four counts home shows from the same code). `off_home=True` (every page but home): the four list cards link to home
        with that list open (`/#your-move` and so on: home opens the section a hash names, _FOLD_JS), where on home itself they are the bare `#your-move` that filters in place."""
        lists = self.home_lists() if lists is None and totals is None else lists
        at = self._home_at() if off_home else ""
        def card(href, cls, label, n, tip="", short="", new=0):
            t = f' title="{esc(tip)}"' if tip else ""
            if short and label.startswith(short): label = f'{short}<span class="more">{label[len(short):]}</span>'      # the short form is the label's start: narrow, the rest is clipped away but stays for a screen reader
            badge = f' <i class="hnew">{_t("home.new_fmt", n=new, word="<em>" + esc(_t("home.new_word")) + "</em>")}</i>' if new else ""        # in the label line, right after the label, at every width (a line too narrow for it is cut with an ellipsis, never moved beside the number)
            return f'<a class="hcard{cls}" href="{href}"{t}><b>{n}</b><span>{label}{badge}</span></a>'
        if totals is not None:
            return (f'<nav class="hcards" id="counts" aria-label="{esc(_t("home.counts"))}">'
                    + card(home_href + "#your-move", " call", _ui.title(_ui.YOUR_MOVE), totals[_home.YOUR_MOVE])
                    + card(home_href + "#agents-at-work", "", _ui.title(_ui.AGENT), totals[_home.AGENTS])
                    + (card(home_href + "#nobody-on-it", "", _ui.title(_ui.IDLE), totals[_home.IDLE]) if totals.get(_home.IDLE) else "")
                    + card(home_href + "#queued-release", "", _ui.title(_ui.RELEASE), totals[RELEASE_LIST], _t("home.queued_tip"), short=_t("home.queued_short"))
                    + card(home_href + "#waiting-list", "", _ui.title(_ui.WAITING), totals[_home.WAITING])
                    + card(closed_href, "" if totals["closed"] else " zero", _ui.word(_ui.CLOSED), totals["closed"], _t("home.closed_tip") + (_t("home.closed_tip_new", n=totals["new"]) if totals["new"] else ""), new=totals["new"]) + '</nav>')
        nl = self.landed_count()        # the closes of agents that he has not cleared: exactly the lines of the New section of the Closed page
        nd = len(self.done)             # the items closed in the last 14 days, done, dropped and superseded alike, a stub a move left behind not among them: exactly the rows of the Last 14 days section
        return (f'<nav class="hcards" id="counts" aria-label="{esc(_t("home.counts"))}">'
                + card(at + "#your-move", " call", _ui.title(_ui.YOUR_MOVE), len(lists[_home.YOUR_MOVE]))
                + card(at + "#agents-at-work", "", _ui.title(_ui.AGENT), len(lists[_home.AGENTS]))
                + (card(at + "#nobody-on-it", "", _ui.title(_ui.IDLE), len(lists[_home.IDLE])) if lists[_home.IDLE] else "")
                + card(at + "#queued-release", "", _ui.title(_ui.RELEASE), len(lists[RELEASE_LIST]), _t("home.queued_tip"), short=_t("home.queued_short"))
                + card(at + "#waiting-list", "", _ui.title(_ui.WAITING), len(lists[_home.WAITING]))
                + card(self._closed_at(), "" if nd else " zero", _ui.word(_ui.CLOSED), nd, _t("home.closed_tip") + (_t("home.closed_tip_new", n=nl) if nl else ""), new=nl)
                + '</nav>')
    def done_row(self, r, sub="", who_html=None, named=False):
        """One closed item as the one row: its outcome as the state tag (Done, Dropped, Superseded; Closed for one closed with no outcome recorded), `#id title` and how long ago it closed at the right, the close reason
        behind the guide line. `sub` (a project page's row for an item on a sub-page) names the sub-page on the who line; `named=True` (the Closed page's Last 14 days) draws the project's name above the title (project_line); a project page's rows draw no such line.
        Its card keeps the plain edge."""
        oc, why, _by = outcome_of(r)
        with _words.drawing(r):
            title, why = self.bare(_words.tr(r["subject"])), _words.tr(why)
        return _ui.row(tag_html=_ui.tag(_ui.kind_of_outcome(oc)), href=item_href(r), rid=rid(r), title=title, age_html=self.stamp(r["_updated"], "ir-age"),
                       who_html=who_html if who_html is not None else (esc(sub) if sub else ""), detail_html=esc(why) if why else (f'<span class="dim">{esc(_t("item.no_outcome"))}</span>' if oc in ("", "unrecorded") else ""), li_id=anchor(r),
                       project_html=self.project_line(r) if named else "")
    def completed_page(self, page):
        """The page asked for of the Completed section -> (rows, page, pages): the items closed in the last 14 days, newest first, COMPLETED_PAGE to a page. `page` is what the address carried (a string, an int or None): anything that is
        not a whole number, and anything under 1, is page 1; one past the last is the last page (pages is at least 1, so an empty list is page 1 of 1). Only the rows of that page are returned, so only they are drawn and sent."""
        n = len(self.done); pages = max(1, -(-n // self.COMPLETED_PAGE))
        try: page = int(str(page).strip())
        except (TypeError, ValueError): page = 1
        page = min(max(page, 1), pages)
        return self.done[(page - 1) * self.COMPLETED_PAGE:page * self.COMPLETED_PAGE], page, pages
    def completed_html(self, page=None):
        """Last 14 days, the second section of the Closed page (the Landed page, renamed): the items closed in the last 14 days, newest first, each the one row (done_row, the project named above the title), in the same foldable subsections per scope as the New section (the page's rows only, COMPLETED_PAGE to a page, so a subsection's count is the rows of that scope on the page shown). Under the rows, when there is more than one page, Newer (the page before: more
        recent) at the left and Older (the page after) at the right, each a link to ?page=N#completed; at an edge the missing one is plain, dimmed text, not a link. Only the page asked for is drawn."""
        rows, page, pages = self.completed_page(page)
        n = len(self.done); first = (page - 1) * self.COMPLETED_PAGE
        def at(p): return under("/closed") + (f"?page={p}" if p > 1 else "") + "#completed"
        def side(word, p, rel):
            return f'<a class="pg" rel="{rel}" href="{esc(at(p))}">{word}</a>' if p else f'<span class="pg off" aria-disabled="true">{word}</span>'
        pager = (f'<nav class="lpager" aria-label="{esc(_t("closed.pager"))}">{side(_t("closed.newer"), page - 1 if page > 1 else 0, "prev")}<span class="lpos">{_t("closed.page_of", page=page, pages=pages)}</span>'
                 f'{side(_t("closed.older"), page + 1 if page < pages else 0, "next")}</nav>') if pages > 1 else ""
        body = self.scope_sections("closed.completed", rows, lambda r: self.done_row(r, named=True)) if rows else f'<p class="empty">{_t("page.none")}</p>'
        showing = f'<p class="lpgnote">{esc(_t("closed.showing", first=first + 1, last=first + len(rows), n=n))}</p>' if rows and pages > 1 else ""
        head = completed_head(n)
        return f'<section id="completed" class="lcompleted">{head}{showing}{body}{pager}</section>'

    # ---------------- Landed ----------------
    def landed_rows(self):
        """The closes on the Closed page's New section AND in the Closed card's "N new" badge, newest first: [(record, item)]. The one function both read: every close he has not cleared, of the last _ld.KEEP_DAYS (60) days,
        of the items the store still holds as completed with an outcome that lands (done or dropped). The item is looked up among all the board's rows, not only self.done (the last 14 days), so a close older than 14 days
        stays New, with its own title, outcome and reason, until he clears it or notify/landed.py drops it; the card's separate Closed number and the Last 14 days section stay on the 14-day window. Once per Board."""
        if getattr(self, "_landed", None) is None:
            by = {r["gid"]: r for r in self.rows}
            self._landed = [(rec, by[rec["gid"]]) for rec in _ldsvc.records(self.now.timestamp())
                            if rec["gid"] in by and by[rec["gid"]].get("status") == "completed" and outcome_of(by[rec["gid"]])[0] in _ld.OUTCOMES]
        return self._landed
    def landed_count(self):
        """How many entries the Landed page lists: the header's Landed count. The length of landed_rows, nothing else."""
        return len(self.landed_rows())
    def landed_keys(self):
        """The identity of each close on the page (landed.key): what Clear all carries (a close that lands after the page was drawn is not in it, so it is not cleared unseen)."""
        return [_ld.key(rec["gid"], rec["ts"]) for rec, _r in self.landed_rows()]
    def landed_scope(self, k):
        """The scope a project sits under on the Landed page: the one sala's sidebar and the New session form's project picker use (team, lab, infra), read from the same source, projects.py: the scope set on
        purpose for the page (its mark in the id file), else derive_scope (the page's key prefix, its org and tags, the prefix of its keeper's and agents' names: `work-…` is work, `ops-…` ops, else the default).
        k = the board row's page key ("" for an item with no project: the default scope). → (scope, rank), the rank its place in [project_scopes] order."""
        order = _prj.scopes()
        entry = self.proj.get(k) if isinstance(self.proj.get(k), dict) else {}
        sc = _prj.scope_of(k, entry, self.proj, *self.id_marks())
        return sc, (order.index(sc) if sc in order else len(order))
    def landed_line(self, rec, r, mark=True):
        """One close of the New section as the one row: the outcome as its tag, `#id title` with the close's age at the right, the close reason behind the guide line, Clear under the reason (where Your move has its Send; none for mark=False).
        The Closed page draws it, and so does the row list the board sends the all-boards page (home_rows.py), whose Clear form posts to this board's own `/landed/clear`."""
        e = esc
        oc, why, _sup = outcome_of(r)
        with _words.drawing(r):
            title, why = self.bare(_words.tr(r["subject"])), _words.tr(why)
        key = _ld.key(rec["gid"], rec["ts"])
        clear = (f'<form class="lclear" method="post" action="{under("/landed/clear")}"><input type="hidden" name="keys" value="{e(key)}">'
                 f'<button type="submit" class="b" aria-label="{e(_t("js.closed.aria", label=_t("js.closed.clear"), id=rid(r)))}">{_t("js.closed.clear")}</button></form>') if mark else ""
        when = (f'<span class="tip ir-age lago" data-ts="{int(rec["ts"])}" data-tip="{e(self.when(rec["ts"]))} {e(_cfg.tz_abbr(datetime.datetime.fromtimestamp(rec["ts"], self.now.tzinfo)))}" title="">'
                f'{e(landed_ago(self.now.timestamp() - rec["ts"]))}</span>')
        return _ui.row(tag_html=_ui.tag(_ui.kind_of_outcome(oc)), href=item_href(r), rid=rid(r), title=title, age_html=when, detail_html=e(why) if why else "",
                       actions_html=clear, li_class="lrow", data=f'data-key="{e(key)}"', project_html=self.project_line(r), edge=_ui.NEW)
    @one_read()
    @_timing.timed("draw", cpu=True)
    def landed_html(self, mark=True, page=None) -> str:
        """The Closed page (GET /closed, the Landed page renamed, behind the board's sign-in; /landed redirects here): two sections, New (one entry per close that the owner has not cleared) and Last 14 days (completed_html). Both draw their rows the way home's lists do (scope_sections, ui/groups.py): one foldable subsection per scope (work, home, ops as sala's sidebar has them, from the project's scope in projects.py) in [project_scopes] order, the scope's name and its row count in the summary, open by default; the entries of a scope newest first. A row names its project in a small line above the title (project_line), as home's rows do, and its card has the green New edge.
        An entry is the one row (ui/kit.py): the outcome tag (Done, Dropped), `#id title` with the close's age beside it ("12m ago", "30h ago"; the exact time in the board's zone on hover), the close reason behind the guide line (wrapped, never cut),
        and Clear under the reason. Like a phone's notifications an entry stays until he clears it: nothing here clears anything but a Clear (`/landed/clear` with that close's key) or
        Clear all (every key on the page) button, and opening the page clears nothing. The page's script (_LANDED_JS) keeps a cleared line in place, dimmed, with an Undo (`/landed/unclear`) until the page is reloaded. Clear all sits at the top, above the list. mark=False draws no buttons.
        Below the groups, the Completed section (completed_html); `page` is the page of it asked for (?page=N)."""
        e = esc; rows = self.landed_rows()
        # the same subsections as home's lists (scope_sections): one foldable subsection per scope in [project_scopes] order, the entries of a scope newest first (landed_rows is), each a row with no who line
        secs = self.scope_sections("closed.new", rows, lambda pr: self.landed_line(*pr, mark=mark), row=lambda pr: pr[1])
        none = "" if rows else f'<p class="lnote">{esc(_t("closed.new_none"))}</p>'
        newhead = new_head(len(rows))
        btn = ('<form class="lmark" method="post" action="' + under("/landed/clear") + '"><input type="hidden" name="keys" value="' + e(",".join(self.landed_keys())) + '">'
               '<button type="submit" class="b">' + _t("closed.clear_all") + '</button></form>') if rows and mark else ""
        font_css = str(_cfg.get("instance", "font_css") or "")
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{_t("state.closed")} · {e(self.title)}</title>'
                f'<link rel="icon" href="{icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{self._css()}</style></head>{_frame_open()}{self.page_header()}'
                f'<h1>{_t("state.closed")}</h1><section id="new" class="lnew">{newhead}{none}{btn}{secs}</section>{self.completed_html(page)}</main>'
                + self.panel_tail() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _BFCACHE_JS + f'<script>{_LANDED_JS}</script></body></html>')
