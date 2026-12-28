"""The list of commands the server sends to the agents' box (docs/agents-box.md, "Every command line the server sends there") against the code: each call site of `agentbox.argv` and
`agentbox.run` has its row, so a key limited to that list is not left behind by a new call.

Then the reader that limits such a key (tools/agents_reader.py): a stub `ssh` on PATH hands it the command the way sshd hands a forced command one (SSH_ORIGINAL_COMMAND), with HOME a folder of the
test's own as the agents' box. The server's own functions ask it for every read (the copies of files, the transcript lookup and lines, the fleet tool's two commands, the released-live git reads, the
runners status) and get what the box holds; what is no read ends with 127 and runs nothing. No real ssh, no network.

    tests/run-suite agents_box_commands        → exit 0 / 1"""
import ast, collections, json, os, pathlib, re, runpy, shlex, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = pathlib.Path(SCR).parent
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {got}" if got is not None else ""), flush=True)

ALIASES = {"_ab", "agentbox", "_agentbox"}
sites = collections.Counter()
for path in sorted((STACK / "stackshot").rglob("*.py")):
    rel = path.relative_to(STACK).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "stackshot.core":
            strange = [a.asname or a.name for a in node.names if a.name == "agentbox" and (a.asname or a.name) not in ALIASES]
            check(f"{rel}: agentbox is imported under a name this suite looks for", not strange, strange)
        if isinstance(node, ast.ImportFrom) and node.module == "stackshot.core.agentbox":
            check(f"{rel}: argv and run are not imported bare", not [a.name for a in node.names if a.name in ("argv", "run")])
        if not isinstance(node, ast.Call): continue
        f = node.func
        if rel == "stackshot/core/agentbox.py":
            if isinstance(f, ast.Name) and f.id == "run": sites[rel] += 1
        elif isinstance(f, ast.Attribute) and f.attr in ("argv", "run") and isinstance(f.value, ast.Name) and f.value.id in ALIASES:
            sites[rel] += 1

doc = (STACK / "docs/agents-box.md").read_text(encoding="utf-8")
section = doc.split("## Every command line the server sends there", 1)[-1].split("\n## ", 1)[0]
listed = collections.Counter(re.findall(r"(?m)^\| `(stackshot/[^`]+\.py)` \|", section))
check("the table has a row for each call site, and none for a call that is gone", listed == sites, {"in the code": dict(sites), "in the table": dict(listed)})
reader = re.search(r'run\(\["python3", "-c", "([^"]+)"\]', (STACK / "stackshot/core/agentbox.py").read_text(encoding="utf-8"))
check("the reader's command line is in the table as the code sends it", reader and f"python3 -c '{reader[1]}'" in section)

# ---- the reader, asked by the server's own functions through a stub ssh
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="agentsreader-"); T = pathlib.Path(tmp)
BOX = T / "agents-home"; CONF = T / "agents-reader.json"; CALLS = T / "calls.log"; RAN = T / "ran"; PWNED = T / "pwned"; READER = STACK / "tools/agents_reader.py"; SYSLOG = T / "syslog.log"
toml = _instance.set_person(_instance.apply(_instance.base_toml()))
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
for k in ("STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "STACKSHOT_SALA"): os.environ.pop(k, None)

def put(rel, text):
    p = BOX / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8"); return p

# The reader writes each request to the system log under its own tag. Run here, those lines would read as real reads and refusals of this machine, so every run of it goes through
# STUBBED, which hands it a `syslog` that writes to SYSLOG. A wrapper and not PYTHONPATH: the reader is run with -I, as sshd runs it, which ignores the environment's paths.
STUBBED = T / "reader_stubbed.py"
STUBBED.write_text(f'''import runpy, sys, types
def record(*args):
    with open({str(SYSLOG)!r}, "a", encoding="utf-8") as f:
        f.write(str(args[-1]) + "\\n")
sys.modules["syslog"] = types.SimpleNamespace(LOG_WARNING=4, openlog=lambda *args: None, syslog=record)
runpy.run_path({str(READER)!r}, run_name="__main__")
''', encoding="utf-8")
STUB = T / "stubbin"; STUB.mkdir()
(STUB / "ssh").write_text(f'''#!/bin/sh
while [ "$1" != "--" ]; do shift; done; shift; shift      # the options, then the host
SSH_ORIGINAL_COMMAND="$*"; export SSH_ORIGINAL_COMMAND
printf '%s\\n' "$*" >> "{CALLS}"
HOME="{BOX}"; export HOME
exec "{sys.executable}" -I "{STUBBED}" "{CONF}"
''', encoding="utf-8")
(STUB / "ssh").chmod(0o755)
os.environ["PATH"] = f"{STUB}{os.pathsep}{os.environ.get('PATH', '')}"
put(".local/bin/sala", f'#!/bin/sh\necho "$@" >> "{RAN}"\necho "[]"\n').chmod(0o755)
put(".claude/sessions/1.json", json.dumps({"pid": os.getpid(), "sessionId": "cse_e1"}))
put(".claude/sessions/2.json", json.dumps({"pid": 2 ** 30, "sessionId": "cse_e2"}))
put(".local/state/fleet-store/a/sessions.json", '{"one": 1}')
put(".local/state/lanes/lanes.tsv", "cse_e1\tmain\n"); put(".local/state/lanes/lane-default", "main\n")
put(".local/state/lanes/other", "not listed\n")
UUID = "0f0e0d0c-0000-4000-8000-000000000001"
transcript = put(f".claude/projects/-srv-demo/{UUID}.jsonl", '{"uuid": "e1", "text": "Alpha"}\n{"uuid": "e2", "text": "beta"}\n')
put(".config/build-pool/mode", "on\r\n"); put(".config/build-pool/hold", "one\ntwo\n")
there = BOX / "work/app"; there.mkdir(parents=True)
def git(*args):
    return subprocess.run(["git", "-C", str(there), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                          capture_output=True, text=True, check=True).stdout.strip()
git("init", "-q", "-b", "main"); git("commit", "-q", "--allow-empty", "-m", "base")
git("checkout", "-q", "-b", "side"); git("commit", "-q", "--allow-empty", "-m", "side work")
git("checkout", "-q", "main"); git("merge", "-q", "--no-ff", "-m", "Merge pull request #7 from demo/side", "side")
sha = git("rev-parse", "HEAD")
settings = {"session_links": "~/.local/state/fleet-store", "lanes_file": "~/.local/state/lanes/lanes.tsv", "checkouts": ["~/work/app"]}
CONF.write_text(json.dumps(settings), encoding="utf-8")

sys.path.insert(0, str(STACK))
from stackshot.core import config as cfg, agentbox as ab
from stackshot.service import released_live as rl, writes
from stackshot.web import runners

cfg.CFG.setdefault("agents_box", {}).update(ssh="agents-box", control_persist=0, cache_seconds=0)

def copy(root, patterns, **kw):
    d = ab.mirror_dir(root, patterns, **kw)
    return {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8") for p in d.rglob("*") if p.is_file()} if d.is_dir() else {}

got = copy("~/.claude/sessions", ("*.json",), pid_key="pid")
check("reader: the registry copy holds the live panes only", sorted(got) == ["1.json"], got)
check("reader: the session links", copy("~/.local/state/fleet-store", ("*/sessions.json", "*/session-registry.json")) == {"a/sessions.json": '{"one": 1}'})
got = copy("~/.local/state/lanes", ("lanes.tsv", "lane-default"))
check("reader: the lane record and its default", sorted(got) == ["lane-default", "lanes.tsv"], got)
found = ab.glob(f"~/.claude/projects/*/{UUID}.jsonl")
check("reader: a transcript is found", [p for p, _ in found] == [str(transcript)], found)
lines = ab.grep_lines(ab.RemoteFile(str(transcript)), any_of=("alpha",), ci=True)
check("reader: the lines that match come back", lines == ['{"uuid": "e1", "text": "Alpha"}'], lines)
for cmd in (["sala", "sessions", "--json"], ["sala", "chat", "delivered", "--session", "cse_e1", "--json", "m1", "m2"]):
    r = ab.run(cmd)
    check(f"reader: the fleet tool's {cmd[1]} {cmd[2]} runs", r.returncode == 0 and r.stdout == "[]\n", (r.returncode, r.stderr))
check("reader: the fleet tool got its words", RAN.read_text() == "sessions --json\nchat delivered --session cse_e1 --json m1 m2\n", RAN.read_text())

co = cfg.RemoteCheckout("agents-box", "~/work/app")
r = rl.git(*rl._rev_args("HEAD"), cwd=co)
check("reader: released-live reads HEAD", r.returncode == 0 and r.stdout.strip() == sha, (r.returncode, r.stderr))
CALLS.write_text("")
for asked in (sha, ""):
    with rl.reading():
        rl.foreign_ahead(co, asked, 20)
        had = rl.foreign_git(co, *rl._log_args(sha, 20)).stdout
        check(f"reader: the one-session read answers the merges (commit {'given' if asked else 'left out'})", "#7" in had, had)
check("reader: each was one session", len(CALLS.read_text().splitlines()) == 2, CALLS.read_text())
with rl.reading():
    rl.foreign_ahead(co, "0" * 40, 20)
    check("reader: an unknown commit is answered as not held", rl.foreign_git(co, *rl._rev_args("0" * 40), answers=(0, 1)).returncode == 1)

out = runners._ssh("agents-box", 20, "sh")
check("reader: the runners status", out == "mode file: on\nhold file: one two \n", out)
shell = subprocess.run(["sh", "-c", runners._sh_status()], capture_output=True, text=True, env={**os.environ, "HOME": str(BOX)}).stdout.replace("\r", "")
check("reader: the runners status reads as the shell's does", out == shell, (out, shell))
try:
    runners._ssh("agents-box", 20, "ps"); out = "answered"
except runners.RunnersError as e:
    out = str(e)
check("reader: the powershell form is refused, so the page asks the shell form", out == "ssh exit 127", out)

code = subprocess.run(["ssh", "-o", "BatchMode=yes", "--", "agents-box", "stackshot-reader-ping"], capture_output=True, text=True, timeout=60)
check("reader: the ping answers one exact line", (code.returncode, code.stdout, code.stderr) == (0, "stackshot-agents-reader 1\n", ""), code)

# ---- what is no read
def asks(command, stdin="", conf=CONF):
    r = subprocess.run([sys.executable, "-I", str(STUBBED), str(conf)], input=stdin, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HOME": str(BOX), "SSH_ORIGINAL_COMMAND": command})
    return r.returncode, r.stdout, r.stderr

def refused(name, command, stdin="", conf=CONF):
    code, out, err = asks(command, stdin, conf)
    check(f"reader refuses {name}", code == 127 and not out and err.startswith("agents reader: refused:") and not RAN.exists() and not PWNED.exists(), (code, out, err))

def wrapped(*words):
    return ab._remote_command(list(words), "", 20)

def request(**spec):
    return wrapped("python3", "-c", "import sys, json; spec = json.loads(sys.stdin.readline()); exec(sys.stdin.read())"), json.dumps(spec) + f"\nopen({str(PWNED)!r}, 'w').write('ran')\n"

RAN.unlink()
refused("a session with no command (the standby push's form)", "")
refused("a shell", "bash -i")
refused("a ping with more after it", f"stackshot-reader-ping; touch {PWNED}")
refused("another word than the ping", "true")
refused("a second command after a read", wrapped("sala", "sessions", "--json") + f"; touch {PWNED}")
refused("shell text in the script", shlex.join(["sh", "-c", f"exec sala sessions --json; touch {PWNED}"]))
refused("shell text in the PATH line", shlex.join(["sh", "-c", f'PATH="$(touch {PWNED}):$PATH"; export PATH; exec sala sessions --json']))
refused("a write of the fleet tool", wrapped("sala", "op", "spawn", "--auto"))
refused("an option in place of an id", wrapped("sala", "chat", "delivered", "--session", "cse_e1", "--json", "--all"))
refused("another program", wrapped("cat", "/etc/hostname"))
refused("a model call", shlex.join(["sh", "-c", 'd=$(mktemp -d "${TMPDIR:-/tmp}/router-XXXXXX") || exit 1; trap \'rm -rf "$d"\' EXIT; cd "$d" || exit 1; bash -c true']))
refused("a slack post", wrapped("slackpost", "--channel", "reports"), "text")
refused("a folder that is not listed", *request(mode="mirror", root="~/.ssh", patterns=["*"], pid_key="", cap=1000))
refused("another file of a listed folder", *request(mode="mirror", root="~/.local/state/lanes", patterns=["other"], pid_key="", cap=1000))
refused("a pattern that climbs", *request(mode="mirror", root="~/.local/state/fleet-store", patterns=["../*"], pid_key="", cap=1000))
refused("a glob outside the transcripts", *request(mode="glob", pattern="~/.ssh/*"))
refused("a wider glob of the transcripts", *request(mode="glob", pattern="~/.claude/projects/*/*.jsonl"))
secret = put("secret.jsonl", "secret\n"); (BOX / ".claude/projects/-srv-demo/link.jsonl").symlink_to(secret)
for name, path in (("a file outside the transcripts", str(secret)), ("a path that climbs out", f"{BOX}/.claude/projects/../../secret.jsonl"), ("a link that leads out", f"{BOX}/.claude/projects/-srv-demo/link.jsonl")):
    refused(name, *request(mode="lines", path=path, all=[], any=[], ci=False, cap=1000))
# only <projects folder>/<folder>/<session id>.jsonl, links followed, is found or read
def sid(n):
    return f"0f0e0d0c-0000-4000-8000-{n:012d}"

project = BOX / ".claude/projects/-srv-demo"
subagent = put(f".claude/projects/-srv-demo/{UUID}/subagents/agent-a1.jsonl", "secret\n")
deeper = put(f".claude/projects/-srv-demo/more/{sid(2)}.jsonl", "secret\n")
other = put(".claude/projects/-srv-demo/history.jsonl", "secret\n")
for n, target in ((3, subagent), (4, deeper), (5, other)):
    (project / f"{sid(n)}.jsonl").symlink_to(target)
for name, path in (("a subagent's transcript", subagent), ("a file in a deeper folder", deeper), ("another .jsonl name", other), ("a link to a subagent's transcript", project / f"{sid(3)}.jsonl"),
                   ("a link to a deeper file", project / f"{sid(4)}.jsonl"), ("a link to another .jsonl name", project / f"{sid(5)}.jsonl"), ("a session id outside a project folder", put(f".claude/projects/{UUID}.jsonl", "secret\n"))):
    refused(name, *request(mode="lines", path=str(path), all=[], any=[], ci=False, cap=1000))
for name, stem in (("a link to a subagent's transcript", sid(3)), ("a link to a deeper file", sid(4)), ("a link to another .jsonl name", sid(5)), ("another .jsonl name", "history")):
    code, out, err = asks(*request(mode="glob", pattern=f"~/.claude/projects/*/{stem}.jsonl"))
    check(f"reader finds nothing for {name}", code == 0 and json.loads(out or "null") == [], (code, out, err))
refused("a checkout that is not listed", shlex.join(["timeout", "10", "git", "-C", "elsewhere", "rev-parse", "--verify", "--quiet", "HEAD^{commit}"]))
refused("another git command", shlex.join(["timeout", "10", "git", "-C", "work/app", "log", "--output=x", "HEAD"]))
refused("shell text in the released-live script", shlex.join(["timeout", "10", "sh", "-c", f"h=$(git -C work/app rev-parse --verify --quiet 'HEAD^{{commit}}'); touch {PWNED}"]))
(T / "bad.json").write_text('{"checkout": []}', encoding="utf-8")
refused("everything when the settings file is wrong", wrapped("sala", "sessions", "--json"), conf=T / "bad.json")

# ---- limits: nesting, links that lead out, the size and time of the released-live script
deep = "[" * 200000
refused("a request nested too deep", wrapped("python3", "-c", "import sys, json; spec = json.loads(sys.stdin.readline()); exec(sys.stdin.read())"), deep + "\n")
(T / "deep.json").write_text(deep, encoding="utf-8")
refused("everything when the settings file is nested too deep", wrapped("sala", "sessions", "--json"), conf=T / "deep.json")

put("outside/sessions.json", "secret\n"); put("outside/key", "secret\n")
store = BOX / ".local/state/fleet-store"
(store / "linked-folder").symlink_to(BOX / "outside")
(store / "c").mkdir(); (store / "c/sessions.json").symlink_to(BOX / "outside/key")
(store / "d").mkdir(); (store / "d/sessions.json").symlink_to(store / "a/sessions.json")
prompts = BOX / ".local/state/stackshot/prompts"; put(".local/state/stackshot/prompts/own", "x\n")
(prompts / "leak").symlink_to(BOX / "outside/key")
def read(root, *patterns):
    out = asks(*request(mode="mirror", root=root, patterns=list(patterns), pid_key="", cap=1000))[1]
    return {k: v[0] for k, v in json.loads(out or "{}").get("files", {}).items()}

got = read("~/.local/state/fleet-store", "*/sessions.json", "*/session-registry.json")
check("reader: a link or a linked folder that leads out of a listed folder is not read", sorted(got) == ["a/sessions.json", "d/sessions.json"], got)
got = read("~/.local/state/stackshot/prompts", "*")
check("reader: a link out of the prompts folder is not read", sorted(got) == ["own"], got)

def batch(n):
    end = "end-" + "0" * 24
    rev = "git -C work/app rev-parse --verify --quiet 'HEAD^{commit}'"
    script = [f"h=$({rev})", "printf " + shlex.quote(f"%s\\n{end} %d\\n") + ' "$h" "$?"']
    for _ in range(n - 1):
        script += [rev, "printf " + shlex.quote(f"\\n{end} %d\\n") + ' "$?"']
    return shlex.join(["timeout", "10", "sh", "-c", "; ".join(script)])

code, out, err = asks(batch(4))
check("reader: a script of four git reads, the most the server sends, is answered", code == 0 and out.count("end-") == 4, (code, out, err))
refused("a released-live script of five git reads", batch(5))
put(".local/bin/git", "#!/bin/sh\nexec sleep 4\n").chmod(0o755)
code, out, err = asks(batch(4))
check("reader: the released-live script has one time limit for all its reads", code == 124 and err.startswith("agents reader: refused:"), (code, out, err))
(BOX / ".local/bin/git").unlink()

check("reader: the program sent with a request never ran", not PWNED.exists())
logged = SYSLOG.read_text(encoding="utf-8") if SYSLOG.exists() else ""
check("reader: its log lines went to the stub, not this machine's system log (sent as sshd does, and run directly)",
      "answered 'stackshot-reader-ping' status 0" in logged and "refused 'bash -i'" in logged, logged[-400:])
check("reader: its copy of the runners status command is the page's", runpy.run_path(str(READER))["status_command"]("~/.config/build-pool") == runners._sh_status())

print(f"agents_box_commands: {'FAILED: ' + str(fails) if fails else 'passed'}")
sys.exit(1 if fails else 0)
