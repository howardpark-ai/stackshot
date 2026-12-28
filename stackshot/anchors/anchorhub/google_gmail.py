"""anchorhub.google_gmail — one poll of one mailbox for the Google receiver (gworkspace.py): the history, the failed gets, the replies filed as new threads and the backfill of a new query anchor."""
import re, time
from stackshot.anchors import gmail_query as _gq
from stackshot.anchors import sent_mail as _sm
from .core import _anc, _cfg, http_status, log, rate_limited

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
MAIL_HEADERS = ["From", "Subject", "To", "Cc", "Auto-Submitted", "Precedence", "In-Reply-To", "References"]      # what a new mail is read for
def saved_hist(v) -> str | None:
    """A Gmail history id from the saved state: Gmail's are strings of digits; anything else (a number, an empty string, a list, None) is no position."""
    return v if isinstance(v, str) and v.isascii() and v.isdigit() else None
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
def saved_gmail(sv: dict) -> dict:
    """A mailbox's Gmail state besides its history id, from the saved state: what the account holds for poll_gmail() below."""
    return {"sent": saved_sent(sv.get("sent")), "retry": saved_retry(sv.get("retry")), "q": saved_q(sv.get("q")),
            "split": saved_retry(sv.get("split"), least=0, keep=SPLIT_KEEP, sizes=(4,)), "threads": {}}      # split: mail waiting for the header lookup; threads: {anchored thread id: the Message-IDs in it}, read when needed
def query_hits(q_anchors, address: str, hdr: dict, boxes: dict) -> list:
    """The Gmail query anchors (`gmail:q:` and `gmail:q@…:` ids) that a mail with the headers `hdr`, which arrived in the mailbox at `address`, matches: the mailbox must
    be one the anchor reads (all of them when it names none), and its terms must match."""
    out = []
    for qa in q_anchors:
        q = _anc.gmail_query(qa)
        if q is not None and _anc.gmail_reads(qa, address, boxes) and header_match(q[1], hdr): out.append(qa)
    return out
def header_match(q: str, hdr: dict) -> bool:
    """gmail:q:<terms> against a mail's lower-cased headers: the grammar (terms, AND, OR, parentheses, key:(a OR b)) is stackshot/anchors/gmail_query.py's."""
    return _gq.matches(q, hdr)

def poll_gmail(hub, a, boxes):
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
    with hub.lock: bound = list(hub.bindings)
    bx = boxes()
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
        if f"gmail:{tid}" in keys: hub.event(f"gmail:{tid}", summ, kind="gmail")
        for qa in query_hits(readers, a["email"], hdr, bx):
            if mid not in seen_of(qa): mark(qa, mid); hub.event(qa, summ, kind="gmail")      # reported to this anchor once, whether the history or the backfill named the mail first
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
                hub.event(k, summary_of(msg, hdr, tid), kind="gmail")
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
                for qa in hits: mark(qa, mid); hub.event(qa, summ, kind="gmail")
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
    if again: hub.trigger("gmail", a["email"])
