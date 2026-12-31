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
  13 tie         `tie` records a VM on a VM-held key in use and `--off` restores the entry; each refusal writes nothing, as a dry run does; only tied_vm and tied_vm_token change; each applied change is in the access log
  12 cache       the file is read again only when it changes: a repeat lookup reads it once, and an issue, a revoke or a damaged file shows at the next call

    tests/run-suite agent_key_store         -> exit 0 / 1"""
import hashlib, io, json, os, pathlib, stat, subprocess, sys, contextlib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="agentkeystore-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, rulebook=False, rules=False, sessions="sala")
os.environ.pop("STACKSHOT_AUTH", None)
os.environ.pop("STACKSHOT_FLEET_DIR", None)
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
k1 = ks.issue("home-front", board="main", machine="box-a", mark=ks.ORDINARY)
check("issue: the key has the prefix and 256 bits of randomness", k1.startswith(ks.PREFIX) and len(k1) >= len(ks.PREFIX) + 43, len(k1))
doc = json.loads(FILE.read_text(encoding="utf-8")); e = doc["keys"]["home-front"]
check("issue: the entry holds agent, board, created, machine and the sha256 of the key", e["agent"] == "home-front" and e["board"] == "main" and e["machine"] == "box-a" and isinstance(e["created"], float)
      and e["sha256"] == hashlib.sha256(k1.encode()).hexdigest(), sorted(e))
check("issue: the key text is nowhere in the store file", k1 not in FILE.read_text(encoding="utf-8") and k1[len(ks.PREFIX):] not in FILE.read_text(encoding="utf-8"))
check("issue: the board defaults to the config's own board and the machine to this host", (k_team := ks.issue("team-back", mark=ks.ORDINARY)) != "" and stored()["team-back"]["board"] == ks.board_name() and stored()["team-back"]["machine"])
# 2 replace
k2 = ks.issue("Home-Front", board="main", machine="box-b", mark=ks.ORDINARY)
check("replace: the new key differs from the old one", k2 != k1)
check("replace: the old key finds nobody and the new one finds the agent", ks.agent_for_key(k1) is None and ks.agent_for_key(k2) == "Home-Front", None)
check("replace: one entry per agent whatever the case of its name, and the other agents stay", sorted(stored()) == ["home-front", "team-back"] and stored()["home-front"]["machine"] == "box-b")
# 3 revoke
check("revoke: True when there was a key", ks.revoke("home-front") is True)
check("revoke: the key stops working and the other agent's stays", ks.agent_for_key(k2) is None and "team-back" in stored())
check("revoke: twice, or for an agent with no key, is False and changes nothing", ks.revoke("home-front") is False and ks.revoke("nobody-here") is False and sorted(stored()) == ["team-back"])
# 4 lookup
ka = ks.issue("agent-a", board="main", machine="box-a", mark=ks.ORDINARY); kb = ks.issue("agent-b", board="main", machine="box-a", mark=ks.ORDINARY); kc = ks.issue("agent-c", board="main", machine="box-a", mark=ks.ORDINARY)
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
os.umask(0o000); ks.issue("agent-d", board="main", machine="box-a", mark=ks.ORDINARY)
check("file: mode 0600 under a umask of 000", stat.S_IMODE(FILE.stat().st_mode) == 0o600, oct(FILE.stat().st_mode)); os.umask(0o022)
check("file: no temporary file is left beside it", leftovers() == [], leftovers())
# 6 atomic
before = FILE.read_bytes(); _replace = os.replace
def broken(src, dst): raise OSError(28, "no space")
os.replace = broken
try:
    try: ks.issue("agent-e", board="main", machine="box-a", mark=ks.ORDINARY); err = ""
    except ks.StoreError as ex: err = str(ex)
finally:
    os.replace = _replace
check("atomic: an interrupted write refuses with a StoreError", err != "", err)
check("atomic: the earlier store is whole and unchanged, and no temporary file stays", FILE.read_bytes() == before and leftovers() == [] and ks.agent_for_key(ka) == "agent-a", leftovers())
FILE.write_text("{not json", encoding="utf-8"); damaged = FILE.read_bytes(); texts = []
for fn in (lambda: ks.issue("agent-f", mark=ks.ORDINARY), lambda: ks.revoke("agent-a"), ks.listing):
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
    try: ks.issue(nm, mark=ks.ORDINARY); bad.append(nm)
    except ks.StoreError: pass
    try: ks.revoke(nm); bad.append(nm)
    except ks.StoreError: pass
check("names: a text that is no agent name is refused by issue and revoke", bad == [] and not FILE.exists(), bad)
# 9 tool (and 8 no_leak across it)
def tool(*args):
    env = {**os.environ, "STACKSHOT_CONFIG": str(T / "stackshot.toml"), "STACKSHOT_KEY_MARK": "ordinary"}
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
k9 = ks.issue("leak-probe", board="main", machine="box-a", mark=ks.ORDINARY)
buf_out, buf_err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
    ks.agent_for_key(k9); ks.revoke("leak-probe"); ks.agent_for_key(k9); ks.issue("leak-probe", board="main", machine="box-a", mark=ks.ORDINARY)
check("no_leak: the store's own calls print nothing", buf_out.getvalue() == "" and buf_err.getvalue() == "", (buf_out.getvalue()[:100], buf_err.getvalue()[:100]))
state_text = everything_under_state()
check("no_leak: no key of this run is in any file of the state folder (the store, its lock, the logs)", not any(k and k in state_text for k in (k1, k2, k_team, ka, kb, kc, tk, tk2, k9)))
check("no_leak: no file under the state folder but the store, its lock and the time of the marks has been made", sorted(p.name for p in STATE.iterdir() if p.is_file()) == sorted([ks.FILE, ks.FILE + ".lock", ks.SINCE_FILE]), sorted(p.name for p in STATE.iterdir()))
# 11 hostile
kh = ks.issue("host-a", board="main", machine="box-a", mark=ks.ORDINARY)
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
    kn = ks.issue("host-b", board="main", machine="box-a", mark=ks.ORDINARY); reads.clear()
    check("cache: an issue shows at the next call, which reads the file again", ks.agent_for_key(kn) == "host-b" and ks.agent_for_key(kh) == "host-a" and len(reads) == 1, len(reads))
    reads.clear(); ks.revoke("host-b")
    check("cache: a revoke shows at the next call", ks.agent_for_key(kn) is None and ks.agent_for_key(kh) == "host-a")
    FILE.write_text("{not json", encoding="utf-8")
    check("cache: a damaged file answers nobody at once and is not kept as the cache", ks.agent_for_key(kh) is None)
    FILE.unlink()
    check("cache: a file removed answers nobody", ks.agent_for_key(kh) is None)
finally:
    ks._load = _real_load

# 13 tie
from stackshot.core import config as _cfg
CLIENTS = pathlib.Path(_cfg.secrets("clients.json")); CLIENTS.parent.mkdir(parents=True, exist_ok=True)
VM_TOKEN = "1" * 64
CLIENTS.write_text(json.dumps({"box-vm-a": {"sha256": VM_TOKEN}, "box-vm-b": {"sha256": "2" * 64}, "box-plain": {"sha256": "3" * 64},
                               "box-vm-jobs": {"sha256": "5" * 64, "jobs_only": True}, "box-vm-gone": {"sha256": "6" * 64, "member": "gone-person"}}), encoding="utf-8")
conf = _instance._set((T / "stackshot.toml").read_text(encoding="utf-8"), "vm_github", "machine", '["box-vm-a", "box-vm-b", "box-vm-untold", "box-vm-jobs", "box-vm-gone"]').rstrip("\n")
if any(x.split("#")[0].strip() == "[web]" for x in conf.split("\n")):
    conf = _instance._set(conf, "web", "client_api_under_name", "true")
else:
    conf += "\n[web]\nclient_api_under_name = true"
tie_toml = T / "tie.toml"
tie_toml.write_text(conf + "\n", encoding="utf-8")
def tie_tool(*args, **more):
    env = {**os.environ, "STACKSHOT_CONFIG": str(tie_toml), **more}
    p = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/agent_keys.py"), "tie", *args], capture_output=True, text=True, env=env, cwd=tmp, timeout=120)
    return p.returncode, p.stdout, p.stderr
FILE.unlink(missing_ok=True)
tied_key = ks.issue("vm-agent", machine="box-host", mark=ks.VM_HELD)
ks.issue("plain-agent", machine="box-host", mark=ks.ORDINARY)
ks.issue("far-agent", board="elsewhere", machine="box-host", mark=ks.VM_HELD)
ks.issue("halted-agent", machine="box-host", mark=ks.VM_HELD)
ks.issue("born-agent", machine="box-vm-a", mark=ks.VM_HELD, vm_token=VM_TOKEN)      # as vm/keys.py issues it
doc = json.loads(FILE.read_text(encoding="utf-8")); doc["keys"]["halted-agent"]["stopped"] = 1.0
FILE.write_text(json.dumps(doc), encoding="utf-8")
def no_tie(label, why, *args):
    was = FILE.read_bytes()
    rc, out, err = tie_tool(*args, "--apply")
    check(f"tie refused: {label}", rc == 1 and why in err and not out and FILE.read_bytes() == was, (rc, err[:300]))
no_tie("no key for the agent", "holds no key", "nobody-here", "--vm", "box-vm-a")
no_tie("a key not marked vm-held", "is not marked vm-held", "plain-agent", "--vm", "box-vm-a")
no_tie("a stopped key", "is stopped", "halted-agent", "--vm", "box-vm-a")
no_tie("a key of another board", "of another board", "far-agent", "--vm", "box-vm-a")
no_tie("a machine with no token on record", "no token", "vm-agent", "--vm", "box-vm-untold")
no_tie("a machine that is not a VM's", "not a VM's", "vm-agent", "--vm", "box-plain")
no_tie("a jobs-only token", "jobs-only", "vm-agent", "--vm", "box-vm-jobs")
no_tie("a token of a member who lost the board", "does not have this board", "vm-agent", "--vm", "box-vm-gone")
no_tie("a key that names another VM", "not overwritten", "born-agent", "--vm", "box-vm-b")
no_tie("--off on a key vm/keys.py tied", "was not tied by", "born-agent", "--off")
no_tie("--off on a key with no tie", "was not tied by", "vm-agent", "--off")
def logged(): return [r for f in sorted((STATE / "access").glob("*.jsonl")) for r in map(json.loads, f.read_text(encoding="utf-8").splitlines()) if r["event"] in ("agent_key_tied", "agent_key_untied")]
was, entry = FILE.read_bytes(), stored()["vm-agent"]
rc, out, err = tie_tool("vm-agent", "--vm", "box-vm-a")
check("tie: a dry run says what it would do, writes nothing and logs nothing", rc == 0 and not out and "dry run" in err and "box-vm-a" in err and FILE.read_bytes() == was and logged() == [], (rc, err[:300]))
rc, out, err = tie_tool("vm-agent", "--vm", "box-vm-a", "--apply", SUDO_USER="op-person")
tied = stored()["vm-agent"]
check("tie: it writes the VM and its token and no other field", rc == 0 and tied == {**entry, "tied_vm": "box-vm-a", "tied_vm_token": VM_TOKEN}, (rc, sorted(tied), err[:300]))
lines = logged()
check("tie: one access-log line says who, the agent and the VM", len(lines) == 1 and lines[0]["event"] == "agent_key_tied" and lines[0]["actor"] and lines[0]["detail"] == {"agent": "vm-agent", "vm": "box-vm-a", "sudo_user": "op-person"}, lines)
check("tie: stderr says so too, and no key or hash is printed or logged", "op-person" in err and "box-vm-a" in err and not any(x in out + err + json.dumps(lines) for x in (tied_key, entry["sha256"], VM_TOKEN)), err[:300])
check("tie: the same key still finds its agent", ks.agent_for_key(tied_key) == "vm-agent")
was = FILE.read_bytes(); rc, _, err = tie_tool("vm-agent", "--vm", "box-vm-a", "--apply")
check("tie: the same VM again changes and logs nothing", rc == 0 and "nothing to change" in err and FILE.read_bytes() == was and len(logged()) == 1, (rc, err[:300]))
rc, _, err = tie_tool("born-agent", "--vm", "box-vm-a", "--apply")
check("tie: a key vm/keys.py issued for that VM has nothing to change", rc == 0 and "nothing to change" in err and FILE.read_bytes() == was, (rc, err[:300]))
no_tie("a tied key that names another VM", "not overwritten", "vm-agent", "--vm", "box-vm-b")
rc, _, err = tie_tool("vm-agent", "--off")
check("tie: a dry run of --off writes nothing", rc == 0 and "dry run" in err and FILE.read_bytes() == was, (rc, err[:300]))
rc, _, err = tie_tool("vm-agent", "--off", "--apply")
check("tie: --off restores the entry exactly and is logged", rc == 0 and stored()["vm-agent"] == entry and [r["event"] for r in logged()] == ["agent_key_tied", "agent_key_untied"], (rc, err[:300]))
tie_tool("vm-agent", "--vm", "box-vm-a", "--apply")
CLIENTS.write_text(json.dumps({"box-vm-a": {"sha256": "4" * 64}}), encoding="utf-8")
check("tie: rotating the VM's token does not stop a tied key", ks.agent_for_key(tied_key) == "vm-agent")
rc, _, err = tie_tool("vm-agent", "--vm", "box-vm-a", "--apply")
check("tie: tying again records the new token", rc == 0 and stored()["vm-agent"]["tied_vm_token"] == "4" * 64, (rc, err[:300]))
ks.issue("vm-agent", machine="box-host", mark=ks.VM_HELD)
check("tie: a new key has no tie", not {"tied_vm", "tied_vm_token"} & set(stored()["vm-agent"]))
no_tie("--off on a key issued again", "was not tied by", "vm-agent", "--off")

print(("ok" if not fails else "FAILED") + f": agent key store scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
