"""anchorhub.github_list — a repo's list of changed issues: which finished anchors it says to read again. Part of GitHubReceiver (github.py), which holds the state these methods share."""
from datetime import datetime, timezone
from .core import _anc, _ts, log
from .github_token import BACKOFF

LIST_OVERLAP = 60   # s; a repo's list of changed issues is asked from this long before the newest change it showed, so a change at the boundary is not missed (an anchor whose saved state already matches the list is not read again for it)
LIST_MAX_AGE = 86400   # s; a repo's list position not brought up to date for longer than this is not trusted: the repo's finished anchors are read in full once, then the list is used again
LIST_PER_PAGE = 100   # issues in a page of the list (GitHub's largest)
LIST_PAGES = 30   # pages one list read may take; more is a change too large to page through: the position is dropped and the finished anchors are read in full once
class TooManyChanges(Exception): """A repo's list of changed issues runs past LIST_PAGES pages."""
def zulu(t: float) -> str: return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")      # GitHub's time form (a `since` parameter, an `updated_at`)
def finished(st) -> bool:
    """A saved state of a closed issue or pull request (merged or not) whose kind is known: what can still happen to it is a late comment or a reopening, and either moves the repo's list of changed issues."""
    return isinstance(st, dict) and st.get("state") == "closed" and "merged" in st

class RepoListDuty:
    def owes(self, a_id):
        """Whether a list may owe the anchor a full read: its saved state is of a finished anchor, or there is none (an open anchor is read every pass anyway)."""
        st = self.state.get(a_id)
        return st is None or finished(st)
    def list_read(self, repo, key, since):
        """The issues and pull requests of `repo` changed since `since` (less LIST_OVERLAP), the oldest change first, paged through gh() → ({number: issue}, the ETags of the first page); the issues are None when the
        first page answers 304 (the list is what the last whole read showed). The first page is read conditionally, the others are not (a 304 of the first says nothing of a later page when the list ran on)."""
        q = f"/repos/{repo}/issues?state=all&since={zulu(_ts(since) - LIST_OVERLAP)}&sort=updated&direction=asc&per_page={LIST_PER_PAGE}"
        tags = dict(self.list_tags.get(key) or {}); out: dict[int, dict] = {}
        for page in range(1, LIST_PAGES + 1):
            got = self.gh(q if page == 1 else f"{q}&page={page}", conditional=page == 1, tags=tags if page == 1 else None)
            if got is None: return None, tags
            if not isinstance(got, list): raise ValueError("the list of issues was not answered as a list")
            for it in got:
                if isinstance(it, dict) and isinstance(it.get("number"), int): out[it["number"]] = it
            if len(got) < LIST_PER_PAGE: return out, tags
        raise TooManyChanges(f"more than {LIST_PAGES * LIST_PER_PAGE} issues changed")
    def list_plan(self, repo):
        """The list of `repo` for this pass, read once (the first finished anchor of the repo that is looked at asks for it) → {"ok", "items"}. With a position younger than LIST_MAX_AGE it is one list read
        from the position on, and the anchors the list shows (those bound) are owed a full read. With none, or an old one, it is the fallback: the position is made from the newest change GitHub shows (before any
        anchor is read, so a read of an anchor is never older than the position), and every issue and pull request anchor of the repo that may be finished is owed a full read, paced like a catch-up. A read that
        fails (not an answer GitHub could give: a 5xx, a refusal, the cap) leaves the position as it was and the repo's finished anchors unread, not marked read: the next pass asks again."""
        key = repo.lower(); p = self.plan.get(key)
        if p is not None: return p
        self.plan[key] = p = {"ok": False, "items": {}}
        now = self.now(); cur = self.cursors.get(key); mine = self.pass_ids.get(key, {})
        try:
            if cur is None or now - cur["at"] > LIST_MAX_AGE:
                top = self.gh(f"/repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1")
                if not isinstance(top, list): raise ValueError("the newest issue was not answered as a list")
                since = str(top[0].get("updated_at") or "") if top and isinstance(top[0], dict) else ""
                self.cursors[key] = {"since": since if _ts(since) > 0 else zulu(now), "at": now, "owed": {a for a in mine.values() if self.owes(a)}, "catch": True}
                self.list_tags.pop(key, None)
            else:
                items, tags = self.list_read(repo, key, cur["since"])
                owed, since = set(cur["owed"]), cur["since"]
                if items is not None:
                    p["items"] = {str(n): it for n, it in items.items()}
                    owed |= {a for n, a in mine.items() if n in p["items"] and self.owes(a)}
                    newest = max((it.get("updated_at") for it in items.values()), key=lambda z: _ts(z) if isinstance(z, str) else 0.0, default=None)
                    if isinstance(newest, str) and _ts(newest) > _ts(since): since = newest
                self.cursors[key] = {"since": since, "at": now, "owed": owed & set(mine.values()), "catch": cur["catch"]}      # one replacement: the minute's snapshot sees it before or after, never half of it
                self.list_tags[key] = tags
            p["ok"] = True; self.listed[0] = True
        except Exception as e:
            log.warning("github %s: issue list: %s", repo, str(e)[:120]); self.list_tags.pop(key, None)
            if isinstance(e, TooManyChanges): self.cursors.pop(key, None)      # too much to page through: the fallback is cheaper, and asked for at the next pass
            if "rate limit" in str(e).lower(): self.hub.hold("github", BACKOFF); self.sleep(BACKOFF)
        return p
    def catching(self, a_id):
        """Whether the anchor's read is the fallback's (a finished anchor of a repo with no usable list position, or one still owed its read by the fallback): paced like a catch-up's."""
        if a_id.endswith("@releases") or a_id.endswith("@notifications"): return False
        e = self.cursors.get(self.split(a_id)[0].lower())
        if e is None or self.now() - e["at"] > LIST_MAX_AGE: return finished(self.state.get(a_id))
        return bool(e["catch"] and a_id in e["owed"])
    def how(self, a_id):
        """how an anchor is looked at in this pass → "skip" | "issue" | "full" | "wait". A FINISHED anchor — a closed issue or pull request, merged or not (what can still happen to it is a late
        comment, a reopening, a merge after one) — is read (CI, issue, comments) only when its repo's list shows it changed (its saved state differs from what the list shows of it) or a read of it is
        still owed (list_plan); otherwise it costs nothing. An anchor not in `looked` (a catch-up: the first start, a change of login) is read, never skipped: the pacing in one_pass lets it through as a read to be paid for,
        and a skip would put it in `looked` unread. "wait": the repo's list could not be read, so nothing is known of the anchor: not read, not marked read, asked for again next pass. An anchor with no saved state is read now
        and seeded, and one saved before `merged` was kept (state without it) is read as an issue only, once, to learn it."""
        st = self.state.get(_anc.anchor_id(a_id) or a_id) or {}
        if st.get("state") != "closed": return "full"
        if "merged" not in st: return "issue"
        repo, n = self.split(a_id); p = self.list_plan(repo)
        if a_id not in self.looked: return "full"
        if not p["ok"]: return "wait"
        it = p["items"].get(n)
        if it is not None:
            try: return "skip" if self.snap(it) == st else "full"
            except Exception: return "full"      # a list entry that does not say what the saved state needs: the anchor is read itself
        return "full" if a_id in self.cursors[repo.lower()]["owed"] else "skip"
