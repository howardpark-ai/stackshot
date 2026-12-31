#!/usr/bin/env bash
# tools/deploy_timer_install.sh <server user> <server checkout> <server config>: root puts the deploy timer in place (docs/deploy-timer.md).
# Run it from a checkout of root's own, at a commit that was reviewed: what it copies becomes what root runs. Running it again updates the program and the units
# and leaves the settings, the token and the state as they are. It does not enable the timer.
set -euo pipefail

die() { echo "deploy_timer_install: $*" >&2; exit 1; }

[ "$#" -eq 3 ] || die "usage: deploy_timer_install.sh <server user> <server checkout> <server config>"
user="$1"; checkout="$2"; config="$3"
[ "$(id -u)" -eq 0 ] || die "run it as root"
id "$user" >/dev/null 2>&1 || die "no such account: $user"
[ -x "$checkout/deploy.sh" ] || die "$checkout holds no deploy.sh"
for value in "$user" "$checkout" "$config"; do
    case "$value" in *['|&"\']*) die "a value holds a character the settings file cannot take: $value" ;; esac
done
python3 -I -c 'import tomllib' 2>/dev/null || die "python3 3.11 or later is needed"
command -v git >/dev/null || die "git is needed, installed for the whole machine"

src="$(cd "$(dirname "$0")/.." && pwd -P)"
for file in "$src" "$src/tools" "$src/units" "$src/tools/deploy_timer.py" "$src/tools/deploy_unit.py" "$src/tools/review_gate.py"; do
    [ "$(stat -c %u "$file")" -eq 0 ] || die "$file is not root's: run this from a checkout root made itself"
done

lib=/usr/local/lib/stackshot-deploy
etc=/etc/stackshot-deploy
state=/var/lib/stackshot-deploy
install -d -o root -g root -m 0755 "$lib" "$etc" "$state" "$state/allow"
for file in deploy_timer.py deploy_unit.py review_gate.py; do
    install -o root -g root -m 0644 "$src/tools/$file" "$lib/$file"
done

wrapper="$(mktemp)"
trap 'rm -f "$wrapper"' EXIT
printf '#!/bin/sh\nexec /usr/bin/python3 -I -B %s/deploy_timer.py "$@"\n' "$lib" > "$wrapper"
install -o root -g root -m 0755 "$wrapper" /usr/local/sbin/stackshot-deploy

if [ ! -e "$etc/settings.toml" ]; then
    sed -e "s|@SERVER_USER@|$user|" -e "s|@CHECKOUT@|$checkout|" -e "s|@CONFIG@|$config|" "$src/units/stackshot-deploy-timer.settings.toml.example" > "$wrapper"
    install -o root -g root -m 0644 "$wrapper" "$etc/settings.toml"
fi
[ -e "$etc/token" ] || install -o root -g root -m 0600 /dev/null "$etc/token"
[ -e "$etc/record-key" ] || install -o root -g root -m 0600 /dev/null "$etc/record-key"

for unit in service timer; do
    install -o root -g root -m 0644 "$src/units/stackshot-deploy-timer.$unit.in" "/etc/systemd/system/stackshot-deploy-timer.$unit"
done
systemctl daemon-reload
loginctl enable-linger "$user"
stackshot-deploy check --modes || die "the install is in place but is refused as above: put that right before enabling the timer"

echo "installed. Next: fill in $etc/settings.toml, then: systemctl enable --now stackshot-deploy-timer.timer ($etc/token may stay empty: GitHub is then read without one; $etc/record-key must hold the deployer's key, or nothing is deployed)"
