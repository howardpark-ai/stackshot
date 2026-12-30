#!/bin/sh
# run.sh <container name> <compose service> [command...]: runs one service of containers/compose.yaml in the foreground, as a
# systemd unit's ExecStart. It builds the app image first when this checkout's image is missing.
set -eu
[ $# -ge 2 ] || { echo "usage: run.sh <container name> <compose service> [command...]" >&2; exit 2; }
name=$1 service=$2
shift 2
here=$(cd "$(dirname "$0")" && pwd)
checkout=$(dirname "$here")
DOCKER_HOST=${DOCKER_HOST:-unix://${XDG_RUNTIME_DIR:?}/docker.sock}
export DOCKER_HOST

info=$(docker info --format '{{.ServerVersion}} {{.SecurityOptions}}')
# under a root daemon the containers would write root's files into the home folder
case $info in
    *name=rootless*) ;;
    *) echo "run.sh: not started: the Docker daemon at $DOCKER_HOST is not a rootless one" >&2; exit 2 ;;
esac
# before 29.5 a rootless daemon's host network is its own: no host process reaches the services (docs/containers.md)
version=${info%% *}
major=${version%%.*}
minor=${version#*.}
minor=${minor%%.*}
if ! { [ "$major" -gt 29 ] || { [ "$major" -eq 29 ] && [ "$minor" -ge 5 ]; }; }; then
    echo "run.sh: not started: Docker Engine $version at $DOCKER_HOST is older than 29.5" >&2; exit 2
fi

tag=$(cat "$here/Containerfile" "$checkout/pyproject.toml" "$checkout/uv.lock" | sha256sum | cut -c1-12)
STACKSHOT_IMAGE=stackshot-app:$tag
STACKSHOT_CHECKOUT=$checkout
export STACKSHOT_IMAGE STACKSHOT_CHECKOUT

if [ "$service" = splitter ]; then
    # made here, closed to others, so the daemon does not make it open
    [ -n "${STACKSHOT_SOCKET_DIR:-}" ] || install -d -m 0700 "$HOME/.config/stackshot/run"
elif ! docker image inspect "$STACKSHOT_IMAGE" >/dev/null 2>&1; then
    # one build at a time: several units start together
    flock "$here/Containerfile" sh -c '
        docker image inspect "$STACKSHOT_IMAGE" >/dev/null 2>&1 ||
        docker build -t "$STACKSHOT_IMAGE" -f "$1/containers/Containerfile" "$1"' sh "$checkout"
fi

# a container left by a start that was killed
docker rm -f "$name" >/dev/null 2>&1 || true
exec docker compose -p stackshot -f "$here/compose.yaml" run --rm --no-deps -T --name "$name" "$service" "$@"
