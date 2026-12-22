"""Release stage check (a browser; run by .github/workflows/browser.yml, not in the suite loop). What a Queued for release row says is tests/release_stage_scenario.py; this is what only a browser shows. The board's
renderers write the home page and the Open items page's release tab into a temporary folder (no live store, no systemd call: systemctl is stubbed, the release logs are fixtures) and the browser opens the files.
At 390 px (touch) and 1280 px, light and dark, it checks that:

  - each queued row says its release's stage and the time in that stage, and keeps saying it as the page's own script moves the time on;
  - that label and the row's title lie whole inside the card, the page does not scroll sideways, and there is no script error;
  - at 390 px the title has the row's whole width and the label sits on its own line under it; at 1280 px the label stays beside the title.

    tests/run-suite release_stage_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    RELEASE_STAGE_SHOTS=<folder> also saves a screenshot of each page there."""
import datetime, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _look_assets

tmp = _scratch.mkdtemp(prefix="relstagechk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("RELEASE_STAGE_SHOTS", "")
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/releases", "secrets", "touch", "brain/projects", "pages"): (T / d).mkdir(parents=True)

now = time.time()
# pull request -> (what its log says: (seconds ago, words) oldest first; the row's label now; the label a minute later)
RELEASES = {
    11: ([(3000, "merged by the merge queue as def5678, 20 min after the enqueue"), (730, "main's tests pass at def5678 (run 1)")], "merged, deploy wait 12m", "merged, deploy wait 13m"),
    12: ([(730, "merged by the merge queue as def5678, 20 min after the enqueue")], "merged, main tests 12m", "merged, main tests 13m"),
    13: ([(730, "enqueued: the merge queue accepted the head abc1234")], "not merged, merge queue 12m", "not merged, merge queue 13m"),
    14: ([(730, "PR #14: fix the thing (head abc1234)")], "not merged, PR tests 12m", "not merged, PR tests 13m"),
}
stamp = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - ago))
for pr, (said, _now, _later) in RELEASES.items():
    (T / f"state/releases/pr-{pr}.log").write_text("".join(f"{stamp(a)} {w}\n" for a, w in said), encoding="utf-8")
    (T / f"store/a/{pr}.json").write_text(json.dumps({"id": str(pr), "subject": "[work] a queued item with a title long enough to wrap on a phone screen when it is shown", "description": "- A thing", "status": "open",
                                                      "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {"owner": "alpha-build", "next": f"alpha-build: release PR #{pr}", "needs": []}}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web.ui import releasing as rel
from stackshot.web.ui import render as r2


def systemctl(argv):
    if "show" in argv:
        return "\n".join(f"Id=stackshot-release-{n}.service\nActiveEnterTimestamp=@{int(now - 5400)}\n" for n in RELEASES)
    return "".join(f"stackshot-release-{n}.service loaded active running x\n" for n in RELEASES)


rel._run = systemctl
rel._OWN[:] = ["acme/widget"]
board = r2.Board(str(T / "store"))
FILES = {}
for name, h in (("home", board.html()), ("open-release", board.open_html("release"))):
    FILES[name] = T / "pages" / f"{name}.html"
    FILES[name].write_text(_look_assets.inline_favicon(h), encoding="utf-8")

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


# each release row: its item, the label, whether the label and the title lie inside the card, the title's share of the title line, and where the label sits
ROWS = r"""() => [...document.querySelectorAll('li.irow[data-st="queued-release"], li.irow[data-st="release"]')].filter(li => li.checkVisibility()).map(li => {
  const c = li.getBoundingClientRect(), a = li.querySelector('.ir-age'), t = li.querySelector('.ir-title'), ar = a.getBoundingClientRect(), tr = t.getBoundingClientRect();
  const within = r => r.left >= c.left - 0.5 && r.right <= c.right + 0.5 && r.left >= 0 && r.right <= innerWidth + 0.5;
  return {id: li.querySelector('.ir-id').textContent, label: a.textContent, inside: within(ar) && within(tr), title: tr.width, line: li.querySelector('.ir-top').getBoundingClientRect().width, under: ar.top >= tr.bottom - 0.5, beside: tr.right <= ar.left + 0.5 && ar.top < tr.bottom, sw: document.documentElement.scrollWidth, vw: innerWidth};
})"""
WANT_NOW = {f"a{pr}": v[1] for pr, v in RELEASES.items()}
WANT_LATER = {f"a{pr}": v[2] for pr, v in RELEASES.items()}

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    try: br = p.chromium.launch()
    except Exception as e:
        print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
    for width, touch in ((390, True), (1280, False)):
        for scheme in ("light", "dark"):
            for name, path in FILES.items():
                tag = f"{name} {width} {scheme}"
                ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, has_touch=touch, is_mobile=touch); pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                pg.clock.install(time=datetime.datetime.fromtimestamp(now, datetime.timezone.utc)); pg.goto(path.as_uri()); pg.clock.run_for(1000)
                rows = pg.evaluate(ROWS)
                check(f"{tag}: each queued row says its stage and the time in it", {r["id"]: r["label"] for r in rows} == WANT_NOW, rows)
                check(f"{tag}: label and title lie inside the card, no sideways scroll",
                      len(rows) == len(RELEASES) and all(r["inside"] and r["sw"] <= r["vw"] for r in rows), rows)
                if touch: check(f"{tag}: the title has the row's whole width, the label on its own line under it", bool(rows) and all(r["under"] and r["title"] >= r["line"] - 1 for r in rows), rows)
                else: check(f"{tag}: the label stays beside the title, the title with room", bool(rows) and all(r["beside"] and r["title"] >= 110 for r in rows), rows)
                if SHOTS: os.makedirs(SHOTS, exist_ok=True); pg.screenshot(path=os.path.join(SHOTS, f"{name}-{width}-{scheme}.png"), full_page=True)
                pg.clock.run_for(60000)
                rows = pg.evaluate(ROWS)
                check(f"{tag}: a minute later the page's script still says the stage, with its time moved on", {r["id"]: r["label"] for r in rows} == WANT_LATER, rows)
                check(f"{tag}: no script error", not errs, errs)
                ctx.close()
    br.close()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
