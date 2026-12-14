"""Scenario test for tools/strip_page_agents.py: fixture pages and records in a temporary config (two boards), no live store, no network, no server process.

Covers: the tool takes the `agents:` block out of a page's front matter and every other byte stays (other front matter lines, the body, the timeline); a dry run writes nothing and says per page what it would do;
--apply writes and reads each page back; a second run changes nothing; a page whose project has no record entry, or whose entry lists fewer agents, is skipped and named unless --seed (which lists the missing
agents in the record through the record's own agent_add, writing no page, and is never used for a sub-page); a sub-page whose agents the project's record lists is stripped; a page with no agents block is left alone;
a page edited between the read and the put is refused, not overwritten; the other board's pages are never read or written when one board is named, and every board is done with none named; a board that does not exist is refused.
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

TOOL = "stackshot/tools/strip_page_agents.py"
fails = []; ran = []; _TMP = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


def setup():
    tmp = _scratch.mkdtemp(prefix="stripagents-"); T = pathlib.Path(tmp); _TMP.append(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    assert not re.search(r"(?m)^\[board_create\]", toml)
    # the second board: the same text with every path moved under <tmp>/boards/b
    boards = T / "boards"; (boards / "b").mkdir(parents=True)
    tomlb = toml.replace(f"{tmp}/", f"{tmp}/boards/b/")
    (boards / "b/stackshot.toml").write_text(tomlb, encoding="utf-8")
    (T / "stackshot.toml").write_text(toml + f'\n[board_create]\nboards_dir = "{boards}"\n', encoding="utf-8")
    for base in (T, boards / "b"):
        (base / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
        for d in ("store/a", "state/anchor-hub", "brain/projects", "secrets"): (base / d).mkdir(parents=True)
        (base / "store/next-id").write_text("10"); (base / "store/anchors.json").write_text("{}")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    return tmp, T


def main():
    tmp, T = setup()
    A, B = T, T / "boards/b"
    cfg_a, cfg_b = str(A / "stackshot.toml"), str(B / "stackshot.toml")
    def sha(b): return hashlib.sha256(b).hexdigest()
    def run(script, *args, cfg=cfg_a):
        r = subprocess.run([sys.executable, f"{STACK}/{script}"] + list(args), capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": cfg}, cwd=str(T))
        return r.returncode, r.stdout, r.stderr
    def page(base, rel, text):
        q = base / "brain" / (rel + ".md"); q.parent.mkdir(parents=True, exist_ok=True); q.write_text(text, encoding="utf-8")
    def text(base, rel): return (base / "brain" / (rel + ".md")).read_text(encoding="utf-8")
    def rec(base): return json.loads((base / "store/project-record.json").read_text()) if (base / "store/project-record.json").exists() else {}
    def recsha(base): return sha((base / "store/project-record.json").read_bytes()) if (base / "store/project-record.json").exists() else ""

    TL = "\n## Timeline\n\n- **2026-11-01** | note — kept as it is\n- **2026-11-02** | note — and this one\n"
    AGENTS = "agents:\n  home-sparrow-main: talks to the owner\n  home-sparrow-docs: keeps the docs\n  background:\n    home-sparrow-engineer: builds and merges\n"
    def pg(title, agents, extra="", body="# x\n\nCurrent state.\n"):
        return f"---\ntype: project\ntitle: {title}\ndisplay-name: home-{title.lower()}\n{agents}status: active\n{extra}---\n\n{body}{TL}"
    alpha = pg("Alpha", AGENTS, "tags:\n  - one\n  - two\n")
    page(A, "projects/alpha", alpha)
    inline = '---\ntype: project\ntitle: Inline\ndisplay-name: home-inline\nagents: {home-inline-main: "does it", home-inline-bot: "runs"}\nstatus: active\n---\n\n# x\n' + TL
    page(A, "projects/inline", inline)
    few = pg("Few", "agents:\n  home-few-main: one\n")                                                    # the record is made from this page, then the page gains two agents
    page(A, "projects/few", few)
    nore = pg("Nore", "agents:\n  home-nore-main: no record\n  background:\n    home-nore-bot: also not\n")      # no record entry
    page(A, "projects/nore", nore)
    keep = pg("Keep", "agents:\n  home-keep-main: has a mark\n", "keeper: home-keep-main\n")
    page(A, "projects/keep", keep)
    plain = "---\ntype: project\ntitle: Plain\ndisplay-name: home-plain\nstatus: active\n---\n\n# x\n" + TL
    page(A, "projects/plain", plain)
    sub = "---\ntype: project\ntitle: Sub\nagents:\n  home-sparrow-docs: the docs of the project\n---\n\n# sub\n" + TL
    page(A, "projects/alpha/sub", sub)
    sub2 = "---\ntype: project\ntitle: Sub two\nagents:\n  home-sparrow-extra: not in the record\n---\n\n# sub two\n" + TL
    page(A, "projects/alpha/sub2", sub2)
    beta = pg("Beta", "agents:\n  home-beta-main: the other board's\n")
    page(B, "projects/beta", beta)
    page(B, "projects/gamma", pg("Gamma", "agents:\n  home-gamma-main: not in its record\n"))

    sys.path.insert(0, STACK)
    import logging; logging.disable(logging.INFO)
    from stackshot.projects import pages as p; from stackshot.projects import project_registry as pr; from stackshot.projects import project_verbs as pv; from stackshot.router import page_debt
    from stackshot.tools import strip_page_agents as S
    p.cmd_registry(quiet=True)
    IO = page_debt.PlainIO()
    for k in ("projects/alpha", "projects/inline", "projects/few", "projects/keep", "projects/plain"):
        pv.adopt(k, by="home-sparrow-main", io=IO, now="2026-11-06T01:00:00Z")
    page(A, "projects/few", pg("Few", "agents:\n  home-few-main: one\n  home-few-docs: two\n  background:\n    home-few-bot: three\n"))
    p.cmd_registry(quiet=True)
    rc, o, e = run("stackshot/projects/pages.py", "registry", cfg=cfg_b); assert rc == 0, (o, e)
    rc, o, e = run("stackshot/tools/project.py", "adopt", "projects/beta", cfg=cfg_b); assert rc == 0, (o, e)
    check("setup: the record of board main lists alpha with its three agents and few with one, and has no entry for nore", sorted(pr.entries()[pr.by_page()["projects/alpha"]]["agents"]) == ["home-sparrow-docs", "home-sparrow-engineer", "home-sparrow-main"]
          and len(pr.entries()[pr.by_page()["projects/few"]]["agents"]) == 1 and "projects/nore" not in pr.by_page(), sorted(pr.by_page()))

    # ---- 1. the text edit: the block goes and nothing else
    new, why = S.strip_text(alpha)
    check("strip_text: the block is the only thing removed (every other byte of the page, timeline included, is as it was)", why == "" and new == alpha.replace(AGENTS, ""), (why, new))
    check("strip_text: an inline map is taken out as the one line it is", S.strip_text(inline)[0] == inline.replace('agents: {home-inline-main: "does it", home-inline-bot: "runs"}\n', ""))
    check("strip_text: a page with no agents block comes back as it is, said so", S.strip_text(plain) == (plain, "none"))
    check("strip_text: front matter that is not closed is refused, not guessed at", S.strip_text("---\ntitle: x\nagents:\n  a: b\n")[0] is None)

    # ---- 2. a dry run writes nothing
    before = {k: (A / "brain" / (k + ".md")).read_bytes() for k in ("projects/alpha", "projects/inline", "projects/few", "projects/nore", "projects/keep", "projects/plain", "projects/alpha/sub", "projects/alpha/sub2")}
    bb = {k: (B / "brain" / (k + ".md")).read_bytes() for k in ("projects/beta", "projects/gamma")}
    ra = recsha(A)
    rc, out, err = run(TOOL, "--board", "main")
    check("dry run: exit 0, the stripable pages named 'strip', the others 'skip' with the missing agents, the counts end it", rc == 0 and re.search(r"(?m)^strip +projects/alpha  agents: home-sparrow-main, home-sparrow-docs, home-sparrow-engineer", out)
          and re.search(r"(?m)^strip +projects/inline ", out) and re.search(r"(?m)^skip +projects/nore .*no record entry.*home-nore-main, home-nore-bot", out)
          and re.search(r"(?m)^skip +projects/few .*lists 1 of its 3 agents.*home-few-docs, home-few-bot", out) and "dry run: --apply writes" in out, (rc, out, err[-300:]))
    check("dry run: a page with a keeper: line is told so, and a page with no block is not named", "keeper: line" in next((l for l in out.splitlines() if "projects/keep" in l), "") and "projects/plain" not in out, out)
    check("dry run: not a page of either board and not the record changed", all((A / "brain" / (k + ".md")).read_bytes() == v for k, v in before.items()) and all((B / "brain" / (k + ".md")).read_bytes() == v for k, v in bb.items()) and recsha(A) == ra)
    check("dry run: the other board's pages are not named when one board is", "beta" not in out and "gamma" not in out and "== board main ==" in out)
    rc, out, err = run(TOOL, "--board", "main", "--seed")
    check("dry run with --seed: says what it would list in the record and writes nothing", rc == 0 and re.search(r"(?m)^strip +projects/nore .*would list in the record first: home-nore-main, home-nore-bot", out) and recsha(A) == ra
          and all((A / "brain" / (k + ".md")).read_bytes() == v for k, v in before.items()), (out, err[-200:]))
    check("--seed never stands for a sub-page: its agent the project lacks is still a skip", re.search(r"(?m)^skip +projects/alpha/sub2 .*home-sparrow-extra.*never added to the project above", out), out)

    # ---- 3. apply: strip, read back, the rest unchanged
    rc, out, err = run(TOOL, "--board", "main", "--apply")
    check("apply: exit 0; alpha, inline, keep and the sub-page whose agent the record lists are stripped; nore, few and the other sub-page are skipped", rc == 0 and all(re.search(rf"(?m)^stripped +{k} ", out) for k in ("projects/alpha", "projects/inline", "projects/keep", "projects/alpha/sub"))
          and all(re.search(rf"(?m)^skip +{k} ", out) for k in ("projects/nore", "projects/few", "projects/alpha/sub2")), (rc, out, err[-300:]))
    check("apply: each stripped page is its old text without the block, byte for byte", text(A, "projects/alpha") == alpha.replace(AGENTS, "") and text(A, "projects/inline") == S.strip_text(inline)[0] and text(A, "projects/keep") == keep.replace("agents:\n  home-keep-main: has a mark\n", "")
          and text(A, "projects/alpha/sub") == sub.replace("agents:\n  home-sparrow-docs: the docs of the project\n", ""))
    check("apply: pages that were skipped are untouched, and so is a page with no block", all((A / "brain" / (k + ".md")).read_bytes() == before[k] for k in ("projects/nore", "projects/few", "projects/plain", "projects/alpha/sub2")))
    check("apply: the record is not written without --seed", recsha(A) == ra)
    check("apply: the other board's pages are untouched", all((B / "brain" / (k + ".md")).read_bytes() == v for k, v in bb.items()))
    from stackshot.projects import pages as _p
    check("apply: read back through the page store the stripped page has no agents key and keeps every other key", "agents" not in _p.frontmatter_text(IO.get("projects/alpha")[0]) and _p.frontmatter_text(IO.get("projects/alpha")[0]).get("tags") == ["one", "two"])
    check("apply: the roster the record gives is unchanged by the strip (the record ruled it already)", sorted(pr.entries()[pr.by_page()["projects/alpha"]]["agents"]) == ["home-sparrow-docs", "home-sparrow-engineer", "home-sparrow-main"])

    # ---- 4. idempotent
    pa = {k: (A / "brain" / (k + ".md")).read_bytes() for k in before}; ra2 = recsha(A)
    rc, out, err = run(TOOL, "--board", "main", "--apply")
    check("a second run strips nothing and writes nothing (the skipped pages are still named, the done ones only counted)", rc == 0 and "0 stripped" in out and "stripped  projects" not in out and all((A / "brain" / (k + ".md")).read_bytes() == v for k, v in pa.items()) and recsha(A) == ra2, (rc, out))

    # ---- 5. --seed
    rc, out, err = run(TOOL, "--board", "main", "--apply", "--seed")
    E = pr.entries()
    check("apply with --seed: few and nore are stripped after the record lists their agents; the sub-page's missing agent is still refused", rc == 0 and re.search(r"(?m)^stripped +projects/few .*listed in the record first: home-few-docs, home-few-bot", out)
          and re.search(r"(?m)^stripped +projects/nore .*listed in the record first: home-nore-main, home-nore-bot", out) and re.search(r"(?m)^skip +projects/alpha/sub2 ", out), (rc, out, err[-300:]))
    fid = pr.by_page().get("projects/few", ""); nid = pr.by_page().get("projects/nore", "")
    fa = (E.get(fid) or {}).get("agents", {}); na = (E.get(nid) or {}).get("agents", {})
    check("seed: the record's few entry lists the three agents with the page's front or background side and mandate; nore got an entry made from its page", sorted(fa) == ["home-few-bot", "home-few-docs", "home-few-main"] and fa["home-few-docs"]["front"] is True
          and fa["home-few-bot"]["front"] is False and fa["home-few-docs"]["mandate_line"] == "two" and sorted(na) == ["home-nore-bot", "home-nore-main"], (fa, na))
    check("seed: the pages carry no agents block after, and nothing else changed on them", text(A, "projects/few").replace("agents:\n", "") != "" and "agents" not in _p.frontmatter_text(text(A, "projects/few")) and "agents" not in _p.frontmatter_text(text(A, "projects/nore"))
          and text(A, "projects/nore") == nore.replace("agents:\n  home-nore-main: no record\n  background:\n    home-nore-bot: also not\n", ""))
    check("seed: the sub-page's agent was not added to the project above", "home-sparrow-extra" not in E[pr.by_page()["projects/alpha"]]["agents"] and text(A, "projects/alpha/sub2") == sub2)

    # ---- 6. a page edited between the read and the put is not overwritten
    class Racy(page_debt.PlainIO):
        def put(self, slug, content, rev):
            page(A, slug, text(A, slug) + "\n- **2026-12-01** | someone — a line written in between\n")
            return super().put(slug, content, rev)
    page(A, "projects/race", pg("Race", "agents:\n  home-race-main: x\n"))
    p.cmd_registry(quiet=True); pv.adopt("projects/race", by="home-sparrow-main", io=IO, now="2026-11-06T01:00:00Z")
    content, rev = IO.get("projects/race")
    res = S.work_page(Racy(), "projects/race", content, rev, S._prj.registry_raw(), True, False)
    check("a page changed since it was read is refused by the revision check: failed, and the other writer's line is kept", res["state"] == "failed" and "someone — a line written in between" in text(A, "projects/race") and "agents:" in text(A, "projects/race"), res)

    # ---- 7. every board, one board, no such board
    rc, out, err = run(TOOL)
    check("no --board: both boards are listed in turn, board b's page the record lists is 'strip', the one its record lacks is 'skip'", rc == 0 and "== board main ==" in out and "== board b ==" in out and re.search(r"(?m)^strip +projects/beta ", out)
          and re.search(r"(?m)^skip +projects/gamma .*no record entry", out) and "all boards:" in out, (rc, out, err[-300:]))
    ba = recsha(B)
    rc, out, err = run(TOOL, "--board", "b", "--apply", "--seed")
    check("--board b --apply --seed: board b's pages are done and board main's are not read", rc == 0 and "== board main ==" not in out and re.search(r"(?m)^stripped +projects/beta ", out) and re.search(r"(?m)^stripped +projects/gamma ", out), (rc, out, err[-300:]))
    check("--board b: board b's record gained the agent, board main's record and pages did not move", "home-gamma-main" in json.dumps(rec(B)) and recsha(A) != "" and "agents:" not in text(B, "projects/beta") and "agents:" not in text(B, "projects/gamma"))
    rc, out, err = run(TOOL, "--board", "nosuch")
    check("a board that does not exist is refused (exit 2) and the boards are named", rc == 2 and "no board 'nosuch'" in err and "main" in err and "b" in err, (rc, err))
    rc, out, err = run(TOOL, "--board", "main", "--json")
    d = json.loads(out) if out.strip().startswith("{") else {}
    check("--json: one object with the board's result and the totals; what is left to strip is only the page the revision check refused, and nothing is stripped on a dry run", rc == 0 and d.get("totals", {}).get("stripped") == 0 and d["boards"][0]["board"] == "main"
          and [r["key"] for r in d["boards"][0]["pages"] if r["state"] == "strip"] == ["projects/race"] and d["totals"]["strip"] == 1, out[:300])
    rc, out, err = run(TOOL, "--board", "main", "projects/alpha/sub2")
    check("a page named on the command line is the only one looked at", rc == 0 and "projects/alpha/sub2" in out and "projects/alpha " not in out and "projects/few" not in out, out)


try:
    main()
finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well, and os._exit below skips that
    shutil.rmtree(_TMP[0], ignore_errors=True) if _TMP else None
print(("ok" if not fails else "FAILED") + f": strip_page_agents scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.stdout.flush()
os._exit(1 if fails else 0)
