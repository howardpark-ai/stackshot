"""anchorhub.github_issues — an issue or pull request anchor: its label, one look at it, a late merge line and a verdict comment. Part of GitHubReceiver (github.py), which holds the state these methods share."""
import os
from .core import _anc, _events, _merges, _ts, log, now_iso_at
from .github_token import BACKOFF

LATE_MERGE_S = _events.FLOOR_H * 3600   # s; an anchor first read on a pull request that merged this recently still writes the merge line (the event log's own window: older is no news)
LATE_TRIES = 3   # a late merge line that cannot be written is tried again on the next pass this many times in all; then the anchor is seeded without it (each try is a counted read of the issue)
LATE_SKEW = 120   # s; how far ahead of the hub's clock a merge time may be and still be read as now (GitHub's clock against this one); further ahead is a torn time and writes nothing

class IssueDuty:
    def res_issue(self, a_id, cached):
        repo, n = self.split(a_id)
        with self.hub.lock: said = bool(((self.hub.status.get("anchors") or {}).get(a_id) or {}).get("unreadable"))
        if cached and not said and (self.state.get(_anc.anchor_id(a_id) or a_id) or {}).get("state") == "closed": return cached      # a finished anchor is not asked again at start-up (one that is said unreadable is: it is read for real); the poll drops this when it sees it change
        path = f"/repos/{repo}/issues/{n}"
        try: i, tag = self.cached_get(a_id, path)
        except Exception as e:
            why = self.read_why(e)
            if not why: return {"url": f"https://github.com/{repo}/issues/{n}"}    # not a refusal: tried again
            self.resolved.pop(a_id, None)
            return {"title": f"{repo}#{n}", "url": f"https://github.com/{repo}/issues/{n}", "unreadable": why}
        if i is None and cached: return cached                           # 304: nothing changed since the last resolution, which is saved
        if i is None: i, tag = self.gh(path), None                            # a 304 with nothing saved to answer it from cannot happen (no validator was sent); read in full if it does
        self.learn(repo, i.get("repository"))
        # newest activity by someone else: opened by them, their newest comment, or a close/merge (notified whoever did it)
        self_ok = bool(os.environ.get("ANCHOR_HUB_ALLOW_SELF"))
        ts = [i.get("closed_at")] + ([i.get("created_at")] if self_ok or i["user"]["login"] != self.me else [])
        whole = True
        if i.get("comments"):
            try: ts += [c["created_at"] for c in self.gh(f"/repos/{repo}/issues/{n}/comments?per_page=100&page={(i['comments'] - 1) // 100 + 1}") if self_ok or c["user"]["login"] != self.me]
            except Exception: whole = False
        ts = [_ts(x) for x in ts if x] or [_ts(i.get("updated_at"))]
        info = {"title": f"{repo.split('/')[1]}#{n} \"{i['title'][:50]}\"", "url": i["html_url"], "seen": now_iso_at(max(ts)) if ts else None}
        return self.keep(a_id, path, tag, info) if whole else info             # an answer the comments read failed in is not saved: it is made again next time
    def verdict_seen(self, a_id, repo, title, c):
        """A pull request comment just read: when its first line is a verification verdict (event_log.is_verdict) and its author is the hub's own login or the repository's own side, record it for the item's last
        activity. record_only: written to the event log and told to no one (Hub.emit); the comment's own notice, when there is one, goes as before. No request of its own."""
        kind = {"": "", "FAIL": "verdict_fail"}.get(_events.verdict_outcome(c.get("body")), "verdict")      # a FAIL is its own kind: it is no verified work
        if not kind: return
        if not _events.verdict_author(c, self.me): return
        who = (c.get("user") or {}).get("login") or ""
        self.hub.event(a_id, {"title": title, "who": who, "text": "verification verdict", "url": c.get("html_url") or "", "ts": c.get("created_at"), "etype": f"pr_{kind}", "repo_id": self.rid(repo), "vouched": kind, "record_only": True}, kind="github-state")
    def logged_event(self, repo, n, kind, ts):
        """Does the event log hold this line already (another anchor on the pull request, or a start that lost its state)? A line is the same by repository, number, kind and time."""
        key = (self.cfg.canon_repo(repo), int(n), kind)
        for r in _events.read(0)[0]:
            try:
                if (self.cfg.canon_repo(r.get("repo")), int(r.get("n")), r.get("kind")) == key and abs(float(r["ts"]) - _ts(ts)) < 1: return True
            except Exception: continue
        return False
    def backfill_verdicts(self, a_id, repo, n, i, title):
        """A pull request read for the first time: the verification verdicts posted before its anchor was added go to the event log (verdict_seen, so under the same author test), each at the comment's own time.
        The newest page of comments is read, once, and only for a pull request with comments that changed within the event log's window."""
        floor = self.now() - _events.FLOOR_H * 3600.0
        if not i.get("pull_request") or not i.get("comments") or _ts(i.get("updated_at")) < floor: return
        for c in self.gh(f"/repos/{repo}/issues/{n}/comments?per_page=100&page={(i['comments'] - 1) // 100 + 1}"):
            outcome = _events.verdict_outcome(c.get("body"))
            if not outcome or _ts(c.get("created_at")) < floor or self.logged_event(repo, n, "verdict_fail" if outcome == "FAIL" else "verdict", c.get("created_at")): continue
            self.verdict_seen(a_id, repo, title, c)
    def snap(self, i):
        """What is saved of an issue or pull request between looks (`merged` and `pr`, kept to tell a finished anchor from a closed pull request that can still be reopened and merged)."""
        pr = i.get("pull_request")
        return {"state": i["state"], "comments": i["comments"], "updated": i["updated_at"], "pr": bool(pr), "merged": bool((pr or {}).get("merged_at"))}
    def logged_merge(self, repo, n):
        """Which logs hold this pull request's merge already (written by another anchor on it, the repository's notifications, an earlier try or start)? → (merge log, event log). Each is read from its start: a merge found late is rare.
        Only a `merged` line of the event log counts (a comment's or a CI result's line is no merge)."""
        key = (self.cfg.canon_repo(repo), int(n)); out = []
        for rows, kind in ((_merges.read(0)[0], None), (_events.read(0)[0], "merged")):
            found = False
            for r in rows:
                try:
                    if (kind is None or r.get("kind") == kind) and (self.cfg.canon_repo(r.get("repo")), int(r.get("n"))) == key: found = True; break
                except Exception: continue
            out.append(found)
        return tuple(out)
    def late_merge(self, a_id, repo, n, i):
        """The anchor was first read (the seed in `watch`) on a pull request that has merged already. A merge within LATE_MERGE_S, at most LATE_SKEW ahead of the hub's clock, gets its merge line now in each log that does not hold it, so an anchor added
        after the merge still counts it (the item it is scoped to is credited by the same tie as for any merge: an anchor scoped to items ties them, a project-wide one none). Recorded only (Hub.record): the sessions
        of the anchor are not told. The event log's line is stamped at the time it merged, and so is the merge log's (the server's merge pass skips a merge older than its floor, so a merge of 20 hours ago credits
        last activity but is not recorded by the merge pass). The body's refs are not read: it can be edited long after the merge, and the anchor's own scope is the tie here. A pull request still open, closed unmerged, merged
        longer ago or at an unreadable or future time is a silent seed, as before. → False when the line could not be written: the caller does not seed, so the next pass reads the pull request again."""
        try:
            merged = (i.get("pull_request") or {}).get("merged_at")
            at, now = _ts(merged), self.now()      # one reading: the window here and the event log's own window are the same test
            if not merged or at <= 0 or at > now + LATE_SKEW or now - at > LATE_MERGE_S: return True
            has_merge, has_event = self.logged_merge(repo, n)
            if has_merge and has_event: return True      # nothing to write: the logs hold it (a try that failed between the two writes writes only the log that lacks it)
            if not self.hub.record(a_id, {"title": f"{repo.split('/')[1]}#{n} \"{str(i.get('title') or '')[:50]}\"", "who": (i.get("closed_by") or {}).get("login") or "someone", "text": "merged it", "url": i.get("html_url") or f"https://github.com/{repo}/pull/{n}",
                                     "ts": merged, "etype": "pr_merged", "repo_id": self.rid(repo), **self.pr_meta(self.ci_st.get(a_id))}, kind="github-state", now=now, at=min(at, now), merge_log=not has_merge, event_log=not has_event):
                return False
            log.info("github %s: merged %d min ago, before the anchor was added: merge line written", a_id, int(now - at) // 60)
            return True
        except Exception as e:
            log.warning("github %s: late merge line not written: %s", a_id, str(e)[:120]); return False
    def watch(self, a_id, with_ci=True):
        """One look at an issue or pull request anchor: its CI (unless `with_ci` is off), then the issue itself (state, comments)."""
        repo, n = self.split(a_id)
        def look_ci(updated):
            if not with_ci: return
            try: self.ci(a_id, repo, n, updated=updated)
            except Exception as e: log.warning("github ci %s: %s", a_id, str(e)[:120])
        try:
            try: i = self.gh(f"/repos/{repo}/issues/{n}", conditional=True)
            except Exception as e:
                if not self.gone_404(e): self.look.errs.append(str(e))      # the issue read itself failed: what says, after the look, that GitHub refused the anchor (a failed CI or comment read does not: the anchor is read)
                if self.gone_404(e):
                    self.look.nothing = True
                    self.issue_gone.add(a_id)      # nothing under this number (yet): the pull request read leaves it alone until the issue read finds something
                    if a_id in self.state: self.suspect.setdefault(a_id, self.now())      # …and one that was read before may be gone for good: when it first showed is kept, and the server's anchor sweep is told only once another read of the repository has answered since (repos_record)
                look_ci(None)
                raise
            self.repo_ok[repo.lower()] = self.now(); self.issue_gone.discard(a_id); self.gone.pop(a_id, None); self.suspect.pop(a_id, None)
            now_is = i and {"state": i["state"], "updated": i["updated_at"]} or self.state.get(a_id) or {}
            look_ci(now_is.get("updated") if now_is.get("state") == "open" else None)      # after the issue read, so a push found by it is read in this same look; a closed one is looked at only when something happened to it, so in full
            if i is None: return                         # 304: nothing changed
            self.learn(repo, i.get("repository"))
            st = self.state.get(a_id)
            if st is None:                                # first sight seeds; a merge of the last day gets its merge line before the seed, and a line that could not be written leaves the anchor unseeded and its ETag dropped, so the next pass reads it again
                if self.late_merge(a_id, repo, n, i): self.state[a_id] = self.snap(i)
                else:
                    self.late_failed[a_id] = self.late_failed.get(a_id, 0) + 1      # per anchor
                    if self.late_failed[a_id] >= LATE_TRIES:
                        self.state[a_id] = self.snap(i); log.warning("github %s: the late merge line could not be written in %d tries; dropped, the anchor is seeded without it", a_id, LATE_TRIES)
                    else: self.etags.pop(f"/repos/{repo}/issues/{n}", None)
                if a_id in self.state: self.backfill_verdicts(a_id, repo, n, i, f"{repo.split('/')[1]}#{n} \"{i['title'][:50]}\"")
                return
            if (i["state"], i["comments"], i["updated_at"]) != (st["state"], st["comments"], st["updated"]): self.resolved.pop(a_id, None)      # the saved label of a finished anchor is made again at the next start
            title = f"{repo.split('/')[1]}#{n} \"{i['title'][:50]}\""
            if i["comments"] > st["comments"]:
                for c in self.gh(f"/repos/{repo}/issues/{n}/comments?since={st['updated']}&per_page=20"):
                    # `since` is inclusive of the seed instant, so the comment that set the seeded updated_at
                    # comes back on the next change (an old comment would come back as new): only
                    # comments created after the last observed state are new
                    if _ts(c.get("created_at")) <= _ts(st.get("updated")): continue
                    if i.get("pull_request"): self.verdict_seen(a_id, repo, title, c)      # before the own-login skip: the sessions post their verdicts as that login
                    if c["user"]["login"] == self.me and not os.environ.get("ANCHOR_HUB_ALLOW_SELF"): continue
                    body = (c.get("body") or "").replace("\n", " ")
                    self.hub.event(a_id, {"title": title, "who": c["user"]["login"], "text": body[:140] + ("…" if len(body) > 140 else ""), "url": c["html_url"], "ts": c["created_at"], "etype": "comment", "repo_id": self.rid(repo), "bot": (c.get("user") or {}).get("type") == "Bot", "vouched": "comment" if _events.trusted_association(c.get("author_association")) else "", **self.pr_meta(self.ci_st.get(a_id))}, kind="github")
            merged_now = bool((i.get("pull_request") or {}).get("merged_at"))
            if i["state"] != st["state"] or (merged_now and st.get("merged") is False):      # …or closed again by a merge after a reopening that fell between two looks
                who = (i.get("closed_by") or {}).get("login") or "someone"
                verb = "merged" if (i.get("pull_request") or {}).get("merged_at") else i["state"]
                etype = ("pr_" if i.get("pull_request") else "issue_") + {"merged": "merged", "closed": "closed"}.get(verb, "reopened")
                self.hub.event(a_id, {"title": title, "who": who, "text": f"{verb} it", "url": i["html_url"], "ts": i["updated_at"], "etype": etype, "repo_id": self.rid(repo), **({"meta": {"refs": _merges.refs(i.get("body"), self.hub.another_board_anchors(a_id))}} if verb == "merged" else {}), **self.pr_meta(self.ci_st.get(a_id))}, kind="github-state")
            self.state[a_id] = self.snap(i)
        except Exception as e:
            log.warning("github %s: %s", a_id, str(e)[:120])
            if not self.gone_404(e): self.look.failed = True                 # nothing under that number is an answer (read again later by the poll's own schedule); any other failure is not a look
            self.etags.pop(f"/repos/{repo}/issues/{n}", None)         # a read that failed after the issue's 200 (the comments, refused by the cap or GitHub) is made again next pass, not answered 304
            if "rate limit" in str(e).lower() or "403" in str(e): self.hub.hold("github", BACKOFF); self.sleep(BACKOFF)
