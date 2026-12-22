#!/bin/sh
# server-python.sh UV CHECKOUT ARGS... — run `python ARGS...` in the checkout's locked environment with the server extra, which holds the driver of the
# registry database. For a unit whose program also has to run where that environment cannot (no uv, a lock that does not match, a download that fails): it
# then runs under the system's python3 and reads the registry's last-good copy. uv is asked with a call that does nothing first, so the program starts once
# and its own exit status is never taken for uv's. 60 s: a unit's start must not hang on a download (a systemd start times out at 90 s).
uv=$1 checkout=$2
shift 2
if timeout 60 "$uv" run --quiet --project "$checkout" --locked --extra server python -c 'import psycopg'; then
    exec "$uv" run --quiet --project "$checkout" --locked --extra server python "$@"
fi
echo "server-python: uv cannot run the project of $checkout with the server extra, so this runs under the system python3, without the registry database's driver" >&2
exec /usr/bin/python3 "$@"
