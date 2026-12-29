"""anchorhub.github_ci — a watched pull request's side of an anchor: its CI, its head commit and its opening. Part of GitHubReceiver (github.py), which holds the state these methods share."""
from stackshot.core import check_runs as _runs
from .core import _events, _ts, log, now_iso

COMMIT_DOWNTIME = 600   # s; a pull request last looked at longer ago than this (or never) was missed by the hub: a new head found then is stamped at its committer date, a new head found live at the time it was seen
PR_FIELDS = ("head_ref", "author", "sha", "own_branch", "key", "looked", "at", "read")   # what the CI state of an anchor says about the pull request itself: dropped when GitHub shows no pull request under that number, so nothing stale is carried into a notice
RECHECK_FAST = 600   # s; a pull request number GitHub answered 404 for is asked again this often during its first RECHECK_FAST_FOR seconds (it may be a number that did not exist yet), then once in RECHECK_SLOW
RECHECK_FAST_FOR = 3600   # s
RECHECK_SLOW = 3600   # s; hourly until the number has been missing for RECHECK_SLOW_FOR seconds, then once in RECHECK_DAILY
RECHECK_SLOW_FOR = 86400   # s
RECHECK_DAILY = 86400   # s

class CiDuty:
    def pr_meta(self, c):
        """The head branch and author of the watched pull request, from the CI state `c` of its anchor (its last read of the PR; {} until it has been read): added to every event on the PR."""
        return {k: c[k] for k in ("head_ref", "author") if (c or {}).get(k)}
    def commit_seen(self, a_id, repo, n, c, down, title=None):
        """The head commit of a watched pull request changed (a push, or a force-push to another commit, an old commit included): record it as the item's last activity. GitHub sends no push notification, so this is the only
        place it is seen. Found live, it is stamped at the time the hub saw it, with no request: the push is what happened now, whenever the commit was made. Found after the hub was away (`down`: its last look at this pull
        request is older than COMMIT_DOWNTIME or unknown), the commit is read once for its committer date (never later than now, never older than the event log's window); a read that fails (the hourly cap, a refusal, an
        unreadable date) stamps the time seen instead, so the signal is not lost. Only a branch of the repository itself counts (nothing is read or recorded for a fork's pull request). The event is record_only: written to the event log and told to no one (Hub.emit)."""
        if not c.get("own_branch"): return
        now = self.now(); when = now
        if down:
            try: cm = self.gh(f"/repos/{repo}/git/commits/{c['sha']}")
            except Exception as e: log.warning("github %s: commit %s: %s", a_id, c["sha"][:7], str(e)[:100])
            else:
                t = _events.commit_time(((cm.get("committer") or {}) if isinstance(cm, dict) else {}).get("date"), now)
                if t is not None: when = t
        if not title:
            with self.hub.lock: title = ((self.hub.status.get("anchors") or {}).get(a_id) or {}).get("title") or f"{repo.split('/')[1]}#{n}"
        self.hub.event(a_id, {"title": title, "who": c.get("author") or "someone", "text": f"new commit {c['sha'][:7]}", "url": f"https://github.com/{repo}/pull/{n}", "ts": when, "etype": "pr_commit", "repo_id": self.rid(repo), "vouched": "commit", "record_only": True, **self.pr_meta(c)}, kind="github-state")
    def opened_seen(self, a_id, repo, n, c, p, title=None):
        """A watched pull request was opened on a branch of the repository itself: record it as the item's last activity and real progress. record_only (written to the event log, told to no one), stamped at the pull request's own creation time. The hub
        reports no such event of its own, so this first sight (no head sha kept before it) is where it is found."""
        if not title:
            with self.hub.lock: title = ((self.hub.status.get("anchors") or {}).get(a_id) or {}).get("title") or f"{repo.split('/')[1]}#{n}"
        self.hub.event(a_id, {"title": title, "who": c.get("author") or "someone", "text": "pull request opened", "url": f"https://github.com/{repo}/pull/{n}", "ts": p.get("created_at"), "etype": "pr_opened", "repo_id": self.rid(repo), "vouched": "opened", "record_only": True, **self.pr_meta(c)}, kind="github-state")
    def ci(self, a_id, repo, n, key=None, title=None, updated=None):
        """CI on a watched pull request (a failed run can otherwise go unnoticed). One notice per head
        commit once all its check runs have finished, naming the failed ones (canceled ones counted, not a trigger); a later
        commit that passes after a failure gets one "passing again", and one that passes after a passing commit gets one "passing on"
        (a green result is activity on the item whatever the head before it was): that one is record_only, written to the event log and
        delivered to no one, so a green on every push wakes nothing. First sight seeds silently when CI has already finished (the result is written to the event log, at the time its last check finished, and told to no one); when it was
        still running, the first finished result is reported (c["pending"]).
        `updated`: the issue's `updated_at` as just read. While it is the one the pull request was last read at, the pull request is not asked for again (PULL_MAX_AGE): its payload carries the
        whole base repository, so its ETag changes on every push to the repository and every open pull request would be a counted read each time."""
        ck = key or a_id
        c = self.ci_st.setdefault(ck, {"pr": None, "sha": None, "key": None})
        now = self.now()
        if c["pr"] is not True and ((self.state.get(a_id) or {}).get("pr") is False or a_id in self.issue_gone): return      # the issue read found an issue, or found nothing under this number: no pull request can be there (a pull request is an issue too), so none is asked for
        if c["pr"] is False:                                  # no pull request under this number as of the last look: asked again after a wait (one that did not exist yet may have been opened since)
            age = now - c.get("missing", now)
            if now - c.get("tried", 0) < (RECHECK_FAST if age < RECHECK_FAST_FOR else RECHECK_SLOW if age < RECHECK_SLOW_FOR else RECHECK_DAILY): return
            self.etags.pop(f"/repos/{repo}/pulls/{n}", None)       # asked in full: an ETag from before the miss (an entry saved by an earlier version) must not turn the answer into a 304 the entry cannot read
        same = updated is not None and c["pr"] is True and bool(c.get("sha")) and c.get("at") == updated and now - c.get("read", 0) < self.pull_max_age
        if not same: c.pop("at", None)      # set again by a read that answers: a failed one is asked again on the next look
        try: p = None if same else self.gh(f"/repos/{repo}/pulls/{n}", conditional=True)
        except Exception as e:
            if not self.gone_404(e): self.look.failed = True      # not an answer (GitHub's error, a refusal, the cap): the look at the anchor is not a read, as for the issue
            else:
                self.ci_st[ck] = c = {**{k: v for k, v in c.items() if k not in PR_FIELDS}, "pr": False, "missing": c.get("missing", now), "tried": now}      # one replacement: the minute's snapshot sees the entry before or after, never half of it; nothing of an earlier pull request stays to be put on a notice
                self.etags.pop(f"/repos/{repo}/pulls/{n}", None); self.committed.get(a_id, {}).pop(f"/repos/{repo}/pulls/{n}", None)      # the saved copy of the ETag goes too (settle() only adds what is still held, and a read that failed after its 200 keeps the older saved one on purpose): a restart must not answer 304 for what is gone
            return
        if c["pr"] is False and p is not None: self.ci_st[ck] = c = {"pr": None, "sha": None, "key": None}      # the pull request exists now: a first sight, with nothing from before it
        last, c["looked"] = c.get("looked"), self.now()      # when this pull request was last looked at (kept with the CI state, so it survives a restart): a head that changed after a gap was missed, not seen live
        if not same and updated is not None: c["at"], c["read"] = updated, now
        if p is not None:
            c["pr"] = True
            self.learn(repo, (p.get("base") or {}).get("repo"))
            was = c.get("sha")
            if (p.get("head") or {}).get("sha"): c["sha"] = p["head"]["sha"]
            c["head_ref"], c["author"] = str((p.get("head") or {}).get("ref") or ""), str((p.get("user") or {}).get("login") or "")      # whose pull request it is (a builder's branch is prefixed with its name); kept with the CI state, so a 304 later still knows
            hr, br = (str((((p.get(k) or {}).get("repo")) or {}).get("full_name") or "").lower() for k in ("head", "base"))
            c["own_branch"] = bool(hr) and hr == br      # the head branch is in the repository itself, not a fork's (a deleted fork has no head repo, and a payload that does not say names none): only then is a CI result the repository's own side moving
            if not was and c.get("sha") and c["own_branch"] and _events.event_time(p.get("created_at"), self.now()) is not None and p.get("created_at"): self.opened_seen(a_id, repo, n, c, p, title)      # a first sight (no head sha kept before it) of a pull request opened within the event window: it was opened for the item (an older one, or a restart that lost the kept sha, records nothing)
            if was and c["sha"] != was: self.commit_seen(a_id, repo, n, c, last is None or c["looked"] - last > COMMIT_DOWNTIME, title)      # the head commit changed since the last read of this pull request (a first sight has no earlier sha and records nothing; a 304 has no payload and records nothing)
        if not c.get("sha"): return
        try: r = self.gh(f"/repos/{repo}/commits/{c['sha']}/check-runs?per_page=100", conditional=True)
        except Exception as e:
            if not self.gone_404(e): self.look.failed = True      # a commit GitHub no longer has (a forced push) is an answer; anything else is not a look
            return
        if r is None: return
        runs = r.get("check_runs") or []
        if not runs or any(x.get("status") != "completed" for x in runs):      # still running: wait for the whole set
            if c["key"] is None: c["pending"] = True      # first sight with CI still running: nothing is seeded, so the first finished result is reported, not swallowed as a seed
            return
        def workflow_runs():
            try: return self.gh(f"/repos/{repo}/actions/runs?head_sha={c['sha']}&per_page=100").get("workflow_runs")
            except Exception as e:      # not read: no row is taken as replaced across suites, so no failure is hidden
                log.warning("workflow runs of %s@%s not read: %s", repo, c["sha"][:7], e); return None
        runs = _runs.newest(runs, workflow_runs)      # a run that a newer run of the same check replaced is no failure
        bad = sorted(x["name"] for x in runs if x.get("conclusion") in self.FAIL)
        canc = sum(1 for x in runs if x.get("conclusion") == "cancelled")
        key = (c["sha"], tuple(bad))
        prev, c["key"] = c["key"], key
        waited = bool(c.pop("pending", None)) and prev is None      # CI was running when the pull request was first looked at: this is its first finished result
        if key == prev: return
        if not title:
            with self.hub.lock: title = (self.hub.status["anchors"].get(a_id) or {}).get("title") or f"{repo.split('/')[1]}#{n}"
        url = f"https://github.com/{repo}/pull/{n}/checks"
        first = prev is None and not waited      # first sight of a head whose CI has finished: no session is told, the result is only recorded
        if bad:
            text = f"failed on {c['sha'][:7]}: {len(bad)} of {len(runs)} checks — " + ", ".join(bad[:6]) + (" …" if len(bad) > 6 else "") + (f" ({canc} canceled)" if canc else "")
        elif prev and prev[1]:
            text = f"passing again on {c['sha'][:7]} ({len(runs)} checks{f', {canc} canceled' if canc else ''})"
        else:
            text = f"passing on {c['sha'][:7]} ({len(runs)} checks{f', {canc} canceled' if canc else ''})"      # a new head that is green after a green one, or the first finished result: ci_passed for the event log (and the item's last activity), record_only so nothing is delivered
        fin = max((x["completed_at"] for x in runs if _ts(x.get("completed_at"))), key=_ts, default=None)      # when the last check run finished: a result seen after downtime keeps its own time; one outside the event log's window (a day old, an hour ahead) is the hub's, as before
        etype = "ci_failed" if bad else "ci_passed"
        summary = {"title": title, "who": "CI", "text": text, "url": url, "ts": fin if fin and _events.event_time(fin, self.now()) is not None else now_iso(), "etype": etype, "repo_id": self.rid(repo), "vouched": etype if c.get("own_branch") else "", **self.pr_meta(c)}
        if first:      # with no time of its own inside the event log's window there is nothing to record: it would stamp an old result as new
            if c.get("own_branch") and summary["ts"] == fin and not self.logged_event(repo, n, etype, fin): self.hub.record(a_id, summary, now=self.now(), merge_log=False)
            return
        self.hub.event(a_id, {**summary, **({"record_only": True} if not bad and not (prev and prev[1]) else {})}, kind="github-state")
