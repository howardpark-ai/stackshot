"""tools/restore_cut_titles.py — the one-off repair of the titles an older server stored cut.

An item's title is never cut: the write gate refuses a subject over [subject] max_length, or one ending in "..." or an ellipsis, and tells the writer to word it short. Until then the server cut a long
subject at the last word that fits and ended it with " …", so some stored titles are clipped. This gives each of those items (open or closed) a whole title from its own words
(`stackshot/model/title_short.py`, `restore`): the first line of the description when it opens with the very words the cut title kept (its `Goal:` label and bullet mark off), else the cut title as far as it
was written, a dangling "the", "of" or "and" taken off, within the limit and with no cut mark. An item whose words give no whole title is left (counted as "no_title"); the title audit
(`title-cut`) still asks its mover to reword it. The old title stays in the item's History; clocks, mover, status and every other field stay as they were.

    tools/restore_cut_titles.py --store <copy>          the dry run (the default): reads the copy's items, prints every title it would put right, writes nothing.
    tools/restore_cut_titles.py --store <copy> --apply  writes the new titles into the COPY (a rehearsal of the repair itself).
    tools/restore_cut_titles.py --live                  the dry run against the live store: read only, allowed while the server runs.
    tools/restore_cut_titles.py --live --apply          refused while the server is running (the user unit stackshot.service is not `inactive` or `failed`, or systemd cannot say): the item lock
                                                        does not reach a second process. Stop the service, run this, start it again.

Read the dry run first: a title taken from the description's first line reads best, one taken from the cut title is its own words as far as they went. It is safe to run twice (a repaired item is left by
the next run). <copy> is a directory made from the live store's repository: the repository with its .git, and its own stackshot.toml with every [paths] entry inside the copy and [github] sync = false
(the same shape tools/restore_close_descriptions.py takes). Exit 0; 1 when the arguments are wrong or --live --apply is refused."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def ensure_env() -> None:
    """Importing server.py needs fastmcp: run again in the tests' uv environment (as tests/run-suite does) when bare python3 has none."""
    try:
        import fastmcp  # noqa: F401, PLC0415
        return
    except ImportError:
        pass
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    env = dict(os.environ)
    env.setdefault("UV_PROJECT_ENVIRONMENT", str(Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "stackshot" / "test-venv"))
    if not Path(uv).exists():
        raise SystemExit("restore_cut_titles: fastmcp is missing and uv was not found")
    os.execve(uv, [uv, "run", "--locked", "--project", str(ROOT), "--only-group", "tests", "python", str(Path(__file__).resolve()), *sys.argv[1:]], env)


def service_running() -> bool | None:
    """Is the server's user unit stackshot.service stopped for good? False only when its ActiveState is `inactive` or `failed` (safe to write); True for `active`, `activating`,
    `deactivating` and the other in-between states, where a server may still hold the store; None when systemd cannot say (no systemctl, no answer, or a state that is none of these): the caller
    treats that as running."""
    try:
        r = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState", "--value", "stackshot.service"], timeout=15, check=False, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    state = r.stdout.strip()
    if state in ("inactive", "failed"):
        return False
    return True if state in ("active", "activating", "deactivating", "reloading", "maintenance", "refreshing") else None


def point_at_copy(store: str) -> Path:
    """Aim every reader of this process at the copy before anything imports config: <copy>/stackshot.toml must keep every path of [paths] inside <copy>, may not be the live config's
    store and may not mirror to GitHub. → the copy's directory."""
    d = Path(store).expanduser().resolve()
    cfg_path = d / "stackshot.toml"
    if not cfg_path.is_file():
        raise SystemExit(f"--store {d}: no stackshot.toml in it; a copy is a directory with the store's repository and its own stackshot.toml")
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    paths = cfg.get("paths") or {}
    for key in ("repo", "store", "markdown", "brain", "state", "secrets"):
        p = Path(str(paths.get(key) or "")).expanduser()
        if not str(paths.get(key) or "") or not p.resolve().is_relative_to(d):
            raise SystemExit(f"--store {d}: [paths] {key} = {paths.get(key)!r} is not inside the copy; refusing to run against anything but a copy")
    live = Path(os.environ.get("STACKSHOT_CONFIG") or "~/.config/stackshot/stackshot.toml").expanduser()
    if live.is_file():
        lp = tomllib.loads(live.read_text(encoding="utf-8")).get("paths") or {}
        if Path(str(lp.get("store") or "x")).expanduser().resolve() == Path(str(paths["store"])).expanduser().resolve():
            raise SystemExit(f"--store {d}: its store is the live store")
    if (cfg.get("github") or {}).get("sync"):
        raise SystemExit(f"--store {d}: [github] sync is on in the copy's config; set it to false")
    os.environ["STACKSHOT_CONFIG"] = str(cfg_path)
    os.environ["STACKSHOT_AUTH"] = "off"
    os.environ.pop("STACKSHOT_URL", None)
    return d


LEFT_WHY = {"no_title": "its own words give no whole title (the audit asks its mover)", "moved": "its title changed while this ran", "failed": "the write failed"}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="restore_cut_titles.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", help="a COPY of the live store's repository (a directory with its own stackshot.toml)")
    ap.add_argument("--live", action="store_true", help="work on the live store (the config this process is pointed at)")
    ap.add_argument("--apply", action="store_true", help="write the new titles (default: a dry run)")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    a = ap.parse_args(argv)
    if bool(a.store) == bool(a.live):
        print("restore_cut_titles: pass exactly one of --store <copy> and --live", file=sys.stderr)
        return 1
    if a.live and a.apply:
        running = service_running()
        if running is not False:
            print("restore_cut_titles: --live --apply is refused while the stackshot server may be running (" + ("systemctl could not say" if running is None else "stackshot.service is active, starting or stopping")
                  + "): the item lock does not reach a second process. Stop the service, run this again, start the service. --store <copy> rehearses it.", file=sys.stderr)
            return 1
    ensure_env()      # first: it may start this process again, and the copy's config must not be taken for the live one on the second start
    if a.store:
        point_at_copy(a.store)
    elif not a.apply:
        os.environ.setdefault("STACKSHOT_AUTH", "off")
    from stackshot.web import server  # noqa: PLC0415,F401  — the migrations are imported through the server, as at its start
    from stackshot.service import migrations as _migrations  # noqa: PLC0415
    rows, skipped = _migrations._cut_title_repair(apply=a.apply)
    if a.json:
        print(json.dumps({"rows": rows, "skipped": skipped}, indent=1, default=str, ensure_ascii=False))
        return 0
    verb = "reworded" if a.apply else "would reword"
    for r in rows:
        print(f"{r['shown']}: {verb} the title\n    now:   {r['before']}\n    after: {r['after']}")
    left = "".join(f"\n  {n} left: {LEFT_WHY.get(k, k)}" for k, n in sorted(skipped.items()))
    print(f"{len(rows)} title(s) {verb}" + left + ("" if a.apply else "\n(dry run: nothing was written; --apply writes)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
