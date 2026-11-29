#!/usr/bin/env python3
"""tests/frontdoor_brains_probe.py: the perf probe of the front door over several brains. Run by hand, NOT a suite (it measures time; CI never runs it).

    uv run --locked --only-group tests python tests/frontdoor_brains_probe.py --brains 2

  --brains 1   one stand-in brain; the caller names no board (what the door did before several brains were served; run it in a checkout of trunk for the baseline)
  --brains 2   two stand-in brains; the caller is on both and names the board of the one it calls

Prints one line: PROBE brains=<n> list_ms=<median of --lists listings> call_ms=<median of --calls calls of `get_page`>. The two lines are compared by hand: the list with two
brains is to be under 1.5x the list of the baseline, and the call under the baseline's plus 20 ms. Each stand-in brain is a process of its own and the door runs in this one, on loopback, so the
numbers hold the door's own work and a loopback hop, not a network. Everything it starts is stopped when it ends."""
import argparse, asyncio, os, statistics, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
import _frontdoor_brains as fb


class Remote:
    """A stand-in brain in a process of its own (so the brains and the door do not share one interpreter lock): the Brain's url and token, and the process."""
    def __init__(self, name: str):
        self.name = name
        self.proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve-brain", name], stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True)
        self.port = int(self.proc.stdout.readline().split()[1])
        self.token = fb.Brain(name).token
        self.url = f"http://127.0.0.1:{self.port}/mcp"

    def stop(self):
        self.proc.stdin.close()
        try: self.proc.wait(20)
        except subprocess.TimeoutExpired: self.proc.terminate(); self.proc.wait(20)


def serve_brain(name: str) -> int:
    b = fb.Brain(name).start()
    print(f"PORT {b.server.port}", flush=True)
    sys.stdin.read()      # runs until the probe closes its end
    b.stop()
    return 0


async def run(n: int, lists: int, calls: int, tmp: str) -> tuple[float, float]:
    brains = [Remote(x) for x in "ab"[:n]]
    members = {"u": [f"brain-{b.name}" for b in brains]}
    door = fb.Door(tmp, {f"brain-{b.name}": (b, "board-" + b.name) for b in brains}, members)
    try:
        args = {"slug": "p"} if n == 1 else {"slug": "p", "board": "board-a"}
        async with door.client("u") as c:
            for _ in range(5): await c.list_tools(); await c.call_tool("get_page", args)      # warm: handshakes, the health cache, the tool cache
            li, ca = [], []
            for _ in range(lists):
                t = time.perf_counter(); await c.list_tools(); li.append((time.perf_counter() - t) * 1000)
            for _ in range(calls):
                t = time.perf_counter(); await c.call_tool("get_page", args); ca.append((time.perf_counter() - t) * 1000)
        return statistics.median(li), statistics.median(ca)
    finally:
        door.stop()
        for b in brains: b.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--brains", type=int, choices=(1, 2))
    ap.add_argument("--lists", type=int, default=50)
    ap.add_argument("--calls", type=int, default=200)
    ap.add_argument("--serve-brain", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.serve_brain: return serve_brain(a.serve_brain)
    if not a.brains: ap.error("--brains is required")
    tmp = _scratch.mkdtemp(prefix="frontdoor-brains-probe-")
    li, ca = asyncio.run(run(a.brains, a.lists, a.calls, tmp))
    print(f"PROBE brains={a.brains} list_ms={li:.2f} call_ms={ca:.2f} (lists={a.lists}, calls={a.calls})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
