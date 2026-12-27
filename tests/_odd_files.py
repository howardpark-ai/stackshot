"""tests/_odd_files.py: what can stand where a reader expects a file, and a reader run in a process of its own, so that one that waits for ever or reads without end is seen and ended instead of holding the suite.

    from _odd_files import ODD, reads
    for what, plant in ODD: plant(path); value, grew = reads("from x import y", "y.read(path)")"""
import json, os, subprocess, sys

ODD = (("a FIFO nobody writes to", os.mkfifo), ("a link to /dev/zero", lambda p: os.symlink("/dev/zero", p)))
MB_MAX = 64        # what a bounded read may add to its process; a read of /dev/zero goes on to the 2 GB the process is given


def reads(setup, expr, secs=20):
    """(the value of `expr` after `setup`, through JSON; the megabytes the process grew by while it was had). The value is "hung after <secs> s" for a read that was still going then, "raised: ..." for one that raised."""
    code = ("import json, resource\nresource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))\n" + setup + "\npeak = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024\n"
            f"was = peak(); got = {expr}; print(json.dumps([got, peak() - was]))")
    try:
        r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=secs)
    except subprocess.TimeoutExpired:
        return f"hung after {secs} s", 0
    if r.returncode:
        return f"raised: {(r.stderr.strip().splitlines() or ['exit ' + str(r.returncode)])[-1]}", 0
    return tuple(json.loads(r.stdout.splitlines()[-1]))
