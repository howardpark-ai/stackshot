"""anchorhub.github — GitHub through the gh CLI: issues and PRs (comments, state, CI), a repo's releases, a repo's notifications (read with a person's token: the one `gh` runs as when it is a person's, else the token in the file `[anchor_hub] notifications_token_file` names, used for that one endpoint; with an App token and no such file they are not read or counted, and each is said unreadable, naming that setting).
This module holds the receiver: its setup, state, poll and the look at one anchor, which hands each kind of anchor to its duty. The duties are in github_token.py, github_ci.py, github_issues.py, github_list.py, github_releases.py and github_notifications.py, and the read itself in github_read.py."""
import re, subprocess, threading, time
from .core import Hub, _anc, _cfg, _ts, guarded_loop, log, now_iso
from .github_read import held, reader
# Not all the names imported from the duty modules are used here: the suites read BACKOFF, REFUSED_WHY, LATE_TRIES, LIST_OVERLAP and zulu off this module.
from .github_ci import PR_FIELDS, CiDuty
from .github_issues import LATE_TRIES, IssueDuty  # noqa: F401
from .github_list import LIST_OVERLAP, RepoListDuty, zulu  # noqa: F401
from .github_notifications import NotificationDuty
from .github_releases import ReleaseDuty
from .github_token import BACKOFF, NOTIF_OFF_WHY, NOTIF_REFUSED_WHY, NOTIF_SETTING, REFUSED_WHY, WHY_STARTS, TokenDuty, refusal_why  # noqa: F401
from stackshot.core import ghbudget as _gb   # the host's one hourly ledger of GitHub calls, shared with the stackshot server (a locked file under <state>/github)

GHPOLL = 60   # s; conditional GETs — a 304 does not count against the API budget
FIRST_PASS = 600   # s; how long the first pass after a start may take before the board counts the silence (announced with hub.hold, cleared by the pass's own check)
PULL_MAX_AGE = 3600   # s; an open pull request whose issue shows no change is still read this often: its payload alone says what moves no `updated_at` of the pull request (its repository archived)
PER_ANCHOR_ETAGS = 6  # ETags kept in the saved file per anchor (pull request, check runs of the newest commit, issue: three in use)
CATCHUP_SHARE = 2 / 3   # an anchor not yet read since the first read or a change of login (a catch-up: every read of it is a full, counted 200, no ETag to answer 304) is started only while the hour's ledger, the server's reads included, holds fewer than this share of [github] read_budget: a third of it is always left, for the server's own reads and for the anchors already read (a change in one of them is a counted 200 too). The check is made before each anchor, so a pass can pass the line by what one anchor costs (a handful of reads), never by more
RETRY_AFTER = 3   # a look that failed this many times in a row is no longer tried every pass, when GitHub answered another look in the passes (a failure of everything may be an outage, not the anchor's: those anchors are tried every pass)
RETRY_FIRST = 4 * GHPOLL   # s; the wait after that, doubled by each further failure up to RETRY_MAX: an anchor that cannot be read (a deleted issue GitHub answers 403 or 5xx for) costs a few reads an hour, not 120, and is behind every anchor not tried yet
RETRY_MAX = 3600   # s


class Look:
    """What the look at the anchor in hand has read and found. The receiver keeps one and begins it again for each anchor; the poll thread's duties write it."""
    def __init__(self):
        self.touched: list[str] = []      # the conditional paths read for the anchor being looked at (reader() appends here: the list is emptied, never replaced)
        self.errs: list[str] = []         # the error texts of the failed reads of the anchor itself (an issue or pull request's issue read, a releases read): what says, after the look, that GitHub refused the anchor
        self.nothing = False              # the anchor's issue read answered "not found"
        self.failed = False               # the look failed for a reason that is not the anchor's (a refusal, GitHub's error, a network): it is then not counted as read, and a catch-up tries it again
    def begin(self):
        self.touched.clear(); self.errs.clear(); self.nothing = False; self.failed = False


class GitHubReceiver(TokenDuty, CiDuty, IssueDuty, RepoListDuty, ReleaseDuty, NotificationDuty):
    """The GitHub receiver: the poll over the bound anchors. start() sets it up and starts its thread or threads. Each duty class holds the methods of one duty; the state is this object's."""
    def __init__(self, hub: Hub):
        self.hub = hub
    # what the duty modules read of this one, looked up on each use: the suites replace these names here
    def now(self): return time.time()
    def sleep(self, seconds): time.sleep(seconds)
    cfg = property(lambda self: _cfg)
    pull_max_age = property(lambda self: PULL_MAX_AGE)
    def start(self):
        self.etags: dict[str, str] = {}
        # the ETags survive a restart, so the first pass after one is answered 304 (free) for every anchor that did not change, not a full 200 (counted)
        # for each of them. An ETag is saved only once the pass has finished with the anchor it belongs to (`committed`, filled by settle()): a save in the
        # middle of a read (the clean stop of a restart, the minute's save) never holds an ETag whose answer the saved state has not taken in yet, so a
        # change that arrives meanwhile is a 200 after the restart and is reported. A 304 needs no body: what the answer would have said is in the saved state.
        self.look = Look()
        self.committed: dict[str, dict[str, str]] = {}              # anchor id → {path: ETag} as of its last finished look: what is saved
        self.resolved: dict[str, dict] = {}                         # anchor id → {path, etag, info}: the board's label, answered from here on a 304
        self.looked: dict[str, float] = {}                          # anchor id → when the poll last finished with it (a finished anchor that is skipped counts). Saved with the ETags and dropped with them when the login changes: an anchor that is not here has not been read under this login, and is what a catch-up still has to do
        # A finished anchor (a closed issue or pull request) is not read one by one. Each pass asks each repo that has one for the issues and pull requests changed since the last pass (one list read,
        # whatever the number of anchors), and reads in full only the finished anchors that list shows changed: a comment, a reopening, a merge. A token that GitHub renews (an App's installation token
        # lasts an hour) makes every ETag useless, and the list is the one read of a repo that does not depend on one. `cursors` is that position, saved with the rest:
        # repo (lower case) → {"since": the `updated_at` of the newest change the list showed, "at": when the hub last had the list answered, "owed": the anchors still to be read in full because the list showed them changed
        # (or, after a fallback, because nothing is known of them since the position was made), "catch": that fallback is under way (its reads are paced like a catch-up's)}. A repo with no position, or one older
        # than LIST_MAX_AGE, gets the fallback: the position is made first (the newest change GitHub shows), then every finished anchor of the repo is read in full once; after that the list is used.
        self.cursors: dict[str, dict] = {}
        self.list_tags: dict[str, dict[str, str]] = {}              # repo → the ETag of the list's first page (memory only: a list that answers 304 is the one the position already took in)
        self.plan: dict[str, dict] = {}                             # repo → this pass's list: {"ok": it was read (or no list is needed), "items": {issue number: what the list showed}}
        self.pass_ids: dict[str, dict[str, str]] = {}               # repo → {issue number: the bound anchor id}, for the issue and pull request anchors of this pass
        self.listed = [False]                                       # a list read was answered in this pass
        # GitHub's numeric repository ID (repository.id) survives a transfer to another owner; the anchor's owner/name does not. IDs are learnt from the
        # responses that carry one, by the repo name the anchor uses, and put on every event as repo_id (Event.repo_id, matched by [pilot] own_repos):
        # a notification thread's `repository`, a pull request's `base.repo`, an issue's `repository` when GitHub includes it. A release answer has none
        # (its event gets the ID only once another call on the same repo has seen it); an event with no ID is matched by name, as before.
        self.repo_ids: dict[str, int] = {}
        self.archived: dict[str, float] = {}                        # repo (lower case) → when a read first showed it archived (`archived` on the repository object): saved as github_repos, read by the server's anchor sweep (anchors/anchor_sweep.py)
        self.gone: dict[str, float] = {}                            # anchor id → when the read of an issue or pull request that had been read before first answered "not found" (a deleted repository or issue) AND another read of the same repository has answered since (the token still has access, so the 404 is about this number and not about the token); dropped by the next read that finds it, and by the anchor's leaving the bindings. Saved as github_repos
        self.suspect: dict[str, float] = {}                         # anchor id → when the read of an anchor that had been read before first answered "not found" (memory only): it becomes `gone` once `repo_ok` shows a later read of the repository that was not a 404
        self.repo_ok: dict[str, float] = {}                         # repo (lower case) → when a read of an issue or pull request under it last got an answer that was not "not found" (a 304 counts): the token still reaches the repository
        self.gh = reader(lambda *a, **kw: subprocess.run(*a, **kw), self.etags, self.look.touched)      # run is looked up on each call: a test puts its fake in this module's `subprocess`
        self.me, self.app_token = self.start_check()
        # The notifications are the one read the App token cannot make. `[anchor_hub] notifications_token_file` names a file with a classic personal token that has the `notifications` scope and nothing else; it is
        # used for that endpoint alone, every other read keeps the token `gh` holds. The file is looked at on every use (its size, time and mode are the cache's key), so a replaced file is taken up without a restart.
        # It counts only when it is a regular file, readable by its owner alone (mode 600 or stricter), holding one word. Unset: a person's token reads the notification anchors as before; an App token cannot, so they are not read and each says so on its status (NOTIF_OFF_WHY).
        # Set but not usable, or refused by GitHub (401, or a 403 that is no rate limit): the notification anchors are not read, and their status says why (never the token); a refused token is not asked again
        # until the file changes.
        self.tok_cache: dict = {"sig": None, "token": None, "why": ""}
        self.notif_refused: dict = {"sig": None}                    # the signature of the file whose token GitHub refused
        self.notif_said: list = [None]                              # the standing last logged (a log line per change, not per pass)
        self.state: dict[str, dict] = {}
        sv = self.hub.saved.get("github") or {}
        for k, v in (sv.get("state") or {}).items():
            if isinstance(v, dict) and isinstance(v.get("seen"), list): v["seen"] = set(v["seen"])
            self.state[_anc.anchor_id(k) or k] = v                     # no silent re-seed after a restart — a downtime's changes are reported; keyed by the anchor's current name ([github.moved])
        self.ci_st: dict[str, dict] = {_anc.anchor_id(k) or k: {**v, "key": (v["key"][0], tuple(v["key"][1])) if isinstance(v.get("key"), list) else v.get("key")}
                                  for k, v in ((self.hub.saved.get("github") or {}).get("ci") or {}).items()}
        for v in self.ci_st.values():
            if v.get("pr") is False:                           # saved while no pull request was known under that number: what it says about one (carried over from an entry of another repository's name, or left by an earlier version) is dropped
                for f in PR_FIELDS: v.pop(f, None)
        self.canon_memo: dict[str, str] = {}; self.canon_for: list = [None]      # id → its current name, and the [github.moved] table that memo was made under (the poll thread alone uses them)
        # restore what a 304 needs to be believed — the ETags with the state they were taken at, the learnt repository IDs, the saved
        # resolutions. Another login's ETags are dropped; so is anything that does not read as expected (a file from before this, or a damaged one).
        if sv.get("me") == self.me:
            try:
                for a, per in (sv.get("etags") or {}).items():
                    a = _anc.anchor_id(a) or a
                    # an anchor's ETags are kept only with the state they were taken at: no seeded state (and, for an issue or pull request, no CI state) → its first look is a full read that seeds, never a 304 that hides a change
                    if a not in self.state or not (a.endswith("@releases") or a.endswith("@notifications") or a in self.ci_st): continue
                    if isinstance(per, dict) and all(isinstance(p, str) and isinstance(t, str) and t for p, t in per.items()):
                        self.committed[a] = dict(per); self.etags.update(per)
                for a, t in (sv.get("looked") or {}).items():
                    if isinstance(t, (int, float)) and not isinstance(t, bool) and t >= 0: self.looked[_anc.anchor_id(a) or a] = float(t)
                for a in self.committed: self.looked.setdefault(a, 0.0)      # a file from before `looked` was kept: an anchor with ETags was read, whenever
                for a, ent in (sv.get("resolved") or {}).items():
                    if isinstance(ent, dict) and isinstance(ent.get("info"), dict) and isinstance(ent.get("etag"), str) and isinstance(ent.get("path"), str): self.resolved[_anc.anchor_id(a) or a] = ent
                for k, v in (sv.get("repo_ids") or {}).items():
                    if isinstance(v, int) and not isinstance(v, bool) and v > 0: self.repo_ids[str(k).lower()] = v
            except Exception as e:
                log.warning("github: saved ETags not used (%s)", str(e)[:80]); self.committed.clear(); self.etags.clear(); self.resolved.clear(); self.looked.clear()
        # the repos' list positions do not depend on the login (the saved state they go with is kept for any login): an entry that does not read as expected is dropped, and its repo gets the fallback
        try:
            for r, ent in (sv.get("lists") or {}).items():
                ow = ent.get("owed", []) if isinstance(ent, dict) else None
                if (isinstance(ow, list) and all(isinstance(x, str) for x in ow) and isinstance(ent.get("since"), str) and _ts(ent["since"]) > 0
                        and isinstance(ent.get("at"), (int, float)) and not isinstance(ent.get("at"), bool) and ent["at"] >= 0):
                    self.cursors[str(r).lower()] = {"since": ent["since"], "at": float(ent["at"]), "owed": {_anc.anchor_id(x) or x for x in ow}, "catch": bool(ent.get("catch"))}
        except Exception as e:
            log.warning("github: saved list positions not used (%s)", str(e)[:80]); self.cursors.clear()
        self.hub.savers["github"] = self.snapshot
        for k, t in ((self.hub.saved.get("github_repos") or {}).get("archived") or {}).items():      # what the server's anchor sweep reads of a repository: kept across a restart, and a login change does not drop it
            if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0: self.archived[str(k).lower()] = float(t)
        for k, t in ((self.hub.saved.get("github_repos") or {}).get("gone") or {}).items():
            if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0: self.gone[_anc.anchor_id(k) or k] = float(t)
        self.hub.savers["github_repos"] = self.repos_record
        self.hub.resolvers["github"] = self.res                          # last: the resolver reads `state` and the saved resolutions, which are restored above
        with self.hub.lock: self.hub.status["github"] = {"user": self.me, "since": now_iso()}; self.hub.push["github"] = {"mode": f"poll · {GHPOLL // 60} min"}
        if not self.app_token: log.info("github: ready as %s", self.me)
        elif self.me: log.info("github: ready with an App token (GET /user is refused to it), as %s: that login's own activity is not news", self.me)
        else: log.info("github: ready with an App token (GET /user is refused to it) and no [anchor_hub] github_login: the token's own activity is not told apart, so every event is news")
        self.REASON = {"author": "on your thread", "comment": "new comment", "mention": "mentioned you", "team_mention": "mentioned your team",
                  "review_requested": "review requested", "state_change": "state changed", "ci_activity": "CI", "assign": "assigned to you",
                  "subscribed": "update", "manual": "update", "security_alert": "security alert", "invitation": "invitation"}
        self.FAIL =("failure", "timed_out", "action_required", "startup_failure", "stale")
        self.issue_gone: set[str] = set()                     # anchors whose issue read answered 404 at the last look (memory only: a restart asks once more)
        self.late_failed: dict[str, int] = {}                  # anchor id → tries of its late merge line that failed (memory only: a restart gives a few more, no more)
        self.hub.hold("github", FIRST_PASS)                         # the first pass after a start reads every anchor: the board counts no age until it ends or this time is up
        self.hub.gh_state = {"ci": self.ci_st, "state": self.state, "etags": self.etags, "news": self.thread_news, "committed": self.committed, "resolved": self.resolved, "looked": self.looked, "lists": self.cursors}      # for inspection and tests
        self.capped_now = [False]                                                # the cap warning is logged when the state changes, not every pass
        self.catching_now = [False]                                              # the catch-up is logged when it begins and when it ends, not every pass
        self.retry: dict[str, tuple[int, float]] = {}                            # anchor id → (looks that failed in a row, when it is tried next): memory only, a restart gives each a few more tries
        self.hub.gh_state["retry"] = self.retry
        threading.Thread(target=self.loop, daemon=True).start()
    def learn(self, repo, obj):
        if isinstance(obj, dict) and isinstance(obj.get("id"), int) and not isinstance(obj.get("id"), bool) and obj["id"] > 0: self.repo_ids[repo.lower()] = obj["id"]
        if isinstance(obj, dict) and isinstance(obj.get("archived"), bool): self.archived.setdefault(repo.lower(), time.time()) if obj["archived"] else self.archived.pop(repo.lower(), None)
    def rid(self, repo): return self.repo_ids.get(repo.lower(), 0)
    def paced(self):
        """Seconds until a catch-up may start another anchor (0 = it may): the ledger's count of the hour, the server's reads included, against CATCHUP_SHARE of the cap. Not the cap itself, so this wait is no failure."""
        return _gb.wait(_gb.READ, max(1, int(_gb.read_cap() * CATCHUP_SHARE)))
    def flag(self, a_id, why):
        """Say in an anchor's status that it is not read (`why`: one line), or (why None) take it back when it says one of the two reasons above (the rescan writes the same words when it names the anchor)."""
        with self.hub.lock:
            sts = self.hub.status.setdefault("anchors", {})
            if why:
                st = sts.setdefault(a_id, {"last": None}); u = st.get("unreadable")
                if not u: st["unreadable"] = {"since": now_iso(), "first": time.time(), "tries": 1, "why": why, "next": time.time() + 60}
                else: u["why"] = why      # still unreadable, now for another reason: one stretch of time, its removal clock and its warning stand
                return
            st = sts.get(a_id) or {}; u = st.get("unreadable")
            if u and str(u.get("why") or "").startswith(WHY_STARTS):
                if u.get("warned"): u["next"] = 0      # the keeper was told: the next rescan reads it again and says it can be read
                else: del st["unreadable"]
    def split(self, a_id): repo, n = a_id[7:].rsplit("#", 1); return repo, n
    def cached_get(self, a_id, path, token=None):
        """the resolver's read of `path` is conditional on the ETag saved with the last resolution of this anchor → (answer, ETag); an
        answer of None is a 304 (free): the saved resolution stands. The resolver's ETags are its own, apart from the poll's: a 200 here must not
        make the poll's next read of the same issue a 304 it never took in."""
        ent = self.resolved.get(a_id)
        tags = {path: ent["etag"]} if ent and ent.get("path") == path and ent.get("etag") else {}
        return self.gh(path, conditional=True, tags=tags, token=token), tags.get(path)
    def keep(self, a_id, path, tag, info):
        if tag: self.resolved[a_id] = {"path": path, "etag": tag, "info": info}
        return info
    def res(self, a_id):
        ent = self.resolved.get(a_id); cached = dict(ent["info"]) if ent and isinstance(ent.get("info"), dict) else None
        if a_id.endswith("@notifications"): return self.res_notifications(a_id, cached)
        if a_id.endswith("@releases"): return self.res_releases(a_id, cached)
        return self.res_issue(a_id, cached)
    def adopt(self, d, a_id):
        """[github.moved]: saved state, CI state and the like are keyed by the anchor id. When a pair is added while the hub runs (a config reload), the
        entry stored under the other name of the same repository is moved to the id the bindings use now, before it is read, so a run in flight, a
        comment or a merge in the gap is still reported and no entry is left under the dead name. An empty table: nothing is looked at, nothing moves."""
        moved = _cfg.moved_repos()
        if not moved: return
        if moved != self.canon_for[0]: self.canon_memo.clear(); self.canon_for[0] = moved      # a name's current form changes only with the table: remembered until it does
        elif len(self.canon_memo) > 20000: self.canon_memo.clear()
        def canon(k):
            c = self.canon_memo.get(k)
            if c is None: c = self.canon_memo[k] = _anc.anchor_id(k) or k
            return c
        want = canon(a_id)
        for k in [k for k in d if k != a_id and k.startswith("github:") and canon(k) == want]:
            v = d.pop(k)
            if a_id not in d: d[a_id] = v
    def settle(self, a_id):
        """The look at `a_id` is finished: the ETags it read (and still holds: a read that failed after its 200 dropped its ETag) are what is saved for it."""
        per = self.committed.setdefault(a_id, {})
        for p in dict.fromkeys(self.look.touched):
            if p in self.etags: per.pop(p, None); per[p] = self.etags[p]
        while len(per) > PER_ANCHOR_ETAGS: per.pop(next(iter(per)))
        self.look.touched.clear()
    def snapshot(self):
        """The saved read position (each list() / dict() below is one step under the GIL, the poll thread goes on meanwhile). Only watched anchors keep ETags and resolutions."""
        with self.hub.lock: bound = {_anc.anchor_id(k) or k for k in self.hub.bindings if k.startswith("github:")}
        return {"state": self.state, "ci": self.ci_st, "me": self.me, "repo_ids": dict(self.repo_ids),
                "lists": {r: {"since": e["since"], "at": e["at"], "owed": sorted(e["owed"]), "catch": e["catch"]} for r, e in list(self.cursors.items())},
                "looked": {a: t for a, t in list(self.looked.items()) if (_anc.anchor_id(a) or a) in bound},
                "etags": {a: dict(per) for a, per in list(self.committed.items()) if (_anc.anchor_id(a) or a) in bound and per},
                "resolved": {a: dict(e) for a, e in list(self.resolved.items()) if (_anc.anchor_id(a) or a) in bound}}
    def repos_record(self):
        """What the anchor sweep reads of the repositories (github_repos). A mark is kept only while an anchor of its repository is bound: the marks of a repository nothing watches any more are forgotten (an archived repository
        or a gone number that gets an anchor again is learned afresh by a read, never taken from an old mark), and a suspected anchor is promoted to `gone` only when a read of its repository that was not a 404 came at or after its first 404."""
        with self.hub.lock: bound = {_anc.anchor_id(k) or k for k in self.hub.bindings if k.startswith("github:")}
        repos = {re.split(r"[#@]", a[7:], maxsplit=1)[0].lower() for a in bound}
        for r in [r for r in list(self.archived) if r not in repos]: self.archived.pop(r, None)
        for d in (self.gone, self.suspect):
            for a in [a for a in list(d) if a not in bound]: d.pop(a, None)
        for a, t in list(self.suspect.items()):
            if a in self.state and "#" in a and self.repo_ok.get(self.split(a)[0].lower(), 0.0) >= t: self.gone.setdefault(a, t)
        return {"archived": dict(self.archived), "gone": {a: t for a, t in list(self.gone.items()) if a in self.state}}
    def fails(self, a_id): return self.retry.get(a_id, (0, 0.0))[0]
    def one_pass(self):
        """One poll over every anchor. A CATCH-UP (a first start, a change of login, anchors bound for the first time: every anchor not in `looked`) reads anchors in turn, the ones never read
        first, and starts another only while `paced()` allows, so it never takes more than CATCHUP_SHARE of the hour's reads; the rest wait for the next pass, and a catch-up the hour's reads cannot yet
        finish is shown on the card as healthy, with a note of how far it is. The anchors already read are looked at in every pass, the one read longest ago first, whatever the catch-up has left."""
        # GitHub answers the user's notifications API only to a person's sign-in (an App's installation token is refused it with a 403, always), so with an App token a repo's `@notifications` anchor can only be read with the
        # token of `[anchor_hub] notifications_token_file`: with none set it is not read here, so it costs no call, no count and no note on the card, and each anchor says on its own status why it is not read. A person's token binds them as ever. A file that is set but not usable
        # (or whose token GitHub refused) leaves them unbound too, and their status says why.
        nstate, _, nwhy, _ = self.notif_access()
        if (nstate, nwhy) != self.notif_said[0]:
            self.notif_said[0] = (nstate, nwhy)
            if nstate == "bad" and nwhy != NOTIF_REFUSED_WHY: log.warning("github: %s", nwhy)      # a refusal has its own line (note_refusal)
            elif nstate == "ok": log.info("github: the notification anchors are read with the token of %s", NOTIF_SETTING)
        notif_on = nstate == "ok" or (nstate == "off" and not self.app_token)
        with self.hub.lock: ids = [k for k in self.hub.bindings if k.startswith("github:") and (notif_on or not k.endswith("@notifications"))]
        for k in self.notif_anchors(): self.flag(k, nwhy if nstate == "bad" else NOTIF_OFF_WHY if nstate == "off" and self.app_token else None)      # an unusable file, a refused token and a declined bind alike: the anchor is said unreadable from the first pass that would have bound it
        # never read first (as bound), then by when each was last read, the longest ago first; within each, an anchor whose looks keep failing goes behind the ones that do not (sorted() is stable: the order bound is kept)
        ids = sorted((a for a in ids if a not in self.looked), key=self.fails) + sorted((a for a in ids if a in self.looked), key=lambda a: (self.fails(a), self.looked[a]))
        self.pass_ids.clear(); self.plan.clear(); self.listed[0] = False
        for a_id in ids:
            if not (a_id.endswith("@releases") or a_id.endswith("@notifications")): repo, n = self.split(a_id); self.pass_ids.setdefault(repo.lower(), {})[n] = a_id
        skipped = False; paced_out = False                          # paced_out: no anchor not yet read is started in this pass
        t0 = time.time(); bad: list[str] = []; answered = False     # bad: the anchors whose look failed in this pass; answered: a look in it that GitHub answered (a failure of every look is an outage, and no anchor's)
        for a_id in ids:
            if held() > 0:                                          # the hourly read cap is spent: the rest of this pass reads nothing; the next pass looks again
                skipped = True; break
            self.adopt(self.state, a_id); self.adopt(self.ci_st, a_id); self.adopt(self.looked, a_id)           # before release, notifications, ci and the issue read look at either
            if self.retry.get(a_id, (0, 0.0))[1] > t0: continue      # its looks keep failing: not before its time (it reads as unread, or as it was, meanwhile)
            if (a_id not in self.looked or self.catching(a_id)) and (paced_out or self.paced() > 0):   # not read yet (or a finished anchor the fallback has still to read), and the catch-up has had its share of the hour: it waits for room, and the anchors already read go on
                paced_out = True; continue
            self.look.begin(); asked = True
            if a_id.endswith("@releases"): self.release(a_id)
            elif a_id.endswith("@notifications"): self.notifications(a_id)      # CI: GitHub's own ci_activity
            elif (mode := self.how(a_id)) == "wait": continue          # its repo's list could not be read: nothing is known of it, so it is not read and not marked read
            elif mode != "skip": self.watch(a_id, with_ci=mode == "full")
            else: asked = False
            self.settle(a_id)
            if not a_id.endswith("@notifications") and asked:      # a refused read (or a number with nothing under it) is said on the anchor, a read that went through takes it back: the anchors service's own retry then decides whether it counts (two refusals, minutes apart)
                why = next((w for w in (refusal_why(e) for e in self.look.errs) if w), "") if self.look.failed else self.notfound_why() if self.look.nothing else ""
                if why: self.flag(a_id, why)
                elif not self.look.failed: self.flag(a_id, None)
            if self.look.failed: bad.append(a_id)                      # a look that failed is not a read: the anchor stays unread (or keeps its old turn) and is tried again
            else:
                self.looked[a_id] = time.time(); self.retry.pop(a_id, None); answered = answered or asked
                if not (a_id.endswith("@releases") or a_id.endswith("@notifications")) and (ent := self.cursors.get(self.split(a_id)[0].lower())):
                    ent["owed"].discard(a_id)                   # read in full (or shown unchanged by the list): no longer owed
                    if not ent["owed"]: ent["catch"] = False
        answered = answered or self.listed[0]                        # a list that GitHub answered is a look too
        for a_id in bad:                                       # every failed look is counted (an anchor that failed goes behind those that did not); the wait between tries starts only in a pass in which GitHub answered another look: if it answered none, it may be down, and the anchors are tried again next pass
            n = self.fails(a_id) + 1; self.retry[a_id] = (n, t0 + min(RETRY_MAX, RETRY_FIRST * 2 ** (n - RETRY_AFTER)) if answered and n >= RETRY_AFTER else 0.0)
        for a_id in [a for a in self.retry if a not in ids]: del self.retry[a_id]      # no longer bound
        if skipped:                                                # a pass the cap cut short is not a finished check
            msg = f"reads held by the hourly cap, resume in {_gb.held_words(held())}"
            if not self.capped_now[0]: log.warning("github: %s; this pass is cut short", msg)
            self.capped_now[0] = True; self.hub.health("github", False, msg)
        else:
            if self.capped_now[0]: log.info("github: the hourly cap on reads has room again; polling resumes")
            self.capped_now[0] = False
            with self.hub.lock: self.hub.status.setdefault("github", {})["last_pass"] = time.time()
            # A catch-up is no failure either: the anchors it has not reached wait for the hour's reads, and the note says how far it is (it is gone once every anchor has been read).
            # An anchor whose looks keep failing is no part of it (it would read "n-1 of n" for good): it is said apart, as tried less often.
            unread = [a for a in ids if a not in self.looked]; stuck = [a for a in ids if self.retry.get(a, (0, 0.0))[1] > 0]; open_ = [a for a in unread if a not in stuck]
            catch_note = f"catching up: {len(ids) - len(unread)} of {len(ids) - len(unread) + len(open_)} anchors read" if open_ else None
            stuck_note = f"{len(stuck)} anchor{'s' if len(stuck) != 1 else ''} could not be read, tried again less often" if stuck else None
            if catch_note and not self.catching_now[0]: log.info("github: %s; it keeps the hour's reads under %d%% of the budget and goes on as they expire", catch_note, round(CATCHUP_SHARE * 100))
            elif not catch_note and self.catching_now[0]: log.info("github: caught up: every anchor that can be read has been read")
            self.catching_now[0] = bool(catch_note)
            self.hub.health("github", True, "; ".join(n for n in (catch_note, stuck_note) if n) or None)      # a finished poll pass is GitHub's real check
    def loop(self):
        # A pass that raises (a status file that could not be written, a bug) is logged and the next pass runs: the poll thread never ends on one.
        # The pause is on the dot: every poll fires at :00 s (conditional GETs: unchanged issues cost nothing); time.sleep is looked up at each call.
        guarded_loop(self.hub, "github", self.one_pass, every=lambda: GHPOLL - time.time() % GHPOLL, retry=GHPOLL, sleep=lambda s: time.sleep(s))


def run(hub: Hub):
    GitHubReceiver(hub).start()
