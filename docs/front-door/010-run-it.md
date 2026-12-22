## Run it

```
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor            # serve
uv run --project <checkout> --locked --extra server python -m stackshot.frontdoor --check    # read the settings, print what would run, exit
```

It needs the `server` extra (FastMCP is already in it, so there is no new dependency). The settings are the `[frontdoor]` table and one `[[frontdoor.backends]]` table per backend of the config file ([Configuration: integrations](configuration-integrations.md), `frontdoor.*`). It does not start (exit 2, the reason on standard error, never a secret) without an `identity_header`, a `members_file` and one usable backend. `--check` also reads the files serving needs: a signing secret, a members file or a backend's credential file that is missing, unreadable or not usable is exit 2, with each one named and no value shown. A backend entry that is wrong is left out, named in the config notes (`stackshot doctor` prints them), and the others are served.

**A board's name is a path segment.** The name of each backend, and a board's `board_name`, must be 2 to 32 lower-case letters, digits and hyphens, starting with a letter (`main`, `brain`, `team-high`), and must not be a name the server or the edge already answers (`items`, `canvas`, `login`, `api`, `boards`, `files`, `search`, `client`, `join`, `mcp`, the manager's page names such as `jobs`, `side` and `board`, and the rest of the list in `stackshot/core/board_names.py`, compared in lower case, so `Canvas` is refused too). The reason is that a board's web address is to carry its name as the first part of the path. The front door does not start with a backend whose name is refused and names the backend and the reason on standard error; a board whose `board_name` is refused names the reason in the config notes (`stackshot doctor` prints them) and has no members until it is fixed. `tests/board_names_scenario.py` builds the route table of the real app and fails when a route's first segment is missing from the reserved list. A name equal to a directory of `[pages] dirs` (the server answers `/<dir>/<page>`) is refused too.

