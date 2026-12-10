"""tests/_parts.py: how a scenario suite made of several small same-subject parts runs them.

A merged suite keeps each former suite as a function of its own (`part_<name>`) in the one file and ends with

    _parts.main(__file__, "<suite>", [("<name>", part_<name>, [extra argv...]), ...])

The suite process starts one child process per part (`python <file> --part <name>`), so every part runs in a fresh interpreter, with its own scratch folder,
config and import state, exactly as the separate suites ran. The suite passes when every part exits 0; each part prints its own `ok ...` / `FAIL ...` lines.
Arguments after the suite name (`--dump`) go to every part. `extra argv` is what the part's old suite got from its own name (a flag a wrapper suite added)."""
import subprocess, sys


def main(path: str, suite: str, parts: list) -> None:
    table = {name: (fn, extra) for name, fn, extra in parts}
    argv = sys.argv[1:]
    if argv[:1] == ["--part"]:
        fn, extra = table[argv[1]]
        sys.argv = [path] + extra + argv[2:]
        fn()
        sys.exit(0)
    bad = []
    for name, _fn, _extra in parts:
        r = subprocess.run([sys.executable, path, "--part", name] + argv)
        if r.returncode != 0:
            bad.append(f"{name} (exit {r.returncode})")
    print(f"FAIL {suite}: {', '.join(bad)}" if bad else f"ok {suite} ({len(parts)} parts: {', '.join(name for name, _f, _e in parts)})")
    sys.exit(1 if bad else 0)
