"""`python -m stackshot.frontdoor`: run the front door (or, with --check, read its settings and the files it reads, and serve nothing).

The settings are the `[frontdoor]` table of the instance's config file (`$STACKSHOT_CONFIG`, else the usual places: see docs/configuration.md). Run it with the
server extra: `uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor`.

Exit status: 0 served until stopped (or, with --check, could start and every file it reads at a request can be used), 2 the front door cannot start (a personal brain whose members are not exactly one included), or with
--check a secret, a token file or the members file is missing or cannot be used, or a board the sign-in service asks refuses its signature (only where this config
also has [frontdoor_signin]; a board that does not answer is noted as not compared) (the reason is on standard error; no secret is ever in it). Serving does not
wait for those files: it reads them at each request.
"""
from __future__ import annotations

import logging
import sys

from stackshot.core import config as _cfg, frontdoor_config as _fc, frontdoor_signin_config as _sc
from stackshot.frontdoor import config as _config


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    check = "--check" in argv
    if [a for a in argv if a != "--check"]:
        print("usage: python -m stackshot.frontdoor [--check]", file=sys.stderr)
        return 2
    settings, problems = _fc.parse()
    for line in problems:
        print(f"note: {line}", file=sys.stderr)
    try:
        settings = _config.load()
    except _config.ConfigError as e:
        print(str(e).splitlines()[0], file=sys.stderr)
        return 2
    if bad := _config.personal_faults(settings) + _config.member_rule_faults(settings):
        print(f"the front door does not start: {'; '.join(bad)}", file=sys.stderr)
        return 2
    if check:
        bad = _config.unusable_files(settings)
        accepted: list[str] = []
        signin_settings, _ = _sc.parse()
        if signin_settings.present and not _sc.blocking(signin_settings):      # the same config runs the sign-in service: every board it asks must take its signature
            from stackshot.frontdoor import signin as _signin
            accepted, refusing, untold = _signin.probe_secret(signin_settings)
            bad += refusing.values()
            for line in untold:
                print(f"note: {line}", file=sys.stderr)
        if bad:
            print(f"the front door cannot work as set: {'; '.join(bad)}", file=sys.stderr)
            return 2
        taken = f", sign-in secret accepted by {', '.join(accepted)}" if accepted else ""
        print(f"front door: {settings.host}:{settings.port}, identity header {settings.identity_header}, "
              f"backends {', '.join(f'{b.kind} {b.name}' for b in settings.backends)}{taken} (config {_cfg.PATH})")
        return 0
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from stackshot.frontdoor import app
    app.serve(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
