"""anchorhub.github_notifications — a repo root anchor: the repo's notification threads and what happened on each. Part of GitHubReceiver (github.py), which holds the state these methods share."""
import os, re
from .core import _anc, _events, _merges, _ts, log, now_iso_at
from .github_read import held
from .github_token import NOTIF_OFF_WHY, NOTIF_REFUSED_WHY

class NotificationDuty:
    def notif_anchors(self):
        with self.hub.lock: return [k for k in self.hub.bindings if k.startswith("github:") and k.endswith("@notifications")]
    def html_of(self, api_url):
        """An API URL of an issue or PR → its github.com page."""
        return (api_url or "").replace("https://api.github.com/repos/", "https://github.com/").replace("/pulls/", "/pull/")
    def res_notifications(self, a_id, cached):
        repo = a_id[7:-14]
        nstate, ntok, nwhy, nsig = self.notif_access()
        named = {"title": f"{repo.split('/')[1]} notifications", "url": f"https://github.com/notifications?query=repo%3A{repo.replace('/', '%2F')}", "seen": None}
        if nstate == "bad": return {**named, "unreadable": nwhy}
        if self.app_token and nstate == "off": return {**named, "unreadable": NOTIF_OFF_WHY}      # an App token cannot read them (the call is a 403) and no token of their own is set: not asked, and said on the anchor
        path = f"/repos/{repo}/notifications?all=true&per_page=50"
        try: ns, tag = self.cached_get(a_id, path, ntok)
        except Exception as e:
            if self.refusal(e, ntok): self.note_refusal(nsig); return {**named, "unreadable": NOTIF_REFUSED_WHY}
            ns, tag = [], None
        if ns is None and cached: return cached                      # 304: as last time
        ts = [_ts(x.get("updated_at")) for x in ns or [] if x.get("updated_at")]
        return self.keep(a_id, path, tag, {"title": f"{repo.split('/')[1]} notifications", "url": f"https://github.com/notifications?query=repo%3A{repo.replace('/', '%2F')}",
                                      "seen": now_iso_at(max(ts)) if ts else None})
    def thread_news(self, repo, n, is_pr, since, foreign):
        """What happened on an issue/PR since `since`, from other people: comments, reviews, review comments, and a merge or
        close by anyone. The owner's own pushes, force-pushes, edits and labels are not news (a push to a pull request is not reported as "on your thread" twice). → (text, who, link, etype, board ids the body of a merged pull request names, the kinds whose author_association is the repository's own side, the newest created_at / submitted_at among the items that side wrote or "") or None; etype names each kind of news (core.GH_TYPES),
        joined with "+", for the hub's decision by type (the turn rule's third build)."""
        self_ok = bool(os.environ.get("ANCHOR_HUB_ALLOW_SELF")); t0 = _ts(since) if since else 0
        i = self.gh(f"/repos/{repo}/issues/{n}")
        news, who, link, types = [], [], i.get("html_url") or f"https://github.com/{repo}/issues/{n}", []
        merged = (i.get("pull_request") or {}).get("merged_at")
        if merged and _ts(merged) > t0: news.append("merged"); who.append(((i.get("closed_by") or {}).get("login")) or ""); types.append("pr_merged")
        elif i.get("closed_at") and i.get("state") == "closed" and _ts(i["closed_at"]) > t0:
            news.append("closed"); who.append(((i.get("closed_by") or {}).get("login")) or ""); types.append("pr_closed" if i.get("pull_request") else "issue_closed")
        def others(xs, stamp):      # other people only: not the owner, not bots (a CI bot's comment is not a person's activity)
            return [x for x in xs or [] if _ts(x.get(stamp)) > t0 and (self_ok or (x.get("user") or {}).get("login") != self.me)
                    and (x.get("user") or {}).get("type") != "Bot" and not str((x.get("user") or {}).get("login", "")).endswith("[bot]")]
        q = f"since={since}&" if since else ""
        own = lambda xs: any(_events.trusted_association(x.get("author_association")) for x in xs)      # the repository's own side (OWNER, MEMBER, COLLABORATOR) among them, from the payload: a stranger's comment is news for the notice but no activity of the item
        vouched, rv, rc = [], [], []
        said = self.gh(f"/repos/{repo}/issues/{n}/comments?{q}per_page=50")
        if is_pr:      # a verdict is mostly the owner's or a bot's own comment, which `others` leaves out
            for c in said or []:
                if _ts(c.get("created_at")) > t0: self.verdict_seen(f"github:{repo}#{n}", repo, f"{repo.split('/')[1]}#{n}", c)
        cs = others(said, "created_at")
        if cs: news.append(f"{len(cs)} new comment" + ("s" if len(cs) > 1 else "")); who += [c["user"]["login"] for c in cs]; link = cs[-1].get("html_url") or link; types.append("comment"); vouched += ["comment"] if own(cs) else []
        if is_pr:
            rv = [r for r in others(self.gh(f"/repos/{repo}/pulls/{n}/reviews?per_page=100"), "submitted_at") if r.get("state") != "PENDING"]
            if rv: news.append("review " + ", ".join(sorted({r.get("state", "").lower().replace("_", " ") for r in rv}))); who += [r["user"]["login"] for r in rv]; link = rv[-1].get("html_url") or link; types.append("review")
            rc = others(self.gh(f"/repos/{repo}/pulls/{n}/comments?{q}per_page=50"), "created_at")
            if rc: news.append(f"{len(rc)} review comment" + ("s" if len(rc) > 1 else "")); who += [c["user"]["login"] for c in rc]; link = rc[-1].get("html_url") or link; types.append("review_comment")
            if rv and own(rv) or rc and own(rc): vouched.append("review")
        if not news: return None
        who = [w for w in dict.fromkeys(who) if w]
        # when the repository's own side last spoke in this batch: the newest stamp among the vouched items only. The thread's updated_at (the event's time before) also moves for a stranger's later comment, which would stamp an
        # earlier comment by the owner's side at the stranger's time. A merge keeps the thread's time (the merge is no comment's).
        own_stamps = [(x.get(k), _ts(x.get(k))) for xs, k in ((cs, "created_at"), (rv, "submitted_at"), (rc, "created_at")) for x in xs if _events.trusted_association(x.get("author_association")) and _ts(x.get(k))]
        vstamp = "" if "pr_merged" in types or not own_stamps else max(own_stamps, key=lambda t: t[1])[0]
        return "; ".join(news), ", ".join(who[:3]) or "someone", link, "+".join(types), (_merges.refs(i.get("body"), foreign) if "pr_merged" in types else []), "+".join(vouched), vstamp      # the board ids the merged pull request's body names: the issue read above already holds the body
    def notifications(self, a_id):
        """A repo root (anchoring a repo as a whole: whatever activity the owner's GitHub account gets notified
        of): the repo's notification threads of the owner's account (all=true, read-only), relying on GitHub's own subscription
        logic. An issue/PR thread reports only other people's comments and reviews and a merge or close; CI (ci_activity, on when
        the account notifies on Actions, failed workflows only) and other thread kinds come as GitHub words them. One thread
        update, one notice. Threads another anchor on the repo already watches (#N, @releases) are skipped. First sight seeds."""
        repo = a_id[7:-14]
        npath = f"/repos/{repo}/notifications?all=true&per_page=50"
        nstate, ntok, _, nsig = self.notif_access()
        if nstate == "bad": return                            # not read (the setting's file is unusable, or its token was refused: said on the anchor); not a failed look, so not tried again every pass
        try: ns = self.gh(npath, conditional=True, token=ntok)
        except Exception as e:
            if self.refusal(e, ntok): self.note_refusal(nsig); return   # GitHub's answer, not a failed look: no retry until the file changes
            log.warning("github %s: %s", a_id, str(e)[:120]); self.look.failed = True; return
        if ns is None: return                                 # 304: nothing new
        st = self.state.setdefault(a_id, {"threads": None, "said": {}})
        seen = st["threads"]
        if seen is None:
            st["threads"] = {x["id"]: x.get("updated_at") for x in ns}; log.info("github %s: seeded with %d threads", a_id, len(ns)); return
        with self.hub.lock: bound = {_anc.anchor_id(k) or k for k in self.hub.bindings if k.startswith("github:")}   # by the current name of each repo ([github.moved]), as the lookups below
        cid = lambda a: _anc.anchor_id(a) or a
        for x in ns:
            if held() > 0: self.etags.pop(npath, None); break           # the read cap is spent: the threads not looked at stay unseen, and the list is read in full again next pass (no ETag kept)
            self.learn(repo, x.get("repository"))
            prev = seen.get(x["id"])
            if prev == x.get("updated_at"): continue
            seen[x["id"]] = x.get("updated_at")
            sub = x.get("subject") or {}; typ = sub.get("type") or ""; url = sub.get("url") or ""; title = (sub.get("title") or "")[:90]
            m = re.search(r"/(?:issues|pulls)/(\d+)$", url)
            if m and cid(f"github:{repo}#{m.group(1)}") in bound: continue          # the issue/PR anchor already reports it
            if typ == "Release" and cid(f"github:{repo}@releases") in bound: continue
            body_refs, vouched, vstamp = [], "", ""
            if m:
                try: got = self.thread_news(repo, m.group(1), typ == "PullRequest", prev, self.hub.another_board_anchors(a_id))
                except Exception as e:
                    log.warning("github %s #%s: %s", a_id, m.group(1), str(e)[:100])
                    if prev is None: seen.pop(x["id"], None)          # the thread was not looked at: it is new again next pass, not lost
                    else: seen[x["id"]] = prev
                    self.etags.pop(npath, None); continue
                if not got: continue                                             # only the owner's own pushes/edits, labels, CI on the thread
                text, who, link, etype, body_refs, vouched, vstamp = got; text = f"{text} on #{m.group(1)} \"{title[:70]}\""
            elif x.get("reason") == "ci_activity" or typ == "CheckSuite":       # GitHub's own CI notice (failed runs, as the owner set it): delivered
                text, who, link, etype = f"\"{title}\"", "CI", f"https://github.com/{repo}/actions", "ci_activity"
            else:                                                                # any other thread kind: unclassified, delivered
                text, who, link, etype = f"({x.get('reason')}) {typ} \"{title}\"", self.REASON.get(x.get("reason"), "update"), self.html_of(url) or f"https://github.com/{repo}", ""
            if st["said"].get(x["id"]) == text: continue                          # one thread update, one notice
            st["said"][x["id"]] = text
            self.hub.event(a_id, {"title": repo.split('/')[1], "who": who, "text": text, "url": link, "ts": vstamp or x.get("updated_at"), "etype": etype, "repo_id": self.rid(repo), "vouched": vouched, **({"meta": {"refs": body_refs}} if body_refs else {})}, kind="github-state")
