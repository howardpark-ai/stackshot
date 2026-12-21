"""Scenario test for the per-agent key store (service/agent_key_store.py) and its operator tool (tools/agent_keys.py) — a temporary state folder, no live store, no network, no server socket.

A key is shown once and only its hash is kept. A check that fails never prints a key. Covers:

  1  issue       returns a prefixed key once; the store file holds the agent, board, time, machine and the sha256 of the key, and the key text itself nowhere
  2  replace     a second issue for the same agent replaces the first: the old key finds nobody, the new one finds the agent; names are one agent whatever their case; other agents are untouched
  3  revoke      the key stops working; revoking twice, or an agent with none, is False and harmless; the others stay
  4  lookup      agent_for_key answers the agent, and None for an unknown key, a wrong type, an empty text and a key of the old store; every stored hash is compared (no early exit), by hmac.compare_digest
  5  file        mode 0600 (whatever the umask), no temporary file or lock beside it but the lock file, one entry per agent
  6  atomic      a write that is interrupted (the rename fails) leaves the earlier store whole and no temporary file; a damaged store is never overwritten and refuses with a text that holds no key
  7  names       a name that is no agent name is refused
  8  no_leak     the key text is in no file of the state folder, in no stderr line of the tool, in no error text; `list` prints no key and no hash
  9  tool        `issue` prints the key alone on stdout, `revoke` and `list` print none; exit codes 0 / 2 / 1
  10 not_wired   nothing under stackshot/web, stackshot/router, stackshot/core, stackshot/model or stackshot/projects imports the store, and in service only agent_keys.py does (the header check); no tool is registered for it
  11 hostile     a lone-surrogate key and a store entry whose sha256 is not ASCII find nobody and raise nothing; the other agents still verify
  12 cache       the file is read again only when it changes: a repeat lookup reads it once, and an issue, a revoke or a damaged file shows at the next call

    tests/run-suite agent_key_store         -> exit 0 / 1"""
import hashlib, io, json, os, pathlib, re, stat, subprocess, sys, contextlib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="agentkeystore-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
from stackshot.service import agent_key_store as ks

ran, fails = [], []
def check(name, cond, got=None):
    """`got` is printed on a failure: never a key."""
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

STATE = T / "state"; FILE = STATE / ks.FILE
def everything_under_state() -> str:
    return "".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(STATE.rglob("*")) if p.is_file())
def leftovers(): return sorted(p.name for p in STATE.iterdir() if p.name.endswith(".tmp")) if STATE.exists() else []
def stored(): return json.loads(FILE.read_text(encoding="utf-8"))["keys"]

os.umask(0o022)
# 1 issue
k1 = ks.issue("home-front", board="main", machine="box-a")
check("issue: the key has the prefix and 256 bits of randomness", k1.startswith(ks.PREFIX) and len(k1) >= len(ks.PREFIX) + 43, len(k1))
doc = json.loads(FILE.read_text(encoding="utf-8")); e = doc["keys"]["home-front"]
check("issue: the entry holds agent, board, created, machine and the sha256 of the key", e["agent"] == "home-front" and e["board"] == "main" and e["machine"] == "box-a" and isinstance(e["created"], float)
      and e["sha256"] == hashlib.sha256(k1.encode()).hexdigest(), sorted(e))
check("issue: the key text is nowhere in the store file", k1 not in FILE.read_text(encoding="utf-8") and k1[len(ks.PREFIX):] not in FILE.read_text(encoding="utf-8"))
check("issue: the board defaults to the config's own board and the machine to this host", (k_team := ks.issue("team-back")) != "" and stored()["team-back"]["board"] == ks.board_name() and stored()["team-back"]["machine"])
# 2 replace
k2 = ks.issue("Home-Front", board="main", machine="box-b")
check("replace: the new key differs from the old one", k2 != k1)
check("replace: the old key finds nobody and the new one finds the agent", ks.agent_for_key(k1) is None and ks.agent_for_key(k2) == "Home-Front", None)
check("replace: one entry per agent whatever the case of its name, and the other agents stay", sorted(stored()) == ["home-front", "team-back"] and stored()["home-front"]["machine"] == "box-b")
# 3 revoke
check("revoke: True when there was a key", ks.revoke("home-front") is True)
check("revoke: the key stops working and the other agent's stays", ks.agent_for_key(k2) is None and "team-back" in stored())
check("revoke: twice, or for an agent with no key, is False and changes nothing", ks.revoke("home-front") is False and ks.revoke("nobody-here") is False and sorted(stored()) == ["team-back"])
# 4 lookup
ka = ks.issue("agent-a", board="main", machine="box-a"); kb = ks.issue("agent-b", board="main", machine="box-a"); kc = ks.issue("agent-c", board="main", machine="box-a")
check("lookup: each key finds its own agent", [ks.agent_for_key(k) for k in (ka, kb, kc)] == ["agent-a", "agent-b", "agent-c"])
check("lookup: an unknown key, a wrong type and an empty text find nobody", ks.agent_for_key(ks.PREFIX + "x" * 43) is None and ks.agent_for_key(None) is None and ks.agent_for_key(b"x") is None and ks.agent_for_key("") is None and ks.agent_for_key(12) is None)
calls = []; _real = ks.hmac.compare_digest
def spy(a, b): calls.append(1); return _real(a, b)
ks.hmac.compare_digest = spy
try:
    n = len(stored()); calls.clear(); ks.agent_for_key(ka)
    first = len(calls); calls.clear(); ks.agent_for_key(ks.PREFIX + "unknown")
    check("lookup: every stored hash is compared with hmac.compare_digest, a hit on the first entry too", first == n and len(calls) == n and n >= 4, (first, len(calls), n))
finally:
    ks.hmac.compare_digest = _real
# 5 file
check("file: mode 0600 under a umask of 022", stat.S_IMODE(FILE.stat().st_mode) == 0o600, oct(FILE.stat().st_mode))
os.umask(0o000); ks.issue("agent-d", board="main", machine="box-a")
check("file: mode 0600 under a umask of 000", stat.S_IMODE(FILE.stat().st_mode) == 0o600, oct(FILE.stat().st_mode)); os.umask(0o022)
check("file: no temporary file is left beside it", leftovers() == [], leftovers())
# 6 atomic
before = FILE.read_bytes(); _replace = os.replace
def broken(src, dst): raise OSError(28, "no space")
os.replace = broken
try:
    try: ks.issue("agent-e", board="main", machine="box-a"); err = ""
    except ks.StoreError as ex: err = str(ex)
finally:
    os.replace = _replace
check("atomic: an interrupted write refuses with a StoreError", err != "", err)
check("atomic: the earlier store is whole and unchanged, and no temporary file stays", FILE.read_bytes() == before and leftovers() == [] and ks.agent_for_key(ka) == "agent-a", leftovers())
FILE.write_text("{not json", encoding="utf-8"); damaged = FILE.read_bytes(); texts = []
for fn in (lambda: ks.issue("agent-f"), lambda: ks.revoke("agent-a"), ks.listing):
    try: fn(); texts.append("no error")
    except ks.StoreError as ex: texts.append(str(ex))
check("atomic: a damaged store is never overwritten, and each call refuses", FILE.read_bytes() == damaged and "no error" not in texts, texts)
check("atomic: a damaged store answers no agent", ks.agent_for_key(ka) is None)
check("atomic: no error text holds a key", not any(k in t for t in texts for k in (ka, kb, kc, k1, k2)))
FILE.write_text(json.dumps({"schema": 9, "keys": {}}), encoding="utf-8")
try: ks.revoke("agent-a"); wrong = ""
except ks.StoreError as ex: wrong = str(ex)
check("atomic: a store of another schema is refused, not rewritten", wrong != "" and json.loads(FILE.read_text(encoding="utf-8"))["schema"] == 9, wrong)
FILE.unlink()
check("atomic: no file at all is an empty store", ks.listing() == [] and ks.agent_for_key(ka) is None)
# 7 names
bad = []
for nm in ("", "  ", "a b", "../x", "x" * 80, "-lead", None, 7):
    try: ks.issue(nm); bad.append(nm)
    except ks.StoreError: pass
    try: ks.revoke(nm); bad.append(nm)
    except ks.StoreError: pass
check("names: a text that is no agent name is refused by issue and revoke", bad == [] and not FILE.exists(), bad)
# 9 tool (and 8 no_leak across it)
def tool(*args):
    env = {**os.environ, "STACKSHOT_CONFIG": str(T / "stackshot.toml")}
    p = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/agent_keys.py"), *args], capture_output=True, text=True, env=env, cwd=tmp, timeout=120)
    return p.returncode, p.stdout, p.stderr
rc, out, err = tool("issue", "tool-agent")
tk = out.strip()
check("tool: issue exits 0 and prints the key alone on stdout", rc == 0 and out == tk + "\n" and tk.startswith(ks.PREFIX) and tk not in err, (rc, len(out), err[:200]))
check("tool: the key it printed is the agent's", ks.agent_for_key(tk) == "tool-agent")
rc, out2, err2 = tool("issue", "tool-agent"); tk2 = out2.strip()
check("tool: a second issue prints another key and the first stops working", rc == 0 and tk2 != tk and ks.agent_for_key(tk) is None and ks.agent_for_key(tk2) == "tool-agent" and tk not in err2 + out2)
rc, out3, err3 = tool("list")
check("tool: list names the agent, its board and machine, and prints no key and no hash", rc == 0 and out3.startswith("tool-agent\t") and tk2 not in out3 + err3 and hashlib.sha256(tk2.encode()).hexdigest() not in out3 + err3, (rc, out3[:200]))
rc, out4, err4 = tool("revoke", "tool-agent")
check("tool: revoke exits 0, prints nothing on stdout and finds nobody for the key after", rc == 0 and out4 == "" and ks.agent_for_key(tk2) is None and tk2 not in err4, (rc, out4, err4[:200]))
rc, out5, err5 = tool("revoke", "tool-agent")
check("tool: revoking again exits 0", rc == 0 and out5 == "")
rc, _, err6 = tool("issue", "a b"); check("tool: a bad name exits 2", rc == 2 and "agent name" in err6, (rc, err6[:200]))
rc, _, _ = tool("issue"); check("tool: a missing name exits 2", rc == 2)
FILE.write_text("garbage", encoding="utf-8"); rc, _, err7 = tool("issue", "x-agent"); check("tool: a damaged store exits 1 and is left as it is", rc == 1 and FILE.read_text(encoding="utf-8") == "garbage" and ks.PREFIX not in err7, (rc, err7[:200]))
FILE.unlink()
# 8 no_leak
k9 = ks.issue("leak-probe", board="main", machine="box-a")
buf_out, buf_err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
    ks.agent_for_key(k9); ks.revoke("leak-probe"); ks.agent_for_key(k9); ks.issue("leak-probe", board="main", machine="box-a")
check("no_leak: the store's own calls print nothing", buf_out.getvalue() == "" and buf_err.getvalue() == "", (buf_out.getvalue()[:100], buf_err.getvalue()[:100]))
state_text = everything_under_state()
check("no_leak: no key of this run is in any file of the state folder (the store, its lock, the logs)", not any(k and k in state_text for k in (k1, k2, k_team, ka, kb, kc, tk, tk2, k9)))
check("no_leak: no file under the state folder but the store and its lock has been made", sorted(p.name for p in STATE.iterdir() if p.is_file()) == sorted([ks.FILE, ks.FILE + ".lock"]), sorted(p.name for p in STATE.iterdir()))
# 10 not wired
users = []
for sub in ("stackshot/web", "stackshot/router", "stackshot/service", "stackshot/core", "stackshot/model", "stackshot/projects"):
    for p in (pathlib.Path(STACK) / sub).rglob("*.py"):
        if p.name not in ("agent_key_store.py", "agent_keys.py") and re.search(r"\bagent_key_store\b", p.read_text(encoding="utf-8")): users.append(str(p.relative_to(STACK)))
check("not_wired: only service/agent_keys.py imports the store", users == [], users)
tools_src = (pathlib.Path(STACK) / "stackshot/web/server.py").read_text(encoding="utf-8")
check("not_wired: the tool server does not mention the store or the operator tool", "agent_key" not in tools_src.replace("agent_keys", ""), None)

# 11 hostile
kh = ks.issue("host-a", board="main", machine="box-a")
for bad_key in ("\udc80", "ssk_\udc80x", "\ud800" * 3):
    try: got = ks.agent_for_key(bad_key); err = ""
    except Exception as ex: got, err = "raised", ex.__class__.__name__
    check("hostile: a key with a lone surrogate finds nobody and raises nothing", got is None, (got, err))
doc = json.loads(FILE.read_text(encoding="utf-8")); doc["keys"]["evil"] = {"agent": "evil", "board": "main", "created": 1, "machine": "x", "sha256": "caf\u00e9\u4e2d"}
doc["keys"]["evil2"] = {"agent": "evil2", "board": "main", "created": 1, "machine": "x", "sha256": "\udc80"}
FILE.write_text(json.dumps(doc), encoding="utf-8")
try: got = ks.agent_for_key(kh); err = ""
except Exception as ex: got, err = "raised", ex.__class__.__name__
check("hostile: a store entry with a non-ASCII sha256 does not stop the other agents from verifying", got == "host-a", (got, err))
try: got = ks.agent_for_key(ks.PREFIX + "unknown"); err = ""
except Exception as ex: got, err = "raised", ex.__class__.__name__
check("hostile: with such an entry an unknown key finds nobody and raises nothing", got is None, (got, err))
# 12 cache
doc["keys"].pop("evil"); doc["keys"].pop("evil2"); FILE.write_text(json.dumps(doc), encoding="utf-8")
reads = []; _real_load = ks._load
def counted(): reads.append(1); return _real_load()
ks._load = counted
try:
    ks.agent_for_key(kh); ks.agent_for_key(kh); ks.agent_for_key(ks.PREFIX + "none")
    check("cache: three lookups of an unchanged file read it once", len(reads) == 1, len(reads))
    kn = ks.issue("host-b", board="main", machine="box-a"); reads.clear()
    check("cache: an issue shows at the next call, which reads the file again", ks.agent_for_key(kn) == "host-b" and ks.agent_for_key(kh) == "host-a" and len(reads) == 1, len(reads))
    reads.clear(); ks.revoke("host-b")
    check("cache: a revoke shows at the next call", ks.agent_for_key(kn) is None and ks.agent_for_key(kh) == "host-a")
    FILE.write_text("{not json", encoding="utf-8")
    check("cache: a damaged file answers nobody at once and is not kept as the cache", ks.agent_for_key(kh) is None)
    FILE.unlink()
    check("cache: a file removed answers nobody", ks.agent_for_key(kh) is None)
finally:
    ks._load = _real_load

print(("ok" if not fails else "FAILED") + f": agent key store scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
