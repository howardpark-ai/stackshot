"""anchorhub.gworkspace — Google Drive and Gmail: push channels (Drive changes.watch, Gmail Pub/Sub) with cursor polling behind them."""
import json, os, glob, hmac, re, threading, time, uuid
from stackshot.anchors import gmail_query as _gq
from stackshot.anchors import sent_mail as _sm
from .core import Hub, HEALTH, HOOK_URL, PollSchedule, _anc, _cfg, _ts, drain, guarded_loop, log, now_iso, now_iso_at, read_env, transient

GDIR = str(_cfg.secrets("anchor-hub", "google"))
ROUTES = ("/hook/drive", "/hook/gmail")   # the webhooks this receiver registers in run(); anchor-hub answers them 503, not 404, while its start is being retried
HISTORY_PAGE = 500    # records asked of Gmail's history.list per call (its largest page)
HISTORY_PAGES = 10    # calls per mailbox per poll: 5000 records; a busier mailbox is read on in the next poll from where this one stopped
MESSAGE_GETS = 200    # messages.get calls per mailbox per poll: a poll that reaches it stops after the last history record it handled whole, and the next poll goes on from there; one record is never split,
                      # so a single record that names more mails than this is read whole in one poll (the cap is checked between records, never inside one)
SENT_KEEP = 1000      # message ids remembered per mailbox as handled (saved with the cursor): the mail a repeated history record names is not delivered twice
GET_TRIES = 3         # messages.get attempts for one mail in all, the first included: a get that fails is tried again at a later poll, and given up on (with a log line) after this many
RETRY_KEEP = 500      # failed gets kept per mailbox (saved with the cursor) for the next polls; past it the oldest is given up on, with a log line
RETRY_SPACING = 60    # s between two tries of one mail's get: polls can follow each other at once (a cap or a page limit asks for the next), and a blip must not use up all the tries in seconds
BACK_DAYS = 14        # how far back a new Gmail query anchor reads the mailbox (the board keeps no creation time for an item, so the window is the same for every anchor)
BACK_MAX = 3000       # mails one backfill reads at most (the newest ones): 6 pages of messages.list
LIST_PAGE = 500       # ids asked of messages.list per call (its largest page)
SEEN_KEEP = 500       # mail ids remembered per query anchor as reported to it (saved with the cursor): a mail the backfill and the history both name is reported once
CLOCK = time.time     # the reader's clock (a name, so a test can set it)
SPLIT_GETS = 50       # messages.get calls per mailbox per poll for the header lookup (new mail outside an anchored thread that may answer it); apart from MESSAGE_GETS, the rest waits for the next poll
SPLIT_KEEP = 2000     # mails waiting for that lookup per mailbox (saved with the cursor); past it the oldest is given up on, with a log line
SPLIT_FAILS = 3       # failed gets in a row that end a poll's header lookup: a server that fails every call must not use up the tries of every mail waiting
RATE_REASONS = re.compile(rb'"(?:rateLimitExceeded|userRateLimitExceeded|quotaExceeded|dailyLimitExceeded)"')      # the reasons in the body of a 403 that is Google's rate or quota
MAIL_HEADERS = ["From", "Subject", "To", "Cc", "Auto-Submitted", "Precedence", "In-Reply-To", "References"]      # what a new mail is read for
GPOLL = 5   # s; fallback only — used while push for that account is unavailable
def _gmail_poll() -> int: return int(_cfg.get("anchor_hub", "gmail_poll_seconds") or 300)  # s; a mailbox whose watch Google refuses is polled for good (an account with no Pub/Sub topic
                                                                         # to push to), so not at the fallback's pace
def mailbox_labels(emails) -> dict:
    """{label: address} of the mailboxes given by address: a mailbox is named by the label [anchor_hub] gmail_names gives its address
    ({ work = "ada@example.com" }), else by the address itself. A Gmail anchor scopes itself to mailboxes by these names (gmail:q@work:from:x)."""
    cfg = _cfg.get("anchor_hub", "gmail_names") or {}
    given = {str(v).strip().lower(): str(k).strip() for k, v in cfg.items() if _cfg.GMAIL_LABEL.match(str(k).strip()) and _cfg.GMAIL_ADDR.match(str(v).strip())} if isinstance(cfg, dict) else {}   # the entries gmail_names_notes says are skipped
    return dict(sorted((given.get(e.lower(), e), e) for e in emails))      # by name: the anchors service's status file and the server's text agree on the order
def http_status(e) -> int | None:
    """The HTTP status a Google client error carries (googleapiclient's HttpError has it as resp.status, and as status_code in newer releases), else None. Never read from the
    error's text: that holds the request URL, whose history id or page token can spell any number."""
    for v in (getattr(getattr(e, "resp", None), "status", None), getattr(e, "status_code", None), getattr(e, "status", None)):
        try: return int(v)
        except (TypeError, ValueError): continue
    return None
def rate_limited(e) -> bool:
    """Whether Google refused a call for its rate or quota (a 429, or a 403 whose body gives such a reason), which says nothing about the thing asked for."""
    status = http_status(e)
    return status == 429 or status == 403 and bool(RATE_REASONS.search(getattr(e, "content", None) or b""))
def saved_hist(v) -> str | None:
    """A Gmail history id from the saved state: Gmail's are strings of digits; anything else (a number, an empty string, a list, None) is no position."""
    return v if isinstance(v, str) and v.isascii() and v.isdigit() else None
def saved_page(v) -> str | None:
    """A Drive page token from the saved state: a non-empty string; anything else is no position."""
    return v if isinstance(v, str) and v else None
def saved_sent(v) -> list:
    """The handled mail ids from the saved state, the last SENT_KEEP: a list of strings, else (a dict, a number, None, a list holding anything but strings) none at all."""
    return list(v[-SENT_KEEP:]) if isinstance(v, list) and all(isinstance(x, str) for x in v) else []
def saved_q(v) -> dict:
    """The query anchors' own state from the saved state: {"known": the anchors read from the start (None: a state saved before the backfill existed, where every anchor bound is known),
    "seen": {anchor: the last mail ids reported to it}, "back": the backfill under way {"anchors", "since", "done", "fail"} or None}. Anything of another shape is dropped."""
    v = v if isinstance(v, dict) else {}
    strs = lambda x: [i for i in x if isinstance(i, str) and i] if isinstance(x, list) else []
    known = strs(v["known"]) if isinstance(v.get("known"), list) else None
    seen = {k: strs(x)[-SEEN_KEEP:] for k, x in v["seen"].items() if isinstance(k, str)} if isinstance(v.get("seen"), dict) else {}
    b = v.get("back")
    ok = isinstance(b, dict) and isinstance(b.get("since"), (int, float)) and not isinstance(b.get("since"), bool) and bool(strs(b.get("anchors")))
    fail = {k: n for k, n in b.get("fail", {}).items() if isinstance(k, str) and isinstance(n, int) and not isinstance(n, bool)} if ok and isinstance(b.get("fail"), dict) else {}
    back = {"anchors": strs(b["anchors"]), "since": float(b["since"]), "done": strs(b.get("done"))[-BACK_MAX:], "fail": fail} if ok else None
    return {"known": known, "seen": seen, "back": back}
def saved_retry(v, least: int = 1, keep: int | None = None, sizes: tuple = (3, 4)) -> list:
    """The failed gets from the saved state, [id, thread id, tries so far, time of the last try] each, the last RETRY_KEEP: the time is missing from an entry saved by an earlier version (tried at once);
    an entry of any other shape (or one with no tries left) is dropped, the rest kept. The mails waiting for the header lookup have the same shape, may have no tries yet (least=0), keep more and always have the time (sizes=(4,))."""
    if not isinstance(v, list): return []
    ok = [list(e) for e in v if isinstance(e, list) and len(e) in sizes and isinstance(e[0], str) and e[0] and isinstance(e[1], str) and e[1]
          and isinstance(e[2], int) and not isinstance(e[2], bool) and least <= e[2] < GET_TRIES and (len(e) == 3 or isinstance(e[3], (int, float)) and not isinstance(e[3], bool))]
    return ok[-(keep or RETRY_KEEP):]
def headers_of(msg: dict) -> dict:
    """A Gmail message's headers, names in lower case."""
    return {x["name"].lower(): x["value"] for x in msg.get("payload", {}).get("headers", [])}
def message_ids(v) -> set:
    """The `<...>` ids in a Message-ID, In-Reply-To or References header."""
    return set(re.findall(r"<[^<>\s]+>", v or ""))
def reply_ids(hdr: dict) -> set:
    """The ids of the mails that a mail with the lower-cased headers `hdr` says it answers."""
    return message_ids(hdr.get("in-reply-to")) | message_ids(hdr.get("references"))
def query_hits(q_anchors, address: str, hdr: dict, boxes: dict) -> list:
    """The Gmail query anchors (`gmail:q:` and `gmail:q@…:` ids) that a mail with the headers `hdr`, which arrived in the mailbox at `address`, matches: the mailbox must
    be one the anchor reads (all of them when it names none), and its terms must match."""
    out = []
    for qa in q_anchors:
        q = _anc.gmail_query(qa)
        if q is not None and _anc.gmail_reads(qa, address, boxes) and header_match(q[1], hdr): out.append(qa)
    return out
# One lock around every Google API call. google-api-python-client sits on httplib2, which is not
# thread-safe: each account's drive/gmail service shares one connection, and the poll loop, the renewal thread and the
# label resolvers can use it at the same moment during startup — interleaved TLS records can corrupt the connection and even
# crash the process.
# Google calls here are few and light, so serializing them costs nothing.
GAPI = threading.RLock()
HEALTH_RETRY = (2.0, 6.0)   # s: a failed health re-read of one account is tried again after each of these waits before Google is marked down (one dropped connection is not an outage)
class GoogleReceiver:
    """The Google receiver: Drive and Gmail, their push channels and the polls behind them. start() sets it up and starts its thread or threads."""
    def __init__(self, hub: Hub):
        self.hub = hub
    def start(self):
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import HttpRequest
        if not getattr(HttpRequest.execute, "_anchor_hub_locked", False):
            _execute = HttpRequest.execute
            def _locked_execute(self, *args, **kwargs):
                with GAPI: return _execute(self, *args, **kwargs)
            _locked_execute._anchor_hub_locked = True
            HttpRequest.execute = _locked_execute
        self.accounts = []
        env0 = read_env()
        gmail_only = {x.strip() for x in env0.get("GMAIL_ACCOUNTS", "").split(",") if x.strip()}   # empty = all accounts
        for f in glob.glob(f"{GDIR}/*.json"):
            email = os.path.basename(f)[:-5]
            creds = Credentials.from_authorized_user_file(f)
            if not creds.valid: creds.refresh(Request())
            drive = build("drive", "v3", credentials=creds, cache_discovery=False)
            gmail = build("gmail", "v1", credentials=creds, cache_discovery=False)
            page = drive.changes().getStartPageToken(supportsAllDrives=True).execute()["startPageToken"]
            hist = gmail.users().getProfile(userId="me").execute()["historyId"] if (not gmail_only or email in gmail_only) else None
            saved_all = self.hub.saved.get("google") if isinstance(self.hub.saved, dict) else None
            sv = saved_all.get(email) if isinstance(saved_all, dict) else None
            if not isinstance(sv, dict): sv = {}                    # a saved state of another shape is no saved state
            resume = set()                                          # the kinds whose saved cursor this start keeps: the first pass leaves it alone instead of resetting it to now
            if saved_page(sv.get("page")): page = sv["page"]; resume.add("drive")                  # resume from the saved cursor, so a downtime's changes replay
            if hist and saved_hist(sv.get("hist")): hist = sv["hist"]; resume.add("gmail")         # (a Gmail history id older than about a week 404s → resync to now)
            self.accounts.append({"email": email, "drive": drive, "gmail": gmail if (not gmail_only or email in gmail_only) else None, "page": page, "hist": hist, "sent": saved_sent(sv.get("sent")), "retry": saved_retry(sv.get("retry")), "q": saved_q(sv.get("q")),
                             "split": saved_retry(sv.get("split"), least=0, keep=SPLIT_KEEP, sizes=(4,)), "threads": {},      # mail waiting for the header lookup; {anchored thread id: the Message-IDs in it}, read when needed
                             "resume": resume, "parents": {}})
            log.info("google: %s ready (drive cursor %s, gmail history %s)", email, page, hist)
        if not self.accounts: log.warning("google: no tokens in %s — run anchor-hub-google-auth.py", GDIR); return
        self.state = {"active": set(), "first": True}       # defined before the saver: the saver reads it
        self.times = PollSchedule()
        # A cursor is saved while its kind is bound (and, until the first pass has seen what is bound, as loaded): a kind with no anchor stops being read, so its cursor goes stale, and a later start must not resume it.
        self.hub.savers["google"] = lambda: {a["email"]: {"page": a["page"] if self.kept("drive") else None, "hist": a["hist"] if self.kept("gmail") else None, "sent": a["sent"], "retry": a["retry"], "split": a["split"], "q": a["q"] if self.kept("gmail") else None} for a in self.accounts}
        self.hub.resolvers["drive"], self.hub.resolvers["gmail"] = self.res_drive, self.res_gmail
        with self.hub.lock: self.hub.status["google"] = {"accounts": [a["email"] for a in self.accounts], "mailboxes": self.boxes(), "since": now_iso()}
        self.hub.hooks["/hook/drive"], self.hub.hooks["/hook/gmail"] = self.hook_drive, self.hook_gmail
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.renewals, daemon=True).start()
    def kept(self, kind): return self.state["first"] or kind in self.state["active"]
    def drive_seen(self, a, fid, f):
        """Newest change by someone else: a folder's newest child (direct children only — Drive cannot query deeper),
        else the file itself, reaching back through its revisions when the owner made the last edit."""
        def other(x): return ((x.get("lastModifyingUser") or {}).get("emailAddress") != a["email"]) or os.environ.get("ANCHOR_HUB_ALLOW_SELF")
        try:
            if f.get("mimeType") == "application/vnd.google-apps.folder":
                xs = a["drive"].files().list(q=f"'{fid}' in parents and trashed = false", orderBy="modifiedTime desc", pageSize=50,
                                             fields="files(modifiedTime,lastModifyingUser(emailAddress))",
                                             supportsAllDrives=True, includeItemsFromAllDrives=True).execute().get("files", [])
            elif other(f): xs = [f]
            else:
                xs = a["drive"].revisions().list(fileId=fid, pageSize=1000, fields="revisions(modifiedTime,lastModifyingUser(emailAddress))").execute().get("revisions", [])[::-1]
            t = next((x["modifiedTime"] for x in xs if other(x)), None) or (xs[0]["modifiedTime"] if xs and f.get("mimeType") == "application/vnd.google-apps.folder" else f.get("modifiedTime"))
            return now_iso_at(_ts(t)) if t else None
        except Exception as e: log.warning("drive seen %s: %s", fid, str(e)[:120]); return None
    def refusal(self, e):
        """True when Google itself says this account may not have the thing (not found, forbidden, a malformed id), or the
        account has no client for that service; False for anything else (the network, a 5xx, an expired token)."""
        if isinstance(e, AttributeError): return True                       # a["gmail"] is None: Gmail is not read on this account
        return http_status(e) in (400, 403, 404)
    def res_drive(self, a_id):
        fid = a_id[6:]; refused = True
        for a in self.accounts:
            try:
                f = a["drive"].files().get(fileId=fid, fields="name,webViewLink,mimeType,modifiedTime,lastModifyingUser(emailAddress)", supportsAllDrives=True).execute()
                a["parents"]["_name_" + fid] = f["name"]
                return {"title": f"\"{f['name']}\"", "url": f.get("webViewLink", ""), "seen": self.drive_seen(a, fid, f)}
            except Exception as e: refused = refused and self.refusal(e)
        return {"url": "", **({"unreadable": "none of the hub's Google accounts can open it (" + ", ".join(a["email"] for a in self.accounts) + "); it has to be shared with one of them"} if refused else {})}
    def res_gmail(self, a_id):
        q = _anc.gmail_query(a_id)
        if q is not None:      # a query: named by its terms and the mailboxes it reads; a scope naming a mailbox that is gone reads nothing and says so
            bx = self.boxes(); labels, bad = _anc.gmail_mailboxes(a_id, bx)
            if q[0] is not None and not labels:       # a scope that reads nothing: its names are all gone, or it names none (a hand-made `gmail:q@:`)
                return {"title": _anc.gmail_title(a_id, bx), "url": "",
                        "unreadable": ("no mailbox of that name is read by the anchors service (" + ", ".join(bx) + ")") if bad else "its scope names no mailbox, so it reads nothing"}
            return {"title": _anc.gmail_title(a_id, bx), "url": ""}
        tid = a_id[6:]; refused = True
        for a in self.accounts:
            try:
                t = a["gmail"].users().threads().get(userId="me", id=tid, format="metadata", metadataHeaders=["Subject"]).execute()
                subj = next((h["value"] for h in t["messages"][0]["payload"]["headers"] if h["name"].lower() == "subject"), "(no subject)")
                ms = [int(m["internalDate"]) for m in t["messages"] if not {"SENT", "DRAFT"} & set(m.get("labelIds", []))]   # newest mail not from the owner
                ms = ms or [int(m["internalDate"]) for m in t["messages"]]
                return {"title": f"\"{subj[:60]}\"", "url": f"https://mail.google.com/mail/u/0/#all/{tid}", "seen": now_iso_at(max(ms) / 1000) if ms else None}
            except Exception as e: refused = refused and self.refusal(e)
        return {"url": "", **({"unreadable": "the thread is in none of the mailboxes the hub reads (" + ", ".join(a["email"] for a in self.accounts if a["gmail"]) + ")"} if refused else {})}
    def boxes(self) -> dict:
        """{label: address} of the mailboxes whose mail the anchors service reads (GMAIL_ACCOUNTS names them, or all accounts when it is empty)."""
        return mailbox_labels([a["email"] for a in self.accounts if a["gmail"] is not None])

    def parents_of(self, a, fid, depth=0):
        """all ancestor folder ids of a file (cached), so a folder anchor catches changes anywhere below it"""
        if depth > 8: return set()
        if fid in a["parents"]: return a["parents"][fid]
        try: ps = a["drive"].files().get(fileId=fid, fields="parents", supportsAllDrives=True).execute().get("parents", [])
        except Exception: ps = []
        out = set(ps)
        for p in ps: out |= self.parents_of(a, p, depth + 1)
        a["parents"][fid] = out
        return out

    def poll_drive(self, a):
        try:
            r = a["drive"].changes().list(pageToken=a["page"], spaces="drive", supportsAllDrives=True, includeItemsFromAllDrives=True, pageSize=100,
                fields="newStartPageToken,nextPageToken,changes(fileId,removed,time,file(name,mimeType,webViewLink,createdTime,modifiedTime,lastModifyingUser(displayName,emailAddress)))").execute()
        except Exception as e:
            if http_status(e) != 404: raise     # as for Gmail: only Google's own 404 says the saved position is gone; any other failure leaves it, and the next poll tries again
            a["page"] = a["drive"].changes().getStartPageToken(supportsAllDrives=True).execute()["startPageToken"]      # a saved page token Google no longer knows → from now
            return
        for c in r.get("changes", []):
            f = c.get("file") or {}
            who = (f.get("lastModifyingUser") or {})
            if who.get("emailAddress") == a["email"] and not os.environ.get("ANCHOR_HUB_ALLOW_SELF"): continue
            fid = c.get("fileId")
            if not fid: continue        # a change about a shared drive itself carries a driveId, no file: nothing to bind to, and it must not stop the page token
            a["parents"].pop(fid, None)
            targets = {fid} | self.parents_of(a, fid)
            with self.hub.lock: hits = [t for t in targets if f"drive:{t}" in self.hub.bindings]
            for t in hits:
                aname = a["parents"].get("_name_" + t) or self.folder_name(a, t)
                if t == fid:
                    text = "removed it" if c.get("removed") else "changed it"
                else:
                    # Drive keeps the uploaded file's own modifiedTime, so "added" = created within 10 min of this change
                    added = f.get("createdTime") and abs(_ts(c.get("time")) - _ts(f["createdTime"])) < 600
                    verb = "removed" if c.get("removed") else ("added" if added else "changed")
                    text = f"{verb} \"{f.get('name', fid)}\""
                self.hub.event(f"drive:{t}", {"title": f"\"{aname}\"", "who": who.get("displayName") or "someone", "text": text,
                                         "url": f.get("webViewLink") or f"https://drive.google.com/open?id={fid}", "ts": c.get("time")}, kind="drive")
        a["page"] = r.get("nextPageToken") or r.get("newStartPageToken") or a["page"]
        if r.get("nextPageToken"): self.hub.trigger("drive", a["email"])      # more pages than one poll reads (after a downtime): go on from this one at once, as Gmail does

    def folder_name(self, a, fid):
        try: n = a["drive"].files().get(fileId=fid, fields="name", supportsAllDrives=True).execute()["name"]
        except Exception: n = fid
        a["parents"]["_name_" + fid] = n
        return n

    def poll_gmail(self, a):
        if a["gmail"] is None: return
        history, token = [], None
        try:
            for _page in range(HISTORY_PAGES):       # history.list is paged: the first page alone loses the mail of a busy mailbox, whose cursor then jumps past it
                r = a["gmail"].users().history().list(userId="me", startHistoryId=a["hist"], historyTypes=["messageAdded"], maxResults=HISTORY_PAGE,
                                                      **({"pageToken": token} if token else {})).execute()
                history += r.get("history", [])
                token = r.get("nextPageToken")
                if not token: break
        except Exception as e:
            if http_status(e) != 404: raise     # only Google's own 404 says the history expired; any other failure leaves the cursor, and the next poll tries again
            a["hist"] = a["gmail"].users().getProfile(userId="me").execute()["historyId"]     # history expired → resync cursor
            a["retry"] = []     # from now: a failed get saved from before is not delivered either
            a["split"], a["threads"] = [], {}      # nor a mail waiting for the header lookup; the threads may have grown unseen
            return
        with self.hub.lock: bound = list(self.hub.bindings)
        bx = self.boxes()
        readers = [k for k in bound if _anc.gmail_query(k) is not None and _anc.gmail_reads(k, a["email"], bx)]     # the query anchors that read this mailbox: a mail in a mailbox nobody reads costs no get
        keys = set(bound)
        winfo = _sm.read_watch_full(CLOCK()); sent_on = winfo["mode"] != "off"       # the server's sent-mail watch (anchors/sent_mail.py): while on, the mail the user sends is read too and the ones that could fit a step are left in the spool for it; off reads none
        own = {str(x).strip().lower() for x in [a["email"], *(_cfg.get("anchor_hub", "self_emails") or [])] if isinstance(x, str)}      # his own addresses: a mail to himself names nobody
        sent = list(a["sent"]); known = set(sent)        # the mail already handled in this mailbox (an inclusive startHistoryId repeats the last record); a mail given up on counts as handled
        seen, gets, stopped, failed, capped, now = set(), 0, None, [], False, CLOCK()     # failed: the gets that failed or wait, [mail id, thread id, tries so far, time of the last try], tried again at later polls
        thread_anchors = [k for k in bound if k.startswith("gmail:") and _anc.gmail_query(k) is None]
        for h in history:      # a thread that gained a mail has a Message-ID not read yet
            for m in h.get("messagesAdded", []): a["threads"].pop(m["message"]["threadId"], None)
        a["threads"] = {t: v for t, v in a["threads"].items() if f"gmail:{t}" in keys}
        waiting = list(a["split"]); queued = {e[0] for e in waiting}; read = {}      # read: the mails this poll has got already, so the header lookup does not get them twice
        def look_up(mid, tid):
            """A new mail that may answer an anchored thread other than its own: left for split_replies()."""
            if mid not in queued and any(k != f"gmail:{tid}" for k in thread_anchors): waiting.append([mid, tid, 0, 0]); queued.add(mid)
        q = a["q"]
        if q["known"] is None: q["known"] = list(readers)      # saved before the backfill existed: the anchors bound then were read from their binding on, and stay so
        q["known"] = [x for x in q["known"] if x in keys]; q["seen"] = {k: v for k, v in q["seen"].items() if k in keys}      # an anchor taken off is new when it is added again
        def seen_of(qa): return q["seen"].setdefault(qa, [])
        def mark(qa, mid): s = seen_of(qa); s.append(mid); del s[:-SEEN_KEEP]
        def summary_of(msg, hdr, tid):
            return {"title": f"\"{hdr.get('subject', '(no subject)')[:60]}\"", "who": hdr.get("from", "?").split("<")[0].strip(' "'),
                    "text": (msg.get("snippet") or "")[:140], "url": f"https://mail.google.com/mail/u/0/#all/{tid}", "ts": msg.get("internalDate")}
        def wanted(tid, labels=()): return bool(readers) or f"gmail:{tid}" in keys or (sent_on and "SENT" in labels)
        def fetch(mid, tid):
            """Get one mail and deliver it to the anchors that read it. False when the get failed: nothing was delivered, and the mail is not marked as handled."""
            try: msg = a["gmail"].users().messages().get(userId="me", id=mid, format="metadata", metadataHeaders=MAIL_HEADERS).execute()
            except Exception as e: log.warning("gmail %s: get of mail %s failed: %s", a["email"], mid, str(e)[:120]); return False
            sent.append(mid); known.add(mid)
            labels = msg.get("labelIds", [])
            hdr = headers_of(msg)
            if sent_on and "SENT" in labels and "DRAFT" not in labels and not _sm.is_auto(hdr):        # a mail he sent (not one a machine made): who it went to, its subject and first words, for the server's matching, left only when it could fit an open send step (the spool file is private, mode 0600, and deleted at its verdict)
                to, cc = _sm.parse_addrs(hdr.get("to")), _sm.parse_addrs(hdr.get("cc"))
                if _sm.may_match(winfo, tid, [x[1] for x in to + cc], own):
                    try: ts = int(msg.get("internalDate")) / 1000.0
                    except (TypeError, ValueError): ts = now
                    _sm.put({"mid": mid, "tid": tid, "box": a["email"], "ts": ts, "to": to, "cc": cc, "subject": hdr.get("subject", ""), "snip": msg.get("snippet") or ""})
            if "SENT" in labels or "DRAFT" in labels: return True   # self-suppression
            summ = summary_of(msg, hdr, tid)
            if f"gmail:{tid}" in keys: self.hub.event(f"gmail:{tid}", summ, kind="gmail")
            for qa in query_hits(readers, a["email"], hdr, bx):
                if mid not in seen_of(qa): mark(qa, mid); self.hub.event(qa, summ, kind="gmail")      # reported to this anchor once, whether the history or the backfill named the mail first
            if reply_ids(hdr): read[mid] = msg; look_up(mid, tid)
            return True
        def give_up(mid, why):
            log.warning("gmail %s: gave up on mail %s (%s)", a["email"], mid, why)
            sent.append(mid); known.add(mid)       # handled: a repeated history record must not start its tries over
        for e in a["retry"]:      # the gets that failed at an earlier poll, before any new mail; they count against MESSAGE_GETS, and the ones the cap leaves stay saved as they are
            mid, tid, tries = e[:3]; at = e[3] if len(e) > 3 else None
            seen.add(mid)
            if mid in known or not (wanted(tid) or sent_on): continue      # with the sent-mail watch on a failed get is tried again whatever it was (the get says whether it was a sent mail)
            if at is not None and 0 <= now - at < RETRY_SPACING: failed.append(e); continue      # tried a moment ago: not before RETRY_SPACING s have passed (an entry with no time, or one from the future, is due)
            if gets >= MESSAGE_GETS: failed.append(e); capped = True; continue
            gets += 1
            if fetch(mid, tid): continue
            if tries + 1 >= GET_TRIES: give_up(mid, f"{GET_TRIES} gets failed")
            else: failed.append([mid, tid, tries + 1, now])
        for i, h in enumerate(history):
            todo, fresh = [], set()
            for m in h.get("messagesAdded", []):
                mid = m["message"]["id"]; tid = m["message"]["threadId"]
                if mid in seen or mid in known or mid in fresh: continue      # a mail is handled once: not again after an earlier record, an earlier poll, or twice in one record
                fresh.add(mid)
                labels = m["message"].get("labelIds") or ()
                todo.append((mid, tid, wanted(tid, labels), labels))
            need = sum(1 for _m, _t, want, _l in todo if want)
            if gets and gets + need > MESSAGE_GETS: stopped = i; break      # the cap on gets in one poll: the records before this one were handled whole, the rest waits for the next poll
            for mid, tid, want, labels in todo:
                seen.add(mid)
                if not want:
                    if not {"SENT", "DRAFT"} & set(labels): look_up(mid, tid)
                    continue
                gets += 1
                if not fetch(mid, tid): failed.append([mid, tid, 1, now])
        if len(failed) > RETRY_KEEP:
            for e in failed[:-RETRY_KEEP]: give_up(e[0], f"more than {RETRY_KEEP} failed gets waiting")
        def thread_ids(tid) -> set:
            """The Message-IDs of the mails in an anchored thread; none when this mailbox does not hold it."""
            if tid not in a["threads"]:
                try: t = a["gmail"].users().threads().get(userId="me", id=tid, format="metadata", metadataHeaders=["Message-ID"]).execute()
                except Exception as e:
                    if http_status(e) not in (400, 404): raise
                    t = {}
                a["threads"][tid] = {i for m in t.get("messages", []) for i in message_ids(headers_of(m).get("message-id"))}
            return a["threads"][tid]
        def split_replies() -> bool:
            """Gmail can file a reply as a new thread. A thread anchor also hears a new mail elsewhere in this mailbox whose In-Reply-To or References names a mail of its thread; the subject plays
            no part, and a mail in spam or trash is not announced. A poll makes at most one threads.get per thread anchor and SPLIT_GETS messages.get. A mail whose lookup fails is tried again at
            a later poll, GET_TRIES times in all; the other waiting mails are looked at meanwhile, until SPLIT_FAILS gets in a row have failed. A rate limit ends the poll's lookup and counts
            as no try. → whether to poll again at once: the cap left mail, some get succeeded, and neither of those two ended the lookup."""
            nonlocal waiting
            def due(e): return not (e[2] and 0 <= now - e[3] < RETRY_SPACING)
            if not any(due(e) for e in waiting): return False
            def stop_on_limit(what, ident):
                log.warning("gmail %s: header lookup: stopped on a rate limit at %s %s; no try is counted, a later poll goes on", a["email"], what, ident)
            mine, unread = {}, set()
            for k in thread_anchors:
                try: mine[k] = thread_ids(k[6:])
                except Exception as e:
                    if rate_limited(e): stop_on_limit("thread", k[6:]); return False
                    unread.add(k); log.warning("gmail %s: header lookup: read of thread %s failed: %s", a["email"], k[6:], str(e)[:120])
            if not unread and not any(mine.values()): waiting = []; return False      # no anchored thread is in this mailbox: no mail here is worth a get
            left, asked, answered, capped, in_row, halted = [], 0, False, False, 0, False      # halted: no more gets in this poll
            def done(mid):
                if mid not in known: sent.append(mid); known.add(mid)
            def again_later(mid, tid, tries):
                if tries + 1 < GET_TRIES: left.append([mid, tid, tries + 1, now])
                else: log.warning("gmail %s: header lookup: gave up on mail %s (%d tries failed)", a["email"], mid, GET_TRIES); done(mid)
            for e in waiting:
                mid, tid, tries = e[:3]
                if not due(e): left.append(e); continue
                msg = read.get(mid)
                if msg is None:
                    if halted: left.append(e); continue
                    if asked >= SPLIT_GETS: left.append(e); capped = True; continue
                    asked += 1
                    try: msg = a["gmail"].users().messages().get(userId="me", id=mid, format="metadata", metadataHeaders=MAIL_HEADERS).execute()
                    except Exception as ex:
                        if rate_limited(ex): stop_on_limit("mail", mid); halted = True; left.append(e); continue
                        if http_status(ex) == 404: answered, in_row = True, 0; done(mid); continue      # deleted since
                        log.warning("gmail %s: header lookup: get of mail %s failed: %s", a["email"], mid, str(ex)[:120]); again_later(mid, tid, tries)
                        in_row += 1
                        if in_row == SPLIT_FAILS: halted = True; log.warning("gmail %s: header lookup: stopped after %d failed gets in a row; a later poll goes on", a["email"], in_row)
                        continue
                    answered, in_row = True, 0
                labels = set(msg.get("labelIds", []))
                if {"SENT", "DRAFT"} & labels: done(mid); continue      # self-suppression, as for a mail in the thread
                junk = sorted({"SPAM", "TRASH"} & labels)
                if junk:      # anyone who has seen a Message-ID of the thread can write these headers
                    log.info("gmail %s: header lookup: skipped mail %s in thread %s, labeled %s", a["email"], mid, tid, ", ".join(junk)); done(mid); continue
                hdr = headers_of(msg); refs = reply_ids(hdr)
                for k, ids in mine.items():
                    if k == f"gmail:{tid}" or not refs & ids or mid in seen_of(k): continue
                    mark(k, mid)
                    log.info("gmail %s: mail %s in thread %s matched by header to %s", a["email"], mid, tid, k)
                    self.hub.event(k, summary_of(msg, hdr, tid), kind="gmail")
                if refs and unread - {f"gmail:{tid}"}: again_later(mid, tid, tries)
                else: done(mid)
            waiting = left
            return capped and answered and not halted
        def backfill() -> bool:
            """A query anchor that is not known yet (it was added after the mail it should report arrived, or the service began reading Gmail for it just now) reads the mail of the last BACK_DAYS days:
            messages.list with no label filter, so a mail that skipped the inbox is there, newest first. Each mail is matched against the new anchors only and reported to each once (the anchor's seen-set,
            which the history path writes too). A poll makes at most MESSAGE_GETS gets in all; the rest of the list waits for the next poll, and the examined ids are saved meanwhile. → whether more is left."""
            nonlocal gets
            back = q["back"]
            if back is not None and not [x for x in back["anchors"] if x in readers]: back = q["back"] = None      # every anchor it was for is gone
            if back is None:
                new = [x for x in readers if x not in q["known"]]
                if not new: return False
                back = q["back"] = {"anchors": new, "since": now - BACK_DAYS * 86400, "done": [], "fail": {}}
            mine = [x for x in back["anchors"] if x in readers]
            ids, token = [], None
            while len(ids) < BACK_MAX:
                r = a["gmail"].users().messages().list(userId="me", q=f"after:{int(back['since'])}", maxResults=LIST_PAGE, **({"pageToken": token} if token else {})).execute()
                ids += [(m["id"], m.get("threadId") or "") for m in r.get("messages", []) if isinstance(m, dict) and m.get("id")]
                token = r.get("nextPageToken")
                if not token: break
            done = set(back["done"])
            for mid, tid in ids:
                if mid in done: continue
                if gets >= MESSAGE_GETS: return True
                gets += 1
                msg = None
                try: msg = a["gmail"].users().messages().get(userId="me", id=mid, format="metadata", metadataHeaders=["From", "Subject", "To", "Cc"]).execute()
                except Exception as e:
                    n = back["fail"][mid] = back["fail"].get(mid, 0) + 1
                    log.warning("gmail %s: backfill get of mail %s failed (%d): %s", a["email"], mid, n, str(e)[:120])
                    if n < GET_TRIES: continue      # left undone: the next poll asks again
                    log.warning("gmail %s: gave up on backfill mail %s", a["email"], mid)
                if msg and not {"SENT", "DRAFT"} & set(msg.get("labelIds", [])):
                    hdr = {x["name"].lower(): x["value"] for x in msg.get("payload", {}).get("headers", [])}
                    hits = [qa for qa in query_hits(mine, a["email"], hdr, bx) if mid not in seen_of(qa)]
                    summ = summary_of(msg, hdr, tid) if hits else None
                    for qa in hits: mark(qa, mid); self.hub.event(qa, summ, kind="gmail")
                back["done"].append(mid); done.add(mid)
            if any(m not in done for m, _t in ids): return False      # a get failed: the backfill stays as it is, and the next poll asks for those mails again (more than BACK_MAX mail in the window: the older are left, the window is a cap)
            q["known"] += [x for x in mine if x not in q["known"]]; q["back"] = None
            return False
        a["sent"] = sent[-SENT_KEEP:]
        a["retry"] = failed[-RETRY_KEEP:]
        def last_id(upto):      # the id of the last record before `upto` that has one (Gmail gives every record one)
            return next((x["id"] for x in reversed(history[:upto]) if x.get("id")), None)
        again = capped      # the saved failed gets the cap left: tried at the next poll, at once
        if stopped is not None:     # the get cap: go on from the last record handled whole, and read the rest at once
            a["hist"] = last_id(stopped) or a["hist"]; again = True
        elif token and history:      # more pages than one poll reads: go on from the last record read, and read the rest at once
            a["hist"] = last_id(len(history)) or a["hist"]; again = True
        else: a["hist"] = r.get("historyId", a["hist"])
        a["split"] = list(waiting)      # saved with the cursor that has just passed them
        try: again = split_replies() or again      # after the delivery above and apart from it: a failure here takes nothing from it
        except Exception as e: log.warning("gmail %s: header lookup: %s", a["email"], str(e)[:120])
        for e in waiting[:-SPLIT_KEEP]: log.warning("gmail %s: header lookup: gave up on mail %s (more than %d waiting)", a["email"], e[0], SPLIT_KEEP)
        a["split"], a["sent"] = waiting[-SPLIT_KEEP:], sent[-SENT_KEEP:]
        try: again = backfill() or again
        except Exception as e: log.warning("gmail %s: backfill of a new query anchor: %s", a["email"], str(e)[:120])      # the history cursor is already moved; the backfill is tried again at the next poll
        if again: self.hub.trigger("gmail", a["email"])

    def drive_watch(self, a):
        """Register (or renew) the Drive changes channel for this account. Returns True on success."""
        with GAPI: return self._drive_watch(a)       # the loop and the renewal thread may both get here; one at a time
    def _drive_watch(self, a):
        w = self.hub.watches.get("drive:" + a["email"])
        cid, secret = str(uuid.uuid4()), uuid.uuid4().hex
        body = {"id": cid, "type": "web_hook", "address": f"{HOOK_URL}/hook/drive", "token": secret,
                "expiration": str(int((time.time() + 86000) * 1000))}
        try:
            r = a["drive"].changes().watch(pageToken=a["page"], supportsAllDrives=True, includeItemsFromAllDrives=True, body=body).execute()
        except Exception as e:
            log.warning("drive watch %s: %s", a["email"], str(e)[:160]); self.hub.push.setdefault("drive", {})[a["email"]] = {"mode": "poll", "error": str(e)[:120]}; return False
        if w.get("channel") and w.get("resource"):
            try: a["drive"].channels().stop(body={"id": w["channel"], "resourceId": w["resource"]}).execute()
            except Exception: pass
        new = {"channel": cid, "resource": r.get("resourceId"), "secret": secret, "expires": int(r.get("expiration", 0)) // 1000}
        self.hub.watches.put("drive:" + a["email"], new); self.hub.push.setdefault("drive", {})[a["email"]] = {"mode": "push", "expires": now_iso_at(new["expires"])}
        log.info("drive watch %s: channel until %s", a["email"], self.hub.push["drive"][a["email"]]["expires"]); return True

    def gmail_watch(self, a):
        with GAPI: return self._gmail_watch(a)
    def _gmail_watch(self, a):
        if a["gmail"] is None: return False
        env = read_env()
        # Gmail accepts only a topic in the Cloud project of the OAuth client the account's token came from, so an account whose
        # client is in another project names its own topic in stackshot.toml; the rest use the hub's default
        topic = str((_cfg.get("anchor_hub", "gmail_topics") or {}).get(a["email"]) or env.get("GMAIL_PUBSUB_TOPIC", "")).strip()
        if not topic: self.hub.push.setdefault("gmail", {})[a["email"]] = {"mode": "poll", "error": "no GMAIL_PUBSUB_TOPIC"}; return False
        try: r = a["gmail"].users().watch(userId="me", body={"topicName": topic, "labelIds": ["INBOX"]}).execute()
        except Exception as e:
            log.warning("gmail watch %s: %s", a["email"], str(e)[:160]); self.hub.push.setdefault("gmail", {})[a["email"]] = {"mode": "poll", "error": str(e)[:120]}; return False
        new = {"expires": int(r.get("expiration", 0)) // 1000}; self.hub.watches.put("gmail:" + a["email"], new)
        self.hub.push.setdefault("gmail", {})[a["email"]] = {"mode": "push", "expires": now_iso_at(new["expires"])}
        log.info("gmail watch %s: until %s", a["email"], self.hub.push["gmail"][a["email"]]["expires"]); return True

    def hook_drive(self, h, body):
        cid, tok, state = h.get("X-Goog-Channel-ID"), h.get("X-Goog-Channel-Token"), h.get("X-Goog-Resource-State")
        for a in self.accounts:
            w = self.hub.watches.get("drive:" + a["email"])
            if cid and cid == w.get("channel") and tok and hmac.compare_digest(tok, w.get("secret", "")):
                if state != "sync": self.hub.trigger("drive", a["email"])
                return 200, "ok"
        return 401, "unknown channel"
    def hook_gmail(self, h, body):
        # Pub/Sub push: verify the Google-signed OIDC token, then read emailAddress from the message data
        auth = h.get("Authorization", "")
        if not verify_google_oidc(auth[7:] if auth.startswith("Bearer ") else "", f"{HOOK_URL}/hook/gmail"): return 401, "bad token"
        import base64
        try: data = json.loads(base64.b64decode(json.loads(body)["message"]["data"]))
        except Exception: return 400, "bad body"
        for a in self.accounts:
            if a["email"] == data.get("emailAddress"): self.hub.trigger("gmail", a["email"]); return 200, f"ok {a['email']}"   # the log names the mailbox
        return 200, f"ignored {data.get('emailAddress')}"

    def renew_pass(self):
        for a in self.accounts:
            w = self.hub.watches.get("drive:" + a["email"])
            if self.hub.push.get("drive", {}).get(a["email"], {}).get("mode") == "push" and w.get("expires", 0) - time.time() < 3600: self.drive_watch(a)
            w = self.hub.watches.get("gmail:" + a["email"])
            if self.hub.push.get("gmail", {}).get(a["email"], {}).get("mode") == "push" and w.get("expires", 0) - time.time() < 86400: self.gmail_watch(a)
        self.hub.write_status()
    def renewals(self): guarded_loop(self.hub, "google renewals", self.renew_pass, every=lambda: 300, retry=300)

    def poll_checked(self, poll, a, kind, health):
        """One account's poll. A health re-read (the 30-min check that decides whether Google shows as down) that fails on the network is tried
        again after each wait in HEALTH_RETRY: the cursor calls are repeatable, and a dropped connection (a broken pipe, an SSL EOF) is gone at the next try.
        An error that waiting does not fix (a refused token, a bug) and the last failure are raised as before."""
        for wait in (HEALTH_RETRY if health else ()):
            try: return poll(a)
            except Exception as e:
                if not transient(e) or self.hub.stopping.is_set(): raise
                log.warning("google %s %s: %s; health re-read tried again in %s s", a["email"], kind, str(e)[:120], wait)
                if self.hub.stopping.wait(wait): raise
        return poll(a)

    def one_pass(self):
        active = self.state["active"]
        with self.hub.lock: kinds = {k.split(":", 1)[0] for k in self.hub.bindings} & {"drive", "gmail"}
        _sm.sweep(CLOCK())                              # the hub's own age limit on the spool, whatever the server does and whether the watch is on
        sent_on = _sm.read_watch(CLOCK()) != "off"
        if sent_on: kinds = kinds | {"gmail"}           # the server's sent-mail watch needs the mailboxes read even when no Gmail anchor is bound
        first = self.state["first"]
        for kind in kinds - active:                     # source just became bound → cursor from now, then register push; at the start of the process the kinds bound already are not new:
            for a in self.accounts:                          # a kind with a saved cursor keeps it (what arrived while the service was stopped is read from it), one with none starts from now
                try:
                    if kind == "drive":
                        if not (first and "drive" in a["resume"]): a["page"] = a["drive"].changes().getStartPageToken(supportsAllDrives=True).execute()["startPageToken"]
                        self.drive_watch(a)
                    if kind == "gmail" and a["gmail"] is not None:
                        if not (first and "gmail" in a["resume"]): a["hist"] = a["gmail"].users().getProfile(userId="me").execute()["historyId"]; a["retry"] = []; a["split"], a["threads"] = [], {}; a["q"] = {**saved_q(None), "known": []}      # from now: the history delivers nothing from before it, a failed get saved from before included; every query anchor bound is new, and the backfill reads its past
                        self.gmail_watch(a)
                except Exception as e: log.warning("google %s cursor reset %s: %s", a["email"], kind, str(e)[:120])
            try: self.hub.write_status()
            except Exception as e: log.warning("google status write after binding %s: %s", kind, str(e)[:120])   # a failed write must not leave the kind unbound: the cursors would be reset and the push channels registered again on every pass
        active = self.state["active"] = kinds
        self.state["first"] = False                          # a kind bound from here on is new, whatever was saved: its saved cursor is as old as the last time it was read
        due: set[tuple[str, str]] = set(drain(self.hub.triggers["google"]))
        now = time.time()
        health_due = self.times.health_due(now, HEALTH)
        if health_due:                                # health poll: same cursor calls; a hit here = the push missed it
            for k in active:
                for a in self.accounts: due.add((k, a["email"], "health"))
        for k in active:                                # once per wall-clock slot; poll only the accounts whose push is unavailable
            if not self.times.slot_due(k, now, _gmail_poll() if k == "gmail" else GPOLL): continue
            for a in self.accounts:
                if k == "gmail" and a["gmail"] is None: continue
                if self.hub.push.get(k, {}).get(a["email"], {}).get("mode") != "push" or (k == "gmail" and sent_on): due.add((k, a["email"]))      # a mailbox pushed for its inbox is read at this pace too while the sent-mail watch is on: Gmail pushes nothing for mail he sends
        hchecked, herr = health_due and not active, None     # nothing bound: no call to make, but the beat is stamped, so an idle receiver does not age on the board
        for item in due:
            kind, email = item[0], item[1]
            if kind not in active: continue
            a = next((x for x in self.accounts if x["email"] == email), None)
            if not a: continue
            try:
                before = self.hub.status["notices"]
                self.poll_checked(self.poll_drive if kind == "drive" else self.poll_gmail, a, kind, len(item) > 2)
                if len(item) > 2 and self.hub.status["notices"] > before and self.hub.push.get(kind, {}).get(email, {}).get("mode") == "push":
                    self.hub.push[kind][email]["push_miss"] = now_iso(); log.warning("%s %s: health poll found events the push did not deliver", kind, email)
            except Exception as e:
                log.warning("google %s %s: %s", email, kind, str(e)[:200])
                if len(item) > 2: herr = herr or f"{kind} {email}: {str(e)[:60]}"
            if len(item) > 2: hchecked = True
        if hchecked: self.hub.health("google", herr is None, herr)          # the 30-min re-read is Google's real check
    def loop(self): guarded_loop(self.hub, "google", self.one_pass, retry=1.0)    # each pass waits on the trigger queue (a second at most); a pass that raises is logged and the next one runs


def run(hub: Hub):
    GoogleReceiver(hub).start()

_GOOGLE_CERTS = {"at": 0.0, "keys": None}
def verify_google_oidc(token: str, audience: str) -> bool:
    """Pub/Sub push auth: a Google-signed OIDC JWT with our URL as audience."""
    if not token: return False
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as greq
        info = id_token.verify_oauth2_token(token, greq.Request(), audience=audience)
        return info.get("iss") in ("https://accounts.google.com", "accounts.google.com")
    except Exception as e:
        log.warning("gmail hook: oidc verify failed: %s", str(e)[:120]); return False

def header_match(q: str, hdr: dict) -> bool:
    """gmail:q:<terms> against a mail's lower-cased headers: the grammar (terms, AND, OR, parentheses, key:(a OR b)) is stackshot/anchors/gmail_query.py's."""
    return _gq.matches(q, hdr)
