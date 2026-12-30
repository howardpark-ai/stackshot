#!/usr/bin/env python3
"""tools/ci_vm/mint.py: give each CI runner host one just-in-time runner config per free slot. Run it from a timer on a machine
where `gh` is signed in; the hosts hold no sign-in. One pass a call. Stdlib only.

    mint.py --config FILE

docs/ci-runner-vms.md is the page."""
import argparse, json, secrets, subprocess, sys, time
from pathlib import Path

import logic
from logic import Refused, create

HOST_WAIT = 90
GH_WAIT = 60
GUEST = Path(__file__).resolve().parent / "guest"


def run(argv, wait, stdin=None):
    """stdout of a command. What it was given and what `gh` answers hold runner configs, and are never printed"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=wait,
                           **({"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}))
    except subprocess.TimeoutExpired:
        raise Refused(f"{argv[0]}: no answer in {wait} s") from None
    except OSError as e:
        raise Refused(f"cannot run {argv[0]}: {e.strerror}") from None
    if r.returncode:
        raise Refused(f"{argv[0]} failed ({r.returncode}): {r.stderr.strip()[-300:]}")
    return r.stdout


def mint(org, group, host, digest, proof_at):
    name = f"ci-vm-{host.name}-{secrets.token_hex(4)}"
    ask = {"name": name, "runner_group_id": group, "labels": logic.runner_labels(host.labels, digest, proof_at), "work_folder": "_work"}
    said = run(["gh", "api", "--method", "POST", f"orgs/{org}/actions/runners/generate-jitconfig", "--input", "-"], GH_WAIT, json.dumps(ask))
    try:
        said = json.loads(said)
        jitconfig, runner = said["encoded_jit_config"], said["runner"]["id"]
        if not isinstance(jitconfig, str) or not jitconfig or type(runner) is not int:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Refused("GitHub's answer holds no runner config") from None
    try:
        run([*host.command, "spool-put"], HOST_WAIT, json.dumps({"runner_name": name, "jitconfig": jitconfig, "digest": digest}))
    except Refused:
        try:          # a runner no host holds would stay listed, offline
            run(["gh", "api", "--method", "DELETE", f"orgs/{org}/actions/runners/{runner}"], GH_WAIT)
        except Refused as e:
            create.say(f"{name} is still registered: {e}")
        raise
    return name


def serve(org, group, max_age, host, digest):
    said = run([*host.command, "spool-state"], HOST_WAIT)
    try:
        state = json.loads(said)
    except ValueError:
        raise Refused("the host's answer is not JSON") from None
    why = logic.may_mint(state, digest, time.time(), max_age)
    if why:
        raise Refused(why)
    for _ in range(min(state["free"], logic.MAX_SLOTS)):
        print(f"{host.name}: {mint(org, group, host, digest, state['proof_at'])}", flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(prog="mint.py", description="give each CI runner host its runner configs")
    p.add_argument("--config", required=True, type=Path)
    a = p.parse_args(argv)
    try:
        org, group, max_age, hosts = logic.parse_mint_config(a.config.read_text())
        digest = logic.pair_digest(*((GUEST / name).read_bytes() for name in logic.PAIR))
    except (Refused, OSError, ValueError) as e:
        create.say(f"refused: {e}")
        return 1
    failed = 0
    for host in hosts:
        try:
            serve(org, group, max_age, host, digest)
        except Refused as e:
            create.say(f"{host.name}: refused: {e}")
            failed = 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
