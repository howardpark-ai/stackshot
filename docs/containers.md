# Running the services in containers

This page says how the server, the sign-in path, the alert receivers and the periodic jobs run in rootless Docker, how to switch to it and back, and what is not proven yet. Nothing here is on by default: `install.sh` and a release install no container.

## Shape

- Each service's systemd user unit stays and keeps its name, order, timers and restarts. A drop-in (`containers/dropins.py`) replaces its command with `containers/run.sh`, which runs one container. A release still moves the checkout and restarts the units, so it needs no change. A change under `containers/` alone restarts no unit: after a switch, restart them by hand.
- The drop-in orders its unit after `docker.service` and wants it, and a service gets `Restart=always`: a daemon restart ends `compose run` as a stop does, which `on-failure` leaves stopped. So a daemon stopped by hand comes back with the next restart of a service; stop the units first to keep it down.
- One image for every Python service (`containers/Containerfile`): the Python environment of `uv.lock` plus git, ssh, gh and `systemctl`. No code, key or data is in it. `run.sh` names it by the hash of `Containerfile`, `pyproject.toml` and `uv.lock` and builds it when missing, so the first start after a dependency change takes as long as a build.
- The splitter runs the official Caddy image with the Caddyfile that `install.sh units` renders.
- Mounted from the host: the account's home folder at the same path (config, keys and logins by their own paths, data, and programs such as `claude` and `gbrain` under `~/.local`), the checkout read-only, and the Postgres socket folder. Set `STACKSHOT_PG_DIR` or `STACKSHOT_SOCKET_DIR` in a unit when those folders are elsewhere.
- Containers use the host network, so every loopback address in the config keeps its meaning. In rootless Docker this needs Engine 29.5 or later with its default settings (`DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS` not turned off). `run.sh` refuses an older Engine.
- The server and the jobs ask the account's systemd user manager which units run: its socket folder (`$XDG_RUNTIME_DIR/systemd`) is mounted and the containers share the host's process namespace (`pid: host`), because the manager drops a caller from another one. So a container has the same say over the account's units as the unit it replaces; containers here are packaging, not a wall around the account.
- Inside a container the services run as root, which in rootless Docker is the account itself. `run.sh` refuses a daemon that is not rootless.

## Stays on the host

- Postgres, `cloudflared`, the brains and tmux.
- The splitter's pre-start check, which reads the host's Caddy, so the host keeps Caddy.
- The units that move the code or act on units: deploy, puller, reload, portal-sync.
- The jobs that call `systemctl`: health, unit-freshness, personal-boards.

## Known gaps: close these before a switch

**Engine version.** A switch needs Docker Engine 29.5 or later on the machine. Ubuntu 26.04's `docker.io` package is 29.1.3, so the Engine comes from Docker's own package source, and installing it restarts that machine's daemon.

Also open:

- A unit whose drop-ins or `EnvironmentFile` set other variables loses them inside the container. `compose.yaml` passes on `STACKSHOT_CONFIG`, `STACKSHOT_READ_ONLY` and `TZ`. Compare `systemctl --user cat <unit>` with that list.
- The jobs that call a model run `claude` as root inside the container, with the account's sign-in. Not tried.

## Switch

Do this only in an agreed window. It restarts the live services.

1. `docker info` shows `rootless` and Engine 29.5 or later, the account lingers (`loginctl enable-linger`), and `docker compose version` answers.
2. Build ahead: `sh containers/run.sh stackshot-build job true`.
3. `python3 containers/dropins.py write`, then `systemctl --user daemon-reload`.
4. Restart `stackshot.service`, the front door, sign-in, splitter, minute, anchor-hub and board units, one at a time, checking each with `systemctl --user status` and a page load.

## Way back

Stop the units first, while the drop-ins still stop their containers: `systemctl --user stop` on the same units. Then `python3 containers/dropins.py remove`, `systemctl --user daemon-reload`, start them, and check that `docker ps` lists none. A restart after `remove` left containers running, which held the ports and locks of the host services. No file or database moves in this step, so there is nothing to copy back.

## Rehearsal

A first partial run, on rootless Docker 29.1.3 without `--detach-netns`, with dummy data and transient units carrying the drop-ins' commands:

- Passed: the image builds (770 MB). The server, minute, front door, sign-in, splitter and anchor hub start. From inside their network namespace, pages load and an item write through the front door lands. Files they wrote belong to the account. HUP reloads the server, minute and anchor hub. Stopping the units leaves no container. `dropins.py write` and `remove` work on a folder of stand-in units.
- Periodic jobs: audit, stale-waits, memo-files-clean and pages-mirror exit 0 with their features off. standby-push refuses for want of a target.
- Failed: step 2 below. No host process reached the services.
- Not tried: the switch over installed units, a daemon stop and a reboot, Postgres over its socket, the alert receivers with their sign-ins, and jobs that call a model.

A second run, in a throwaway virtual machine (Ubuntu 26.04, dummy data), on the network and the unit state:

- Docker 29.1.3 with its default settings: step 2 below fails both ways. With `--detach-netns` turned on, that daemon did not start.
- Docker Engine 29.10.2 from Docker's package source, default settings: step 2 passes. With `DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false` it fails both ways.
- From inside the server's container, the release view, `unit_active`, the front door check and doctor's systemd check answer as on the host, also after `systemctl --user daemon-reexec`. Without `pid: host` they all fail.
- The server unit, moved into a container by `dropins.py write`, serves `/healthz`, reloads, and stops without a failed state and with no container left.

A third run, in a throwaway virtual machine (Ubuntu 26.04, Docker Engine 29.10.2, installed units, fake data and tokens, a stub in place of `claude`):

- Passed: the switch over the installed units. The host reaches the server, sign-in, front door, splitter and anchor hub, and a container reaches the host's loopback. An item write lands before and after, and the files stay the account's. The registry database is read over its socket. Unit state and a unit restart work from inside the server's container. Reload, stop and restart work. The anchor hub takes a Notion handshake and a signed event, and refuses a forged one. Audit, stale-waits, memo-files-clean, pages-mirror, standby-push, health and unit-freshness exit 0. After a reboot every service starts at the first try. After a daemon restart and a daemon stop the services come back.
- Failed: the way back as `remove`, `daemon-reload`, restart. Three containers kept running and the host units for minute and sign-in could not run beside them. The stop-first order above comes from this failure.
- Not tried: the Slack, Google and GitHub receivers with real sign-ins, a model job against a model, and personal-boards and portal-sync, which this setup did not install.

A fourth run, in a throwaway virtual machine (Docker Engine 29.10.2, rootless with slirp4netns, fake data), of the switch and the stop-first way back:

- Passed: 187 checks, none failed. After the way back as written above (stop, `remove`, `daemon-reload`, start), `docker ps` listed no container and the service answered.
- Not tried: the receivers with real sign-ins, a model job against a model, and personal-boards and portal-sync.

The full run, on a machine with rootless Docker that serves nothing, with a throwaway account, a copy of the example config and ports no other service uses:

1. `install.sh units`, then the switch above.
2. A host `curl` reaches the server, and a container reaches a listener on the host's loopback address.
3. A page loads and an item write lands. Files it wrote belong to the account.
4. `systemctl --user reload stackshot.service` reloads the config. `stop` leaves no container behind.
5. Stop the Docker daemon and reboot: the units come back.
6. Run each periodic job once.
7. The way back, then the pages load again.
