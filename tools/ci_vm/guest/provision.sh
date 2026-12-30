#!/usr/bin/bash
# Run by cloud-init, as root, in the build guest: turn a cloud image into the runner image, then power off.
# Arguments: the runner's download address and its SHA-256. The console marker is written last: without it the image is not kept.
set -euo pipefail
trap poweroff EXIT
url=$1
sum=$2
export DEBIAN_FRONTEND=noninteractive
apt() { apt-get -o DPkg::Lock::Timeout=600 "$@"; }

apt update
apt install -y --no-install-recommends git curl ca-certificates gh jq tar gzip xz-utils zip unzip build-essential python3 nodejs npm \
    postgresql postgresql-client tmux qemu-utils strace e2fsprogs util-linux
systemctl disable --now postgresql.service

install -d /opt/actions-runner
curl -fsSL --retry 5 --retry-all-errors -o /tmp/actions-runner.tar.gz "$url"
echo "$sum  /tmp/actions-runner.tar.gz" | sha256sum --check --quiet
tar -xzf /tmp/actions-runner.tar.gz -C /opt/actions-runner
rm /tmp/actions-runner.tar.gz
/opt/actions-runner/bin/installdependencies.sh

useradd --create-home --shell /bin/bash runner              # no sudo
useradd --create-home --shell /usr/sbin/nologin neighbour   # second-user.yml needs another account whose home is closed
chmod 750 /home/neighbour
chown -R runner:runner /opt/actions-runner

apt purge -y openssh-server
rm -f /etc/ssh/ssh_host_* /etc/ssl/private/ssl-cert-snakeoil.key
systemctl disable apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service
apt clean
truncate -s 0 /etc/machine-id
fstrim --all || true
sync
echo CI_VM_IMAGE_OK > /dev/ttyS0
