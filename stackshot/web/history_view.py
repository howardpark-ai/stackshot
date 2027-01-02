"""The History of an item as web/render.py's Board draws it (the search index reads it), with the tag for a recorded word. The pages draw their own, translated,
in ui/render_item.py. web/render.py builds its Board on HistoryViews and imports the moved names back. The class uses the Board that inherits it: now, data_dir, proj,
sess_of, sess_html, mover_name, proj_label, md_line and when."""
import json, os, re
from stackshot.core import config as _cfg
from stackshot.core import legacy_owner as _lo   # an old version of an item (from the store's history) read as the current code reads it: History only, never written back
from stackshot.core import members as _members
from stackshot.core import proc as _proc
from stackshot.core.text import one_line
from stackshot.web import item_history as _ihist   # the commits of an item's file in the store's git, kept per item (item_history.py)
from stackshot.web import itempage as _ip  # the item page's words on the item model: since, next lines
from stackshot.web.item_markdown import md_block
from stackshot.web.ui.text_shared import esc, badge
from stackshot.web.ui.state_shared import (due_of, needs_sessions, needs_kind, shown_ref, same_ref, after_of, after_open, is_held, wake_of, wait_date_of,
    answers_of, ask_of, _vtime, shown, proj_key, outcome_word, outcome_of)
from stackshot.model import title_label as _tl   # the leading tag an older title still carries, hidden wherever a title is shown (title_label.py)
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.model.ask_shape import options_of, parse_ask
from stackshot.model.answer_code import AnswerKind
from stackshot.model import work as _work   # an item's work lines
from stackshot.model import said as _said   # the trailers: his words on an item, a tag on the History line of the write that recorded them, the quote behind it
from stackshot.model import states as _states   # an open item's stored state, or the one derived from its fields (states.py)
from stackshot.model import steps as _steps   # the checklist behind next: done, dropped and open steps (steps.py)
from stackshot.model import model as _model   # the item model: dead, alive or waiting, the mover and the wait (model.py)
from stackshot.audit import hourly_log as _hlog   # the hourly audit lines written on an item (History lines)
from stackshot.waits import stall as _stall   # the steps of the stall pass written on an item (History lines)
from stackshot.waits import handover as _hov   # a finished step handed the item on: the record behind a History line (handover.py)
from stackshot.waits import quiet as _quiet   # what a front agent was or was not told of an item, one History line each
from stackshot.github import ghsync as _gh   # how an id is written for a person, and the refile lines

WHOSE ={"call": "your call", "relay": "on others", "": "on agent"}   # whose move, in words: needs_kind → the board's names
_OWNER = _members.first().name   # whom a Next line addresses with "<owner>:"
HISTORY_CAP = 50
HIST_NEXT_CLIP = 160


class HistoryViews:
    """The History, drawn from the model and the store's git by the Board that inherits this."""
    # ---------------- the trailers: his words on an item ----------------
    def said_tag(self, r, n, tag, who="", checked=True):
        """The History's tag for one of his recorded words, on the line of the write that recorded them: "Acked-by the owner",
        reading "Acked-by the owner · unchecked" itself when the transcript could not be read. It expands (a details element) to the
        quote, the session he said it in (linked like other session names), the message's time in the board's zone, and whether
        it was checked. Anchored said-<n> (the entry's position on the item), where the issue's trailer link lands."""
        e = esc
        ents = _said.entries_of(r["metadata"]); ent = ents[n - 1] if 0 < n <= len(ents) else None
        if ent is not None: checked = ent["checked"]
        label = f"{tag} {who or _OWNER}" + ("" if checked else " · unchecked")
        summary = f'<summary>{badge(label, "said" + ("" if checked else " unchecked"))}</summary>'
        if ent is None:
            return f'<details class="said" id="{e(_said.anchor(n))}">{summary}<div class="sbody"><span class="dim">the item holds no record of this entry</span></div></details>'
        x = self.sess_of(ent["session"]) or {}
        nm = x.get("name") or ent["session"] or "an unknown session"
        sess = self.sess_html(nm)
        when = f' · {e(self.when(ent["ts"]))}' if ent["ts"] else ""
        chk = "checked against the transcript" if checked else "unchecked" + (f": {e(ent['why'])}" if ent.get("why") else "")
        if ent["kind"] == _said.ACTED:        # a pasted result that proves a step was done, not his words
            return (f'<details class="said" id="{e(_said.anchor(n))}">{summary}<div class="sbody"><blockquote>{e(ent["quote"])}</blockquote>'
                    f'<span class="smeta">pasted in {sess}{when} · {chk} · proof of a step, not his words</span></div></details>')
        return (f'<details class="said" id="{e(_said.anchor(n))}">{summary}<div class="sbody"><blockquote>{e(ent["quote"])}</blockquote>'
                f'<span class="smeta">{e(_OWNER)} in {sess}{when} · {chk}</span></div></details>')
    HISTORY_CAP = HISTORY_CAP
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
    HIST_NEXT_CLIP = HIST_NEXT_CLIP
    def hist_field(self, r, field, text, suffix=""):
        """One text field's change as a History bullet and its fold (item model section 8, the field named, never the whole field re-dumped) → (bullet html, fold html).
        next: the new text's first line, clipped to HIST_NEXT_CLIP characters (markdown as the Next list reads it), with a closed fold for the rest when there is any; ask, options,
        description: "<field> edited" and a closed fold with the new text; a field emptied: "<field> cleared". `suffix`: a bundle's " (2×, 09:00–09:01)"."""
        t = str(text or "").strip()
        if not t:
            return f"{field} cleared" + esc(suffix), ""
        if field == "next":
            lines = [ln for ln in t.splitlines() if ln.strip()]
            shown = _ip.clip_md(lines[0], HIST_NEXT_CLIP)
            bullet = "next: " + self.md_line(shown, r["gid"]) + esc(suffix)
            more = len(lines) > 1 or shown != _ip.clean(lines[0])
            title = "the whole next"
        else:
            bullet, more, title = f"{field} edited" + esc(suffix), True, f"the new {field}"
        fold = f'<details class="ehold"><summary class="more">{title}</summary><div class="body md">{md_block(t)}</div></details>' if more else ""
        return bullet, fold
    @staticmethod
    def hist_bullets(items):
        """[(bullet html, fold html)] → the entry's body: one line each."""
        return "".join(f'<div class="eb">{b}{f}</div>' for b, f in items)
    def item_events(self, r):
        """The item's history as (ts, kind, html) tuples, one per change, newest first (item_log without the merge, the author and the plain text); → ([(ts, kind, html)], n_more)."""
        evs, more = self.item_log(r, merge=False)
        return [(x["ts"], x["kind"], x.get("brief", x["html"]).replace('</div><div class="eb">', "; ")) for x in evs], more     # a bullet each, without the fold that holds a field's text (the migration comment, the search index)
    def item_log(self, r, merge=True):
        """The item's history as events, newest first, at most HISTORY_CAP → ([(ts, kind, html)], n_more). Always derived from the store's git by diffing
        consecutive versions (item_versions), also with the GitHub mirror on: since an earlier change the issue carries no history comments, so the issue is no
        source of it (until then, with the mirror on, the issue's comments were): created; whose move (needs); owner; due; on hold / back from hold; completed /
        reopened; priority; project; subject, next, ask and description edits; a confirm with nothing else changed. One entry per revision (the item page): its author
        (`written_by`, which every save records since step 1; an older revision names none), then everything the revision changed; a comment he wrote on GitHub is an entry of its own.
        merge=False gives one entry per change instead (item_events).
        → ([{ts, kind, html, who, what (the entry as plain text), comment (True: it belongs under Comments)}], n_more)."""
        e = esc
        def fev(field, text):          # a text field's change: its bullet and, in the 4th place, the fold with its text
            b_, f_ = self.hist_field(r, field, text); return ("edit", b_, None, f_)
        def owner(v):          # a cloud owner's name: the version's owner_name, else today's when it is the same owner
            m = v.get("metadata") or {}; o = m.get("owner") or v.get("owner") or ""
            x = self.sess_of(o, m.get("owner_name") or (r["metadata"].get("owner_name", "") if o == r["owner"] else "")) or {}
            return x.get("name") or x.get("id") or "nobody"        # the creator: the History says "created by" and nothing more of it
        def mover_of(v):       # step 4b: who moves the item in this version, as the model reads its fields ("" for a closed or a waiting item)
            try:
                mod = _model.derive(v, self.now.timestamp(), after_open=after_open)
            except Exception: return ""
            return mod.mover if mod.state == _model.ALIVE else ""
        def mover_show(w): return "no one" if not w else (w if _members.is_member(w) else self.mover_name(w))
        def whose(v):
            if is_held(v): return "parked"
            return "completed" if v.get("status") == "completed" else WHOSE[needs_kind({"metadata": v.get("metadata") or {}})]
        def due(v): return due_of({"metadata": v.get("metadata") or {}})
        def proj(v):
            k = proj_key({"metadata": v.get("metadata") or {}})
            return self.proj_label(k) if k in self.proj else (k or "no project")
        out = []
        vs = self.item_versions(r); prev = None
        for vi, (ts, v) in enumerate(vs):
            m = v.get("metadata") or {}; ev = []
            if prev is None:
                ev.append(("created", f"created as “{e(_tl.bare(v.get('subject')))}” · {e(whose(v))} · " + (f"mover {e(mover_show(mover_of(v)))} · " if mover_of(v) else "") + f"created by {e(owner(v))}"   # the subject it was born with
                           + "".join(" " + self.said_tag(r, n, x["tag"], "", x["checked"]) for n, x in _said.new_entries(None, m))))   # his words the first version already held
                rl = _gh.refile_line(None, m)          # "Refile itself": filed under another project, moved to the owner's
                if rl: ev.append(("project", e(rl)))
            else:
                pm = prev.get("metadata") or {}
                ps, s_ = str(prev.get("status") or "open"), str(v.get("status") or "open")
                ph, h_ = is_held(prev), is_held(v)          # a hold is a property of an open item (legacy versions: status on_hold), not a status
                if ps != s_ or ph != h_:
                    if s_ == "completed":
                        oc, why, by = outcome_of(v)   # an item closed before then says only "completed"
                        ev.append(("completed", "completed" + (f" · <b>{e(outcome_word(oc))}</b>" if oc else "") + (f" by {e(shown(by))}" if by else "") + (f" — {e(why)}" if why else "")))
                    elif h_ and not ph:
                        w = wake_of(v); ev.append(("hold", "parked" + (f" · wake {e(self.when(w))}" if w else "")))
                    elif ph and not h_: ev.append(("unhold", f"unparked · {e(whose(v))}"))
                    elif ps == "completed": ev.append(("reopened", f"reopened · {e(whose(v))}"))
                if not h_ and not ph and s_ != "completed" and ps == s_:
                    a, b = needs_kind({"metadata": pm}), needs_kind({"metadata": m})
                    if a != b:
                        po = options_of(prev) if a == "call" else []    # the options leave the page with the decision and stay here
                        pk = ask_of(prev) if a == "call" else ""        # and so does the ask, its Decide part (the raw line if misshaped)
                        pk = ((parse_ask(pk) or {}).get("decide") or pk) if pk else ""
                        ev.append(("needs", f"whose move: {e(WHOSE[a])} → <b>{e(WHOSE[b])}</b>"))
                        if pk: ev.append(("needs", f"the ask was: {e(_ip.clip(pk, 160))}", None, f'<details class="ehold"><summary class="more">the whole ask</summary><div class="body md">{md_block(ask_of(prev))}</div></details>'))
                        if po: ev.append(("needs", "the options were: " + "; ".join(f'{e(_ol.listed(o["label"], i))}{" (recommended)" if o["recommended"] else ""}' for i, o in enumerate(po))))
                    elif [shown_ref(x) for x in needs_sessions({"metadata": pm})] != [shown_ref(x) for x in needs_sessions({"metadata": m})]:   # the sessions named changed, the lane not
                        ns = [shown_ref(x) for x in needs_sessions({"metadata": m})]; ev.append(("needs", "needs: <b>" + e(", ".join(ns)) + "</b>" if ns else "needs: no session named any more"))
                elif is_held(v) and is_held(prev) and wait_date_of(prev) != wait_date_of(v):
                    w = wait_date_of(v); ev.append(("hold", f"wake {'set to ' + e(self.when(w)) if w else 'cleared'}"))
                if not h_ and not ph and s_ != "completed" and ps == s_ and wait_date_of(prev) != wait_date_of(v):   # a date that is no wait (a backstop): set, moved or gone
                    w = wait_date_of(v); ev.append(("hold", f"backstop {'set to ' + e(self.when(w)) if w else 'cleared'}"))
                if s_ != "completed" and after_of({"metadata": pm}) != after_of({"metadata": m}):   # what it waits on
                    af = after_of({"metadata": m}); ev.append(("hold", "after: <b>" + e(", ".join(shown(g) for g in af)) + "</b>" if af else "after cleared: nothing left to wait on"))
                if s_ != "completed" and (pm.get("state") != m.get("state") or any(pm.get(k) != m.get(k) for k in _states.CARRY_FIELDS)):   # where it stands, with what the state carries
                    ev.append(("hold", (f"state {e(pm['state'])} → <b>{e(m['state'])}</b>" if pm.get("state") in (*_states.STATES, *_states.LEGACY_STATES) and pm.get("state") != m.get("state") else f"state <b>{e(m['state'])}</b>") + "".join(f" · {k}: {e(_ip.clip(m[k], 300))}" for k in _states.CARRY.get(m["state"], ()) if m.get(k)) if m.get("state") in _states.STATES
                               else f"state cleared (was {e(pm.get('state'))})"))
                if s_ != "completed" and (pm.get("draft") or "") != (m.get("draft") or ""):   # the draft's own line its text is on the item
                    ev.append(("edit", "draft cleared" if not m.get("draft") else "draft edited" if pm.get("draft") else "draft set"))
                if s_ != "completed" and (pm.get("draft_head") or None) != (m.get("draft_head") or None):   # the draft's header facts, drawn above its box
                    ev.append(("edit", "draft head cleared" if not m.get("draft_head") else "draft head edited" if pm.get("draft_head") else "draft head set"))
                if s_ != "completed" and (pm.get("ask_rows") or None) != (m.get("ask_rows") or None):   # the rows under the question
                    ev.append(("edit", "ask rows cleared" if not m.get("ask_rows") else "ask rows: " + e("; ".join(" | ".join(r.values()) for r in m["ask_rows"]))))
                if s_ != "completed" and (pm.get("links") or None) != (m.get("links") or None):   # the reference links beside the ask
                    ev.append(("edit", "links cleared" if not m.get("links") else "links edited" if pm.get("links") else "links set"))
                if s_ != "completed" and pm.get("rank") != m.get("rank"):   # the builder's queue order
                    ev.append(("hold", f"rank set to <b>{e(m['rank'])}</b>" if m.get("rank") else f"rank cleared (was {e(pm.get('rank'))})"))
                if s_ != "completed":                       # a step the stall pass took (its mover's pane had no turn running), one line each, said by stackshot
                    for x in _stall.new_entries(pm, m): ev.append(("stall", "stackshot: " + e(x["text"])))
                    for x in _hlog.new_entries(pm, m): ev.append(("stall", "stackshot: " + e(x["text"])))      # the hourly audit line (audit/hourly.py), its own log
                if s_ != "completed":                       # a front agent's notice about the item (told on his next turn, or not told), the board keeps the news either way
                    for x in _quiet.new_entries(pm, m): ev.append(("front", "stackshot: " + e(x["text"])))
                if s_ != "completed" and ps == "open":      # a mover change, in the model's words; a close or a reopening says its own line
                    mv_a, mv_b = mover_of(prev), mover_of(v)
                    if mv_a and mv_b and mv_a != mv_b and not same_ref(mv_a, mv_b):      # a hold or a wait takes the mover away: its own line says that
                        ev.append(("mover", f"mover: {e(mover_show(mv_a))} → <b>{e(mover_show(mv_b))}</b>"))
                ho_ = _hov.fresh(pm, m) if s_ != "completed" else {}       # a finished step handed the item on, or could not: its own line (handover.py)
                if ho_:
                    ev.append(("mover", f"step hand-over: item moved{(' from ' + e(mover_show(mover_of(prev)))) if mover_of(prev) else ''} to <b>{e(mover_show(mover_of(v)))}</b>" if ho_.get("kind") == _hov.MOVED
                               else f"step hand-over: the next step is {e(self.mover_name(ho_.get('to') or ''))}'s but that session isn't running; it stays with <b>{e(mover_show(mover_of(v)) if mover_of(v) != 'no one' else 'its mover')}</b>"))
                a, b = due(prev), due(v)
                if a != b:
                    ev.append(("due", f"due set to <b>{e(self.when(b))}</b>" if not a else f"due cleared (was {e(self.when(a))})" if not b
                               else f"due moved: {e(self.when(a))} → <b>{e(self.when(b))}</b>"))
                if (pm.get("priority") or "p2") != (m.get("priority") or "p2"): ev.append(("priority", f"priority: {e(pm.get('priority') or 'p2')} → <b>{e(m.get('priority') or 'p2')}</b>"))
                if proj_key({"metadata": pm}) != proj_key({"metadata": m}):
                    rl = _gh.refile_line(pm, m)        # "Refile itself": the server moved it to its owner's project
                    ev.append(("project", e(rl) if rl else f"project: {e(proj(prev))} → <b>{e(proj(v))}</b>"))
                if prev.get("subject") != v.get("subject"): ev.append(("edit", f"subject edited (was “{e(_tl.bare(prev.get('subject')))}”)"))
                for word, line in _steps.changes(pm, m, s_ == "completed"):     # a step checked or dropped, one line each
                    ev.append(("step", f"step {word}: " + self.md_line(_ip.clip_md(line, HIST_NEXT_CLIP), r["gid"])))
                if (pm.get("next") or "") != (m.get("next") or ""): ev.append(fev("next", m.get("next")))
                pa, a_ = str(pm.get("ask") or "").strip(), str(m.get("ask") or "").strip()
                if pa != a_: ev.append(fev("ask", a_))
                if (pm.get("options") or []) != (m.get("options") or []): ev.append(fev("options", _gh._options_text(m.get("options"))))
                if (prev.get("description") or "") != (v.get("description") or ""): ev.append(fev("description", v.get("description")))
                pa_, na_ = answers_of(prev), answers_of(v)
                if len(na_) > len(pa_) and na_[:len(pa_)] == pa_:        # phase 3: his answer from the board, one line each
                    for a in na_[len(pa_):]:
                        ch, tx = str(a.get("choice") or ""), str(a.get("text") or a.get("server_note") or "")      # a step the server ticked on a mail he sent carries its own sentence, not his words
                        ev.append(("answer", f"{e(_members.recorded_by(a))} ({e(a.get('via') or 'board')}): " + (f"<b>{e(ch)}</b>" if ch else "") + (" — " if ch and tx else "")
                                   + e(tx) + (' <span class="dim">· comment</span>' if a.get("kind") == AnswerKind.COMMENT else ' <span class="dim">· note on his step</span>' if a.get("kind") == AnswerKind.STEPREPLY else "")))
                for w in _work.legacy_changes(pm, m): ev.append(("work", e(w)))   # a line of the old work list added, moved or removed (a step status is folded under its step in the page, not a line each here)
                new_said = _said.new_entries(pm, m)                          # the trailers: his words recorded by this version, a tag each
                if new_said: ev.append(("said", e(_said.recorded_words([x for _n, x in new_said])) + "".join(" " + self.said_tag(r, n, x["tag"], "", x["checked"]) for n, x in new_said)))
                if (prev.get("confirmed") != v.get("confirmed") and v.get("confirmed")
                        and {k_: ({kk: vv for kk, vv in x.items() if kk not in ("phase", "waits_on", "project_id", "last_activity", "last_pr_event")} if k_ == "metadata" and isinstance(x, dict) else x) for k_, x in prev.items() if k_ not in ("confirmed", "activity")} == {k_: ({kk: vv for kk, vv in x.items() if kk not in ("phase", "waits_on", "project_id", "last_activity", "last_pr_event")} if k_ == "metadata" and isinstance(x, dict) else x) for k_, x in v.items() if k_ not in ("confirmed", "activity")}):      # `activity` is a clock too (activity.py): seeding it is no change to the item, and neither are the stored phase and the kind of its wait that every save of an open item writes (metadata.phase, metadata.waits_on), nor the last-activity records the hub's event pass stamps (metadata.last_activity, metadata.last_pr_event)
                    ev.append(("confirm", "confirmed"))   # the confirm tool: confirmed changed alone
                pa_ = answers_of(prev)
                for a in answers_of(v)[len(pa_):]:      # phase 3: the owner's comment written on GitHub, at the comment's own time
                    if a.get("via") == "github":
                        u, t = str(a.get("url") or ""), re.sub(r"\s+", " ", str(a.get("text") or "")).strip()
                        t = t if len(t) <= 160 else t[:159].rstrip() + "…"
                        where = f'<a href="{e(u)}" target="_blank" rel="noopener">on GitHub</a>' if u else "on GitHub"
                        try: at = float(a.get("ts") or 0) or None
                        except (TypeError, ValueError): at = None
                        ev.append(("comment", f"{e(_members.recorded_by(a))} commented {where}: “{e(t)}”", at, _members.recorded_by(a)))
            who = shown_ref(one_line(v.get("written_by")))          # the revision's author (model.py: every save records it); older revisions carry none
            chg = [x for x in ev if x[0] != "comment"]
            if not merge:                                                    # one entry per change, as before (item_events)
                out += [(vi, j, {"ts": (x[2] if len(x) > 2 and x[2] else ts), "kind": x[0], "html": x[1], "who": who, "what": _ip.plain(x[1]), "comment": x[0] == "comment"}) for j, x in enumerate(ev)]
            else:
                if chg:                                                      # one entry per revision: its author and time on the header line, one bullet per change (a text field's text in a fold)
                    h = self.hist_bullets([(x[1], x[3] if len(x) > 3 else "") for x in chg])
                    out.append((vi, 0, {"ts": ts, "kind": next((k_ for k_ in ("completed", "reopened", "answer", "created", "said") if any(x[0] == k_ for x in chg)), chg[0][0]), "html": h, "who": who, "what": "; ".join(_ip.plain(x[1]) for x in chg), "comment": False}))
                for j, x in enumerate(c for c in ev if c[0] == "comment"):   # his comment written on GitHub: its own line, at the comment's own time
                    out.append((vi, j + 1, {"ts": (x[2] if len(x) > 2 and x[2] else ts), "kind": "comment", "html": self.hist_bullets([(x[1], "")]), "who": x[3] if len(x) > 3 and x[3] else _OWNER, "what": _ip.plain(x[1]), "comment": True}))
            prev = v
        out.sort(key=lambda x: (-x[0], x[1]))
        return [x for _vi, _j, x in out[:HISTORY_CAP]], max(len(out) - HISTORY_CAP, 0)
