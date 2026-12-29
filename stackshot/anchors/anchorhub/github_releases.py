"""anchorhub.github_releases — a repo's releases anchor. Part of GitHubReceiver (github.py), which holds the state these methods share."""
from .core import _ts, log, now_iso_at
from .github_token import BACKOFF, refusal_why

class ReleaseDuty:
    def res_releases(self, a_id, cached):
        repo = a_id[7:-9]; path = f"/repos/{repo}/releases/latest"
        try: rl, tag = self.cached_get(a_id, path)
        except Exception as e:
            if refusal_why(e): return {"title": f"{repo.split('/')[1]} releases", "url": f"https://github.com/{repo}/releases", "unreadable": refusal_why(e)}
            rl, tag = {}, None
        if rl is None and cached: return cached
        pub = (rl or {}).get("published_at")
        return self.keep(a_id, path, tag, {"title": f"{repo.split('/')[1]} releases", "url": f"https://github.com/{repo}/releases", "seen": now_iso_at(_ts(pub)) if pub else None})
    def release(self, a_id):
        """Latest published release (drafts and prereleases excluded by the endpoint). The first observation
        seeds silently; a changed tag_name is one notice. A repo with no release yet (404) is seeded as none."""
        repo = a_id[7:-9]
        try: r = self.gh(f"/repos/{repo}/releases/latest", conditional=True)
        except Exception as e:
            if "404" in str(e) or "Not Found" in str(e): self.state.setdefault(a_id, {"tag": None}); return
            log.warning("github %s: %s", a_id, str(e)[:120]); self.look.failed = True; self.look.errs.append(str(e))
            if "rate limit" in str(e).lower() or "403" in str(e): self.hub.hold("github", BACKOFF); self.sleep(BACKOFF)
            return
        if r is None: return                                  # 304: unchanged
        st = self.state.get(a_id)
        self.state[a_id] = {"tag": r["tag_name"]}
        if st is None: log.info("github %s: seeded at %s", a_id, r["tag_name"]); return
        if r["tag_name"] == st["tag"]: return
        pub = now_iso_at(_ts(r.get("published_at")))[:16] if r.get("published_at") else "?"
        self.hub.event(a_id, {"title": f"{repo.split('/')[1]} releases", "who": f"new release {r['tag_name']}",
                         "text": f"(published {pub} {self.cfg.tz_abbr()})", "url": r["html_url"], "ts": r.get("published_at"),
                         "body": (r.get("body") or "") + " " + (r.get("name") or ""), "repo_id": self.rid(repo)}, kind="github-release")
