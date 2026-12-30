#!/usr/bin/bash
# Run by cloud-init, as root, in a CI runner guest: one job as the user `runner`, then power off.
# Arguments: the cap in seconds; then, for tests only, the mark folder, the job folder and the console.
set -u
trap poweroff EXIT
cap=$1
marks=${2:-/run/ci-vm}
job=${3:-/run/ci-vm-job}
console=${4:-/dev/ttyS0}

jitconfig=$(cat "$job/jitconfig") || exit 1
rm -f "$job/jitconfig"
install -d -m 755 -o runner -g runner "$marks" || exit 1

# a refused hook never returns: root takes the guest down at once, asking nothing in it to stop, so no later step runs
(
    while [ ! -e "$marks/refused" ]; do sleep 1; done
    echo CI_VM_JOB_STARTED >> "$console"
    systemctl poweroff --force --force
) &
(
    while [ ! -e "$marks/started" ]; do sleep 2; done
    echo CI_VM_JOB_STARTED >> "$console"
) &

echo CI_VM_RUNNER_UP >> "$console"
timeout --kill-after=60 "$cap" runuser -u runner -- env -i \
    HOME=/home/runner USER=runner LOGNAME=runner SHELL=/bin/bash LANG=C.UTF-8 \
    PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    ACTIONS_RUNNER_HOOK_JOB_STARTED=/opt/ci-vm/job_started.sh \
    bash -c 'cd /opt/actions-runner && exec ./run.sh --jitconfig "$1"' run "$jitconfig" \
    > >(while IFS= read -r line; do          # the runner's own words, and a mark for the controller once GitHub may give it a job
        printf '%s\n' "$line"
        case $line in *"Listening for Jobs"*) echo CI_VM_LISTENING >> "$console" ;; esac
    done)
