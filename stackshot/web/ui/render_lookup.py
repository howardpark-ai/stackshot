"""ui/render_lookup.py — the board's names and small lookups: the movers and sessions, the mentions and the Markdown lines, a project's labels and anchors, the History's tags. LookupMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import datetime
import html as H
import re
from stackshot.anchors.anchors import KINDS as _KIND, hub_of as _hub_of
from stackshot.model import actor_names as _actors
from stackshot.web.ui import item_words as _words
from stackshot.web.ui.render_text import _LINK_OR_CODE, _cmd_blocks, ago, anchor_key, badge, esc, esc_dq, linkify, md_block, md_inline, when_words
from stackshot.core import board_fields as _bf
from stackshot.core import config as _cfg, datewords as _datewords, members as _members, front_pick as _fp
from stackshot.fleet import fleet as _fleet, sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.web import board_home as _board_home, home as _home, i18n as _i18n
from stackshot.service import member_scope as _scope
from stackshot.model import item_project as _iproj, josa as _josa, model as _model, said as _said, step_commands as _sc, work as _work
from stackshot.projects import projects as _prj
from stackshot.router import routing as _routing
from stackshot.web.i18n import t as _t
from stackshot.waits import waiting as _wt
from stackshot.web.ui.render_state import after_open, clean_anchor_entries, due_of, hold_at, hold_by, hold_set_of, hold_whys, is_held, item_href, num, proj_key, rid, shown, wake_of
from stackshot.web.ui.render_parts import NO_AGENT, _AFLAG, _BOARD_MENTION, _KIND_ORDER, _MSKIP


def _links() -> bool:
    """Whether what is drawn now may link a session's view (member_scope.opens_sessions; board_home.links_open for a reader no viewer names)."""
    return _board_home.links_open() or _scope.opens_sessions(_board_home.viewer())


class LookupMixin:
    """Names and lookups: Board's methods, moved here unchanged (render.py)."""
    # ---------------- the model ----------------
    def basis_due(self):
        """Is today the weekday the head lists the waits that stand on a real-world date ([waiting] basis_weekday, Monday when unset; -1 every day)?"""
        wd = _wt.basis_weekday()
        return wd == -1 or self.now.weekday() == wd

    def mover_name(self, who):
        """A session mover as the Owner field names it (sess_of: a transcript id or a cse_ id → the session's name); an id that does not resolve stays as it is."""
        try: return str((self.sess_of(who) or {}).get("name") or who)
        except Exception: return str(who)
    def sess_of(self, owner, owner_name=""):
        """`_sess_row`, without the session's address for a viewer who may open no session (member_scope.opens_sessions)."""
        x = self._sess_row(owner, owner_name)
        return {**x, "url": ""} if x and x.get("url") and not _links() else x
    def _sess_row(self, owner, owner_name=""):
        """Resolve an item's owner (session id, or a legacy name) to {id, kind, name, url, machine}."""
        o = str(owner or "")
        if not o: return None
        if o.startswith("cse_"):     # cloud session: its claude.ai title and link from the CLI's own lookup (cloud.py);
            from stackshot.core import cloud as _cloud   # a chat's workspace opens as the chat and keeps the name the session gave
            ci = _cloud.info(o)
            return {"id": o, "kind": "cloud", "name": ci["title"] or owner_name or o, "url": ci["url"], "machine": "c"}
        sid = _sr.resolve(o)
        if sid:                      # the fleet tool's registry knows the session (step B): its name now, on the object of its present transcript
            nm = _sr.display_name(sid) or o
            best = None
            for t in _sr.transcripts(sid):
                x = self.sess.get(t)
                if x is not None and (best is None or (_fleet.running(x), str(x.get("seen", ""))) >= (_fleet.running(best), str(best.get("seen", "")))): best = x
            base = best or self.sess.get("name:" + nm) or {"id": sid, "kind": "pane", "name": nm, "url": "", "machine": ""}
            return {**base, "name": nm}
        if o in self.sess: return self.sess[o]
        if "name:" + o in self.sess: return self.sess["name:" + o]
        return {"id": o if len(o) >= 32 else "", "kind": "pane", "name": owner_name or o, "url": "", "machine": ""}
    # A session name on the web pages links to that session's view in the fleet tool's web UI (link
    # the board and the fleet tool both ways, so on a phone one tap takes the owner from an item to its session; Remote
    # Control is not relied on, so the name no longer opens the url the fleet tool's store gives, which board.md and the brief keep). The link is
    # by permanent id, [client] session_view with {id} (the name, url-quoted, in {name}; a session the registry does not resolve is linked by its name), read at use (a reload is live), and only while the session holding that name
    # has a live pane by fleet's one rule (present: running, or relaunching within the grace; the name's row is the running
    # one first, else the latest gone, __init__). A name with no live pane, a cloud session's included, stays plain text.
    # Every place that shows a session name draws it here, inline mentions too; the view is another site, so it opens in a new
    # tab, which the installed app's click handler (_APP_HEAD) leaves outside the app window.
    def sess_href(self, name) -> str:
        """The fleet tool's view of the session named `name` ([client] session_view) when it has a live pane and the page's viewer may open it (member_scope.opens_sessions), else ""."""
        return LookupMixin._pane_href(self, name) if _links() else ""
    def _pane_href(self, name) -> str:
        """sess_href before the viewer is asked about: the same for everyone, so what the Board keeps (`_mention_rx`) is built on it."""
        tpl, n = str(_cfg.get("client", "session_view") or ""), str(name or "")
        x = self.sess.get("name:" + n) if n else None
        if not tpl or not x or x.get("kind") != "pane" or not _fleet.present(x): return ""
        return _sr.session_link(n, tpl)[0]
    def sess_html(self, name, label=None, cls="", title=None, arrow=False, inner=None) -> str:
        """A session name as HTML: a link to its view (sess_href) when it has a live pane, else the text. label = the words shown
        (default the name; "a/name" or a "-main" suffix on the index), escaped here; inner = HTML already escaped, in its place.
        cls goes on the link or on a <span> around the text; title on the link (default "open this session in <[fleet] tool_name>",
        "open this session's view" when that is unset), and on the span only when given."""
        body = inner if inner is not None else esc(name if label is None else label)
        u = self.sess_href(name); c = f' class="{esc(cls)}"' if cls else ""
        tool = _cfg.fleet_tool(); lt = title or (_t("link.session_in", tool=tool) if tool else _t("link.session_view"))
        if u: return (f'<a{c} href="{esc(u)}" target="_blank" rel="noopener" title="{esc_dq(lt)}">'
                      f'{body}{" ↗" if arrow else ""}</a>')
        t = f' title="{esc_dq(title)}"' if title else ""
        return f'<span{c}{t}>{body}</span>' if cls or title else body
    def _mention_rx(self):
        """The one regex Board.mentions runs, built on first use and kept for the Board's life (a Board is one load): _MSKIP,
        else a word-bounded mention, a hyphen counting as part of the word (alpha is not found inside alpha-main).
        A mention is a known session name with a link (longest first) or an id-shaped token, board#N and
        board-tmp-<machine>#3 among them (matched first); whether that token is an item is a lookup in the id map, so nothing
        is linked for looking like an id. Machine names stay plain: not sessions."""
        if getattr(self, "_mrx", None) is None:
            mach = set(self.fleet.values())
            self._mids = {r["gid"]: r for r in self.rows}                                      # open, on hold and completed
            self._mnames = {k[5:] for k in self.sess if k.startswith("name:") and k[5:] not in mach
                            and self._pane_href(k[5:])}   # the names with a live pane: each is drawn by sess_html, a link for who may open it
            alt = "".join(re.escape(n) + "|" for n in sorted(self._mnames, key=len, reverse=True))
            self._mrx = re.compile(_MSKIP + r"|(?<![\w-])(?P<m>" + _BOARD_MENTION.replace("<B>", _gh.text_word()) + "|" + alt + r"[a-z]\d+)(?![\w-]|\.\d)", re.S)
        return self._mrx
    def mentions(self, h, own=""):
        """Escaped HTML → the same, with every inline mention of a board item or a session linked:
        an item id to its page,
        a session name to its view (sess_html), both in a new tab as the board's own id and session links open. Never inside
        a link, code, a tag or an entity; `own` (an item page's own id) stays plain. A session with no live pane stays text."""
        def _m(m):
            t = m.group("m")
            if not t: return m.group(0)
            if t in self._mnames: return self.sess_html(t, inner=t)
            g = _gh.norm(t) if "#" in t else t   # → g7, board-tmp-<machine>#3 → l3 (another machine's: no item)
            r = self._mids.get(g)
            if r is None or g == own: return t
            return f'<a href="{item_href(r)}" target="_blank" rel="noopener" title="{esc(self.titled(r))}">{esc(shown(g))}</a>'
        return self._mention_rx().sub(_m, h)
    def linkify(self, text, own=""): return self.mentions(linkify(_words.tr(text)), own)   # free text a session wrote → HTML, mentions linked (in Korean where the item drawn has it: item_words)
    def md_html(self, text, own=""):
        """Item text (a description, a comment in the History) → HTML as the safe markdown subset (md_block), then the mentions pass:
        an item id and a live session name become links in the text only, never inside a link, code or a tag."""
        return self.mentions(md_block(_words.tr(text)), own)
    def md_line(self, text, own=""):
        """One line (a Next step) → inline HTML (md_inline), mentions linked."""
        return self.mentions(md_inline(_words.tr(text)), own)
    def cmd_step(self, x, own="", fmt=None):
        """A Next step addressed to the owner ("<owner>: in PowerShell run `ssh …`"): each backticked box (a command, or a value he is told to paste: _sc.span_kind, the one rule every step is read by; a label, a name to
        click such as `sala gate` and a lone word stay inline) leaves the line for its own block with a copy button (an inline shell command is hard to copy, so it sits in an isolated code block). fmt turns the
        rest of the line into HTML (default linkify; the item page passes md_line, the markdown subset)."""
        fmt = fmt or self.linkify
        def kind(m):      # code inside a link's label is the label's; this line is addressed to him, so a span with a space that the line asks him to run (_sc.asks_to_run) is a command even when it reads as none (`a b`)
            if m.group(3) is None: return "text"
            k = _sc.span_kind(m.group(3), x[:m.start()], x[m.end():])
            said = re.sub(opener, "", x[:m.start()])      # a place phrase opens the line after his name
            return "command" if k == "text" and " " in m.group(3).strip() and _sc.asks_to_run(m.group(3), said, x[m.end():]) else k
        opener = rf"\A\s*{re.escape(self._owner_name())}\b[^:`]*:"
        boxes = [(m, kind(m)) for m in _LINK_OR_CODE.finditer(x)] if re.match(rf"\s*{re.escape(self._owner_name())}\b", x) else []
        boxes = [(m, k) for m, k in boxes if k in ("command", "value")]
        if not boxes: return fmt(x, own)
        marks = {m.start(): (k, n) for n, (m, k) in enumerate(boxes, 1)}
        words = _home.box_words_for(x)
        line = _josa.replace(x, [(m.start(), m.end(), words(*marks[m.start()], len(boxes))) for m, _k in boxes])
        seen: list[bool] = [False]      # the line's one shell link, over its boxes
        return fmt(line, own) + "".join(_cmd_blocks([_sc.boxed(m.group(3), k)], seen, context=x, label=_t("home.copy_the", label=_t("home.value" if k == "value" else "home.command"))) for m, k in boxes)
    def due_badge(self, r):
        d = due_of(r)
        if not d: return ""
        left = (d - self.now.date()).days
        cls = "due"   # one color for every due date (no traffic-light coloring)
        return badge(_t("item.due_today" if left == 0 else "item.due_overdue" if left < 0 else "item.due_in", n=abs(left), md=f"{_datewords.numeric_day(d, self.now)} {_t(f'date.wd.{d.weekday()}')}"), cls)
    def _sess_obj(self, r): return self.sess_of(*self.mover_ref(r))
    def mover_ref(self, r):
        """The agent an item sits under on the board, as a (session ref, display name) pair: the session that moves it now (alive: its mover; waiting: the one who picks it up when the wait ends);
        an item the owner moves sits under its `then` agent. ("", "") for none: the creator is no one's agent (it stays a History fact, "created by")."""
        try:
            mod = r.get("_mod") or _model.derive(r, self.now.timestamp())
            if mod.state == _model.ALIVE:
                who = mod.then if _members.is_member(mod.mover) else mod.mover
            else:      # waiting: the one who picks it up when the wait ends; when the owner does, his `then`
                who = (mod.then if _members.is_member(mod.wait.mover) else mod.wait.mover) if mod.wait else ""
        except Exception: return ("", "")
        if not who or _members.is_member(who): return ("", "")
        return (who, "")
    def mover_word(self): return "mover"
    def lab(self, r):
        """The agent label an item is drawn under ("machine/name"); the no-agent group's name for an open item that sits under none; "" for a closed item with no session
        (a closed item has no mover, so there is nothing to name: the store letter "g" it used to return drew as a stray letter on the Completed rows)."""
        x = self.sess_of(*self.mover_ref(r))
        if not x: return NO_AGENT if r.get("status") != "completed" else ""
        return f"{x.get('machine') or r['L']}/{x.get('name') or x.get('id')}"
    def url(self, r):
        x = self._sess_obj(r); return (x or {}).get("url") or None
    def keeper_split(self, k, rs):
        """The project's keeper — its page's `session:` — as (label, url), and the owners of its open items who are not the
        keeper as {label: (url, [rows], short)} (the column shows the keeper, not every owner). A cloud or
        Cowork keeper is named by its items' owner_name."""
        sid = str((self.proj.get(k) or {}).get("session") or "")
        x = self.sess_of(sid) if sid else None
        st = (f"{x.get('machine') or '?'}/{x.get('name') or x.get('id')}", x.get("url") or "") if x else None
        sname, smach = str((x or {}).get("name") or ""), str((x or {}).get("machine") or "")
        others = {}                                    # label → (url, [rows], short): short = "-<suffix>" for an agent named <keeper>-<suffix>
        for r in rs:                                   # on the keeper's machine (the naming convention makes the suffix enough);
            o = self._sess_obj(r) or {}                # any other owner keeps its full label
            if x and ((o.get("id") and o.get("id") == x.get("id")) or (o.get("name") and o.get("name") == x.get("name"))): continue
            oname = str(o.get("name") or "")
            short = oname[len(sname):] if sname and oname.startswith(sname + "-") and len(oname) > len(sname) + 1 and str(o.get("machine") or r["L"]) == smach else ""
            others.setdefault(self.lab(r), (self.url(r), [], short))[1].append(r)
        return st, others
    def declared_agents(self, k):
        """The agents a hub page lists in its `agents:` line → {name: what it is for} (the keeper writes it, the
        board checks it against the open items and the live sessions)."""
        a = (self.proj.get(k) or {}).get("agents")
        return {str(n): str(m) for n, m in a.items()} if isinstance(a, dict) else {}
    def agent_roles(self, k):
        """The page's agents split by role → (front, back), each {name: one-line mandate}: front agents are the ones the owner
        talks to; background agents run out of his sight. The registry's `agents` holds every agent and `back_agents` the
        background ones (pages.py's reading of the page's nested `agents: background:` map); front = the
        rest. (The transitional "background:" mandate prefix went once every page had moved.)"""
        back = {str(n): str(m).strip() for n, m in ((self.proj.get(k) or {}).get("back_agents") or {}).items()}
        front = {n: m.strip() for n, m in self.declared_agents(k).items() if n not in back}
        return front, back
    def agent_live(self, name):
        """False when roles.json says sala lists no session of that name (its `live` flag is false) or lists it only as the old name of a renamed session (`renamed_to`: the agent is drawn under its new name);
        a name roles.json does not know, or a file written while sala could not be read, is shown."""
        n = str(name).split("/", 1)[-1]
        return n not in self.renamed and self.live_flags.get(n, True)
    def finished(self, k):
        """Is the project page `k` archived (retired): its `status:` word is one of [project_scopes] retired_statuses (the one rule the project picker and roles use)."""
        return bool(k) and _prj.page_status(self.proj.get(k) or {}) in _prj.retired_statuses()
    def is_hub(self, k):
        """A hub page splits its sessions into a keeper and agents: it lists them under `agents:` (background ones nested under `background:`)."""
        front, back = self.agent_roles(k)
        return bool(front or back)
    def lines(self, k, rs):
        return self._lines(k, rs)[1]
    def _lines(self, k, rs):
        """A project's lines on the index, each a session with the open items it owns (an agent is its own
        row with its items on it, instead of a hover): the keeper first, then the other owners by label.
        → [(label, url, short, is_agent, rows, flag, tip)]; short as in keeper_split(); with no keeper the owners are plain lines.
        When the hub page lists its agents (`agents:`), every listed agent has a line, with or without an open item, and the
        line says what does not match: flag "unlisted" = it owns an item here but the page does not list it; "no session" =
        the page lists it but no such session is known to the fleet. tip = the agent's one line of mandate from the page.
        Every session is listed, background agents too (board.md and brief read this); the index thins it in index_lines().
        On a hub row the page's keeper gets a line only while it owns an open item here or is a listed agent
        (retired name-line sessions were back on the index); with no pane it is flagged "no session"
        (a cloud keeper counts as live). Otherwise its line goes and the others keep their full labels.
        _lines → (has a name line first, the lines)."""
        st, others = self.keeper_split(k, rs)
        theirs = {id(r) for _u, g, _s in others.values() for r in g}
        front, back = self.agent_roles(k)
        decl = {**front, **back}; sname = st[0].split("/", 1)[-1] if st else ""; smach = st[0].split("/", 1)[0] if st else ""
        srows = [r for r in rs if id(r) not in theirs] if st else []      # the keeper's own items (keeper_split() left them out of others)
        sflag = ""
        if st and decl:                                                    # a hub row (agents listed): the keeper is no line of its own for nothing
            if not srows and sname not in decl:
                st, sname = None, ""                                       # dropped: no label is shortened against a line that is not shown (smach still names the machine of an unknown listed agent)
                others = {l: (u, g, "") for l, (u, g, _s) in others.items()}
            else:
                sx = self.sess.get("name:" + sname)
                sflag = "" if smach == "c" or (sx and _fleet.present(sx)) else "no session"
        out = [(st[0], st[1], "", False, srows, sflag, decl.get(sname, ""))] if st else []   # a keeper the page lists keeps its mandate
        rest, seen = [], set()
        pair = _bf.pair()      # the board's own agents are its members on every project: never "unlisted"
        for l, (u, g, short) in others.items():
            name = l.split("/", 1)[-1]; seen.add(name)
            rest.append((l, u, short, bool(st), g, "unlisted" if decl and name not in decl and name not in pair and l != NO_AGENT else "", decl.get(name, "")))
        for name, what in decl.items():                 # a listed agent with no open item still has its line
            if name in seen or name == sname: continue
            x = self.sess.get("name:" + name)
            l = f"{(x or {}).get('machine') or smach or '?'}/{name}"
            short = name[len(sname):] if sname and name.startswith(sname + "-") and (not x or str(x.get("machine") or "") == smach) else ""
            rest.append((l, (x or {}).get("url") or "", short, bool(st), [], "" if x and _fleet.present(x) else "no session", what))   # gone past the grace: not running
        return bool(st), out + sorted(rest, key=lambda t: t[0])
    def index_lines(self, k, rs):
        """The index's lines for a row: on a hub row the background agents leave the index, and come
        back dimmed with a tag ("background") only while they own an open item here, so drift shows; the page's keeper
        line is a front agent like the others (the project sessions were retired, so it carries no tag), as are
        the front agents and unlisted owners of lines(). A row that is not a hub is lines() unchanged.
        → [(label, url, short, is_agent, rows, flag, tip, tag)]; the first line shown carries its full label and leads
        the row (is_agent False); when every line is hidden, one empty line (label "")."""
        has_st, ls0 = self._lines(k, rs)
        ls = [x for x in ls0 if x[4] or self.agent_live(x[0])]      # an agent with no live session is not drawn, unless it owns an open item (that item stays on the index)
        has_st = has_st and bool(ls) and ls[0] is ls0[0]
        if not ls and ls0: return [("", "", "", False, [], "", "", "")]      # every line was hidden: the project's row still renders
        if not self.is_hub(k): return [(*x, "") for x in ls]
        _front, back = self.agent_roles(k)
        front = _fp.front_sorted([x for x in ls if x[0].split("/", 1)[-1] not in back], name=lambda x: x[0])   # the -main agent leads: the owner's point of contact
        out = [(*x, "") for x in front] + [(*x, "background") for x in ls if x[0].split("/", 1)[-1] in back and x[4]]
        if not out: return [("", "", "", False, [], "", "", "")]
        lead_st = has_st and out[0][:2] == ls[0][:2]            # the suffixes are the keeper's: they read right only under its own line
        l, u, _short, _ag, g, flag, tip, tag = out[0]
        return [(l, u, "", False, g, flag, tip, tag)] + [(a, b, sh if lead_st else "", has_st, *z) for a, b, sh, _ag, *z in out[1:]]
    def proj_state(self, r):
        """→ (key, registry info or None). The "page older than item" badge is gone: the server's page-debt
        ledger is the one freshness signal, and the badge cost a git log per project per render."""
        k = proj_key(r)
        return k, (self.proj.get(k) if k else None)
    def row_of(self, k):
        """The board row a page key rolls up to: itself or the nearest ancestor with `board_row: true`, else its hub page: the
        page a `hub:` line in its chain names (ops/hub sits on the hub project's row, with its keeper and
        agents), else the top-level page."""
        if not k: return ""
        parts = k.split("/")
        for n in range(len(parts), 2, -1):
            cand = "/".join(parts[:n])
            if (self.proj.get(cand) or {}).get("board_row"): return cand
        return _hub_of(k, self.proj)
    def proj_label(self, k):
        """An item's project as the card says it: the scope and the row's name, then the sub-page's when the item sits below the row, with plain
        slashes ("ops/hub/sharing/sub-page", "home/general")."""
        row = self.row_of(k)
        if row == k: return self.proj_title(k)
        return f"{self.proj_title(row)}/{self.sub_title(k, row)}"
    def sub_title(self, k, row):
        """A sub-page's name below its row: an unnamed sub-page is named by its path below the row ("alpha-ops/notes",
        not "alpha-ops/alpha-ops/notes"); a page on another project's row through `hub:`
        keeps its own name. The card's project label and the project page's sub-page badge. No scope: the row's name in front of it has one."""
        return (self.proj.get(k) or {}).get("name") or (k[len(row) + 1:] if k.startswith(row + "/") else self.proj_name(k))
    def proj_name(self, k):
        """The project's name without its scope: the page's `name:`, else the slug — never the long title."""
        info = self.proj.get(k) or {}
        return info.get("name") or (k.split("/", 1)[1] if "/" in k else k) or _t("item.no_project")
    def proj_title(self, k):
        """The name the board shows for a project: its scope, a slash and its name ("ops/general", "home/general", "work/General"; projects.scoped_name). Made here,
        at display time, from the page key and the page's own lines: the `display-name:` line, the session names and the keys are never changed. An instance with
        a single scope shows the plain name."""
        return _prj.scoped_name(self.label_scope(k), self.proj_name(k))
    def label_scope(self, k):
        """The scope word in front of a project's name (projects.label_scope), read once per key for the draw; "" for no key, a key that is no page, or a single-scope instance."""
        if not k or k not in self.proj: return ""
        c = self.__dict__.setdefault("_lscope", {})
        if k not in c:
            ids, mk = self.id_marks()
            c[k] = _prj.label_scope(k, self.proj.get(k) or {}, self.proj, ids, mk)
        return c[k]
    def id_marks(self):
        """(key → id, the marks) of the id file, read once for the draw; {} for the ids of a damaged file, where the registry's own copy of the id answers."""
        if "_lscope_id" not in self.__dict__:
            try: ids = _prj.ids_by_key()
            except ValueError: ids = {}
            self.__dict__["_lscope_id"] = (ids, _prj.marks())
        return self.__dict__["_lscope_id"]
    def proj_mirror(self, k):
        return (self.proj.get(k) or {}).get("mirror") or ""
    def proj_scope(self, k):
        _SC_DEFAULT, _SC_ORG, _SC_TAG, _SC_PRE = self._sc
        info = self.proj.get(k) or {}
        if not k: return _SC_DEFAULT
        org = str(info.get("org") or "").lower()
        if org in _SC_ORG: return _SC_ORG[org]
        tags = info.get("tags") or []
        if isinstance(tags, str): tags = [tags]
        for t in tags:
            if str(t).lower() in _SC_TAG: return _SC_TAG[str(t).lower()]
        for pre, sc in _SC_PRE.items():
            if k.startswith(pre): return sc
        return _SC_DEFAULT
    def stamp(self, t, cls="", quiet=False, label=""):
        """HTML: a time shown as its age (">21h ago" when it only marks the start of a silence), the full time in an instant CSS
        tooltip (a native title waits ~1 s); the page script keeps the age current. title="" stops a card's own title popping up.
        `label` (an age.label.* key) says what the age counts, "in the release queue for 11m": the text is that template's, and data-l names it so the script's redraw says the same."""
        s_ = (self.now - t).total_seconds()
        at = f"{t:%Y-%m-%d %H:%M} {_cfg.tz_abbr(t)}"
        text = esc(_i18n.fmt_label(label, s_)) if label else _i18n.fmt_age(s_, quiet=True) if quiet else ago(s_)
        lbl = f' data-l="{label}"' if label else ""
        return (f'<span class="tip{" " + cls if cls else ""}" data-ts="{int(t.timestamp())}"{" data-q" if quiet else ""}{lbl} '
                f'data-tip="{esc(_t("item.when.no_change_since", when=at) if quiet else at)}" title="">{text}</span>')
    def anchor_entries(self, page):
        """One page's anchors from the anchors file, as clean dicts (clean_anchor_entries)."""
        return clean_anchor_entries(self.anchors.get(page))
    def _when(self, st, added=None):
        """HTML (already escaped): the anchor's last activity as a stamp (anchor-hub reads it from the source at first sight);
        none known (a source it cannot read) → ">age ago", counted from the later of the anchor's addition and
        the start of anchor-hub's unbroken change record."""
        u = st.get("unreadable")
        if u:       # the hub asked the source and was refused: no notice can come from it
            return f'<span class="aflag" title="{H.escape(_t("item.when.unreadable_tip", since=str(u.get("since")), tz=_cfg.tz_abbr(), why=str(u.get("why"))), quote=True)}">{esc(_t("item.when.unreadable"))}</span>'
        when = esc(_t("item.when.quiet"))
        if st.get("last"):
            try: when = self.stamp(datetime.datetime.strptime(st["last"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.now.tzinfo))
            except Exception: when = H.escape(str(st["last"]))
        else:
            try: ad = datetime.datetime.fromtimestamp(float(added), self.now.tzinfo) if added else None
            except (TypeError, ValueError, OverflowError, OSError): ad = None      # an `added` that is no time shows nothing
            since = [x for x in (self.anchor_since, ad) if x]
            if since: when = self.stamp(max(since), quiet=True)
        if st.get("mode") == "poll": when += esc(_t("item.when.poll"))
        return when
    def anchor_row(self, e):
        """One anchor entry as the lists draw it: (kind, (name, url, when, scope, hot)): the name and link anchor-hub knows it by, the stamp of its last activity, the items it is about, whether it moved in the last day."""
        from stackshot.anchors import anchors as _anc
        u = str(e.get("url") or ""); base, _frag = _anc.split_fragment(u)
        key = anchor_key(base); st = self.anchor_status.get(key, {}) if key else {}
        kind = _KIND.get((key or "").split(":", 1)[0], "Link")
        name = st.get("title") or st.get("label") or (key or base); url = st.get("url") or (base if base.startswith("http") else "")
        scope = "project-wide" if not e.get("items") else ", ".join(e["items"])
        hot = False
        try:
            hot = bool(st.get("last")) and (self.now - datetime.datetime.strptime(st["last"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.now.tzinfo)).total_seconds() < 86400
        except Exception:
            hot = False
        return kind, (name, url, self._when(st, e.get("added")), scope, hot)
    def proj_anchor_groups(self, k):
        """A project's anchors grouped by type, in a fixed order (one row per type, one chip per type that
        opens the list). → [(kind, [(name, url, when, scope, hot)], any_hot)]."""
        groups = {}
        seen = set()
        for e in [e for page in (self.group.get(k) or [k]) for e in self.anchor_entries(page)]:   # the row and every page under it
            if (str(e.get("url")), tuple(e.get("items") or ())) in seen: continue
            seen.add((str(e.get("url")), tuple(e.get("items") or ())))
            kind, row = self.anchor_row(e)
            groups.setdefault(kind, []).append(row)
        return [(kind, groups[kind], any(x[4] for x in groups[kind])) for kind in _KIND_ORDER if kind in groups]

    def routing_counts(self, k):
        """The row's last 24 hours from the routing log, over every page that rolls up to it."""
        return _routing.counts(self.group.get(k) or [k], now=self.now.timestamp(), wait=60.0 * float(_cfg.get("pilot", "waiting_minutes") or 60))
    def watch(self, k):
        """The row's watch state (a green / yellow / red icon showing status health;
        mapping by the project's main agent), or None for the no-project row. → (state, the detail lines). Precedence bad > wait > ok > none:
        bad = an anchor anchor-hub cannot read;
        wait = a notice unruled past [pilot] waiting_minutes; ok = something watched and all of it heard and ruled;
        none = no anchors and nothing in the log. The counts go in the overlay, one per line, not in the cell. anchor-hub itself being down is the
        Machines panel's, not this column's: it blinds every row at once."""
        from stackshot.anchors import anchors as _anc
        if not k: return None
        c = self.routing_counts(k); keys = self.group.get(k) or [k]
        n_anch = sum(len(self.anchor_entries(p)) for p in keys)
        bad = sum(1 for p in keys for e in self.anchor_entries(p)
                  if (self.anchor_status.get(anchor_key(_anc.split_fragment(str(e.get("url") or ""))[0]) or "") or {}).get("unreadable"))
        mins = lambda key, d: int(float(_cfg.get("pilot", key) or d))
        span = lambda m: "an hour" if m == 60 else f"{m // 60} hours" if m % 60 == 0 else f"{m} minutes"
        pl = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
        state = ("bad" if bad else "wait" if c["waiting"] else "ok" if (n_anch or c["in"] or c["pending"]) else "none")
        parts = [pl(n_anch, "anchor") + " watched" + (f", {bad} unreadable by the anchors service" if bad else ""),
                 pl(c["in"], "notice") + " in the last 24 hours"]
        if c["waiting"] > 0: parts.append(f"{c['waiting']} unruled past {span(mins('waiting_minutes', 60))}")
        return state, parts
    def sessions_html(self, k):
        """The project page's Sessions section → (count, HTML): every session of the row, in groups —
        Agents (the page's name line among them, the -main agent first), Background agents on a hub page; one group "Session"
        otherwise. Each line: the name (linked to its view while it has a live pane, sess_html), the machine, the flags the index uses,
        the open items it owns here (links to the board) and its mandate. The open items are the row's, sub-pages rolled up as on the index."""
        rs = self.by_proj.get(k, []) if k in self.group else [r for r in self.needs + self.agent + self.held if proj_key(r) == k or proj_key(r).startswith(k + "/")]
        ls = [x for x in self._lines(k, rs)[1] if self.agent_live(x[0])]      # an agent with no live session is not drawn (roles.json's live flag)
        e = lambda x: H.escape(str(x), quote=True)
        def li(l, _u, g, flag, tip):   # _u: the store's link (board.md's); the name links to its view
            mach, nm = l.split("/", 1) if "/" in l else ("", l)
            where = "" if mach in ("", "?") else (_t("sessions.cloud") if mach == "c" else self.fleet.get(mach) or mach)
            name = self.sess_html(nm)
            ids = ", ".join(f'<a href="{item_href(r)}">{e(rid(r))}</a>' for r in sorted(g, key=lambda r: (r["L"], num(r))))
            return (f'<li><span class="sn">{name}</span>' + (f' <span class="dim">· {e(where)}</span>' if where else "")
                    + (f' <span class="aflag" title="{e(_t(_AFLAG[flag][1]))}">{e(_t(_AFLAG[flag][0]))}</span>' if flag else "")
                    + (f' <span class="own">{_t("sessions.owns", ids=ids)}</span>' if ids else "")
                    + (f'<span class="mand">{self.mentions(e(tip))}</span>' if tip else "") + '</li>')   # the page's mandate words: mentions linked
        if self.is_hub(k):
            _front, back = self.agent_roles(k)
            groups = [(_t("sessions.agents"), _fp.front_sorted([x for x in ls if x[0].split("/", 1)[-1] not in back], name=lambda x: x[0])),
                      (_t("sessions.background"), [x for x in ls if x[0].split("/", 1)[-1] in back])]
        else:
            groups = [(_t("sessions.session"), ls)]
        body = "".join(f'<h3 class="sgrp">{e(t)}</h3><ul class="alist slist">' + "".join(li(x[0], x[1], x[4], x[5], x[6]) for x in xs) + '</ul>'
                       for t, xs in groups if xs)
        if body and self.finished(k): body = f'<details class="archived"><summary>{_t("page.archived")}</summary>{body}</details>'       # an archived project's agents sit in a group that starts closed
        return len(ls), body
    def when(self, ts, clock=True):
        """"Mon Mar 2nd 20:00" (clock=False: "Mon Mar 2nd"): the rulebook's form for a date a person reads, in the board's zone.
        ts = epoch seconds, a datetime, or a date (a date has no clock)."""
        if isinstance(ts, datetime.datetime): t = ts.astimezone(self.now.tzinfo)
        elif isinstance(ts, datetime.date): t, clock = ts, False
        else: t = datetime.datetime.fromtimestamp(float(ts), self.now.tzinfo)
        return when_words(t, clock, self.now)
    def arrival_when(self, ts):
        """When a line of a wait on a list arrived, as `when` says it; "" for a time no date can show (the stored shape keeps those out, this keeps a page whole whatever it is handed)."""
        try: return self.when(ts)
        except (ValueError, OverflowError, OSError, TypeError): return ""
    def span_words(self, a, b):
        """A span of time for a History line that folds several writes: "Tue Nov 10th 08:31 – 09:39" (the second time alone when it is the same day), the board's zone."""
        ta, tb = (datetime.datetime.fromtimestamp(float(x), self.now.tzinfo) for x in (a, b))
        return self.when(a) if (ta.hour, ta.minute, ta.date()) == (tb.hour, tb.minute, tb.date()) else f"{self.when(a)} – {tb:%H:%M}" if ta.date() == tb.date() else f"{self.when(a)} – {self.when(b)}"
    def new_hold_words(self, r):
        """A new hold's words for the briefings: "set by my-x Sat Mar 21st 09:00 · wake Mon Mar 23rd · parked for after board#N",
        or "… · nothing holds it now" when no open after, recycle, needs external or item-scoped anchor holds it."""
        h, w = hold_set_of(r), wake_of(r)
        why = hold_whys(r, self.scoped_urls(r["gid"]), self.after_words(r))
        return " · ".join([f"set by {hold_by(r) or 'unknown'} {self.when(hold_at(r))}", f"wake {self.when(w)}" if w else "no wake date", "parked for " + ", ".join(why) if why else "nothing holds it now"])
    def after_words(self, r):
        """"after board#N" (several: "after board#N, board#M"): the open items an item waits on, "" when none."""
        a = after_open(r)
        return ("after " + ", ".join(shown(g) for g in a)) if a else ""
    def hold_tip(self, r):
        """A parked item's words for a tooltip or a list: "parked · wakes Fri Mar 6th 12:00", "parked · no wake date", or for an
        item that waits on another "after board#N · until it closes" (both when both)."""
        w = wake_of(r); parts = []
        if is_held(r): parts.append("parked · " + (f"wakes {self.when(w)}" if w else "no wake date"))
        if after_open(r): parts.append(self.after_words(r) + " · until it closes")
        return " · ".join(parts)
    def md_hold(self, r):
        """board.md's mark on a parked item: "parked, wake Thu Mar 12th 09:30", "parked, no wake date", or "after board#N"."""
        w = wake_of(r); parts = []
        if is_held(r): parts.append("parked, " + (f"wake {self.when(w)}" if w else "no wake date"))
        if after_open(r): parts.append(self.after_words(r))
        return "; ".join(parts)
    # ---------------- step statuses: what is in motion on an item ----------------
    def work_prefix(self, r):
        """The keeper whose prefix an agent's name drops on a row (work.short_agent: my-engineer → engineer): the
        `session:` of the item's board row page, else of its own page."""
        k = proj_key(r); row = self.row_of(k) if k else ""
        return str((self.proj.get(row) or self.proj.get(k) or {}).get("session") or "")
    def work_row(self, r):
        """A row's words for the work in progress on an item, as HTML: "engineer: migrating · board: answer box +1" (at most two
        step statuses, the agent's short name in bold, the other open ones counted); "" with nothing in progress. The title lists every open status."""
        shown, more = _work.row_parts(r["metadata"], self.work_prefix(r))
        if not shown: return ""
        tip = " · ".join(f"{l['text']} — {l['state']}" + (f" ({_work.agent_name(l['agent'])})" if l["agent"] else "") for l in _work.open_lines(r["metadata"]))
        body = " · ".join((f"<b>{esc(a)}</b>: " if a else "") + esc(t) for a, t in shown) + (f' <span class="dim">+{more}</span>' if more > 0 else "")
        return f' <span class="iwork" title="{esc(tip)}">{body}</span>'
    def work_html(self, r):
        """The old Work field of the sidebar, for an item that still carries the old `work` list (read-compat: a closed item keeps the list it was closed with; the lines live on the steps
        otherwise and the field is not drawn): every line with its state, its agent and when it last changed; "" with none."""
        ls = _work.legacy_lines(r["metadata"])
        if not ls: return ""
        rank = {"in progress": 0, "assigned": 1, "defined": 2, "done": 3}
        e = esc; L = lambda x: self.mentions(e(_words.tr(x)), r["gid"])
        items = "".join(f'<li class="w-{e(l["state"].replace(" ", "-"))}"><span class="wtext">{L(l["text"])}</span>{badge(l["state"], "w-" + l["state"].replace(" ", "-"))}'
                        + (f'<span class="wagent">{L(_actors.label(_work.agent_name(l["agent"])))}</span>' if l["agent"] and _actors.label(_work.agent_name(l["agent"])) else "") + (f'<span class="dim">· {e(self.when(l["ts"]))}</span>' if l["ts"] else "") + '</li>'
                        for l in sorted(ls, key=lambda l: rank.get(l["state"], 4)))
        return f'<dt>{esc(_t("item.work"))} <span class="count">{len(ls)}</span></dt><dd><ul class="iwork">{items}</ul></dd>'
    # ---------------- the trailers: his words on an item ----------------
    def said_tag(self, r, n, tag, who="", checked=True):
        """The History's tag for one of his recorded words, on the line of the write that recorded them: "Acked-by the owner",
        reading "Acked-by the owner · unchecked" itself when the transcript could not be read. It expands (a details element) to the
        quote, the session he said it in (linked like other session names), the message's time in the board's zone, and whether
        it was checked. Anchored said-<n> (the entry's position on the item), where the issue's trailer link lands."""
        e = esc
        ents = _said.entries_of(r["metadata"]); ent = ents[n - 1] if 0 < n <= len(ents) else None
        if ent is not None: checked = ent["checked"]
        base = f"{tag} {who or self._owner_name()}"
        label = base if checked else _t("said.label_unchecked", label=base)
        summary = f'<summary>{badge(label, "said" + ("" if checked else " unchecked"))}</summary>'
        if ent is None:
            return f'<details class="said" id="{e(_said.anchor(n))}">{summary}<div class="sbody"><span class="dim">{_t("said.no_record")}</span></div></details>'
        when = f' · {e(self.when(ent["ts"]))}' if ent["ts"] else ""
        chk = _t("said.checked") if checked else (_t("said.unchecked_why", why=e(ent["why"])) if ent.get("why") else _t("said.unchecked"))
        return (f'<details class="said" id="{e(_said.anchor(n))}">{summary}<div class="sbody"><blockquote>{e(ent["quote"])}</blockquote>'
                f'<span class="smeta">{_t("said.meta_bare", owner=e(self._owner_name()), when=when, chk=chk)}</span></div></details>')
    def words_language(self, ref):
        """The language the project of the item `ref` (its row, or its board id) is marked with, "" for none or an item the board does not hold."""
        try:
            return _iproj.language_of((ref if isinstance(ref, dict) else self.item(ref))["metadata"])
        except (KeyError, TypeError, ValueError):
            return ""
