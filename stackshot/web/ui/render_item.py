"""ui/render_item.py — the item page: its History and log, the answer, files, Sent blocks, the owner and mover rows, the page itself and its wait and more blocks. ItemMixin is one of the mixins of Board (render.py): its methods are moved here unchanged and read the module-level helpers this module imports."""
import datetime
import json
import os
import re
from stackshot.web.ui.render_js import (_ABOX_JS, _ANSWER_JS, _APP_HEAD, _BFCACHE_JS, _CARDS_JS, _COPY_JS, _FOLD_HEAD, _LACT_JS, _RELOAD_JS, _SAID_JS, _SENDKEY_JS,
    _THEME_HEAD, _THEME_JS, _TOTOP_JS)
from stackshot.web.ui.render_chrome import _FAB_PAIR, _STICK_JS, _abox, _back_to_panel, _frame_open, _send_btn, _step_done_chip, _view
from stackshot.anchors import anchor_scope as _ascope
from stackshot.web.ui import asset, attach as _attach, kit as _ui, canvas as _ui_canvas, explain as _xp, panel_timeline as _ptl
from stackshot.core import config as _cfg, legacy_owner as _lo, members as _members
from stackshot.service import memo_files as _memo_files, watching as _watching
from stackshot.github import ghsync as _gh
from stackshot.waits import handoff as _hand, handover as _hov, quiet as _quiet, stall as _stall, watchers as _wat, waiting as _wt
from stackshot.audit import hourly_log as _hlog
from stackshot.web import i18n as _i18n, item_history as _ihist, itempage as _ip, wait_words as _ww
from stackshot.model import consent as _consent
from stackshot.model import actor_names as _actors
from stackshot.model import (bullet_text as _bt, member_gates as _mgates, model as _model, option_labels as _ol, queued as _queued, said as _said, said_wait as _saidwait, states as _states,
    steps as _steps, title_label as _tl, work as _work)
from stackshot.web.i18n import t as _t
from stackshot.model import consent_step as _cstep, step_commands as _scmd
from stackshot.web.ui.render_state import (one_read, _vtime, after_of, after_open, answers_of, ask_of, confirmed_at, due_of, id_href, is_held, list_word, mockup_link, needs_kind,
    needs_of, observers_of, open_ask, open_options, options_of, outcome_of, canvas_line, outcome_ui, parse_ask, proj_key, proj_top, ref_links, rid, same_ref, shown,
    shown_ref, stale_tip, wait_date_of, waits_recycle, wake_of, yesno_options)
from stackshot.web.ui import item_words as _words
from stackshot.web.ui.render_text import _cmd_blocks, badge, esc, esc_dq, md_block
from stackshot.web import page_title as _pt
from urllib.parse import quote
from stackshot.web.ui.render_parts import HISTORY_CAP, HIST_NEXT_CLIP, _KIND_ORDER, _SENT_KEYS, _SENT_SHARED, _card_order, _cards_html, _named_only, _ref_field
from stackshot.core import timing as _timing
from stackshot.core import proc as _proc
from stackshot.core.text import one_line as _one_line
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.model.answer_code import AnswerKind


_HISTORY_JS = "<script>" + asset("item-history.js").removesuffix("\n") + "</script>"


class ItemMixin:
    """The item page: Board's methods, moved here unchanged (render.py)."""
    def _index(self):
        kept = getattr(self, "_by_gid", None)
        if kept is None or kept[0] is not self.rows:      # one index serves every lookup of the draw; reversed: of two rows with one id, the first
            kept = self._by_gid = (self.rows, {r["gid"]: r for r in reversed(self.rows)})
        return kept[1]
    def item(self, gid):
        """The item with board id `gid`, open, on hold or completed; KeyError when the store has none."""
        return self._index()[str(gid)]
    def admit(self, row):
        """`item()` finds `row` for the rest of the draw, though no row list holds it (a test item on its own page)."""
        self._index()[row["gid"]] = row
    def item_versions(self, r):
        """The item's json at every commit of the store's git that touched its file, oldest first, then the file on disk when
        it differs from the last commit (the server commits on a debounce, so the newest write may not be in git yet).
        → [(epoch seconds, dict)]: a version's time is the later of its own `updated` and `confirmed` clocks (the confirm tool
        moves `confirmed` alone), else its commit time. One `git log` and one
        `git cat-file --batch`; a store outside git, or git failing, → [] (the page then shows no history). A version that holds the old needs value (legacy_owner.py) reads it as
        `decision`, so History compares old and new versions in the same words; nothing is written."""
        d = self.data_dir; rel = os.path.relpath(r["_path"], d)
        legacy = _lo.name_from_owner(_cfg.owner())     # an old commit keeps the old needs value for good: it reads as `decision`, as the live store now holds it
        def git(*args, inp=None):
            return _proc.git(d, *args, input=inp, timeout=10)
        try:
            got = _ihist.commits(d, rel)              # git log --follow, kept per item with the HEAD it was read at (item_history.py)
            if got is None: return []
            commits = list(got)      # newest first
            commits.reverse(); out = []
            if commits:
                buf = git("cat-file", "--batch", inp="".join(f"{sha}:{path}\n" for sha, _c, path in commits).encode()).stdout; i = 0
                for _sha, ct, _path in commits:
                    nl = buf.find(b"\n", i)
                    if nl < 0: break
                    hdr = buf[i:nl].split(); i = nl + 1
                    if len(hdr) < 3 or hdr[1] != b"blob": continue          # "<name> missing"
                    n = int(hdr[2]); body = buf[i:i + n]; i += n + 1
                    try: v = json.loads(body)
                    except Exception: continue
                    if isinstance(v, dict): v = _lo.history_version(v, legacy); out.append((_vtime(v) or float(ct), v))
        except Exception:
            return []
        try: cur = json.load(open(r["_path"], encoding="utf-8"))
        except Exception: cur = None
        if isinstance(cur, dict): cur = _lo.history_version(cur, legacy)
        if isinstance(cur, dict) and (not out or out[-1][1] != cur):
            out.append((_vtime(cur) or os.path.getmtime(r["_path"]), cur))
        return out
    def hist_field(self, r, field, text, suffix=""):
        """One text field's change as a History bullet and its fold (item model section 8, the field named, never the whole field re-dumped) → (bullet html, fold html).
        next: the new text's first line, clipped to HIST_NEXT_CLIP characters (markdown as the Next list reads it), with a closed fold for the rest when there is any; ask, options,
        description: "<field> edited" and a closed fold with the new text; a field emptied: "<field> cleared". `suffix`: a bundle's " (2×, 09:00–09:01)"."""
        t = str(text or "").strip()
        fk = {"next": "item.log.field.next", "ask": "item.log.field.ask", "options": "item.log.field.options", "description": "item.log.field.description"}.get(field)
        fw = _t(fk) if fk else field          # the field's name in the request's language
        if not t:
            return _t("item.log.field_cleared", field=fw) + esc(suffix), ""
        if field == "next":
            lines = [ln for ln in t.splitlines() if ln.strip()]
            shown = _ip.clip_md(lines[0], HIST_NEXT_CLIP)
            bullet = _t("item.log.next_line", line=self.md_line(shown, r["gid"])) + esc(suffix)
            more = len(lines) > 1 or shown != _ip.clean(lines[0])
            title = _t("item.log.fold_next")
        else:
            bullet, more, title = _t("item.log.field_edited", field=fw) + esc(suffix), True, _t("item.log.fold_field", field=fw)
        fold = f'<details class="ehold"><summary class="more">{title}</summary><div class="body md">{md_block(t)}</div></details>' if more else ""
        return bullet, fold
    @staticmethod
    def hist_bullets(items):
        """[(bullet html, fold html[, class])] → the entry's body: one line each; the class "osub" sets a bullet under the one above it (the options of a decision)."""
        return "".join(f'<div class="eb{" " + x[2] if len(x) > 2 and x[2] else ""}">{x[0]}{x[1]}</div>' for x in items)
    @staticmethod
    def decision_made(prev, v):
        """The decision answer (metadata.answers entry, kind decision) that version v added to the one before it, None when v added none."""
        pa, na = answers_of(prev), answers_of(v)
        return next((a for a in (na[len(pa):] if na[:len(pa)] == pa else []) if a.get("kind") == AnswerKind.DECISION and a.get("via") != "github"), None)
    def item_events(self, r):
        """The item's history as (ts, kind, html) tuples, one per change, newest first (item_log without the merge, the author and the plain text); → ([(ts, kind, html)], n_more)."""
        with _i18n.use(_i18n.DEFAULT):          # English whatever the viewer reads: the search index and the migration comment are not a page
            evs, more = self.item_log(r, merge=False)
        return [(x["ts"], x["kind"], re.sub(r'</div><div class="eb(?: osub)?">', "; ", x.get("brief", x["html"]))) for x in evs], more     # a bullet each, without the fold that holds a field's text (the migration comment, the search index)
    def creator_name(self, r, v=None) -> str:
        """The name of whoever created an item, the one rule behind the History's "created by" and the sidebar's Creator row: the version's owner (a cloud owner's
        owner_name, else today's when it is the same owner) resolved as a session name; "" when the version names no owner. `v`: a stored version of the item
        (item_versions); None reads the item as it is now."""
        v = r if v is None else v
        m = meta_of(v); o = m.get("owner") or v.get("owner") or ""
        x = self.sess_of(o, m.get("owner_name") or (r["metadata"].get("owner_name", "") if o == r["owner"] else "")) or {}
        return x.get("name") or x.get("id") or ""
    @staticmethod
    def is_comment_answer(a) -> bool:
        """A record of metadata.answers that is a person's comment: typed in the board's box, or written on GitHub."""
        return a.get("kind") == AnswerKind.COMMENT or a.get("via") == "github"
    def comment_said(self, r, a) -> str:
        """A comment's line: GitHub's cut short beside its link, the board box's whole with its files."""
        e = esc
        if a.get("via") == "github":
            u, t = str(a.get("url") or ""), _one_line(a.get("text"))
            t = t if len(t) <= 160 else t[:159].rstrip() + "…"
            where = f'<a href="{e(u)}" target="_blank" rel="noopener">{_t("item.log.on_github")}</a>' if u else _t("item.log.on_github")
            return _t("item.log.gh_comment", owner=e(_members.recorded_by(a)), where=where, text=e(t))
        return (_t("item.log.answer_via", owner=e(_members.recorded_by(a)), via=e(a.get("via") or _t("item.log.via_board")))
                + e(str(a.get("text") or "")) + self.files_html(r["gid"], a.get("files")))
    def comments_log(self, r):
        """What the Comments fold lists, newest first, in item_log's entry shape. Read from the item's own record (metadata.answers, which only grows), not from the History:
        HISTORY_CAP never drops a comment, and the cost is one pass over those records, no git, however many changes the item has."""
        out = []
        for a in reversed(answers_of(r)):
            if not self.is_comment_answer(a):
                continue
            try: at = float(a.get("ts") or 0)
            except (TypeError, ValueError): at = 0
            said = self.comment_said(r, a)
            out.append({"ts": at or _vtime(r) or 0, "kind": "comment", "html": self.hist_bullets([(said, "")]), "who": _members.recorded_by(a)})
        return out
    def item_log(self, ref, *a, **k):
        """The method it wraps, `_item_log`, with the server's own wait questions drawn in the language the item's project is marked with (wait_words.in_language)."""
        with _ww.in_language(self.words_language(ref)):
            with _words.as_written():
                return self._item_log(ref, *a, **k)
    def _item_log(self, r, merge=True):
        """The item's history as events, newest first, at most HISTORY_CAP → ([(ts, kind, html)], n_more). Always derived from the store's git by diffing
        consecutive versions (item_versions), also with the GitHub mirror on: since an earlier change the issue carries no history comments, so the issue is no
        source of it (until then, with the mirror on, the issue's comments were): created; whose move (needs); owner; due; on hold / back from hold; completed /
        reopened; priority; project; subject, next, ask and description edits; a confirm with nothing else changed. One entry per revision (the item page): its author
        (`written_by`, which every save records since step 1; an older revision names none), then everything the revision changed; a comment he wrote on GitHub is an entry of its own.
        merge=False gives one entry per change instead (item_events).
        → ([{ts, kind, html, who, what (the entry as plain text), comment (True: it belongs under Comments)}], n_more)."""
        e = esc
        def fev(field, text):          # a text field's change: its bullet and, in the 4th place, the fold with its text
            b_, f_ = self.hist_field(r, field, text)
            return ("edit", b_, None, f_)
        def owner(v):          # the creator's name (creator_name, also the sidebar's Creator row); "nobody" when the version names none
            return _actors.label(self.creator_name(r, v)) or _t("item.log.nobody")      # a session that created it is no name a member reads
        def by_session(v): return bool(self.creator_name(r, v)) and not _actors.label(self.creator_name(r, v))      # a session created it: the line says no creator
        def mover_of(v):       # step 4b: who moves the item in this version, as the model reads its fields ("" for a closed or a waiting item)
            try:
                mod = _model.derive(v, self.now.timestamp(), after_open=after_open)
            except Exception: return ""
            return mod.mover if mod.state == _model.ALIVE else ""
        def mover_show(w): return _t("item.log.no_one") if (not w or w == 'no one') else (w if _members.is_member(w) else "")      # a session is no name a member reads: "" (the line that would name it is left out)
        def whose(v):
            if is_held(v): return _t("item.log.on_hold")
            return _t("item.log.completed_word") if is_completed(v) else list_word(meta_of(v).get("state"), needs_kind({"metadata": meta_of(v)}))
        def due(v): return due_of({"metadata": meta_of(v)})
        def step_word(w): return {"done": _t("item.log.step_word.done"), "dropped": _t("item.log.step_word.dropped")}.get(w, w)     # the mark a step took, as the History says it
        def proj(v):
            k = proj_key({"metadata": meta_of(v)})
            return self.proj_label(k) if k in self.proj else (k or _t("item.no_project"))
        out = []
        groups = {}          # a step's key -> the status updates written on it while it was open (folded under its one line); a closed group stays here only for the line it made
        vs = self.item_versions(r); prev = None
        for vi, (ts, v) in enumerate(vs):
            m = meta_of(v); ev = []
            if prev is None:
                ev.append(("created", ((_t("item.log.created_mover_bare" if by_session(v) else "item.log.created_mover", subject=e(_tl.bare(v.get('subject'))), whose=e(whose(v)), mover=e(mover_show(mover_of(v))), owner=e(owner(v)))) if mover_of(v) and mover_show(mover_of(v))
                                  else _t("item.log.created_bare" if by_session(v) else "item.log.created", subject=e(_tl.bare(v.get('subject'))), whose=e(whose(v)), owner=e(owner(v))))   # the subject it was born with
                           + "".join(" " + self.said_tag(r, n, x["tag"], "", x["checked"]) for n, x in _said.new_entries(None, m))))   # his words the first version already held
                rl = _gh.refile_line(None, m)          # "Refile itself": filed under another project, moved to the owner's
                if rl: ev.append(("project", e(rl)))
            else:
                pm = meta_of(prev)
                ps, s_ = str(prev.get("status") or "open"), str(v.get("status") or "open")
                ph, h_ = is_held(prev), is_held(v)          # a hold is a property of an open item (legacy versions: status on_hold), not a status
                if ps != s_ or ph != h_:
                    if s_ == "completed":
                        oc, why, by = outcome_of(v)   # an item closed before then says only "completed"
                        ev.append(("completed", (_t("item.log.completed_outcome", outcome=f"<b>{e(outcome_ui(oc))}</b>") if oc else _t("item.log.completed")) + (" " + _t("item.by", who=e(shown(by))) if by else "") + (_t("item.log.completed_why", why=e(why)) if why else "")))
                    elif h_ and not ph:
                        w = wake_of(v); ev.append(("hold", _t("item.log.hold_wake", when=e(self.when(w))) if w else _t("item.log.hold")))
                    elif ph and not h_: ev.append(("unhold", _t("item.log.unhold", whose=e(whose(v)))))
                    elif ps == "completed": ev.append(("reopened", _t("item.log.reopened", whose=e(whose(v)))))
                if not h_ and not ph and s_ != "completed" and ps == s_:
                    a, b = needs_kind({"metadata": pm}), needs_kind({"metadata": m})
                    if a != b:
                        po = options_of(prev) if a == "call" else []    # the options leave the page with the decision and stay here
                        pk = ask_of(prev) if a == "call" else ""        # and so does the ask, its Decide part (the raw line if misshaped)
                        was_ask = pk
                        pk = _ww.one_line((parse_ask(pk) or {}).get("decide") or pk) if pk else ""
                        mv = ("needs", _t("item.log.moved_to", lane=f"<b>{e(list_word(m.get('state'), b))}</b>"))
                        ev.append(mv)
                        if pk: ev.append(("needs", _t("item.log.ask_was", ask=e(_ip.clip(pk, 160))), None, f'<details class="ehold"><summary class="more">{_t("item.log.whole_ask")}</summary><div class="body md">{md_block(_ww.one_line(was_ask))}</div></details>'))
                        dec = self.decision_made(prev, v)                # his answer written with this change, when it is one
                        kept = {"metadata": {"options": (dec or {}).get("options")}}
                        po, rpo = (options_of(kept), options_of(kept, raw=True)) if options_of(kept) else (po, options_of(prev, raw=True) if a == "call" else [])      # the options he was shown, kept on his answer (a record from before that has them from the version before); rpo = their labels as stored
                        if po:
                            ev.append(("needs", _t("item.log.options_were")))
                            hits = [j for j, (o, ro) in enumerate(zip(po, rpo)) if dec and dec.get("choice") and dec["choice"] in (o["label"], ro["label"])]      # the label as shown, or as stored (an answer from before the letter was dropped on read)
                            lt = str((dec or {}).get("letter") or "")
                            hit = (ord(lt) - 65 if len(lt) == 1 and lt.isascii() and lt.isalpha() and ord(lt) - 65 in hits else hits[0] if hits else -1)      # one option is marked: the letter's place when the answer carries one, else the first match (as the pick resolves)
                            for i, (o, ro) in enumerate(zip(po, rpo)):
                                taken = i == hit
                                ev.append(("needs", _t("item.log.opt_rec" if o["recommended"] else "item.log.opt", label=f'<b>{e(_ol.listed(_ww.label(was_ask, o["label"]), i))}</b>', line=e(_ww.line(was_ask, o["line"]))) + (_t("item.log.opt_picked", picked=f'<b>{_t("item.log.picked")}</b>') if taken else ""), None, "", "osub"))
                            if dec and not dec.get("choice"): ev.append(("needs", _t("item.log.no_pick")))
                    # the sessions a line needs changed, the lane not: only sessions are named there, and a member reads none (the line is left out)
                elif is_held(v) and is_held(prev) and wait_date_of(prev) != wait_date_of(v):
                    w = wait_date_of(v); ev.append(("hold", _t("item.log.wake_set", when=e(self.when(w))) if w else _t("item.log.wake_cleared")))
                if not h_ and not ph and s_ != "completed" and ps == s_ and wait_date_of(prev) != wait_date_of(v):   # a date that is no wait (a backstop): set, moved or gone
                    w = wait_date_of(v); ev.append(("hold", _t("item.log.backstop_set", when=e(self.when(w))) if w else _t("item.log.backstop_cleared")))
                if s_ != "completed" and after_of({"metadata": pm}) != after_of({"metadata": m}):   # what it waits on
                    af = after_of({"metadata": m}); ev.append(("hold", _t("item.log.after", ids="<b>" + e(", ".join(shown(g) for g in af)) + "</b>") if af else _t("item.log.after_cleared")))
                if s_ != "completed" and (pm.get("state") != m.get("state") or any(pm.get(k) != m.get(k) for k in _states.CARRY_FIELDS)):   # where it stands, with what the state carries
                    ev.append(("hold", (_t("item.log.state_moved", old=e(pm['state']), new=f"<b>{e(m['state'])}</b>") if pm.get("state") in (*_states.STATES, *_states.LEGACY_STATES) and pm.get("state") != m.get("state") else _t("item.log.state", new=f"<b>{e(m['state'])}</b>")) + "".join(_t("item.log.state_carry", label=k, value=e(_ip.clip(m[k], 300))) for k in _states.CARRY.get(m["state"], ()) if m.get(k)) if m.get("state") in _states.STATES
                               else _t("item.log.state_cleared", old=e(list_word(pm.get('state')) or pm.get('state')))))
                if s_ != "completed" and (pm.get("draft") or "") != (m.get("draft") or ""):   # the draft's own line its text is on the item
                    ev.append(("edit", _t("item.log.draft_cleared") if not m.get("draft") else _t("item.log.draft_edited") if pm.get("draft") else _t("item.log.draft_set")))
                if s_ != "completed" and pm.get("rank") != m.get("rank"):   # the builder's queue order
                    ev.append(("hold", _t("item.log.rank_set", rank=f"<b>{e(m['rank'])}</b>") if m.get("rank") else _t("item.log.rank_cleared", old=e(pm.get('rank')))))
                if s_ != "completed":                       # a step the stall pass took (its mover's pane had no turn running), one line each, said by stackshot
                    for x in _stall.new_entries(pm, m): ev.append(("stall", "stackshot: " + e(x["text"])))
                    for x in _hlog.new_entries(pm, m): ev.append(("stall", "stackshot: " + e(x["text"])))      # the hourly audit line (audit/hourly.py), its own log
                if s_ != "completed":                       # a front agent's notice about the item (told on his next turn, or not told), the board keeps the news either way
                    for x in _quiet.new_entries(pm, m): ev.append(("front", "stackshot: " + e(x["text"])))
                if s_ != "completed" and ps == "open":      # a mover change, in the model's words; a close or a reopening says its own line
                    mv_a, mv_b = mover_of(prev), mover_of(v)
                    if mv_a and mv_b and mv_a != mv_b and not same_ref(mv_a, mv_b) and mover_show(mv_a) and mover_show(mv_b):      # a hold or a wait takes the mover away: its own line says that; a session on either side is no name a member reads, so no line
                        ev.append(("mover", _t("item.log.mover", old=e(mover_show(mv_a)), new=f"<b>{e(mover_show(mv_b))}</b>")))
                ho_ = _hov.fresh(pm, m) if s_ != "completed" else {}       # a finished step handed the item on, or could not: its own line (handover.py)
                if ho_ and mover_show(mover_of(v)) and (mover_show(mover_of(prev)) or not mover_of(prev)) and _members.is_member(str(ho_.get("to") or "")):      # a hand-over to a session names it: no line for a member then
                    ev.append(("mover", (_t("item.log.handover_moved_from", old=e(mover_show(mover_of(prev))), to=f"<b>{e(mover_show(mover_of(v)))}</b>") if mover_of(prev) else _t("item.log.handover_moved", to=f"<b>{e(mover_show(mover_of(v)))}</b>")) if ho_.get("kind") == _hov.MOVED
                               else _t("item.log.handover_kept", who=e(self.mover_name(ho_.get('to') or '')), to=f"<b>{e(mover_show(mover_of(v)) if mover_of(v) != 'no one' else _t('item.log.its_mover'))}</b>")))
                a, b = due(prev), due(v)
                if a != b:
                    ev.append(("due", _t("item.log.due_set", when=f"<b>{e(self.when(b))}</b>") if not a else _t("item.log.due_cleared", old=e(self.when(a))) if not b
                               else _t("item.log.due_moved", old=e(self.when(a)), new=f"<b>{e(self.when(b))}</b>")))
                if (pm.get("priority") or "p2") != (m.get("priority") or "p2"): ev.append(("priority", _t("item.log.priority", old=e(pm.get('priority') or 'p2'), new=f"<b>{e(m.get('priority') or 'p2')}</b>")))
                if proj_key({"metadata": pm}) != proj_key({"metadata": m}):
                    rl = _gh.refile_line(pm, m)        # "Refile itself": the server moved it to its owner's project
                    ev.append(("project", e(rl) if rl else _t("item.log.project", old=e(proj(prev)), new=f"<b>{e(proj(v))}</b>")))
                if prev.get("subject") != v.get("subject"): ev.append(("edit", _t("item.log.subject_edited", old=e(_tl.bare(prev.get('subject'))))))
                who_ = shown_ref(_one_line(v.get("written_by")))
                for te in _work.tag_events(pm, m):          # a step's status line set, moved or cleared: folded under the step's one line (below), not a line of its own
                    g = groups.get(te["key"])
                    if g is None or g["closed"]:
                        g = groups[te["key"]] = {"step": te["step"], "ups": [], "first": ts, "closed": False, "vi": vi}
                    g["ups"].append((ts, te)); g["last"] = ts; g["vi"] = vi; g["who"] = who_
                just_closed = set()
                for k_, mark_ in _work.closed_steps(pm, m):         # a step marked done or dropped closes its group
                    g = groups.get(k_)
                    if g is not None and not g["closed"]:
                        g["closed"] = True; g["vi"] = vi; g["last"] = ts; g["who"] = who_; g["mark"] = mark_
                        just_closed.add(g["step"])
                for word, line in _steps.changes(pm, m, s_ == "completed"):     # a step checked or dropped, one line each (a step with status updates has the folded line instead)
                    if line in just_closed: continue
                    ev.append(("step", _t("item.log.step_mark", mark=step_word(word), line=self.md_line(_ip.clip_md(_actors.text(_ww.step(line)), HIST_NEXT_CLIP), r["gid"]))))
                if (pm.get("next") or "") != (m.get("next") or ""): ev.append(fev("next", m.get("next") and _actors.text(_ww.steps(m["next"]))))
                pa, a_ = str(pm.get("ask") or "").strip(), str(m.get("ask") or "").strip()
                if pa != a_: ev.append(fev("ask", _ww.one_line(a_)))
                if (pm.get("options") or []) != (m.get("options") or []): ev.append(fev("options", _gh._options_text(_ww.worded(a_, m.get("options")))))
                if (prev.get("description") or "") != (v.get("description") or ""): ev.append(fev("description", v.get("description")))
                pa_, na_ = answers_of(prev), answers_of(v)
                if len(na_) > len(pa_) and na_[:len(pa_)] == pa_:        # phase 3: his answer from the board, one line each
                    for a in na_[len(pa_):]:
                        ch, tx = str(a.get("choice") or ""), str(a.get("text") or a.get("server_note") or "")      # a step the server ticked on a mail he sent carries its own sentence, not his words
                        if ch: ch = _ww.label(str(a.get("ask") or ""), ch)
                        if ch and a.get("letter"): ch = _ol.pick_words(ch, a["letter"])      # the letter the answer box drew beside the option
                        ev.append(("answer", _t("item.log.answer_via", owner=e(_members.recorded_by(a)), via=e(a.get('via') or _t("item.log.via_board"))) + (f"<b>{e(ch)}</b>" if ch else "") + (" — " if ch and tx else "")
                                   + e(tx) + (f' <span class="dim">{_t("item.log.tag_comment")}</span>' if a.get("kind") == AnswerKind.COMMENT else f' <span class="dim">{_t("item.log.tag_step_note")}</span>' if a.get("kind") == AnswerKind.STEPREPLY else "") + self.files_html(r["gid"], a.get("files"))))
                for w in _work.legacy_changes(pm, m): ev.append(("work", e(w)))   # a line of the old work list added, moved, reassigned or removed, one line each (an item the migration has not reached)
                new_said = _said.new_entries(pm, m)                          # the trailers: his words recorded by this version, a tag each
                if new_said: ev.append(("said", e(_said.recorded_words([x for _n, x in new_said])) + "".join(" " + self.said_tag(r, n, x["tag"], "", x["checked"]) for n, x in new_said)))
                if (prev.get("confirmed") != v.get("confirmed") and v.get("confirmed")
                        and {k_: ({kk: vv for kk, vv in x.items() if kk not in ("phase", "waits_on", "project_id", "last_activity", "last_pr_event")} if k_ == "metadata" and isinstance(x, dict) else x) for k_, x in prev.items() if k_ not in ("confirmed", "activity")} == {k_: ({kk: vv for kk, vv in x.items() if kk not in ("phase", "waits_on", "project_id", "last_activity", "last_pr_event")} if k_ == "metadata" and isinstance(x, dict) else x) for k_, x in v.items() if k_ not in ("confirmed", "activity")}):      # `activity` is a clock too (activity.py): seeding it is no change to the item, and neither are the stored phase and the kind of its wait that every save of an open item writes (metadata.phase, metadata.waits_on), nor the last-activity records the hub's event pass stamps (metadata.last_activity, metadata.last_pr_event)
                    ev.append(("confirm", _t("item.log.confirmed")))   # the confirm tool: confirmed changed alone
                pa_ = answers_of(prev)
                for a in answers_of(v)[len(pa_):]:      # a person's comment, an entry of its own at its own time
                    if not self.is_comment_answer(a):
                        continue
                    try: at = float(a.get("ts") or 0) or None
                    except (TypeError, ValueError): at = None
                    said = self.comment_said(r, a)
                    ev.append(("comment", said, at, _members.recorded_by(a)))
            who = shown_ref(_one_line(v.get("written_by")))          # the revision's author (model.py: every save records it); older revisions carry none
            chg = [x for x in ev if x[0] != "comment"]
            if not merge:                                                    # one entry per change, as before (item_events)
                out += [(vi, j, {"ts": (x[2] if len(x) > 2 and x[2] else ts), "kind": x[0], "html": x[1], "who": who, "what": _ip.plain(x[1]), "comment": x[0] == "comment"}) for j, x in enumerate(ev)]
            else:
                if chg:                                                      # one entry per revision: its author and time on the header line, one bullet per change (a text field's text in a fold)
                    h = self.hist_bullets([(x[1], x[3] if len(x) > 3 else "", x[4] if len(x) > 4 else "") for x in chg])
                    out.append((vi, 0, {"ts": ts, "kind": next((k_ for k_ in ("completed", "reopened", "answer", "created", "said") if any(x[0] == k_ for x in chg)), chg[0][0]), "html": h, "who": who, "what": "; ".join(_ip.plain(x[1]) for x in chg), "comment": False}))
                for j, x in enumerate(c for c in ev if c[0] == "comment"):   # his comment written on GitHub: its own line, at the comment's own time
                    out.append((vi, j + 1, {"ts": (x[2] if len(x) > 2 and x[2] else ts), "kind": "comment", "html": self.hist_bullets([(x[1], "")]), "who": x[3] if len(x) > 3 and x[3] else self._owner_name(), "what": _ip.plain(x[1]), "comment": True}))
            prev = v
        for g in groups.values():          # one line per step: a closed step says it was closed, the status updates written on it folded under; an open step's updates are one line too, at its newest update
            n = len(g["ups"])
            fold = ("".join(f'<li><span class="dim">{e(self.when(t_))}</span> {e(te["text"]) if not te["removed"] else _t("item.log.status_cleared", text=e(te["text"]))}'
                            + (f' <span class="dim">· {e(te["state"])}</span>' if te["state"] else "") + '</li>' for t_, te in g["ups"]))
            nstat = _t("item.log.status_one" if n == 1 else "item.log.status_many", n=n)
            body = [((_t("item.log.step_mark", mark=step_word(g["mark"]), line="") if g["closed"] else _t("item.log.step_open", line="")) + self.md_line(_ip.clip_md(g["step"], HIST_NEXT_CLIP), r["gid"]),
                     f'<details class="ehold"><summary class="more">{nstat}</summary><div class="body"><ul class="estat">{fold}</ul></div></details>')]
            ent = {"ts": g["last"], "ts_from": g["first"], "kind": "work", "html": self.hist_bullets(body), "who": g.get("who", ""),
                   "what": (_t("item.log.step_mark", mark=step_word(g["mark"]), line=g["step"]) if g["closed"] else _t("item.log.step_open", line=g["step"])) + f'; {nstat}: ' + "; ".join(te["text"] for _w, te in g["ups"]), "comment": False}
            host = next((x[2] for x in out if merge and g["closed"] and x[0] == g["vi"] and x[1] == 0), None)      # the write that closed the step is one entry: its step line first, its other changes (a new next) after it
            if host is not None:
                host["html"], host["ts_from"], host["what"] = ent["html"] + host["html"], g["first"], ent["what"] + "; " + host["what"]
            else:
                out.append((g["vi"], 0.5, ent))
        out.sort(key=lambda x: (-x[0], x[1]))
        return [x for _vi, _j, x in out[:HISTORY_CAP]], max(len(out) - HISTORY_CAP, 0)
    @staticmethod
    def words_key() -> str:
        """The heading over the words behind a wake (waiting.words_of): `His words`; with several members one that claims nobody's, since the source beside the words names whose they are."""
        return "wait.words_behind" if _mgates.many() else "wait.his_words"
    def sent_keys(self):
        """The ?sent= codes this board knows: _SENT_KEYS, and with several members the ones only such a board answers with."""
        return {**_SENT_KEYS, **(_SENT_SHARED if len(_members.members()) > 1 else {})}
    def sent_msg(self, code, taken_by="") -> str:
        """The notice of a ?sent= code (a key of _SENT_KEYS) in the request's language, as plain text (not escaped): the item page's wording (the home page's own, where a code has one, is read by sent_notes_html).
        After Done or a note on the step, `taken_by` (who moves the item now) names them. "" for a code that is none."""
        v = self.sent_keys().get(code)
        if not v: return ""
        if taken_by and code == "done": return _t("js.sent_done", who=taken_by)
        if taken_by and code == "donenote": return _t("js.sent_done_note", who=taken_by)
        if taken_by and code == "stepreply": return _t("sent.stepreply_by", who=taken_by)
        return _t(v[1])
    def answer_html(self, ref, *a, **k):
        """The method it wraps, `_answer_html`, with the server's own wait questions drawn in the language the item's project is marked with (wait_words.in_language)."""
        with _ww.in_language(self.words_language(ref)):
            return self._answer_html(ref, *a, **k)
    def where_text(self, r, answer, brief: bool) -> str:
        """Where what is sent from a box goes (service/answer.py `_answer`: saved on the item, the agent on it told), for the box's "?"; `brief`: the panel, whose Answer section shows a reply too. '' on the
        consent step's pick, which records a choice and goes to no agent."""
        if _cstep.asks(r.get("metadata"), str((answer or {}).get("member") or "")):
            return ""
        return _t("answer.where") + (" " + _t("answer.where_reply") if brief else "")
    def where_tip(self, r, answer, brief: bool) -> str:
        """The click-open "?" at a box's Send that says where_text; '' when that is ''."""
        text = self.where_text(r, answer, brief)
        return _xp.explain(f"answer-where-{_gh.href_id(r['gid'])}", text, _t("answer.where_name"), click_only=True) if text else ""
    def _answer_html(self, r, answer, comment_only=False, brief=False) -> str:
        """the answer box under the Ask of an open item, for a signed-in viewer (`answer` = {"action", "token"} from
        the server; None draws nothing). While it needs his decision: one card per stored option (_cards_html: the label and the whole text of the option, the recommended one marked by its badge;
        three or more options in the stored order, lettered A, B, C, two with the recommended one first), an optional note and one Send, which is the only way to send and which the page script (_CARDS_JS) greys until a card is
        picked or the note has text; when the owner listed no options, two cards of our own, Yes (recommended, first) and No (Approve and Decline are options like any other: only an owner who
        lists them gets them, and one who lists options gets only those). Otherwise a text box with one Send, a comment. A plain form
        POST that the page's script (_ANSWER_JS) sends as a fetch, so the answer replaces the page in history; the form itself
        holds no script and works without it (the cards are radio inputs; Send is then always on). A picked card also sends what the note holds, as a note to the choice.
        comment_only (an item he does not move, whose box takes the answer box's slot on the item model's page, and on a board of several members the box of a member the item does not ask): the same form with the comment button alone."""
        if not answer or is_completed(r): return ""
        e = esc
        where = self.where_tip(r, answer, brief)
        if comment_only:
            return (f'<form class="ianswer" data-comment-only method="post" action="{e(answer["action"])}"><b>{_t("answer.add_comment")}</b>'
                    f'<input type="hidden" name="token" value="{e(answer["token"])}">'
                    f'<label class="avh" for="atext">{_t("answer.write_comment")}</label>'
                    + _abox('<textarea id="atext" name="text" rows="1" maxlength="4000"></textarea>',
                            f'<div class="abtns">{where}{_send_btn("comment")}</div>') +
                    '<p class="isent warn aerr" role="alert" hidden></p></form>')
        cv = str(answer.get("member") or "")      # the signed-in viewer (the consent step's question is theirs alone: open_ask)
        call = "decision" in [x.lower() for x in needs_of(r)] or bool(_cstep.asks(r.get("metadata"), cv))          # the server takes a choice only then (`_answer` of service/answer.py), or on the consent step of a waiting item (model/consent_step.py)
        opts = _card_order(_words.options(_ww.options(open_ask(r, cv), options_of(r) or open_options(r, cv) or yesno_options(r))), _named_only(r)) if call else []     # three or more in the stored order (lettered), two with the recommended one first; the owner's stored options only, and with none, Yes and No
        if opts:                  # the cards (_cards_html), an optional note and one Send, greyed by the page script (_CARDS_JS) until a card is picked or the note has text
            carried = " cvcarried" if _ui_canvas.carries(r["gid"], [o["label"] for o in opts]) else ""      # the item's canvas carries the decision (ui/canvas.py carries): the form stays for the canvas's send, drawn as its notice alone
            return (f'<form class="ianswer{carried}" data-cards method="post" action="{e(answer["action"])}"><b>{_t("answer.your_answer")}</b>'
                    f'<input type="hidden" name="token" value="{e(answer["token"])}">{_ref_field(r)}{_cards_html(opts, _named_only(r))}'
                    f'<label class="anote avh" for="atext">{_t("home.note_optional")}</label>'
                    + _abox('<textarea id="atext" name="text" rows="1" maxlength="4000"></textarea>',
                            f'<div class="abtns-send">{"" if brief else where}{_send_btn("answer")}</div>') +      # in the panel the one "?" of a box with cards says it (ui/brief.py _box)
                    '<p class="isent warn aerr" role="alert" hidden></p></form>')
        return (f'<form class="ianswer" method="post" action="{e(answer["action"])}"><b>{_t("answer.your_answer") if call else _t("answer.add_comment")}</b>'
                f'<input type="hidden" name="token" value="{e(answer["token"])}">{_ref_field(r) if call else ""}'
                f'<label class="avh" for="atext">{_t("answer.write_answer") if call else _t("answer.write_comment")}</label>'
                + _abox('<textarea id="atext" name="text" rows="1" maxlength="4000"></textarea>',
                        f'<div class="abtns">{where}{_send_btn("answer" if call else "comment")}</div>') +
                '<p class="isent warn aerr" role="alert" hidden></p></form>')
    def file_rows(self, r) -> list:
        """A row of the brief's timeline for each answer of the item that carries files (a comment with an image): the writer and his words, and the files under them (files_html). A decision's words are its own row's already."""
        out = []
        for a in answers_of(r):
            try: at = float(a.get("ts") or 0)
            except (TypeError, ValueError): continue
            drawn = self.files_html(r["gid"], a.get("files"))
            if at and drawn:
                words = "" if a.get("kind") == AnswerKind.DECISION else _one_line(a.get("text"))
                out.append((at, _ptl.Raw(f'{esc(_members.recorded_by(a))}: ' + (esc(words) + " " if words else "") + drawn)))
        return out

    def files_html(self, gid, files) -> str:
        """The files of a note under its History line (service/memo_files.py): an image as a thumbnail that opens it, any other file as a link that downloads it. The address is the item's own files route, which a signed-in person (the page's own rule) may open;
        an image is sent inline and every other file as a download, never rendered. "" for a note with none."""
        out = []
        for f in files if isinstance(files, list) else []:
            if not isinstance(f, dict) or not _memo_files.valid_id(f.get("id")) or not f.get("name"): continue
            name = str(f["name"]); href = f'{id_href(gid)}/files/{f["id"]}/{quote(name, safe="")}'
            if f.get("type") == "image":
                out.append(f'<a class="mfile mimg" href="{esc(href)}" target="_blank" rel="noopener" title="{esc(_t("page.file_image", name=name))}"><img src="{esc(href)}" alt="{esc(_t("page.file_image", name=name))}" loading="lazy"></a>')
            else:
                out.append(f'<a class="mfile" href="{esc(href)}" download rel="noopener">{esc(_t("page.file_download", name=name, size=_memo_files.size_words(int(f.get("size") or 0))))}</a>')
        return f'<div class="mfiles"><span class="dim">{_t("page.files")}</span> {" ".join(out)}</div>' if out else ""
    def sent_html(self, answer, taken_by="") -> str:
        """The short notice after a POST (?sent=<code>): sent, or why nothing was. After Done or a note on the step `taken_by` is who moves the item now."""
        k = str((answer or {}).get("sent") or "")
        known = self.sent_keys().get(k)
        if not known: return ""
        cls = known[0]
        msg = self.sent_msg(k, taken_by)
        return f'<p class="isent {cls}" role="status">{esc(msg)}</p>'
    def contact_name(self, r, contact=None) -> str:
        """The item's contact as the side column's first row names it: `contact` as the server derived it (an open item's live contact, contacts._contact_label), else the stored metadata.contact as the session's name now; "" when none."""
        stored = str(meta_of(r).get("contact") or "").strip()
        return str(contact).strip() if contact is not None else (self.mover_name(stored) if stored else "")
    def owner_row(self, r, contact=None) -> tuple:
        """The side column's first row → (the "Owner" label with its hover text, the value), or ("", "") when the item has no contact (no row). The value is the contact's session
        name, drawn as every session on the page is (sess_html): a link to the fleet tool's view ([client] session_view) while the session has a live pane, plain text otherwise. `contact`: the name as the server
        derived it (an open item's live contact, contacts._contact_label); None reads the stored metadata.contact as the session's name now."""
        name = self.contact_name(r, contact); name = name if _members.is_member(name) else ""      # a session is no row a member reads (actor_names): the row is dropped
        if not name: return ("", "")
        val = self.sess_html(name, arrow=True)      # a person's name; a link to the fleet tool's view while a pane of that name lives, plain text otherwise
        return (f'<span title="{esc(_t("item.owner_tip"))}">{_t("item.owner")}</span>', val)
    def mover_row(self, r) -> tuple:
        """The side column's first row → (the "Mover" label, the value): the agent the item sits under (its mover; for an item the owner moves, its `then`; for a waiting one, the session
        that takes it when the wait ends), drawn as every session on the page is (sess_html) with the machine it runs on, or "no agent" when none. The creator is no one's agent (a History
        line, "created by"). The row is drawn once, first in the column, in the group with Owner and Creator; the line under the title no longer names the mover."""
        x = self._sess_obj(r) or {}
        if x.get("name") or x.get("id"): return ("", "")      # the agent's name, id and machine are no row a member reads (actor_names): the row is dropped
        return (_t("item.mover"), self.sess_html(_t("item.no_agent"), arrow=True))
    def creator_row(self, r) -> tuple:
        """The side column's row under Owner (Mover, Owner, Creator are its first three) → (the "Creator" label with its hover text, the value): whoever created the item, by the name the History's first line gives (creator_name),
        drawn as every session on the page is (sess_html). It is on every item, open or closed; one that names no creator reads as a muted "unknown", never blank."""
        name = self.creator_name(r)
        if name and not _members.is_member(name): return ("", "")      # a session that created it is no row a member reads (actor_names)
        val = self.sess_html(name, arrow=True) if name else f'<span class="dim">{_t("item.unknown")}</span>'
        return (f'<span title="{esc(_t("item.creator_tip"))}">{_t("item.creator")}</span>', val)
    def _log_row(self, x, gid) -> str:
        """One entry of the History or the Comments."""
        e = esc
        return f'<li class="ev ev-{x["kind"]}"><div class="eh">{"<b>" + e(_actors.label(x["who"])) + "</b> · " if _actors.label(x["who"]) else ""}<span class="t">{e(self.span_words(x["ts_from"], x["ts"]) if x.get("ts_from") else self.when(x["ts"]))}</span>{" " + x["mark"] if x.get("mark") else ""}</div><div class="w">{self.mentions(x["html"], gid)}</div></li>'
    def _history(self, r) -> tuple:
        """(the count the History's heading says, the fold's inside), from the store's git."""
        evs, more = _timing.parted("history")(self.item_log)(r)
        changes = [x for x in evs if not x["comment"]]
        rows = (f'<ul class="hist">{"".join(self._log_row(x, r["gid"]) for x in changes)}</ul>' + (f'<p class="empty">{_t("item.older_events", n=more)}</p>' if more else "")) if changes else f'<p class="empty">{_t("item.no_history")}</p>'
        return f'{len(changes)}{"+" if more else ""}', rows
    def _history_later(self, src) -> str:
        """What stands in the History fold until its fetch answers: 'Loading…', or on a failure a line and 'Try again' (static/item-history.js)."""
        return (f'<div id="hist-later" data-src="{esc(src)}"><p class="empty hl">{esc(_t("item.history_loading"))}</p>'
                f'<p class="empty hf" hidden>{esc(_t("item.history_failed"))} <button type="button" class="b">{esc(_t("item.history_retry"))}</button></p></div>' + _HISTORY_JS)
    @one_read()
    def history_html(self, gid) -> str:
        """The History fold's inside alone, for the page's fetch; its `data-count` is the heading's count. KeyError for an unknown id."""
        with _ww.in_language(self.words_language(gid)), _words.drawing(self.item(gid)):
            count, rows = self._history(self.item(gid))
        return f'<div class="hbody" data-count="{count}">{rows}</div>'
    @one_read()
    @_timing.timed("draw", cpu=True)
    def item_html(self, gid, answer=None, contact=None, parts=None, chips: str = "", history: str = "") -> str:
        """The item page, with the server's own wait questions drawn in the language the item's project is marked with (wait_words.in_language); the routes read this signature (board_pages), so it is spelled out."""
        with _ww.in_language(self.words_language(gid)), _words.drawing(self.item(gid)):
            return self._item_html(gid, answer=answer, contact=contact, parts=parts, chips=chips, history=history)
    def _item_html(self, gid, answer=None, contact=None, parts=None, chips: str = "", history: str = "") -> str:
        """An item's own page at /items/<gid>, on the item model (the layout is GitHub's: a main column beside a right-hand sidebar, one
        column under 768px). The goal as the title (the subject when it has none; the id first, muted, beside the item's GitHub issue link), then in the main column: one state line in
        words (alive · since; waiting on · watched by · until · then; done · date · outcome; the mover and the `then` are the sidebar's Mover and Then rows) on its own (the History keeps every change),
        the ask with its buttons and box (or the Your step block) while it is alive with the owner as mover, Next (every line, numbered, each
        `<mover>: <action>`), the wait and its chases while it waits, the Outcome of a closed item (the stored `outcome_text`, first among the sections, under the state line; none for an open item or a close with no outcome text), the Background (the stored `description`, which a close leaves as it was), and History and Comments, closed folds. The sidebar opens with Mover, Owner and Creator (one group, in that order) and holds
        project, then, priority, wake, anchors, and the GitHub issue; today's other fields (agent at work, due, confirmed, work, after,
        observers) sit in a closed "More details" fold below them. The History is one line per revision with its author. Rendered on request; KeyError for an unknown id.
        answer: the server's {"action", "token", "sent"} for a signed-in viewer: the answer box under the Ask (an item the owner does not move has the comment box in the same place, open).
        contact: the item's contact as the server derives it (contacts._contact_label), the sidebar's second row, "Owner" (after Mover); None reads the stored one; no contact, no row.
        parts: a dict the item brief passes (ui/brief.py): it is filled with this page's own state line, ask, step, answer box, draft, wait and notice, and "" comes back, so what the brief shows to whom is what this page shows."""
        r = self.item(gid); m = r["metadata"]; e = esc
        done = is_completed(r)
        L = lambda x: self.linkify(x, r["gid"])       # session-written free text: links, and item and session mentions
        M = lambda t: self.mentions(e(t), r["gid"])   # a plain sentence: escaped, then the sessions and items it names linked
        tnow = self.now.timestamp()
        # the project, the scoped anchors (the model reads an outside item as an anchor wait when one is scoped to it)
        pk = proj_key(r); mirror = self.proj_mirror(pk) if pk else ""
        # the anchors that count for the item are the ones scoped to it on any project's page (anchor_scope.anchor_scope: the rule the server and the lists read); one held by another project's page says whose
        arows = sorted(((self.anchor_row(x), x) for x in _ascope.anchor_scope(self.anchors, r["gid"], pk)), key=lambda t: _KIND_ORDER.index(t[0][0]) if t[0][0] in _KIND_ORDER else len(_KIND_ORDER))
        held_on = lambda x: (f' · <span class="dim">{_t("item.anchor_on", page=e(self.proj_label(x["page"]) if x["page"] in self.proj else x["page"]))}</span>' if x["page"] != pk else "")
        alist = "".join(f'<li><b>{e(kind)}</b> ' + (f'<a href="{e(u)}" target="_blank" rel="noopener">{e(nm_)}</a>' if u else e(nm_)) + f' <em>· {w}</em>{held_on(x)}</li>'
                        for (kind, (nm_, u, w, _sc, _h)), x in arows)
        mod = _queued.overlay(_saidwait.overlay(r, _model.view(r, _model.derive(r, now=tnow, after_open=after_open, anchored=lambda _i: bool(arows)), tnow, after_open)), self.queued_behind(r))      # a doing item whose wake is far out with every step dated reads as waiting
        alive, waiting = mod.state == _model.ALIVE, mod.state == _model.WAITING
        who_text = lambda w: w if (not w or _members.is_member(w)) else ""     # a member as he is named; whoever is no member is a session, and not named (actor_names)
        who_html = lambda w: e(who_text(w))
        # ---- the title and the state line
        goal = _ip.clean(m.get("goal")); title = self.bare(r["subject"])      # the subject as home shows it (no leading "[project]" tag), never the goal; the goal is the line under it
        title_shown = self.bare(_words.tr(r["subject"]))
        since = _ip.since_of(r, mod)
        oc, why, by = outcome_of(r)
        not_taken = bool(alive and _hand.awaiting_session(r, mod.mover, same_ref))      # a hand-off to a session only, never the owner's
        wtext = wend = wlab = ""                # a waiting item: what it waits on and its end, as plain text
        w_ = mod.wait
        wbasis = "" if done else _wt.basis_of(m)         # a long wait that stands on a real-world date (wait_basis), and his words when they were recorded
        wwords = {} if done else _wt.words_of(m)
        if waiting and w_:
            reason = wbasis or (wwords.get("quote") or "")
            wtext = _ip.wait_what(w_, shown=shown, words=_words.tr(reason), mode=_ip.list_mode_words(mod))
            wlab = _ip.wait_end_label(w_) if (w_.until or w_.backstop) else _t("wait.end.until")
            wend = (w_.until or w_.backstop or _ip.clean(m.get("wake"))) if (_ip.wait_shows_end(w_) or _model.server_end(m)) else ""      # (the day the server stored when the call gave none is shown even on a wait on the close of an item) a wait the fields end by a date (a relay's ask-by, an event's backstop), else the wake the item carries; none for a wait on the close of an item
        post = w_.mover if (waiting and w_) else ""
        # ---- the History (what changed), and apart from it the Comments (what people said)
        # `history`: the address the page fetches its History from once drawn (history_html); "" draws it here. Reading it is the store's git (a whole `git log --follow` for an item not read since
        # the server started), and the brief panel (parts) never draws the History or Comments
        count, hist = self._history(r) if parts is None and not history else ("", self._history_later(history) if history else "")
        said_ = self.comments_log(r) if parts is None else []
        extra = []
        if not done and waits_recycle(r): extra.append(badge(_t("item.waits_recycle"), "recycle"))   # held ones too (they keep the field)
        # ---- Next: every line, numbered, each `<mover>: <action>` (no "+N more" fold)
        nmover = who_text(mod.mover if alive else post)
        lines = _ip.next_lines(m.get("next") or "", nmover)
        for nl_ in lines: nl_.text = _actors.drop_opener(nl_.text)
        # Next is the item's checklist: open ones with an empty box, done ones checked and dimmed with who checked them and when, dropped ones struck through
        # drawn with the finished steps first, in the order they were marked, then the open ones in their planned order (steps.drawn_order); the stored order and the positions in get are unchanged
        # his decisions on the board (option picks, Approve/Decline/Yes/No/Done) are drawn among the finished rows by time, as rows of their own: not steps, nothing stored, no position in get
        sl, sl_at = _steps.view_rows(m, closed=done)
        checklist = _steps.drawn_order(sl, self.decision_rows(r, sl), sl_at)      # the open steps in the order of their lines in next
        boxes = {}
        def cli(x):
            row, x = x, self.pick_step(r, x)
            if x["status"] == "decided":
                return (f'<li class="cl-decided"><span class="cb" aria-hidden="true">✓</span><div class="cl-b"><span class="sr">{_t("item.sr", word=_t("item.step.decided"))}</span><span class="cl-t">{self.md_line(x["text"], r["gid"])}</span>'
                        f'<span class="cl-by"><b>{_t("item.stamp.decided")}</b>{" · " + e(self.when(float(x["at"]))) if x.get("at") else ""}</span></div></li>')
            nl = (_ip.next_lines(_ww.step(x["text"]), "" if _steps.is_bare(x["text"]) else nmover) or [_ip.NextLine("", True)])[0]
            nl.text = _actors.drop_opener(nl.text)      # a bare bullet is a step of its own (nextlines) and reads as a sub-step: no mover put in front of it
            st = x["status"]; fmt = self.cmd_step if st == _steps.OPEN else (lambda t_, g_, f_: f_(t_, g_))      # a command block (with Copy) only on a step still to do
            subs = "".join(f"<li class=\"icode\"><div class=\"md\">{self.md_html(s_, r['gid'])}</div></li>" if _ip.is_fence(s_) else f"<li>{fmt(s_, r['gid'], self.md_line)}</li>" for s_ in nl.subs)
            box = boxes.get(id(row), "")
            at = next((i for i, s_ in enumerate(nl.subs) if _scmd.says_below(s_)), None) if box else None      # under the sub-line that says "the command below", else under the step's line
            if at is not None: subs = "".join(f"<li class=\"icode\"><div class=\"md\">{self.md_html(s_, r['gid'])}</div></li>" if _ip.is_fence(s_) else f"<li>{fmt(s_, r['gid'], self.md_line)}{box if i_ == at else ''}</li>" for i_, s_ in enumerate(nl.subs))
            body = (fmt(nl.text, r['gid'], self.md_line) if nl.text else '') + (box if at is None else "")
            who = e(_actors.label(shown_ref(str(x.get("by") or "")))); when_ = e(self.when(float(x["at"]))) if x.get("at") else ""
            stamp = " · ".join(b_ for b_ in ((f"<b>{_t('item.stamp.done') if st == _steps.DONE else _t('item.stamp.dropped')}</b>" + (" " + _t("item.by", who=who) if who else "")), when_) if b_)      # the verb opens the byline, done and dropped alike
            word = {_steps.OPEN: _t("item.step.todo"), _steps.DONE: _t("item.step.done"), _steps.DROPPED: _t("item.step.dropped")}[st]
            glyph = {_steps.OPEN: "", _steps.DONE: "✓", _steps.DROPPED: "×"}[st]
            tg = _steps.tag_of(x) if st == _steps.OPEN else None      # an open step's status line, under its words: where its session is with it, and since when
            tag = (f'<span class="cl-tag">{self.md_line(tg["text"], r["gid"])}' + (f' <span class="dim">· {e(tg["state"])}</span>' if tg["state"] != "in progress" else "")
                   + (f' <span class="dim">· {e(self.when(tg["ts"]))}</span>' if tg["ts"] else "") + '</span>') if tg else ""
            return (f'<li class="cl-{st}"><span class="cb" aria-hidden="true">{glyph}</span><div class="cl-b"><span class="sr">{_t("item.sr", word=word)}</span><span class="cl-t">{body}</span>' + tag
                    + (f"<ul>{subs}</ul>" if subs else "") + (f'<span class="cl-by">{stamp}</span>' if st != _steps.OPEN and stamp else "") + "</div></li>")
        opens = [x for x in checklist if x["status"] == _steps.OPEN]; earlier = [x for x in checklist if x["status"] != _steps.OPEN]
        his_ = [x for x in opens if _steps.is_his(x["text"])]      # a line of theirs that is a command alone is drawn inside the step that runs it, never as a row of its own
        inside_ = set()
        for who_ in dict.fromkeys(x["text"].partition(":")[0] for x in his_):      # one person's lines at a time
            rows_ = [x for x in his_ if x["text"].partition(":")[0] == who_]
            texts_ = [_steps.strip_owner(x["text"]) for x in rows_]
            for a_, h_ in _scmd.command_hosts(texts_).items():
                boxes[id(rows_[h_])] = boxes.get(id(rows_[h_]), "") + _cmd_blocks(_scmd.commands_of(texts_[a_]), context=texts_[h_])
                inside_.add(id(rows_[a_]))
        opens = [x for x in opens if id(x) not in inside_]
        if checklist:
            # one list: the open steps always show; of the finished ones only the newest done (or decided) step shows above them, and the rest fold behind one line that opens to one line per step
            newest = next((x for x in reversed(earlier) if x["status"] in (_steps.DONE, "decided")), None)
            folded = [x for x in earlier if x is not newest]
            nxt = ""
            if folded:        # every earlier line kept as it was drawn (the board's record, struck-through drops); only the order changes
                nd, ndr, ndec = (sum(1 for x in folded if x["status"] == k) for k in (_steps.DONE, _steps.DROPPED, "decided"))
                tally = _t("item.tally", parts=_t("item.tally_sep").join(_t(k_, n=n) for n, k_ in ((nd, "item.tally.done"), (ndr, "item.tally.dropped"), (ndec, "item.tally.decided")) if n)) if (ndr or ndec) else ""
                head = _t("item.steps_done_one" if len(folded) == 1 else "item.steps_done", n=len(folded)) if nd == len(folded) else _t("item.earlier_one" if len(folded) == 1 else "item.earlier", n=len(folded), tally=tally)
                nxt += (f'<details class="iearlier"><summary>{head} · <span class="sh-show">{_t("item.show")}</span><span class="sh-hide">{_t("item.hide")}</span></summary>'
                        f'<ul class="inext" aria-label="{e(_t("item.earlier_steps"))}">{"".join(cli(x) for x in folded)}</ul></details>')
            shown_ = ([newest] if newest is not None else []) + opens
            nxt += f'<ul class="inext" aria-label="{e(_t("item.next_steps"))}">{"".join(cli(x) for x in shown_)}</ul>' if shown_ else ""
            if not opens and not done: nxt += f'<p class="empty">{_t("item.no_open_steps")}</p>'
        else: nxt = f'<p class="empty">{_t("item.none")}</p>'
        def fold(sid, h2, body, open_=False, cls=""):      # every section of the page is a fold with the same heading and indent; the key is remembered per browser
            return f'<details class="fold{" " + cls if cls else ""}" data-fold="item.{sid}"{" open" if open_ else ""} id="{sid}"><summary><h2>{h2}</h2></summary>{body}</details>'
        cv = None if not answer else str(answer.get("member") or "")      # the consent step's question is drawn for the signed-in member it asks, for no one else (open_ask)
        ask = open_ask(r, cv); pa = _ww.parts(ask, parse_ask(ask), (m.get("woke") or {}).get("what")) if ask else None   # a completed item shows no ask; nor one whose decision left its needs
        # ---- the ask, the options, the answer box: while the owner moves it
        waitq = _ww.question(ask) if ask and not pa else None      # the server's own wait question: the question and what it waits for, each on its line; its options are the cards, never part of the line
        if waitq: ask_html = f'<div class="iask"><b>{_t("item.ask")}</b>' + "".join(f'<p>{L(x)}</p>' for x in waitq if x) + '</div>'
        elif pa: ask_html = (f'<div class="iask"><b>{_t("item.ask")}</b><dl>' + "".join(f'<dt>{lb}</dt><dd>{L(pa[k_])}{(ref_links(r) + mockup_link(r, ask) + canvas_line(r)) if k_ == "decide" else ""}</dd>' for lb, k_ in
                           ((_t("item.ask.decide"), "decide"), (_t("item.ask.recommend"), "recommend"), (_t("item.ask.stakes"), "stakes"), (_t("item.ask.by"), "by")) if pa[k_]) + '</dl></div>')
        elif ask: ask_html = f'<div class="iask"><b>{_t("item.ask")}</b><p>{L(ask)}{ref_links(r)}{mockup_link(r, ask)}{canvas_line(r)}</p></div>'   # present but misshaped (a hand edit): the raw line
        else: ask_html = ""
        opts = _words.options(_ww.options(ask, open_options(r, cv)))      # the options, one line each, the recommended one marked; only while his decision is open
        ol = ""
        if opts:                                      # in the root UI the answer box's cards show each option with its whole text, so the Ask block lists them only when no box is drawn (below)
            ol = ('<ol class="iopts">' + "".join(f'<li{" class=rec" if o["recommended"] else ""}><b>{e(_ol.listed(o["shown"], i))}</b>'
                                                  + (f' <span class="badge rec">{_t("home.recommended")}</span>' if o["recommended"] else "") + f'<span class="oline">{L(o["shown_line"])}</span></li>'
                                                  for i, o in enumerate(opts)) + '</ol>')
        asked = bool(ask_html) or bool(ol)            # the item asks something (an ask line or options), whether or not the options are listed in the Ask block
        # his answer is asked while the item is open and his: the model says he moves it, or its needs still hold his decision (old data, until the step 4 migration)
        his = (not done) and (mod.owner_moves or "decision" in [x.lower() for x in needs_of(r)] or bool(answer) and bool(_cstep.asks(m, str(answer.get("member") or ""))))      # the consent step is the member's whatever the wait says
        if not his: ask_html = ""
        sb_html = ""
        member = str((answer or {}).get("member") or "")      # the signed-in member of a board of several members: the step block is their part of the step, drawn only when they have one
        step_here = bool(his and not asked and _ip.step_block(r)) and (not member or _steps.takes_part(m, member))
        if step_here and answer:       # a your-step item: the step, directly under the state line, then the note box with its arrow and the Done chip
            sb_html = (f'<div class="iask istep"><b>{_t("item.your_step")}</b><div class="istepbody">{self.your_step_html(r, member=member, about=parts is None)}</div></div>'
                       f'<form class="ianswer" data-step method="post" action="{e(answer["action"])}"><input type="hidden" name="token" value="{e(answer["token"])}">'
                       f'<label class="avh" for="atext">{_t("home.step_note_aria")}</label>'
                       + _abox(f'<textarea id="atext" name="text" rows="1" maxlength="4000"></textarea>',
                               f'<div class="abtns">{self.where_tip(r, answer, parts is not None)}{_send_btn("note", " data-needs-text")}</div>') +
                       '<p class="isent warn aerr" role="alert" hidden></p>' + _step_done_chip(r["gid"]) + '</form>')
        elif step_here:                 # signed out (or no token): the step is still the page's
            sb_html = f'<div class="iask istep"><b>{_t("item.your_step")}</b><div class="istepbody">{self.your_step_html(r, about=parts is None)}</div></div>'
        others_draft = bool(member and _ip.step_block(r)) and member != _steps.member_for(m.get("step"), m)      # the draft of a step asked of another member is theirs to post
        draft_html = "" if sb_html or others_draft else self.draft_alone_html(r)      # a draft on an item that is not in the Your step block (stored before the step, or a step that is not his) is still on the page, under the state line
        others = bool(member) and not _mgates.may_answer(m, member)      # the item asks another member: a note box, which answers nothing
        form = sb_html or (self.answer_html(r, answer, comment_only=others, brief=parts is not None) if his else "")
        if his and ol and "data-cards" not in form:   # no answer box with cards is drawn (signed out, or no token): the options are still the page's, as a list in the Ask block
            ask_html = (ask_html[:-len('</div>')] + f'<b class="osub">{_t("home.options")}</b>' + ol + '</div>') if ask_html else f'<div class="iask"><b>{_t("home.options")}</b>{ol}</div>'
        cform = "" if his else self.answer_html(r, answer, comment_only=True, brief=parts is not None)     # an item he does not move: the comment box takes the answer box's slot, open
        # ---- the wait and its chases
        wait_html = self.wait_html(r, mod, wtext, ((wlab.capitalize(), self.wait_day(wend)) if wend else None if not (_ip.wait_shows_end(w_) or _model.server_end(m)) else (_t("wait.label.end"), _t("item.no_end_date"))), post, who_html) if waiting and w_ else ""
        # ---- the sidebar: mover, owner and creator first, then project, then, priority, wake, anchors, the GitHub issue
        tk = proj_top(r) or pk                        # the project it shows is the top-level one; the link stays the page the item is filed on (pk), as the gbrain page link below does
        has_proj_page = (pk in self.proj or tk in self.proj) and bool(self.label_scope(tk))      # the Project field already names it through proj_label, scope and all, but only on a multi-scope instance (label_scope's own rule): the sidebar's own Group field below is left out then, so the group is read once, not twice; a single-scope instance has no scope on the Project row (label_scope hides it there too), so Group still carries it
        if pk in self.proj: prj = f'<a href="{e(_view("/" + pk))}">{e(self.proj_label(tk))}</a>'
        elif tk in self.proj: prj = f'<a href="{e(_view("/" + tk))}">{e(self.proj_label(tk))}</a>'      # the filed page has no row of its own: the project's page stands in
        elif pk: prj = (f'<code>{e(tk)}</code> <span class="dim">·</span> ' if tk != pk else "") + f'<code>{e(pk)}</code> <span class="aflag">{_t("item.page_missing")}</span>'      # the flag sits beside the page that is missing, the one the item is filed on
        else: prj = f'<span class="dim">{_t("item.no_project")}</span>'
        if mirror: prj += f' <span class="dim">·</span> <a href="{e(mirror)}" target="_blank" rel="noopener">{_t("item.gbrain_page")}</a>'
        then_v = who_html(mod.then) if mod.then else ""      # who takes it after his answer: the sidebar's Then row, only while it stands (the owner moves the item, or picks it up when its wait ends)
        pr = str(m.get("priority") or "p2")
        prio = '<span class="tag t-p1">P1</span>' if pr == "p1" else e(pr.upper())      # P1 red; P2 and P3 plain
        wk = wake_of(r)
        wlabel = {"relay": _t("wait.label.ask_by"), "anchor": _t("wait.label.backstop"), "item": _t("wait.label.backstop"), "list": _t("wait.label.backstop")}.get(w_.kind if w_ else "", _t("item.wake")) if (w_ and (w_.until or w_.backstop)) else _t("item.wake")
        wakev = e(self.when(wk)) if (wk and not done and not waiting) else (e(self.wait_day(wend)) if (waiting and wend) else "")
        gu = self._issue_url(r["gid"], self.data_dir)       # in the sidebar: the item's GitHub issue, when it has one and the mirror is on
        ghl = (f'<a class="hgh" href="{e(gu)}" target="_blank" rel="noopener" title="{esc_dq(_t("item.github_issue_tip"))}">{_t("item.github_issue")}</a>' if gu else "")
        def grp(*fields):                             # one sidebar group: a small heading over each value, a thin line between groups
            body = "".join(f'<dt>{h}</dt><dd>{v}</dd>' for h, v in fields if v)
            return f'<dl class="sgrp">{body}</dl>' if body else ""
        olab, ov = self.owner_row(r, contact)
        cl, cv = self.creator_row(r)
        ml, mv = self.mover_row(r)
        who_rows = (f'<dt>{ml}</dt><dd>{mv}</dd>' if mv else "") + (f'<dt>{olab}</dt><dd>{ov}</dd>' if ov else "") + (f'<dt>{cl}</dt><dd>{cv}</dd>' if cv else "")      # Mover first, then Owner, then Creator, in one group
        acnt = f'<span class="count">{alist.count("<li>")}</span>'
        side = ((f'<dl class="sgrp">{who_rows}</dl>' if who_rows else "") + grp((_t("item.project"), prj), (_t("item.group"), "" if has_proj_page else e(self.item_group(r)))) + grp((_t("item.then"), then_v)) + grp((_t("item.priority"), prio))
                + grp((wlabel if waiting else _t("item.wake"), wakev))
                + (f'<dl class="sgrp"><dt>{_t("item.anchors", count=acnt)}</dt><dd><ul class="alist">{alist}</ul></dd></dl>' if alist else "")
                + grp(("GitHub", ghl))
                + self.more_html(r, done))
        # ---- the header line: [state tag] · since (the words and colors of the lists; the mover, the then and the project are the sidebar's Mover, Then and Project rows, never this line), then why it ended when it has
        kind_ = self.state_kind(r)
        bits = [_ui.tag(kind_)]
        if since:
            stamp_ = self.stamp(datetime.datetime.fromtimestamp(since, self.now.tzinfo))
            bits.append(stamp_ if done else _t("item.since", when=stamp_))
        if done and by: bits.append(_t("item.by", who=f'<a href="{e(id_href(by))}">{e(shown(by))}</a>'))
        if not_taken: bits.append(f'<span class="iwarn">{_t("item.not_taken")}</span>')
        sline = " · ".join(bits)
        act = self.act_parts(r) if kind_ == _ui.AGENT else None      # an item on an agent shows its last activity beside the state, as its row on the home page does: the age, the pill, what it was and when
        act_html = f'<div class="ir-actl"><span class="ir-lbl">{esc(_t("home.last_label"))}</span>{act[0]}{act[1]}</div>' if act else ""      # the label tells this age from the "since" one beside the state
        said = "" if not done else (_t("item.no_outcome") if oc == "unrecorded" else (_ip.clean(why) or (_t("item.no_outcome") if not by else "")))
        said_shown = _words.tr(said)
        reason_html = f'<p class="ireason">{M(said_shown)}</p>' if said else ""
        goal_html = f'<p class="igoal">{self.mentions(e(_words.tr(goal)), r["gid"])}</p>' if goal and goal != title else ""
        font_css = str(_cfg.get("instance", "font_css") or "")
        # Next, Background, History and Comments are folds: Next and Background open, History and Comments closed (the page's folds remember a reader's choice per browser, as the board's)
        comm = f'<ul class="hist">{"".join(self._log_row(x, r["gid"]) for x in said_)}</ul>' if said_ else f'<p class="empty">{_t("item.no_comments")}</p>'      # the list only: the form is drawn in the answer box's slot
        desc = (r.get("description") or "").strip()
        dsc = f'<div class="desc md">{self.md_html(desc, r["gid"])}</div>' if desc and desc != r["subject"] else f'<p class="empty">{_t("item.none")}</p>'
        outcome_text = str(m.get("outcome_text") or "").strip() if done else ""      # how a closed item ended, in bullets, kept apart from the description (a close leaves that as it was); an open item, or a close with no outcome text, has no block
        outcome_html = fold("outcome", _t("item.outcome"), f'<div class="desc md">{self.md_html(outcome_text, r["gid"])}</div>', True, "ioutcome") if outcome_text else ""
        canvas_html = "" if parts is not None else (lambda b: b + _ui_canvas.ITEM_FIT if b else "")("".join(_ui_canvas.item_block(r["gid"], fit=True)))      # every canvas of the item, whatever its state (the brief draws its own, ui/brief.py)
        cline = canvas_line(r, record=True)      # the item keeps its canvas after the answer and the close: where no question above draws the link, the page draws it on its own
        drawn = sb_html + draft_html + ("" if "ianswer cvcarried" in form else ask_html) + ("" if sb_html else (form or cform))
        cline_html = f"<p>{cline}</p>" if cline and "askcanvas-link" not in drawn else ""
        if parts is not None:      # what the brief draws (ui/brief.py): the goal, what happened, what the item holds now and what comes next
            gline = (_bt.goal_of(desc) if desc != r["subject"] else None) or goal      # the goal the description states, else the stored one
            until = f'<b>{e(wlab.capitalize())}</b> {e(self.wait_day(wend))}' if wend else ""      # the wait's end, in the words and the date style of the item page's wait block
            dated = bool(until) and wtext == _t("wait.a_date")      # "a date" says nothing beside the date itself
            # what is being done now, and since when: the newest status line in progress, else (an item on an agent, or one with no wait to show) the first open step that is not his. Only a status line says since when. Next is the first open step after it in list order, else another one (`after_now`); `nline` stays for a box that asks, which draws no step under way.
            steps_ = [x for x in opens if not _steps.is_his(x["text"])]      # a line that names nobody counts as his
            running = None if done else max(_work.in_progress(m), key=lambda l: l["ts"], default=None)
            first = steps_[0] if steps_ and not done and running is None and (kind_ == _ui.AGENT or not (until or wtext)) else None
            at = running.get("step") if running else _steps.first_line(first["text"]) if first else None
            moved = first and any(x and same_ref(_steps.opener(at), x) for x in (mod.mover, m.get("mover")))      # the line opens with the item's mover, which a board with no registry cannot tell is a session
            current = running["text"] if running else (_steps.strip_opener(at) if moved else _actors.text(at)) if first else ""      # the box names no session
            current_since = running["ts"] if running else 0
            cut = next((i for i, x in enumerate(opens) if _steps.first_line(x["text"]) == at), -1)
            following = [x for x in opens[cut + 1:] + opens[:max(cut, 0)] if not _steps.is_his(x["text"]) and _steps.first_line(x["text"]) != at]
            nline, after_now = (_actors.text(_steps.first_line(xs[0]["text"])) if xs else "" for xs in (steps_, following))
            parts.update(until=until, holder=who_html(mod.mover) if alive and mod.mover else "")
            if sb_html:
                with _words.as_written():      # the panel asks whether the step repeats the brief's question, both as written
                    parts.update(step_written=self.your_step_html(r, member=member, about=False))
            parts.update(now=self.md_line(current, r["gid"]) if current else "", now_since=current_since,
                         goal=self.md_line(gline, r["gid"]) if gline and gline != title else "", said=M(said_shown) if said else "",
                         rows=_ptl.with_files(_ptl.rows(checklist, m, answers_of(r)), self.file_rows(r)), closed=done, ended=since if done else None, kind=kind_, own_since=since, not_taken=not_taken, waiting_on="" if dated else e(wtext), oc=oc,
                         reason=M(_words.tr(_ip.clean(why))) if done and _ip.clean(why) else "", by=f'<a href="{e(id_href(by))}">{e(shown(by))}</a>' if done and by else "",
                         outcome=outcome_text, nline=self.md_line(nline, r["gid"]) if nline else "", after_now=self.md_line(after_now, r["gid"]) if after_now else "", then=e(_actors.label(who_text(mod.then))) if mod.then else "",
                         stepdraft=self.draft_alone_html(r) if sb_html and not others_draft else "",
                         r=r, mod=mod, ask=ask_html, pa=pa, ol=ol, step=sb_html, box="" if sb_html else (form or cform), draft=draft_html, wait=wait_html,
                         sent=self.sent_html(answer, who_text(mod.mover) if alive else ""))
            return ""
        return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">'
                f'{_pt.head(f"{rid(r)} · {title_shown}", _pt.board_name())}' + (f'<link rel="stylesheet" href="{e(font_css)}">' if font_css else "")
                + _THEME_HEAD + _FOLD_HEAD + _APP_HEAD + f'<style>{_timing.parted("css")(self._css)()}</style></head>' + _frame_open('class="itempage" id="top"') + _timing.parted("header")(self.page_header)(chips=chips) +
                _back_to_panel(_gh.href_id(r["gid"])) + f'<div class="ihead"><h1><span class="hid">{e(rid(r))}</span> {self.mentions(e(title_shown), r["gid"])}</h1>{_words.control(r)}</div>{goal_html}{self.sent_html(answer, who_text(mod.mover) if alive else "")}'
                # the sidebar comes first in the source; from 768px wide the grid puts it in the right-hand column. On a phone
                # (one column) the CSS orders it after the state line, the Ask and the answer box and before Next (the Ask first, not a screen below the fields as on GitHub's mobile page)
                f'<div class="ilayout"><aside class="iside" aria-label="{e(_t("item.details"))}">{side}</aside><div class="imain">'
                f'<div class="istat"><p class="istate">{sline}</p>{" ".join(extra)}{act_html}</div>{reason_html}{outcome_html}{cline_html}{canvas_html}{sb_html}{draft_html}{"" if "ianswer cvcarried" in form else ask_html}{"" if sb_html else (form or cform)}{wait_html}'
                + ("" if done and not checklist else fold("next", _t("item.after_wait") if waiting else _t("item.next"), nxt, True))
                + fold("description", _t("item.background"), dsc, True)
                + fold("history", _t("item.history", count=f'<span class="count">{count}</span>'), hist)
                + fold("comments", _t("item.comments", count=f'<span class="count">{len(said_)}</span>'), comm)
                + f'</div></div>' + (f'<script>(function(){{{_LACT_JS}}})();</script>' if act_html else "") + _STICK_JS + '</main>' + _timing.parted("panel")(self.panel_tail)() + _FAB_PAIR + _THEME_JS + _RELOAD_JS + _TOTOP_JS + _COPY_JS + _SAID_JS + _BFCACHE_JS + (_ANSWER_JS + _CARDS_JS + _attach.bundle() + "<script>" + _ABOX_JS + "</script>" + _SENDKEY_JS if '<form class="ianswer' in form + cform else "") + '</body></html>')
    def wait_day(self, v) -> str:
        """A wait's end as a person reads it: "Sat Mar 28th" for a date, "Sat Mar 28th 09:00" for a date and a time (the board's zone); the text itself when it reads as neither."""
        t = str(v or "").strip().replace(" ", "T")
        try:
            if "T" in t: return self.when(datetime.datetime.fromisoformat(t[:16]).replace(tzinfo=self.now.tzinfo))
            return self.when(datetime.date.fromisoformat(t[:10]))
        except ValueError: return str(v or "")
    def matches_rows(self, r, w) -> list:
        """The row of an open anchor wait that says how the watch is going: the notices logged for its anchor since the wait's own stamp (service/watching.anchor_matches), "none since <day>" when there are none; [] for any other wait."""
        if w.kind != "anchor" or not is_open(r): return []
        try: got = _watching.anchor_matches(r, getattr(self, "anchors", None))
        except Exception: return []      # the page never fails over a count
        if got is None: return []
        try: dropped = _watching.anchors_unwatched(r, getattr(self, "anchors", None))
        except Exception: dropped = False
        if dropped:      # the hub drops this anchor on a shared board: no count, whatever the log holds; the row says so and where the consent stands
            try: chan = _watching.anchors_unwatched_channel(r, getattr(self, "anchors", None))
            except Exception: chan = False
            has = _consent.of(r.get("metadata")) is not None
            key = ("wait.not_watched_channel" if chan else "wait.not_watched") + ("_consent" if has else "")
            return [(_t("wait.matches"), _t(key))]
        n, last, floor = got
        since = esc(self.when(floor))
        text = _t("wait.matches_n", n=n, since=since, last=esc(self.when(last))) if n else _t("wait.matches_none", since=since)
        return [(_t("wait.matches"), text + " " + _xp.explain("wait-matches", _t("wait.matches_help"), _t("wait.matches")))]
    def consent_rows(self, r) -> list:
        """The row of an item with a consent record (model/consent.py): its state and what may cross, naming the source and never holding its text; [] for none."""
        c = _consent.of(r.get("metadata"))
        if c is None: return []
        e = esc
        state = _t("consent.state." + c["state"].lower(), member=e(c["member"]), source=e(c["source"]))
        return [(_t("consent.label"), f'{state} <span class="dim">({e(c["source"])}: {e(c["condition"])}; {e(_t("consent.scope." + c["may_cross"]))})</span>')]
    def wait_html(self, r, mod, wtext, end, post, who_html) -> str:
        """The wait line and the chases of a waiting item: what it waits on in full (an anchor's link and event, the items it waits after and whether each is
        open, the party a relay waits on, a time's basis or his words), who watches, until when, who takes it after, and every chase logged on it."""
        e = esc; m = r["metadata"]; w = mod.wait; rows = []
        by_server = bool(end) and bool(_model.server_end(m))      # the end is the day the server stored when the call gave none
        if w.kind == "list" and mod.waits:      # a wait on a list: each line with its tick, then the one backstop day (no chases: a list is never chased)
            rows = [(_t("wait.waits_on"), self.wait_list_html(r, mod, page=True)), (_t("wait.label.backstop"), e(self.wait_day(w.backstop)) + " " + _xp.explain("wait-backstop", _t("wait.list.help_backstop"), _t("wait.label.backstop"))), (_t("wait.picks_up"), f'<b>{who_html(post)}</b>' if who_html(post) else "")]
            rows += [(_t("item.then"), f'<b>{who_html(mod.then)}</b>')] if mod.then and who_html(mod.then) else []
            return f'<section class="iwait"><h2>{_t("state.wait")}</h2><dl class="iwl">' + "".join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows if v) + '</dl></section>'
        if w.kind == "anchor":
            what = self.wait_anchor_html(r, w, full=True)      # the stored anchor in full, else the ones scoped to the item
        elif w.kind == "item":
            opn = set(after_open(r))
            what = ", ".join(f'<a href="{e(id_href(g))}">{e(shown(g))}</a> <span class="dim">{_t("wait.state_open" if (g in opn or w.queued) else "wait.state_closed")}</span>' for g in w.after) or _t("wait.item_none")
            if w.queued: what += f' <span class="dim">· {e(_t("wait.queued"))}</span> ' + _xp.explain("wait-queued", _t("wait.queued_help"), _t("wait.queued"))
        elif w.kind == "relay": what = self.mentions(e(_words.tr(_wat.subject_of(m))), r["gid"]) + f' <span class="dim">{_t("wait.relay_note", who=e(_model.wait_owner(mod)))}</span>'
        else:
            what = e(wtext) if wtext and wtext != _t("wait.a_date") else _t("wait.a_date")
        rows += [(_t("wait.waits_on"), what), (_t("wait.watched_by"), e(_ip.watched_by(w.kind)))] + self.matches_rows(r, w) + self.consent_rows(r) + ([(e(end[0]), e(end[1]) + (f' <span class="dim">({e(_t("wait.end_by_server"))})</span>' if by_server else ""))] if end else []) + [(_t("wait.picks_up"), f'<b>{who_html(post)}</b>' if who_html(post) else "")] + ([(_t("item.then"), f'<b>{who_html(mod.then)}</b>')] if mod.then else [])
        wwords = _wt.words_of(m)
        if wwords.get("quote"):
            rows.append((_t(self.words_key()), f'{e(wwords["quote"])}' + (f' <span class="dim">({e(wwords["source"])})</span>' if wwords.get("source") else "")))
        ch = _ip.chase_rows(m)
        if ch:
            def one(c):
                try: at = self.when(float(c.get("at") or 0))
                except (TypeError, ValueError): at = ""
                who = _actors.label(shown_ref(str(c.get("by") or "")))      # "" for a session: its note stands alone
                by = f'<b>{self.mentions(e(who), r["gid"])}</b>: ' if who else ""
                return f'<li><span class="dim">{e(at)}</span> · {by}{self.mentions(e(str(c.get("note") or "")), r["gid"])}</li>'
            more = " " + _xp.explain("wait-chases", _t("wait.chase_help", n=_wat.CHASES_MAX, owner=_model.wait_owner(mod)), _t("wait.chases")) if w.kind in _wat.CHASE_KINDS else ""
            rows.append((_t("wait.chases"), f'{len(ch)}{more}<ul class="ichases">{"".join(one(c) for c in ch)}</ul>'))
        elif w.kind in _wat.CHASE_KINDS: rows.append((_t("wait.chases"), f'<span class="dim">{_t("wait.none_yet")}</span>'))
        return f'<section class="iwait"><h2>{_t("state.wait")}</h2><dl class="iwl">' + "".join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows if v) + '</dl></section>'
    def more_html(self, r, done) -> str:
        """The sidebar's closed "More details" fold: the fields the page showed before the item model and the sidebar's rows do not cover (agent at work on the item, due, confirmed and
        stale, a leftover old work list, after and observers, a wait's basis and his words). Nothing is dropped, and it is one fold to delete once the owner has seen the page."""
        e = esc; m = r["metadata"]; L = lambda x: self.mentions(e(x), r["gid"])
        def grp(*fields):
            body = "".join(f'<dt>{h}</dt><dd>{v}</dd>' for h, v in fields if v)
            return f'<dl class="sgrp">{body}</dl>' if body else ""
        due_b = self.due_badge(r) if not done and due_of(r) else ""
        ca = confirmed_at(r); conf = ""
        if not done and ca > 0:            # when the item was last confirmed true; " · stale" past its lane's limit
            conf = (f'{e(self.when(ca))}' + (f' <span class="iwarn stw" title="{e(stale_tip(r, self.mover_name))}">{_t("more.stale")}</span>' if r.get("_fresh") == "stale" else ""))
        waits = ""                                    # what it waits on, who observes it (open items only)
        if not done:
            af = after_of(r)
            if af:
                opn = set(after_open(r))
                waits += f'<dt>{_t("more.after")}</dt><dd>' + " · ".join(f'<a href="{e(id_href(g))}">{e(shown(g))}</a> <span class="dim">{_t("wait.state_open" if g in opn else "wait.state_closed")}</span>' for g in af) + '</dd>'
            ob = [x for x in observers_of(r) if _actors.label(shown_ref(x))]      # a session observer is no name a member reads
            if ob: waits += f'<dt>{_t("more.observers")}</dt><dd>{self.mentions(e(", ".join(shown_ref(x) for x in ob)), r["gid"])}</dd>'
        agents = [] if done else list(dict.fromkeys(a for a in (_actors.label(_work.agent_name(l["agent"])) for l in _work.in_progress(m) if l["agent"]) if a))   # who is working on it now
        wbasis = "" if done else e(_wt.basis_of(m))
        wwords = {} if done else _wt.words_of(m)
        wwhy = (f'{e(wwords["quote"])} <span class="dim">({e(wwords["source"])})</span>' if wwords.get("source") else e(wwords["quote"])) if wwords else ""
        body = (grp((_t("state.agent"), " · ".join(L(a) for a in agents)))
                + grp((_t("more.due"), due_b), (_t("more.confirmed"), conf))
                + (f'<dl class="sgrp">{wk}</dl>' if (wk := self.work_html(r)) else "")
                + (f'<dl class="sgrp">{waits}</dl>' if waits else "")
                + grp((_t("wait.waits_on"), wbasis), (_t(self.words_key()), wwhy)))
        return f'<details class="fold imore" data-fold="item.more"><summary><h3>{_t("item.more_details")}</h3></summary>{body}</details>' if body else ""
