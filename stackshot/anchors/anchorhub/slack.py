"""anchorhub.slack — Slack (Socket Mode, user token): new messages and edits in watched channels and DMs, with catch-ups.

Catch-ups. Every HEALTH s: new top-level messages after the newest seen. After every new connection (Slack's "hello", a restart's
first one included): everything since the hub was last in step (`synced`), thread replies and edits included. `sent` holds the
ids already reported, so a message is reported once whichever path saw it first; `said` holds a hash of each message's last
reported text and files, so an edit that changes neither is silent in a catch-up as it is live. A read cut at PAGES pages goes on
where it stopped at the next pass, and `synced` waits for it; a failed one is tried again, further apart each time. Once, on the
first start of this code over a saved state: the gaps since RECOVER_SINCE that the hub's own journal shows, at most RECOVER_CAP
messages per channel, one count logged per gap.
Not caught: a message or thread older than LOOKBACK; an edit of a reply in a thread with no reply for THREAD_IDLE before the gap.

The hub's own user (`me`, the owner) is not news: its posts and edits are dropped, except in the channels listed in
[anchor_hub] slack_allow_self_channels (channel ids, a TOML list or one comma- or whitespace-separated string; read at each
message, so a config reload applies it at once), where his own posts and edits are delivered like anyone's. A bot post stays
dropped there too (a bot_id or subtype bot_message): the incoming webhook that posts the briefing would otherwise loop.
ANCHOR_HUB_ALLOW_SELF (env, every receiver) still lets every self post through, everywhere.
The owner's own posts in a digest channel reach the session that reads it.

Every message also carries its whole text (full, newlines kept) and its ids (meta: ts, and thread_ts for a thread reply), which
a direct anchor ([anchor_hub] direct, core.direct()) delivers in full. On a direct anchor every bot's message is dropped, edits
and catch-up included (the session's replies come back through a webhook as a bot post, and letting
one through would loop the chat)."""
import hashlib, json, math, os, re, subprocess, threading, time
from .core import Hub, HEALTH, PollSchedule, _cfg, _routing, direct, log, main_routes, now_iso, now_iso_at, read_env, guarded_loop
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from slack_sdk.socket_mode import SocketModeClient
    from slack_sdk.socket_mode.request import SocketModeRequest

WATCH = 60   # s; the socket check and the board's health stamp for Slack (receiver_health.EVERY holds the same beat)
MARGIN = 60             # s: a catch-up starts this long before `synced`, for a connection that was dead before it was seen to be
LOOKBACK = 7 * 86400    # s: how far back a catch-up reads for thread parents and edited messages; also the longest break it covers
THREAD_IDLE = 86400     # s: a thread's replies are read when its newest reply is no older than this before the break
KEEP = LOOKBACK + 86400     # s: how long a reported id is remembered
PAGE, PAGES = 200, 10   # messages a call asks for (Slack's advice); pages one pass reads of a channel or thread
RETRY_MAX = 3600        # s: the longest wait between two tries of a catch-up or recovery that keeps failing
RECOVER_CAP = 20        # messages the one-time recovery reports of one channel; the newest are kept
RETRIES = 3             # waits on a rate-limit answer before the call is given up (the catch-up is run again later)
# conversations.history and .replies are Tier 3 (50+ a minute) for an internal app; an app distributed outside the Marketplace gets
# 1 a minute and 15 messages a call. Either way Slack answers 429 with Retry-After, which call() waits out.
RECOVER_SINCE = "2026-12-29 00:00:00"
SHOWN = (None, "file_share", "thread_broadcast")     # the message subtypes that are news
NO_ACCESS = ("channel_not_found", "not_in_channel", "thread_not_found", "missing_scope")     # a refusal: waiting does not change it
SESSION = "A new session has been established (session id: "
BREAKS = ("The connection seems to be stale", "Unable to send a ping message", "The session seems to be already closed",
          "Received CLOSE event", "stopping: ")     # slack_sdk's lines for a lost connection, and the hub's own clean stop
JOURNAL_LINE = re.compile(r"^(\d+(?:\.\d+)?) \S+ ([^:\n\[]*)\[(\d+)\]: (.*)$", re.M)     # time, identifier, process id, message
LOGGED = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (?:INFO|WARNING|ERROR) (.*)")     # the hub's own log format
DIED = re.compile(r"Main process exited|killed by the OOM killer|Failed with result|^Stopp(?:ing|ed) ")     # systemd's lines for an end
TOLD_URL = re.compile(r"(?:/archives/|slack:)(\w+)/p([\d.]+)")

def self_channels() -> set[str]:
    """[anchor_hub] slack_allow_self_channels as a set of channel ids (a list, or a comma- or whitespace-separated string)."""
    v = _cfg.get("anchor_hub", "slack_allow_self_channels") or []
    if isinstance(v, str): v = [v]
    return {c for x in v for c in re.split(r"[\s,]+", str(x)) if c}

def self_ok(cid, m) -> bool:
    """A message by the hub's own user passes: everywhere under ANCHOR_HUB_ALLOW_SELF; in an opted-in channel when it is no
    bot's post (the owner's own posts in a briefing channel reach the session that reads it; the briefing's webhook
    posts there too, and letting a bot through would loop)."""
    if os.environ.get("ANCHOR_HUB_ALLOW_SELF"): return True
    return cid in self_channels() and not m.get("bot_id") and m.get("subtype") != "bot_message"

def is_bot(m) -> bool:
    """A bot's message: a bot_id, or subtype bot_message."""
    return bool(m.get("bot_id")) or m.get("subtype") == "bot_message"

def bot_on_direct(cid, m) -> bool:
    """A bot's message on a direct anchor: dropped, so the session's own replies (a webhook's bot post) never come back."""
    return f"slack:{cid}" in direct() and is_bot(m)

def ids(m, ts=None) -> dict:
    """The message's ids for a direct notice: ts, and thread_ts when it is a reply in a thread (thread_ts set and not its own ts)."""
    ts = m.get("ts") or ts; th = m.get("thread_ts")
    return {"ts": ts, **({"thread_ts": th} if th and th != ts else {})}

def content(m) -> str:
    """A hash of what an edit can change that is news: the text and which files."""
    files = [str(f.get("id") or f.get("name")) for f in m.get("files") or []]
    return hashlib.sha256(json.dumps([m.get("text") or "", files]).encode()).hexdigest()[:16]

def number(v) -> float | None:
    """A saved value as a finite number, None when it is not one."""
    try: n = float(v)
    except (TypeError, ValueError, OverflowError): return None
    return n if math.isfinite(n) else None

def gaps_from_journal(text: str) -> tuple[bool, list[tuple[float, float]]]:
    """(a session line was found, [(lost from, connected again)]) from `journalctl -o short-unix` of the hub. A connection
    closed with its successor already up (Slack's planned refresh: under 1 s, no error) is no gap. A session of another process
    id is a restart, so a gap whatever ended the one before (crash, kill): from systemd's line of that end, else its last line."""
    seen, gaps, current, broke, error_at = False, [], None, None, float("-inf")
    pid, last, died = None, 0.0, None
    for found in JOURNAL_LINE.finditer(text):
        t, ident, proc, rest = float(found[1]), found[2], found[3], found[4]
        if ident == "systemd":
            if died is None and DIED.search(rest): died = t
            continue
        logged = LOGGED.match(rest)
        if not logged: continue
        msg = logged[1]
        if msg.startswith(SESSION):
            if pid is not None and proc != pid and (not broke or broke[2]):
                lost = last if died is None else died
                broke = (min(lost, broke[0]) if broke else lost, lost, False)
            seen, current, pid, last, died = True, msg[len(SESSION):].rstrip(")"), proc, t, None
            if broke:
                start, at, closed_only = broke
                if not closed_only or t - at >= 1 or at - error_at < 5: gaps.append((start, t))
                broke = None
            continue
        if pid is not None and proc != pid: continue      # a new process that has no session yet, or a child of the hub
        last = t
        if msg.startswith("on_error invoked"): error_at = t
        elif not broke:
            closed_only = msg == f"The connection has been closed (session id: {current})"
            if closed_only or msg.startswith(BREAKS):
                quiet = re.search(r"disconnected for (\d+)\+ seconds", msg)     # the last answer from Slack came that long ago
                broke = (t - (int(quiet[1]) + 1 if quiet else 1), t, closed_only)
    return seen, gaps

def journal() -> str:
    """This process's unit's journal since RECOVER_SINCE. It holds message text: read for the connection lines, never logged."""
    try: unit = next(p for p in reversed(open("/proc/self/cgroup").read().strip().split("/")) if p.endswith(".service") and not p.startswith("user@"))
    except (OSError, StopIteration): unit = "anchor-hub.service"
    r = subprocess.run(["journalctl", "--user", "-u", unit, "--since", RECOVER_SINCE, "-o", "short-unix", "--no-pager"],
                       capture_output=True, text=True, errors="replace", timeout=60)
    if r.returncode != 0: raise RuntimeError(f"journalctl exit {r.returncode}")
    return r.stdout

def slack_error(e) -> str | None:
    return getattr(getattr(e, "response", None), "get", lambda k: None)("error")

class SlackReceiver:
    """The Slack receiver: the socket, its handlers and the catch-up. start() sets it up and starts its thread or threads."""
    def __init__(self, hub: Hub):
        self.hub = hub
    def start(self):
        from slack_sdk import WebClient
        from slack_sdk.socket_mode import SocketModeClient
        env = read_env()
        self.web = WebClient(token=env["SLACK_USER_TOKEN"].strip())
        self.me = self.web.auth_test()["user_id"]
        self.names: dict[str, str] = {}
        self.gone: set[str] = set()          # channels Slack says the hub's user cannot see
        self.hub.resolvers["slack"] = self.res
        self.team = self.web.auth_test().get("url", f"https://{_cfg.get('anchor_hub', 'slack_team') or 'app'}.slack.com/").split("//")[1].split(".")[0]
        self.restore(self.hub.saved.get("slack") or {})
        self.hub.savers["slack"] = self.position
        self.client = SocketModeClient(app_token=env["SLACK_APP_TOKEN"].strip(), web_client=self.web)
        self.client.socket_mode_request_listeners.append(self.handle)
        self.client.message_listeners.append(self.hello)
        try: self.client.connect()
        except Exception:
            # a failed start is retried by start_receiver, which builds a new client: close this one so its two daemon threads do not stay behind
            try: self.client.close()
            except Exception: pass
            raise
        with self.hub.lock: self.hub.status["slack"] = {"connected": True, "user": self.me, "since": now_iso()}
        log.info("slack: connected as %s", self.me)
        self.times = PollSchedule(health_at=time.time())      # no catch-up at the start
        self.hub.catchups["slack"] = lambda since: self.catch_up(since)
        threading.Thread(target=self.watch, daemon=True).start()
    def restore(self, saved: dict):
        """The read position as position() saved it. A value of the wrong type is left out, counted in one warning."""
        bad = getattr(self.hub, "saved_bad", False)     # cursors.json was there and could not be read
        if not isinstance(saved, dict): saved, bad = {}, True
        self.t_start = time.time()
        dropped = 0
        def table(name, take) -> dict:
            nonlocal dropped
            raw = saved.get(name)
            if raw is None: return {}
            if not isinstance(raw, dict): dropped += 1; return {}
            out = {str(k): v for k, x in raw.items() if (v := take(x)) is not None}
            dropped += len(raw) - len(out)
            return out
        def said(x):
            return [x[0], n] if isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and (n := number(x[1])) is not None else None
        self.hw: dict[str, float] = table("hw", number)       # channel → newest message ts seen
        self.sent: dict[str, float] = table("sent", number)   # reported id → when
        self.said: dict[str, list] = table("said", said)      # channel:ts → [content() of what was last reported, when]
        self.synced: float | None = number(saved.get("synced"))     # nothing before this is owed; None until the first connection
        if saved.get("synced") is not None and self.synced is None: dropped += 1
        if dropped: log.warning("slack: %d saved value(s) of the wrong type are left out", dropped)
        self.recovered = saved.get("recovered") is True or (not saved and not bad)     # a hub with no saved state has no past
        if bad and not self.recovered: log.warning("slack: the saved state could not be read; the one-time recovery runs")
        self.due, self.breaks, self.session = False, 0, ""      # a catch-up is owed · connections seen · the session that said hello
        self.owed = 0                                           # failed reports
        self.rest: dict[str, list] = {}                         # channel → reads the owed catch-up has not finished
        self.done: set[str] = set()                             # channels its current round has read to the end
        self.round = (0, 0, 0.0)                                # breaks, owed and time when its current round began
        self.back: dict[str, tuple] = {}                        # "resume"/"recover" → (failures, next try, why)
        self.plan, self.tally = None, []                        # the recovery's (gaps, told) and counts per gap, kept across its passes
        self.found, self.left_out, self.read_done, self.recover_rest = {}, {}, set(), {}
        self.guard, self.resuming = threading.Lock(), threading.Lock()
    def position(self) -> dict:
        with self.guard:
            floor = time.time() - KEEP
            self.sent = {k: v for k, v in self.sent.items() if v > floor}
            self.said = {k: v for k, v in self.said.items() if v[1] > floor}
            return {"hw": dict(self.hw), "sent": dict(self.sent), "said": dict(self.said), "synced": self.synced, "recovered": self.recovered}
    def watched(self) -> list[str]:
        with self.hub.lock: chans = [k[6:] for k in self.hub.bindings if k.startswith("slack:")]
        return chans + [k[6:] for k in direct() if k.startswith("slack:") and k[6:] not in chans]   # a direct anchor bound to no project too
    def claim(self, cid, key: str) -> bool:
        """Take `key` for reporting: False when it was reported before. Ids are kept for watched channels alone."""
        if cid not in self.watched(): return True
        with self.guard:
            if key in self.sent: return False
            self.sent[key] = time.time()
            return True
    def report(self, cid, key: str, summary: dict, kind: str):
        try: self.hub.event(f"slack:{cid}", summary, kind=kind)
        except Exception:
            with self.guard: self.sent.pop(key, None)     # not reported: the next catch-up tries it again
            raise
    def note(self, cid, ts, mark: str):
        """`mark` is the content() now known of the message. Kept for watched channels alone."""
        if cid not in self.watched(): return
        with self.guard: self.said[f"{cid}:{ts}"] = [mark, time.time()]
    def owe(self, at: float):
        """A report of an event of time `at` failed: a catch-up from before it is owed."""
        with self.guard:
            self.synced = at if self.synced is None else min(self.synced, at)
            self.due = True; self.owed += 1
    def tried(self, name: str, why: str | None):
        """A try of `name` ended; after a failure the next one waits, twice as long each time."""
        if why is None: self.back.pop(name, None); return
        n = self.back.get(name, (0,))[0] + 1
        self.back[name] = (n, time.time() + min(WATCH * 2 ** min(n - 1, 16), RETRY_MAX), why)
    def waiting(self, name: str) -> str | None:
        """Why `name` last failed, while its next try is not due yet."""
        n, at, why = self.back.get(name, (0, 0.0, None))
        return why if time.time() < at else None
    def link(self, cid, ts) -> str:
        try: return self.web.chat_getPermalink(channel=cid, message_ts=ts)["permalink"]
        except Exception: return f"slack:{cid}/p{ts}"
    def hello(self, client, message: dict, raw_message=None):
        """Slack says hello on every new connection: whatever came while there was none is owed."""
        if message.get("type") != "hello": return
        with self.guard:
            self.breaks += 1
            self.session = getattr(client, "session_id", lambda: None)()
            if self.synced is None: self.synced = time.time(); return     # the first connection ever: nothing to compare with
            self.due = True
            self.back.pop("resume", None)      # a new connection is tried at once
        threading.Thread(target=self.resume, daemon=True).start()
    def resume(self) -> str | None:
        """The catch-up owed since the last break; → why it failed, None when it did not. A failed or unfinished one stays owed."""
        if not self.resuming.acquire(blocking=False): return None
        try:
            with self.guard:
                if not self.due: return None
                began = time.time()
                if not self.rest: self.round, self.done = (self.breaks, self.owed, began), set()
                since = max(self.synced - MARGIN, began - LOOKBACK)
            n = self.catch_up(since, self.rest, self.done)
            with self.guard:
                breaks, owed, began = self.round
                if not self.rest and self.owed == owed:      # everything up to the round's start was read
                    self.synced, self.due = began, self.breaks != breaks     # a break during the read leaves it owed
            if n: self.hub.push.setdefault("slack", {})["push_miss"] = now_iso(); log.warning("slack: the catch-up after a reconnect found %d message(s)", n)
            self.tried("resume", None)
            return None
        except Exception as e:
            log.warning("slack catch-up after a reconnect: %s", str(e)[:160])
            why = f"catch-up failed: {str(e)[:80]}"
            self.tried("resume", why)
            return why
        finally: self.resuming.release()
    def recover(self):
        """Once: what the gaps since RECOVER_SINCE lost, at most RECOVER_CAP messages per channel. The ids reported before this
        code are not saved, so only a message posted or edited inside a gap is taken, and one a routing log already links to is
        left. A channel is reported once it was read to the end, which can take several passes; a failing one holds no other back."""
        if self.recovered: return
        if self.plan is None:
            seen, gaps = gaps_from_journal(journal())
            if not seen: raise RuntimeError("the journal holds no session line")
            gaps = [(start - MARGIN, end) for start, end in gaps if start < self.t_start]
            told = set()
            if gaps:
                first = min(start for start, _ in gaps)
                projects = {r["project"] for cid in self.watched() for r in main_routes(f"slack:{cid}")}
                told = {(found[1], found[2].replace(".", "")) for p in projects for n in _routing.read(p, first - MARGIN)
                        if (found := TOLD_URL.search(str(n.get("url") or "")))}
            self.plan, self.tally = (gaps, told), [0] * len(gaps)
        gaps, told = self.plan
        if gaps:
            def gather(cid):
                if cid in self.read_done: return
                messages, left = self.read(cid, gaps, True, self.recover_rest.get(cid))
                kept, out = self.found.setdefault(cid, {}), self.left_out.setdefault(cid, {})
                for m in messages:
                    c = self.pick(cid, m, gaps, told)
                    if c and c["key"] not in out: kept[c["key"]] = c
                for c in sorted(kept.values(), key=lambda c: c["t"])[:max(len(kept) - RECOVER_CAP, 0)]: out[c["key"]] = kept.pop(c["key"])
                if left: self.recover_rest[cid] = left
                else: self.recover_rest.pop(cid, None); self.read_done.add(cid)
            failed = None
            try: self.channels(gather, self.recover_rest)
            except Exception as e: failed = e
            for cid in [c for c in self.found if c in self.read_done]:
                kept, out = self.found[cid], self.left_out.get(cid, {})
                lead = f"{len(out)} earlier missed message(s) here left out" if out else ""
                try:
                    for i, c in enumerate(sorted(kept.values(), key=lambda c: c["t"])):
                        if self.send(cid, c, "" if i else lead): self.tally[c["at"]] += 1
                except Exception as e: failed = e; continue
                for c in out.values():
                    self.claim(cid, c["key"])
                    if c["also"]: self.claim(cid, c["also"])
                if out: log.info("slack: recovery left out %d older message(s) of channel %s", len(out), cid)
                del self.found[cid]; self.left_out.pop(cid, None)
            if failed: raise failed
            if self.recover_rest: return
        for (start, end), n in zip(gaps, self.tally, strict=True):
            log.info("slack: recovered the gap %s to %s: %d message(s)", now_iso_at(start), now_iso_at(end), n)
        log.info("slack: one-time recovery done, %d gap(s)", len(gaps))
        self.recovered = True
        self.found, self.left_out, self.read_done = {}, {}, set()
        self.hub.persist()
    def chan(self, cid):
        if cid in self.gone: self.gone.discard(cid); self.names.pop(cid, None)     # asked again by the hub's retry
        if cid not in self.names:
            try:
                c = self.web.conversations_info(channel=cid)["channel"]
                if c.get("is_im"): self.names[cid] = "DM " + self.user(c["user"])
                elif c.get("is_mpim"):
                    mem = [m for m in self.web.conversations_members(channel=cid)["members"] if m != self.me]
                    self.names[cid] = "Group DM " + ", ".join(self.user(m).split(" ", 1)[-1] for m in mem)
                else: self.names[cid] = "#" + c["name"]
            except Exception as e:
                err = slack_error(e)
                if err not in ("channel_not_found", "not_in_channel"): return cid        # Slack's trouble, not a refusal: not kept, tried again
                self.names[cid] = cid; self.gone.add(cid)
        return self.names[cid]
    def seen(self, cid):
        """Newest post by someone else, by the notices' rule (bots, joins and other subtypes don't count); none → the newest post."""
        try:
            ms = [m for m in self.web.conversations_history(channel=cid, limit=100)["messages"] if m.get("subtype") in (None, "file_share", "thread_broadcast")]
            m = next((m for m in ms if m.get("user") != self.me or self_ok(cid, m)), ms[0] if ms else None)
            return now_iso_at(float(m["ts"])) if m else None
        except Exception as e: log.warning("slack seen %s: %s", cid, str(e)[:120]); return None
    def res(self, a):
        cid = a[6:]; name = self.chan(cid)
        if cid in self.gone: return {"title": cid, "url": f"https://{self.team}.slack.com/archives/{cid}", "unreadable": "Slack shows the hub's user no such channel or conversation"}
        if name == cid: return {"url": f"https://{self.team}.slack.com/archives/{cid}"}
        return {"title": name, "url": f"https://{self.team}.slack.com/archives/{cid}", "seen": self.seen(cid)}
    def user(self, uid):
        if uid not in self.names:
            try: u = self.web.users_info(user=uid)["user"]; self.names[uid] = u.get("real_name") or u["name"]
            except Exception: self.names[uid] = uid
        return self.names[uid]
    def handle(self, client: "SocketModeClient", req: "SocketModeRequest"):
        from slack_sdk.socket_mode.response import SocketModeResponse
        if req.type == "events_api":
            client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
            ev = req.payload.get("event", {})
            if ev.get("type") != "message": return
            cid, sub = ev.get("channel"), ev.get("subtype")
            if cid and sub != "message_changed":
                try: self.hw[cid] = max(self.hw.get(cid, 0.0), float(ev.get("ts") or 0))
                except Exception: pass
            def clip(t, n, ts):   # say when a notice is cut, and how to get the rest (a bare "…" would hide a paragraph)
                t = t.replace("\n", " ")
                return t if len(t) <= n else t[:n] + f" [… truncated, {len(t):,} chars — fetch message ts {ts}]"
            if sub == "message_changed":
                # An edit (also how Slack reports a file added to an existing message). Delivered whenever the text differs
                # at all or a file was added; only a byte-identical text (a link unfurl, an attachment change) stays silent
                # (a same-length rewrite can flip the meaning, so no length threshold; the earlier ≥ 40 chars /
                # ≥ 20 % rule is not enough: a post can grow by several paragraphs or a file after delivery.
                new, old = ev.get("message") or {}, ev.get("previous_message") or {}
                if bot_on_direct(cid, new): return
                if new.get("user") == self.me and not self_ok(cid, new): return     # the edited message itself decides
                if new.get("subtype") == "tombstone": return
                nt, ot = (new.get("text") or ""), (old.get("text") or "")
                nf = [f.get("name") or f.get("id") for f in new.get("files") or []]
                of = [f.get("name") or f.get("id") for f in old.get("files") or []]
                added = [f for f in nf if f not in of]
                ts = new.get("ts") or ev.get("ts")
                if not added and nt == ot:
                    # so a catch-up is silent about it too; not while one is owed, or an edit missed before this would be silenced
                    if not self.due and self.recovered: self.note(cid, ts, content(new))
                    return
                edit = (new.get("edited") or {}).get("ts") or ev.get("ts")
                key = f"{cid}:{ts}:{edit}:{content(new)}"     # the content too: a file added later keeps the earlier edit's ts
                if not self.claim(cid, key): return
                url = self.link(cid, ts)
                delta = f"ts {ts}; {len(ot):,}→{len(nt):,} chars; files {len(of)}→{len(nf)}" + (f", added {', '.join(added)}" if added else "")
                try:
                    self.report(cid, key, {"title": self.chan(cid), "who": self.user(new["user"]) if new.get("user") else (new.get("username") or "bot"),
                                           "text": f"({delta}) " + clip(nt, 300, ts), "url": url, "ts": ts,
                                           "full": nt + (f"\n[files added: {', '.join(added)}]" if added else ""), "meta": ids(new, ts), "bot": is_bot(new)}, "slack-edit")
                except Exception: self.owe(number(edit) or time.time()); raise
                self.note(cid, ts, content(new))
                return
            if sub not in (None, "file_share", "thread_broadcast"): return
            if bot_on_direct(cid, ev): return
            if ev.get("user") == self.me and not self_ok(cid, ev): return   # self-suppression, but for the opted-in channels
            ts = ev.get("ts")
            if not self.claim(cid, f"{cid}:{ts}"): return
            url = self.link(cid, ts)
            files = [f.get("name") or f.get("id") for f in ev.get("files") or []]
            txt = clip(ev.get("text") or "", 140, ts) + (f" [files: {', '.join(files)}]" if files else "")
            try:
                self.report(cid, f"{cid}:{ts}", {"title": self.chan(cid), "who": self.user(ev["user"]) if ev.get("user") else (ev.get("username") or "bot"),
                                                 "text": txt, "url": url, "ts": ts,
                                                 "full": (ev.get("text") or "") + (f"\n[files: {', '.join(files)}]" if files else ""), "meta": ids(ev), "bot": is_bot(ev)}, "slack")
            except Exception: self.owe(number(ts) or time.time()); raise
            self.note(cid, ts, content(ev))
    def call(self, method, **kw):
        """One Web API call, waiting out a rate-limit answer for as long as its Retry-After says."""
        for attempt in range(RETRIES + 1):
            try: return method(**kw)
            except Exception as e:
                r = getattr(e, "response", None)
                if attempt == RETRIES or not (getattr(r, "status_code", 0) == 429 or slack_error(e) == "ratelimited"): raise
                if self.hub.stopping.wait(int((getattr(r, "headers", None) or {}).get("Retry-After") or 30)): raise
    def pages(self, method, **kw) -> tuple[list, str | None]:
        """Up to PAGES pages → (their messages, the cursor to go on from, None when that was all)."""
        out = []
        for _ in range(PAGES):
            r = self.call(method, **kw)
            out += r["messages"]
            kw["cursor"] = (r.get("response_metadata") or {}).get("next_cursor")
            if not kw["cursor"]: return out, None
        return out, kw["cursor"]
    def read(self, cid, windows, deep: bool, jobs: list | None = None) -> tuple[list, list]:
        """(the channel's messages a catch-up over `windows` looks at, oldest first; the reads not finished, to pass back as
        `jobs`). deep: parents and edited messages up to LOOKBACK before them, and the replies of the threads that moved."""
        first = min(start for start, _ in windows)
        if not deep:
            ms = self.call(self.web.conversations_history, channel=cid, oldest=f"{first:.6f}", limit=100)["messages"]
            return sorted(ms, key=lambda m: float(m["ts"])), []
        jobs = list(jobs or [(None, {"oldest": f"{first - LOOKBACK:.6f}"})])     # (a thread's ts, None for the history; the call's arguments)
        found, left = {}, []
        for thread, kw in jobs:      # grows while it is walked: a parent adds its thread
            if thread is None:
                messages, cursor = self.pages(self.web.conversations_history, channel=cid, limit=PAGE, **kw)
                for m in messages:
                    found[m["ts"]] = m
                    if m.get("reply_count") and float(m.get("latest_reply") or 0) > first - THREAD_IDLE: jobs.append((m["ts"], {}))
                if cursor: log.warning("slack catch-up: channel %s holds more than %d pages; the older messages are not read yet", cid, PAGES)
            else:
                try: messages, cursor = self.pages(self.web.conversations_replies, channel=cid, ts=thread, limit=PAGE, **kw)
                except Exception as e:
                    if slack_error(e) not in NO_ACCESS: raise
                    log.warning("slack catch-up: a thread of channel %s is not read: %s", cid, slack_error(e)); continue
                for m in messages: found[m["ts"]] = m
                if cursor: log.warning("slack catch-up: a thread of channel %s holds more than %d pages; the newer replies are not read yet", cid, PAGES)
            if cursor: left.append((thread, {**kw, "cursor": cursor}))
        return sorted(found.values(), key=lambda m: float(m["ts"])), left
    def pick(self, cid, m, windows, told) -> dict | None:
        """What to report of `m` if it was posted, or else edited, inside a window and was not reported before."""
        ts, edit = float(m["ts"]), (m.get("edited") or {}).get("ts")
        def inside(t): return next((i for i, (start, end) in enumerate(windows) if start < t <= end), None)
        posted, edited = inside(ts), inside(float(edit)) if edit else None
        if posted is None and edited is None: return None
        if m.get("subtype") not in SHOWN or bot_on_direct(cid, m): return None
        if m.get("user") == self.me and not self_ok(cid, m): return None
        key, mark = f"{cid}:{m['ts']}", content(m)
        full = f"{key}:{edit}:{mark}" if edit else None
        if posted is not None and (cid, m["ts"].replace(".", "")) not in told and key not in self.sent:
            return {"m": m, "key": key, "also": full, "at": posted, "t": ts, "kind": "slack", "note": "", "n": 140}
        if edited is None or full in self.sent or self.said.get(key, [None])[0] == mark: return None     # unchanged: silent, as live
        return {"m": m, "key": full, "also": None, "at": edited, "t": float(edit), "kind": "slack-edit", "note": f"(ts {m['ts']}; edited) ", "n": 300}
    def send(self, cid, c: dict, lead: str = "") -> bool:
        """Report what pick() chose; → False when it was reported meanwhile. `lead`: a line the notice opens with."""
        m, key, note, n = c["m"], c["key"], c["note"], c["n"]
        if not self.claim(cid, key): return False
        if c["also"]: self.claim(cid, c["also"])      # reported with its edited text
        txt = (m.get("text") or "").replace("\n", " ")
        try:
            self.report(cid, key, {"title": self.chan(cid), "who": self.user(m["user"]) if m.get("user") else (m.get("username") or "bot"),
                                   "text": "(caught up) " + (f"({lead}) " if lead else "") + note + txt[:n] + ("…" if len(txt) > n else ""),
                                   "url": self.link(cid, m["ts"]), "ts": m["ts"], "full": (f"({lead})\n" if lead else "") + (m.get("text") or ""),
                                   "meta": {**ids(m), "caught_up": True}, "bot": is_bot(m)}, c["kind"])
        except Exception:
            with self.guard: self.sent.pop(c["also"], None)
            raise
        self.note(cid, m["ts"], content(m))
        return True
    def channels(self, step, rest: dict):
        """step(cid) on every watched channel. A channel Slack refuses is left out; any other failure is raised after the other
        channels were read. `rest` loses the channels no longer watched."""
        failed, watched = None, self.watched()
        for cid in [c for c in rest if c not in watched]: rest.pop(cid)
        for cid in watched:
            try: step(cid)
            except Exception as e:
                if slack_error(e) in NO_ACCESS or slack_error(e) == "invalid_cursor": rest.pop(cid, None)
                if slack_error(e) in NO_ACCESS: log.warning("slack catch-up: channel %s is not read: %s", cid, slack_error(e))
                else: failed = e
        if failed: raise failed
    def sweep(self, windows_of, counts: list, deep: bool, rest: dict, done: set | None = None):
        """Every watched channel over windows_of(channel), adding what each window gave to `counts`; `rest` holds the reads not
        finished, per channel, and `done` the channels read to the end, which are passed over."""
        done = set() if done is None else done
        def step(cid):
            if cid in done: return
            windows = windows_of(cid)
            messages, left = self.read(cid, windows, deep, rest.get(cid))
            for m in messages:
                c = self.pick(cid, m, windows, frozenset())
                if c and self.send(cid, c): counts[c["at"]] += 1
                ts = float(m["ts"])      # moved only past what was reported or is no news
                if any(start < ts <= end for start, end in windows): self.hw[cid] = max(self.hw.get(cid, 0.0), ts)
            if left: rest[cid] = left
            else: rest.pop(cid, None); done.add(cid)
        self.channels(step, rest)
    def catch_up(self, since: float | None = None, rest: dict | None = None, done: set | None = None):
        """What the socket did not deliver in the watched channels; returns how many it caught. With no `since` (every HEALTH s):
        new top-level messages after the newest seen. With one (after a reconnect, and a reboot's resume from its pause time):
        everything posted or edited after it, thread replies included. `rest` and `done` are the owed catch-up's; without them, a read too
        long for one pass is owed from `since`."""
        counts = [0]
        if since is None: self.sweep(lambda cid: [(self.hw.get(cid, self.t_start), float("inf"))], counts, False, {})
        else:
            own = rest is None
            rest = {} if own else rest
            self.sweep(lambda cid: [(since, float("inf"))], counts, True, rest, done)
            if own and rest:
                with self.guard: self.synced = since if self.synced is None else min(self.synced, since); self.due = True; self.owed += 1
        return counts[0]
    def watch_pass(self):
        try: ok = bool(self.client.is_connected())
        except Exception: ok = False
        with self.hub.lock: self.hub.status["slack"]["connected"] = ok
        err = None if ok else "socket not connected"
        if ok:
            with self.guard:     # in step while the session that said hello is up and nothing is owed
                if not self.due and self.session == getattr(self.client, "session_id", lambda: None)(): self.synced = time.time()
            if self.due: err = self.waiting("resume") or self.resume()
            why = self.waiting("recover")
            if why is None:
                try: self.recover(); self.tried("recover", None)
                except Exception as e:
                    why = f"recovery failed: {str(e)[:80]}"; log.warning("slack recovery: %s", str(e)[:160])
                    self.tried("recover", why)
            err = err or why
        if self.times.health_due(time.time(), HEALTH):
            try:
                n = self.catch_up()
                self.hub.push.setdefault("slack", {})["last_catchup"] = now_iso()
                if n: self.hub.push["slack"]["push_miss"] = now_iso(); log.warning("slack: catch-up found %d message(s) the socket did not deliver", n)
            except Exception as e: err = err or f"catch-up failed: {str(e)[:80]}"; log.warning("slack catch-up: %s", str(e)[:160])
        self.hub.health("slack", ok and err is None, err)
    def watch(self): guarded_loop(self.hub, "slack", self.watch_pass, every=lambda: WATCH, retry=WATCH, pause_first=True)    # a pass that raises is logged and the next one runs a minute later


def run(hub: Hub):
    SlackReceiver(hub).start()
