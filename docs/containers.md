# Running the services in containers

This page says how the server, the sign-in path, the alert receivers and the periodic jobs run in rootless Docker, how to switch to it and back, and what is not proven yet. Nothing here is on by default: `install.sh` and a release install no container.

## Shape

- Each service's systemd user unit stays and keeps its name, order, timers and restarts. A drop-in (`containers/dropins.py`) replaces its command with `containers/run.sh`, which runs one container. A release still moves the checkout and restarts the units, so it needs no change.
- One image for every Python service (`containers/Containerfile`): the Python environment of `uv.lock` plus git, ssh and gh. No code, key or data is in it. `run.sh` names it by the hash of `Containerfile`, `pyproject.toml` and `uv.lock` and builds it when missing, so the first start after a dependency change takes as long as a build.
- The splitter runs the official Caddy image with the Caddyfile that `install.sh units` renders.
- Mounted from the host: the account's home folder at the same path (config, keys and logins by their own paths, data, and programs such as `claude` and `gbrain` under `~/.local`), the checkout read-only, and the Postgres socket folder. Set `STACKSHOT_PG_DIR` or `STACKSHOT_SOCKET_DIR` in a unit when those folders are elsewhere.
- Containers use the host network, so every loopback address in the config keeps its meaning. In rootless Docker this needs RootlessKit's detached network namespace (the default of current releases).
- Inside a container the services run as root, which in rootless Docker is the account itself. `run.sh` refuses a daemon that is not rootless.

## Stays on the host

- Postgres, `cloudflared`, the brains and tmux.
- The splitter's pre-start check, which reads the host's Caddy, so the host keeps Caddy.
- The units that move the code or act on units: deploy, puller, reload, portal-sync.
- The jobs that call `systemctl`: health, unit-freshness, personal-boards.

## Known gaps: close these before a switch

A container cannot reach the user's systemd. Code that runs inside one and asks `systemctl` or `journalctl` gets no answer: the releasing view, the unit checks of `doctor`, and any check of a unit's state made by the server or a job. Each needs a decision: ask from a host unit, or drop the answer in a container.

Also open:

- A unit whose drop-ins or `EnvironmentFile` set other variables loses them inside the container. `compose.yaml` passes on `STACKSHOT_CONFIG`, `STACKSHOT_READ_ONLY` and `TZ`. Compare `systemctl --user cat <unit>` with that list.
- The jobs that call a model run `claude` as root inside the container, with the account's sign-in. Not tried.

## Switch

Do this only in an agreed window. It restarts the live services.

1. `docker info` shows `rootless`, the account lingers (`loginctl enable-linger`), and `docker compose version` answers.
2. Build ahead: `sh containers/run.sh stackshot-build job true`.
3. `python3 containers/dropins.py write`, then `systemctl --user daemon-reload`.
4. Restart `stackshot.service`, the front door, sign-in, splitter, minute, anchor-hub and board units, one at a time, checking each with `systemctl --user status` and a page load.

## Way back

`python3 containers/dropins.py remove`, `systemctl --user daemon-reload`, restart the same units. No file or database moves in this step, so there is nothing to copy back.

## Rehearsal

On a machine with rootless Docker that serves nothing, with a throwaway account, a copy of the example config and ports no other service uses:

1. `install.sh units`, then the switch above.
2. A host `curl` reaches the server, and a container reaches a listener on the host's loopback address.
3. A page loads and an item write lands. Files it wrote belong to the account.
4. `systemctl --user reload stackshot.service` reloads the config. `stop` leaves no container behind.
5. Stop the Docker daemon and reboot: the units come back.
6. Run each periodic job once.
7. The way back, then the pages load again.
