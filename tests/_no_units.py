"""tests/_no_units.py — stand-ins for the host's unit tools, for a suite whose code asks systemd which units run.

`import _no_units; _no_units.stub()` puts a `systemctl` and a `systemd-run` first on this process's PATH, so everything the suite starts asks them and never the host:
no unit runs, none is on, and every other call is refused. A suite's own stub bin, put before PATH, still comes first. The folder is removed when the process ends (_scratch).
"""
import os, pathlib

import _scratch

NO_UNITS = ('#!/bin/sh\ncase " $* " in\n  *" list-units "*) exit 0 ;;\n  *" is-active "*) echo inactive; exit 3 ;;\n  *" is-enabled "*) echo disabled; exit 1 ;;\n  *" show "*) exit 0 ;;\nesac\n'
            'echo "the test\'s unit stub refuses: ${0##*/} $*" >&2\nexit 1\n')


def stub() -> pathlib.Path:
    """Put the stand-ins first on PATH; the folder that holds their bin, for what else a suite keeps beside them."""
    host = pathlib.Path(_scratch.mkdtemp(prefix="nounits-"))
    (host / "bin").mkdir()
    for n in ("systemctl", "systemd-run"):
        (host / "bin" / n).write_text(NO_UNITS)
        (host / "bin" / n).chmod(0o755)
    os.environ["PATH"] = f"{host}/bin:" + os.environ.get("PATH", "")
    return host
