#!/usr/bin/env python3
"""tools/release_config.py: read a repository's release.toml and print it as `section.key=value` lines, defaults filled in, one line per key in the schema's order.

    python3 -I tools/release_config.py [DIR]       DIR holds release.toml (default: the checkout this file is in)

The shell never parses TOML: it reads these lines. A string prints as it is, a boolean as true or false, an integer as digits, a list as its items joined by one space,
a path with `~` expanded. A key outside the schema, a value of the wrong type, a missing or unreadable file and a string with a newline are an error: nothing on stdout,
one line on stderr, exit 2. Standard library only. For another repository (`release.sh --repo`) release.sh takes every setting from this output; for its own it reads it for these decisions only: [session] enabled, [snapshot_mend] enabled, whether [warm] cmd and [deploy] ssh are empty, [deploy] last_good_copy and [deploy] running_notice (it also writes what it does to RELEASE_TRACE). [report] quiet_unchanged, [wait] no_checks_grace_s, [merge] retry_failed_checks, [deploy] after_cmd and [snapshot_mend] list are read for another repository only.
"""
from __future__ import annotations

import os
import re
import sys
import tomllib

STR, INT, BOOL, LIST, PATH, ENV = "str", "int", "bool", "list", "path", "env"
ENGINE_ENV = ("DEPLOY_TO", "DEPLOY_ROLLBACK", "DEPLOY_LOCK_FILE")   # what release.sh itself tells the deploy command
# (section, key, type, default); a default of None is made from [repo] name (see _default). Order is the output's order.
SCHEMA = (
    ("repo", "name", STR, None),
    ("repo", "unit_prefix", STR, None),
    ("repo", "state_dir", PATH, None),
    ("repo", "tests_check", LIST, ["suites"]),
    ("repo", "main_step", STR, "run every suite, measured"),   # the step of main's tests.yml run that holds the tests; "" = the run's conclusion
    ("report", "to", STR, ""),
    ("report", "client", STR, ""),
    ("report", "quiet_unchanged", BOOL, False),   # no report of a release whose deploy says `changed: nothing`
    ("wait", "checks_s", INT, 3000),
    ("wait", "poll_s", INT, 60),
    ("wait", "queue_s", INT, 10800),
    ("wait", "orphan_queued_s", INT, 1800),
    ("wait", "runner_wait_s", INT, 1200),
    ("wait", "lock_s", INT, 900),
    ("wait", "no_checks_grace_s", INT, 0),   # a merge commit with no workflow run at all is deployed after this long; 0 = wait for main's tests as ever
    ("merge", "mode", STR, "auto"),
    ("merge", "start_max", INT, 4),
    ("merge", "host_mq", BOOL, False),
    ("merge", "retry_failed_checks", BOOL, False),   # one second enqueue after the merge queue drops the PR for failed checks
    ("review", "codex", BOOL, True),
    ("deploy", "cmd", STR, "./deploy.sh"),
    ("deploy", "rollback_cmd", STR, ""),   # "" = deploy.cmd with DEPLOY_ROLLBACK=1
    ("deploy", "env", ENV, []),   # "NAME=value" words added to the deploy's and the rollback's environment
    ("deploy", "hold_until_resume", BOOL, False),   # a deploy pause holds every later release until `deploy --resume`; false = it clears on the next good deploy
    ("deploy", "check_cmd", STR, ""),
    ("deploy", "after_cmd", STR, ""),   # started, never waited for, after a release's deploy ended well; told RELEASE_PR, RELEASE_COMMIT, RELEASE_CHANGED
    ("deploy", "per_batch", BOOL, True),
    ("deploy", "ssh", STR, "host:stackshot-host"),   # release.sh reads whether it is empty ("" = no server box); a file without the key keeps the server box deploy on, as before the switch existed
    ("deploy", "last_good_copy", BOOL, True),   # read by release.sh; a file without the key keeps the copy on
    ("deploy", "running_notice", BOOL, True),   # read by release.sh; a file without the key keeps the notice on
    ("session", "enabled", BOOL, False),
    ("session", "recycle_cmd", STR, ""),
    ("session", "notice_cmd", STR, ""),
    ("snapshot_mend", "enabled", BOOL, True),   # read by release.sh; a file without the key keeps the mend on, as before the switch existed
    ("snapshot_mend", "path", STR, "tests/tool_text.snapshot.json"),
    ("snapshot_mend", "list", STR, ""),   # the file of main that lists the generated files: a conflict in those alone takes main's copies; "" = stackshot's own generators
    ("warm", "cmd", STR, "python3 tests/suitemap.py warm"),   # release.sh reads whether it is empty ("" = no warm run); a file without the key keeps the warm run on, as before the switch existed
)
MODES = ("auto", "direct", "queue")


class ConfigError(Exception):
    pass


def _default(section: str, key: str, name: str) -> object:
    if (section, key) == ("repo", "unit_prefix"):
        return f"{name}-release-"
    if (section, key) == ("repo", "state_dir"):
        return f"~/.local/state/{name}/releases"
    return next(d for s, k, _t, d in SCHEMA if (s, k) == (section, key))


def _check(section: str, key: str, kind: str, v: object) -> object:
    where = f"[{section}] {key}"
    if kind in (STR, PATH):
        if not isinstance(v, str):
            raise ConfigError(f"{where} must be a string")
        if "\n" in v or "\r" in v:
            raise ConfigError(f"{where} must be one line")
        return v
    if kind == INT:
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ConfigError(f"{where} must be a whole number, 0 or more")
        return v
    if kind == BOOL:
        if not isinstance(v, bool):
            raise ConfigError(f"{where} must be true or false")
        return v
    if kind == ENV:
        if not isinstance(v, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=\S*", x) for x in v):
            raise ConfigError(f'{where} must be a list of "NAME=value" words, no spaces')
        taken = [x.split("=", 1)[0] for x in v if x.split("=", 1)[0] in ENGINE_ENV]
        if taken:
            raise ConfigError(f"{where} cannot set {taken[0]}: release.sh sets it")
        return v
    if not isinstance(v, list) or not v or not all(isinstance(x, str) and x and not any(c.isspace() for c in x) for x in v):
        raise ConfigError(f"{where} must be a list of words, at least one")
    return v


def load(directory: str) -> list[tuple[str, str]]:
    """The (section.key, text) pairs of DIR/release.toml with the defaults in, in schema order."""
    path = os.path.join(directory, "release.toml")
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except OSError as e:
        raise ConfigError(f"cannot read {path}: {e.strerror or e}") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    known = {(s, k) for s, k, _t, _d in SCHEMA}
    for section, body in data.items():
        if not isinstance(body, dict):
            raise ConfigError(f"{path}: {section} must be a section")
        for key in body:
            if (section, key) not in known:
                raise ConfigError(f"{path}: [{section}] {key} is not a release.toml key")
    name = _check("repo", "name", STR, data.get("repo", {}).get("name", os.path.basename(os.path.abspath(directory))))
    out: list[tuple[str, str]] = []
    for section, key, kind, _d in SCHEMA:
        raw = name if (section, key) == ("repo", "name") else data.get(section, {}).get(key, _default(section, key, name))
        v = _check(section, key, kind, raw)
        if (section, key) == ("merge", "mode") and v not in MODES:
            raise ConfigError(f"[merge] mode must be one of {', '.join(MODES)}")
        text = "true" if v is True else "false" if v is False else " ".join(v) if isinstance(v, list) else os.path.expanduser(v) if kind == PATH else str(v)
        out.append((f"{section}.{key}", text))
    return out


def main(argv: list[str]) -> int:
    if len(argv) > 1 or argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        pairs = load(argv[0] if argv else here)
    except ConfigError as e:
        print(f"release_config: {e}", file=sys.stderr)
        return 2
    sys.stdout.write("".join(f"{k}={v}\n" for k, v in pairs))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
