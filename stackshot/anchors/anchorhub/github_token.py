"""anchorhub.github_token — the reader's tokens: the start check of the one `gh` runs as, the notifications token's file, and what GitHub's refusal of a read says. Part of GitHubReceiver (github.py), which holds the state these methods share."""
import os, re, stat, subprocess
from .core import Transient, log

BACKOFF = 600   # s; the wait after GitHub refuses a read for its rate limit (announced to the board with hub.hold, so it is not shown stale)
GONE = re.compile(r"HTTP(?:/\d(?:\.\d)?)? 4(?:04|10)\b|Not Found|\bGone\b")   # what GitHub answers for a number with nothing under it, for good: 404, or 410 for a deleted issue (the answer to the question, not a failed look)
APP_TOKEN = re.compile(r"Resource not accessible by integration", re.I)   # what GitHub answers an App's installation token for a call only a person's token may make
NOTIF_SETTING = "[anchor_hub] notifications_token_file"   # the setting that names the file holding the token the notifications are read with (a classic personal token with the `notifications` scope and nothing else)
NOTIF_REFUSED_WHY = f"notifications token refused by GitHub; replace the file named by {NOTIF_SETTING}"
NOTIF_REFUSED = re.compile(r"HTTP(?:/\d(?:\.\d)?)? 40[13]\b|Bad credentials", re.I)   # what GitHub answers a token it will not take
NOTIF_WAIT = re.compile(r"rate limit|abuse|secondary", re.I)   # a 403 that is a wait, not a refusal
NOTIF_OFF_WHY = f"notifications are not read: no token is set for them ({NOTIF_SETTING}) and the token the reader runs as is an App's, which GitHub does not answer the notifications for"   # said on a repo's notification anchors while the reader declines to bind them
REFUSED_READ = re.compile(r"HTTP(?:/\d(?:\.\d)?)? 40[13]\b|Bad credentials|Resource not accessible by integration", re.I)   # what GitHub answers a read its token may not make
REFUSED_WHY = "GitHub refuses the reader's token access to it"   # the reason said on an issue, pull request or releases anchor whose read was refused (HTTP 401 or 403 that is no rate limit), with the code after it
WHY_STARTS = ("notifications are not read:", "notifications token refused", REFUSED_WHY, "GitHub shows ")   # how the reasons the poll says on an anchor begin: it takes back only those
NOTIF_TOKEN_MAX = 4096   # bytes of the token file that are read
def refusal_why(e):
    """The reason a read's error says the anchor cannot be read (one line), or "" for an error that is no refusal (a rate limit or abuse wait, the network, GitHub's own error, anything unsaid)."""
    t = str(e)
    if NOTIF_WAIT.search(t) or not REFUSED_READ.search(t): return ""
    return f"{REFUSED_WHY} (HTTP {'401' if re.search(r'HTTP(?:/\d(?:\.\d)?)? 401\b|Bad credentials', t, re.I) else '403'})"

class TokenDuty:
    def start_check(self):
        """The start check → (the login whose own activity is not news, whether the token is a GitHub App's). `gh api /user` answers for a person's login. An App's installation token
        (the bot a server box's `gh` runs as) is answered 403 "Resource not accessible by integration" there and for the notifications, though it reads repositories and pull requests
        fine; `gh api /rate_limit` answers for any token that is accepted, so a 403 of that kind on /user is followed by a probe of /rate_limit and a token that passes it is usable.
        The App's own login cannot be read cheaply (`gh api /app` takes a JWT, not the installation token), so it is the `[anchor_hub] github_login` setting; unset, there is no login, the
        self-activity filter is off (every event, the bot's own included, is news) and one log line says so. Every failure here is raised as a Transient: start_receiver tries the start again
        (5 s doubling to 5 min) until it passes, whatever the cause, a network that is down and a login that is not made yet alike, so a receiver is never left off until the next restart."""
        def failed(e):
            if isinstance(e, subprocess.TimeoutExpired): return Transient("gh api timed out")
            # gh says "error connecting to api.github.com" when the network is down (DNS down at boot): the network's own words; anything else (HTTP 401, not logged in, no gh) is the credential, retried the same way
            return Transient(str(e).replace("\n", " ")[:120] if re.search(r"error connecting|githubstatus|could not resolve|timed? ?out|connection (refused|reset)|HTTP 5\d\d", str(e), re.I)
                             else "gh not authenticated (%s)" % str(e).replace("\n", " ")[:80])
        try: return self.gh("/user", capped=False)["login"], False      # counted, never held: a spent cap must not read as "gh not authenticated" and turn the receiver off
        except Exception as e:
            if not APP_TOKEN.search(str(e)): raise failed(e)  # noqa: B904  (the line as it was before the split)
        try: self.gh("/rate_limit", capped=False)
        except Exception as e: raise failed(e)  # noqa: B904  (the line as it was before the split)
        return str(self.cfg.get("anchor_hub", "github_login") or "").strip(), True
    def notfound_why(self): return f"GitHub shows {self.me or 'this token'} no issue or pull request there"
    def read_why(self, e):
        """Why a read that failed with `e` leaves an issue or pull request anchor unreadable (one line), "" when the failure says nothing of the anchor (a rate limit, the network, GitHub's own error): a 404 or 410 is that nothing is there for this token, a 401 or a 403 that is no rate limit is a refusal."""
        return self.notfound_why() if GONE.search(str(e)) else refusal_why(e)
    def notif_access(self):
        """The notifications token's standing now → (state, token, why, signature of the file): "off" (no setting: as before), "ok" (the token to read with), "bad" (the reason, which never holds the token)."""
        raw = str(self.cfg.get("anchor_hub", "notifications_token_file") or "").strip()
        if not raw: return "off", None, "", None
        path = os.path.expanduser(raw)
        def bad(why, sig=None): return "bad", None, f"notifications are not read: {NOTIF_SETTING} {why}", sig
        try: st = os.stat(path)
        except OSError: return bad("names a file that does not exist or cannot be read")
        sig = (path, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ino)
        if self.tok_cache["sig"] != sig:
            self.tok_cache.update(sig=sig, token=None, why="")
            if not stat.S_ISREG(st.st_mode): self.tok_cache["why"] = "does not name a regular file"
            elif st.st_mode & 0o177: self.tok_cache["why"] = "names a file that others can read or write (it must be mode 600)"
            elif st.st_size == 0: self.tok_cache["why"] = "names an empty file"
            elif st.st_size > NOTIF_TOKEN_MAX: self.tok_cache["why"] = "names a file that is too large for a token"
            else:
                try:
                    with open(path, "r", encoding="utf-8") as f: word = f.read(NOTIF_TOKEN_MAX).strip()
                except (OSError, UnicodeDecodeError): self.tok_cache["why"] = "names a file that cannot be read"
                else:
                    if not word: self.tok_cache["why"] = "names an empty file"
                    elif re.search(r"\s", word): self.tok_cache["why"] = "names a file that holds more than a single token"
                    else: self.tok_cache["token"] = word
        if not self.tok_cache["token"]: return bad(self.tok_cache["why"], sig)
        if self.notif_refused["sig"] == sig: return "bad", None, NOTIF_REFUSED_WHY, sig
        return "ok", self.tok_cache["token"], "", sig
    def refusal(self, e, token): return bool(token) and bool(NOTIF_REFUSED.search(str(e))) and not NOTIF_WAIT.search(str(e))
    def note_refusal(self, sig):
        """GitHub refused the notifications token: no read of them until the file changes, said on each notification anchor."""
        self.notif_refused["sig"] = sig; log.warning("github: GitHub refused the notifications token; the notification anchors are not read until the file named by %s changes", NOTIF_SETTING)
        for k in self.notif_anchors(): self.flag(k, NOTIF_REFUSED_WHY)
    def gone_404(self, e): return bool(GONE.search(str(e)))
