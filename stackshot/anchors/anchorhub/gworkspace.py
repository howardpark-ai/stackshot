"""anchorhub.gworkspace — Google Drive and Gmail: push channels (Drive changes.watch, Gmail Pub/Sub) with cursor polling behind them."""
import json, os, glob, hmac, threading, time, uuid
from stackshot.anchors import sent_mail as _sm
from . import google_gmail
from .core import Hub, HEALTH, HOOK_URL, PollSchedule, _anc, _cfg, _ts, drain, guarded_loop, http_status, log, now_iso, now_iso_at, read_env, transient
from .google_gmail import poll_gmail, saved_gmail, saved_hist, saved_q

GDIR = str(_cfg.secrets("anchor-hub", "google"))
ROUTES = ("/hook/drive", "/hook/gmail")   # the webhooks this receiver registers in run(); anchor-hub answers them 503, not 404, while its start is being retried
GPOLL = 5   # s; fallback only — used while push for that account is unavailable
def _gmail_poll() -> int: return int(_cfg.get("anchor_hub", "gmail_poll_seconds") or 300)  # s; a mailbox whose watch Google refuses is polled for good (an account with no Pub/Sub topic
                                                                         # to push to), so not at the fallback's pace
def mailbox_labels(emails) -> dict:
    """{label: address} of the mailboxes given by address: a mailbox is named by the label [anchor_hub] gmail_names gives its address
    ({ work = "ada@example.com" }), else by the address itself. A Gmail anchor scopes itself to mailboxes by these names (gmail:q@work:from:x)."""
    cfg = _cfg.get("anchor_hub", "gmail_names") or {}
    given = {str(v).strip().lower(): str(k).strip() for k, v in cfg.items() if _cfg.GMAIL_LABEL.match(str(k).strip()) and _cfg.GMAIL_ADDR.match(str(v).strip())} if isinstance(cfg, dict) else {}   # the entries gmail_names_notes says are skipped
    return dict(sorted((given.get(e.lower(), e), e) for e in emails))      # by name: the anchors service's status file and the server's text agree on the order
def saved_page(v) -> str | None:
    """A Drive page token from the saved state: a non-empty string; anything else is no position."""
    return v if isinstance(v, str) and v else None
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
            self.accounts.append({"email": email, "drive": drive, "gmail": gmail if (not gmail_only or email in gmail_only) else None, "page": page, "hist": hist, **saved_gmail(sv),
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
        if a["gmail"] is not None: poll_gmail(self.hub, a, self.boxes)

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
        _sm.sweep(google_gmail.CLOCK())                              # the hub's own age limit on the spool, whatever the server does and whether the watch is on
        sent_on = _sm.read_watch(google_gmail.CLOCK()) != "off"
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
