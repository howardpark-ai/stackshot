"""tests/_parts.py: how a scenario suite made of several small same-subject parts runs them.

A merged suite keeps each former suite as a function of its own (`part_<name>`) in the one file and ends with

    _parts.main(__file__, "<suite>", [("<name>", part_<name>, [extra argv...]), ...])

The suite process starts one child process per part (`python <file> --part <name>`), so every part runs in a fresh interpreter, with its own scratch folder,
config and import state, exactly as the separate suites ran. The suite passes when every part exits 0; each part prints its own `ok ...` / `FAIL ...` lines.
Arguments after the suite name (`--dump`) go to every part. `extra argv` is what the part's old suite got from its own name (a flag a wrapper suite added).

With `at_once=True` the parts run side by side (tests/brief_check.py), each line of a part's output printed as it comes with the part's name before it. A part must then share
nothing with another: a folder, a port and a browser of its own. A part still running when the suite ends (a cancelled job) is told to stop."""
import os, signal, subprocess, sys, threading


def _relay(name, stream, lock) -> None:
    for line in iter(stream.readline, b""):
        with lock:
            sys.stdout.buffer.write(f"[{name}] ".encode() + line.rstrip(b"\n") + b"\n"); sys.stdout.flush()


def _side_by_side(path: str, names: list, argv: list) -> list:
    """every part at once; the names of those that failed"""
    lock, running = threading.Lock(), []
    was = signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(128 + signum))      # so that the `finally` below runs
    try:
        for name in names:
            proc = subprocess.Popen([sys.executable, path, "--part", name] + argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONUNBUFFERED="1"))
            relay = threading.Thread(target=_relay, args=(name, proc.stdout, lock), daemon=True); relay.start()
            running.append((name, proc, relay))
        for _name, proc, relay in running:
            proc.wait(); relay.join(timeout=10)      # a process the part left behind may hold the pipe open
        return [f"{name} (exit {proc.returncode})" for name, proc, _ in running if proc.returncode != 0]
    finally:
        for _name, proc, _relay_thread in running:
            if proc.poll() is None: proc.terminate()
        for _name, proc, relay in running:
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            relay.join(timeout=2)
        signal.signal(signal.SIGTERM, was)


def main(path: str, suite: str, parts: list, at_once: bool = False) -> None:
    table = {name: (fn, extra) for name, fn, extra in parts}
    argv = sys.argv[1:]
    if argv[:1] == ["--part"]:
        fn, extra = table[argv[1]]
        sys.argv = [path] + extra + argv[2:]
        fn()
        sys.exit(0)
    if at_once:
        bad = _side_by_side(path, [name for name, _fn, _extra in parts], argv)
    else:
        bad = []
        for name, _fn, _extra in parts:
            r = subprocess.run([sys.executable, path, "--part", name] + argv)
            if r.returncode != 0:
                bad.append(f"{name} (exit {r.returncode})")
    print(f"FAIL {suite}: {', '.join(bad)}" if bad else f"ok {suite} ({len(parts)} parts: {', '.join(name for name, _f, _e in parts)})")
    sys.exit(1 if bad else 0)
