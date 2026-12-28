#!/usr/bin/env bash
# The job for vm/test/testvm.sh that runs the agent-key sign-in suite inside the throwaway VM. Among its checks: a key marked as a
# member's own agent writes a page in that member's brain and reads it back, and the same key is refused another brain. The server,
# the front door, the boards, the members and the brains are the suite's own made-up stand-ins.
#
#   vm/test/testvm.sh vm/test/brain-job.sh
set -euo pipefail
[ "$(hostname)" = testvm ] && [ "$(id -u)" = 0 ] || { echo "brain-job: run me through vm/test/testvm.sh"; exit 2; }
export DEBIAN_FRONTEND=noninteractive
{ apt-get update && apt-get install -y git curl; } >/var/tmp/brain-apt.log 2>&1 || { tail -20 /var/tmp/brain-apt.log; exit 1; }
curl -fsSL -o /var/tmp/uv-install.sh https://astral.sh/uv/install.sh
env UV_INSTALL_DIR=/var/tmp/uv INSTALLER_NO_MODIFY_PATH=1 sh /var/tmp/uv-install.sh >/dev/null
# as the guest's ordinary account: the suite checks what an account may not do
chmod 755 /var/tmp/uv
sudo -u ubuntu -H env PATH="/var/tmp/uv:$PATH" /var/tmp/repo/tests/run-suite agent_key_signin
