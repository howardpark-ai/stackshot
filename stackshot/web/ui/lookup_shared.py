"""The names and lookups the two renderers share: the mover and its session's address, a project's title, label, agents and scope. web/render.py (board.md and the brief) and ui/render_lookup.py (the pages) both
build their Board on this class. A method that calls a helper each renderer keeps for itself stays with that renderer; a self.<name> call here reaches the renderer's own."""
from stackshot.core import board_fields as _bf, config as _cfg, members as _members
from stackshot.fleet import fleet as _fleet, sessions_registry as _sr
from stackshot.model import model as _model, said_wait as _saidwait
from stackshot.projects import projects as _prj
from stackshot.router import routing as _routing
from stackshot.waits import waiting as _wt
from stackshot.web.ui.state_shared import after_open, clean_anchor_entries, proj_key, shown
from stackshot.web.ui.text_shared import anchor_key

NO_AGENT = "no agent"      # D7: the group of an open item that sits under no agent (it is the owner's and its `then` names none)


class SharedLookups:
    """Board's methods, moved here unchanged."""
    def basis_due(self):
        """Is today the weekday the head lists the waits that stand on a real-world date ([waiting] basis_weekday, Monday when unset; -1 every day)?"""
        wd = _wt.basis_weekday()
        return wd == -1 or self.now.weekday() == wd

    def mover_name(self, who):
        """A session mover as the Owner field names it (sess_of: a transcript id or a cse_ id → the session's name); an id that does not resolve stays as it is."""
        try: return str((self.sess_of(who) or {}).get("name") or who)
        except Exception: return str(who)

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

    def lines(self, k, rs):
        return self._lines(k, rs)[1]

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

    def proj_title(self, k):
        """The name the board shows for a project: its scope, a slash and its name ("ops/general", "home/general", "work/General"; projects.scoped_name). Made here,
        at display time, from the page key and the page's own lines: the `display-name:` line, the session names and the keys are never changed. An instance with
        a single scope shows the plain name."""
        return _prj.scoped_name(self.label_scope(k), self.proj_name(k))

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

    def routing_counts(self, k):
        """The row's last 24 hours from the routing log, over every page that rolls up to it."""
        return _routing.counts(self.group.get(k) or [k], now=self.now.timestamp(), wait=60.0 * float(_cfg.get("pilot", "waiting_minutes") or 60))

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
    sess_of = _sess_row      # the pages' Board overrides it, and sess_href, with what their viewer may see
    def _pane_href(self, name) -> str:
        """The fleet tool's view of the session named `name` ([client] session_view) when it has a live pane, else "". The same for every viewer, so what the pages' Board keeps (`_mention_rx`) is built on it."""
        tpl, n = str(_cfg.get("client", "session_view") or ""), str(name or "")
        x = self.sess.get("name:" + n) if n else None
        if not tpl or not x or x.get("kind") != "pane" or not _fleet.present(x): return ""
        return _sr.session_link(n, tpl)[0]
    sess_href = _pane_href
    def lab(self, r):
        """The agent label an item is drawn under ("machine/name"); the no-agent group's name for an open item that sits under none; "" for a closed item with no session
        (a closed item has no mover, so there is nothing to name: the store letter "g" it used to return drew as a stray letter on the Completed rows)."""
        x = self.sess_of(*self.mover_ref(r))
        if not x: return NO_AGENT if r.get("status") != "completed" else ""
        return f"{x.get('machine') or r['L']}/{x.get('name') or x.get('id')}"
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
    def proj_state(self, r):
        """→ (key, registry info or None). The "page older than item" badge is gone: the server's page-debt
        ledger is the one freshness signal, and the badge cost a git log per project per render."""
        k = proj_key(r)
        return k, (self.proj.get(k) if k else None)
    def anchor_entries(self, page):
        """One page's anchors from the anchors file, as clean dicts (clean_anchor_entries)."""
        return clean_anchor_entries(self.anchors.get(page))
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
    def after_words(self, r):
        """"after board#N" (several: "after board#N, board#M"): the open items an item waits on, "" when none."""
        a = after_open(r)
        return ("after " + ", ".join(shown(g) for g in a)) if a else ""
    def base_mod(self, r):
        """The item as the model reads it (model.derive: the stored model fields, else today's fields), once per row, before the queue rule."""
        m = r.get("_base")
        if m is None:
            m = r["_base"] = _saidwait.overlay(r, _model.view(r, _model.derive(r, self.now.timestamp(), after_open=after_open, anchored=lambda it: str(it["gid"]) in self.scoped_urls()), self.now.timestamp(), after_open))      # a doing item whose wake is far out with every step dated reads as waiting
        return m
