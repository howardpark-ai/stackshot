"""anchorhub.google_drive — the Drive side of the Google receiver (gworkspace.py): a drive: anchor's title and seen time, one poll of one account's changes, and its changes.watch channel."""
import hmac, os, time, uuid
from .core import HOOK_URL, _ts, http_status, log, now_iso_at, refusal

def saved_page(v) -> str | None:
    """A Drive page token from the saved state: a non-empty string; anything else is no position."""
    return v if isinstance(v, str) and v else None

def start_token(drive) -> str:
    """The page token that reads changes from now on."""
    return drive.changes().getStartPageToken(supportsAllDrives=True).execute()["startPageToken"]

def seen(a, fid, f):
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

def resolve(accounts, a_id):
    """A drive: anchor from the first account that can open it."""
    fid = a_id[6:]; refused = True
    for a in accounts:
        try:
            f = a["drive"].files().get(fileId=fid, fields="name,webViewLink,mimeType,modifiedTime,lastModifyingUser(emailAddress)", supportsAllDrives=True).execute()
            a["parents"]["_name_" + fid] = f["name"]
            return {"title": f"\"{f['name']}\"", "url": f.get("webViewLink", ""), "seen": seen(a, fid, f)}
        except Exception as e: refused = refused and refusal(e)
    return {"url": "", **({"unreadable": "none of the hub's Google accounts can open it (" + ", ".join(a["email"] for a in accounts) + "); it has to be shared with one of them"} if refused else {})}

def parents_of(a, fid, depth=0):
    """all ancestor folder ids of a file (cached), so a folder anchor catches changes anywhere below it"""
    if depth > 8: return set()
    if fid in a["parents"]: return a["parents"][fid]
    try: ps = a["drive"].files().get(fileId=fid, fields="parents", supportsAllDrives=True).execute().get("parents", [])
    except Exception: ps = []
    out = set(ps)
    for p in ps: out |= parents_of(a, p, depth + 1)
    a["parents"][fid] = out
    return out

def folder_name(a, fid):
    try: n = a["drive"].files().get(fileId=fid, fields="name", supportsAllDrives=True).execute()["name"]
    except Exception: n = fid
    a["parents"]["_name_" + fid] = n
    return n

def poll(hub, a):
    """One page of the account's changes: an event for every bound file or folder a change is in."""
    try:
        r = a["drive"].changes().list(pageToken=a["page"], spaces="drive", supportsAllDrives=True, includeItemsFromAllDrives=True, pageSize=100,
            fields="newStartPageToken,nextPageToken,changes(fileId,removed,time,file(name,mimeType,webViewLink,createdTime,modifiedTime,lastModifyingUser(displayName,emailAddress)))").execute()
    except Exception as e:
        if http_status(e) != 404: raise     # as for Gmail: only Google's own 404 says the saved position is gone; any other failure leaves it, and the next poll tries again
        a["page"] = start_token(a["drive"])      # a saved page token Google no longer knows → from now
        return
    for c in r.get("changes", []):
        f = c.get("file") or {}
        who = (f.get("lastModifyingUser") or {})
        if who.get("emailAddress") == a["email"] and not os.environ.get("ANCHOR_HUB_ALLOW_SELF"): continue
        fid = c.get("fileId")
        if not fid: continue        # a change about a shared drive itself carries a driveId, no file: nothing to bind to, and it must not stop the page token
        a["parents"].pop(fid, None)
        targets = {fid} | parents_of(a, fid)
        with hub.lock: hits = [t for t in targets if f"drive:{t}" in hub.bindings]
        for t in hits:
            aname = a["parents"].get("_name_" + t) or folder_name(a, t)
            if t == fid:
                text = "removed it" if c.get("removed") else "changed it"
            else:
                # Drive keeps the uploaded file's own modifiedTime, so "added" = created within 10 min of this change
                added = f.get("createdTime") and abs(_ts(c.get("time")) - _ts(f["createdTime"])) < 600
                verb = "removed" if c.get("removed") else ("added" if added else "changed")
                text = f"{verb} \"{f.get('name', fid)}\""
            hub.event(f"drive:{t}", {"title": f"\"{aname}\"", "who": who.get("displayName") or "someone", "text": text,
                                     "url": f.get("webViewLink") or f"https://drive.google.com/open?id={fid}", "ts": c.get("time")}, kind="drive")
    a["page"] = r.get("nextPageToken") or r.get("newStartPageToken") or a["page"]
    if r.get("nextPageToken"): hub.trigger("drive", a["email"])      # more pages than one poll reads (after a downtime): go on from this one at once, as Gmail does

def watch(hub, a):
    """Register (or renew) the Drive changes channel for this account. Returns True on success. The caller holds the Google API lock."""
    w = hub.watches.get("drive:" + a["email"])
    cid, secret = str(uuid.uuid4()), uuid.uuid4().hex
    body = {"id": cid, "type": "web_hook", "address": f"{HOOK_URL}/hook/drive", "token": secret,
            "expiration": str(int((time.time() + 86000) * 1000))}
    try:
        r = a["drive"].changes().watch(pageToken=a["page"], supportsAllDrives=True, includeItemsFromAllDrives=True, body=body).execute()
    except Exception as e:
        log.warning("drive watch %s: %s", a["email"], str(e)[:160]); hub.push.setdefault("drive", {})[a["email"]] = {"mode": "poll", "error": str(e)[:120]}; return False
    if w.get("channel") and w.get("resource"):
        try: a["drive"].channels().stop(body={"id": w["channel"], "resourceId": w["resource"]}).execute()
        except Exception: pass
    new = {"channel": cid, "resource": r.get("resourceId"), "secret": secret, "expires": int(r.get("expiration", 0)) // 1000}
    hub.watches.put("drive:" + a["email"], new); hub.push.setdefault("drive", {})[a["email"]] = {"mode": "push", "expires": now_iso_at(new["expires"])}
    log.info("drive watch %s: channel until %s", a["email"], hub.push["drive"][a["email"]]["expires"]); return True

def hook(hub, accounts, h):
    """The Drive webhook: a notification of a current channel, with its token, asks for a poll of that account."""
    cid, tok, state = h.get("X-Goog-Channel-ID"), h.get("X-Goog-Channel-Token"), h.get("X-Goog-Resource-State")
    for a in accounts:
        w = hub.watches.get("drive:" + a["email"])
        if cid and cid == w.get("channel") and tok and hmac.compare_digest(tok, w.get("secret", "")):
            if state != "sync": hub.trigger("drive", a["email"])
            return 200, "ok"
    return 401, "unknown channel"
