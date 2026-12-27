#!/usr/bin/env bash
# A throwaway VM for one test job: boot it, run the job script inside as root, remove it, pass or fail.
#
#   vm/test/testvm.sh JOB.sh            JOB.sh is a path inside this checkout
#   vm/test/testvm.sh --check JOB.sh    only the checks made before anything is written
#
# Disk is capped, and the run refuses to start (exit 77) unless the cap is in force and there is room for it:
#   the guest's disk is 20 GiB virtual, so nothing the guest does (inner guests and their images included) grows past that;
#   no file the run writes may pass 21 GiB (ulimit -f), and the guest's console log stops at 8 MiB;
#   the run's folder may hold 24 GiB at most, watched every 5 seconds together with the free space, and the VM is killed past either
#   (under WSL also when the mount table stops listing the drive);
#   24 GiB for this run and for each one already running, plus a 40 GiB reserve, must be free where the folder is, where an export goes
#   and on every drive behind them. Under WSL the Linux disk is a file on a Windows drive that can be full while df shows hundreds of
#   GiB free inside Linux, so the C: drive is checked too, found in the mount table: the drive itself or, with no such mount, a folder of
#   it. /mnt/c need not be one. If the disk file lives on another drive, set TESTVM_BACKING to that drive's mount point.
#
# No sudo and nothing installed on the machine that runs it: QEMU is unpacked from Debian packages into a temporary folder. The guest
# gets 4 vCPU, 4 GB and a 20 GB disk, the files git tracks in this checkout in /var/tmp/repo and the cloud image in /var/tmp/image.img.
# Its network is QEMU's user mode: in comes only SSH on the loopback address, and out goes everything, unfiltered. The guest reaches
# what the machine that runs it reaches: the internet, that machine's LAN and private networks, and its own services, its sshd
# included, at that network's host alias. Put no real credential and no user's data in it: only tracked files and made-up data.
#
# The job script is run as `bash JOB.sh PHASE`, PHASE starting at 1. Exit status 100 asks for a reboot of the guest and a run of the
# next phase; any other status is the job's result.
#
# Environment:
#   TESTVM_CPUS, TESTVM_MEM     the guest's size (4 and 4G)
#   TESTVM_MAX                  how many runs may be up at once (1); another account's run folders are mode 700 and not counted
#   TESTVM_ROOT                 the folder the runs' own folders are made and counted in (/var/tmp)
#   TESTVM_RESERVE_GIB          free space to keep on top of the runs' 24 GiB (40)
#   TESTVM_KEY                  an operator's private key file, its .pub beside it, instead of a key made for this run
#   TESTVM_HOLD=FILE            after the job, stay up until FILE appears, then run `JOB.sh verify`
#   TESTVM_EXPORT=DIR           after a passed job, power off and write disk.qcow2, seed.iso, vm.def and SHA256SUMS to DIR
#   TESTVM_IMPORT=DIR           boot such a folder instead of a new image (needs TESTVM_KEY), sizes from vm.def, run `JOB.sh verify`
set -euo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
CHECK=
if [ "${1:-}" = --check ]; then CHECK=1; shift; fi
JOB=${1:?usage: vm/test/testvm.sh [--check] JOB.sh}
JOB=$(realpath --relative-to="$REPO" "$JOB")
[ -f "$REPO/$JOB" ] || { echo "testvm: no job script at $JOB" >&2; exit 2; }
# only what git tracks goes into the guest, so no untracked or ignored file of this machine's does
git -C "$REPO" ls-files --error-unmatch -- "$JOB" >/dev/null 2>&1 || { echo "testvm: refused: $JOB is not a file git tracks in $REPO" >&2; exit 77; }
NAME=resolute-server-cloudimg-amd64.img
IMG=https://cloud-images.ubuntu.com/resolute/current

DISK_GIB=20        # the guest's virtual disk
FILE_GIB=21        # the largest any one file may grow
TOTAL_GIB=24       # one run's folder
CPUS=${TESTVM_CPUS:-4}
MEM=${TESTVM_MEM:-4G}
MAX=${TESTVM_MAX:-1}
ROOT=${TESTVM_ROOT:-/var/tmp}
RESERVE_GIB=${TESTVM_RESERVE_GIB:-40}
refuse() { echo "testvm: refused: $1" >&2; exit 77; }
free_kib() { df -Pk "$1" 2>/dev/null | awk 'NR==2 && $4 ~ /^[0-9]+$/ {print $4}'; }
absolute() { [ -z "$1" ] || realpath -m -- "$1"; }
# "SOURCE MOUNTPOINT" of each mount of a Windows drive or a folder of one, the drive itself before its folders. A later mount on the
# same point hides an earlier one. findmnt -r writes a space or a backslash as \xNN
drive_mounts() {
    findmnt -rn -o TARGET,FSTYPE,SOURCE \
        | awk '{from[$1] = ($2 == "9p" || $2 == "drvfs") && $3 ~ /^[A-Za-z]:/ ? $3 : ""} END {for (at in from) if (from[at] != "") print from[at], at}' \
        | LC_ALL=C sort
}
KEY=$(absolute "${TESTVM_KEY:-}")
HOLD=$(absolute "${TESTVM_HOLD:-}")
EXPORT=$(absolute "${TESTVM_EXPORT:-}")
IMPORT=$(absolute "${TESTVM_IMPORT:-}")
[ -z "$KEY" ] || { [ -f "$KEY" ] && [ -f "$KEY.pub" ]; } || refuse "TESTVM_KEY is a private key file with its .pub beside it"
if [ -n "$IMPORT" ]; then
    [ -n "$KEY" ] || refuse "TESTVM_IMPORT needs TESTVM_KEY: the imported guest accepts only the key it was made with"
    [ -f "$IMPORT/SHA256SUMS" ] || refuse "no SHA256SUMS in $IMPORT"
    listed=$(awk '{sub(/^\*/, "", $2); print $2}' "$IMPORT/SHA256SUMS" | LC_ALL=C sort | tr '\n' ' ')
    [ "$listed" = "disk.qcow2 seed.iso vm.def " ] || refuse "$IMPORT/SHA256SUMS does not list exactly disk.qcow2, seed.iso and vm.def"
    (cd "$IMPORT" && sha256sum -c --quiet SHA256SUMS) || refuse "the files in $IMPORT do not match their sums"
    defined() { sed -n "s/^$1=//p" "$IMPORT/vm.def"; }
    CPUS=$(defined cpus)
    MEM=$(defined mem)
    size=$(defined disk_gib)
    [[ "$size" =~ ^[1-9][0-9]*$ ]] && [ "$size" -le "$DISK_GIB" ] || refuse "the definition's disk is not within $DISK_GIB GiB"
    DISK_GIB=$size
fi
[[ "$CPUS" =~ ^[1-9][0-9]*$ ]] || refuse "the CPU count is not a whole number: $CPUS"
[[ "$MEM" =~ ^[1-9][0-9]*[MG]$ ]] || refuse "the memory size is a number with M or G: $MEM"
[[ "$MAX" =~ ^[1-9][0-9]*$ ]] || refuse "TESTVM_MAX is not a whole number: $MAX"
[[ "$RESERVE_GIB" =~ ^(0|[1-9][0-9]*)$ ]] || refuse "TESTVM_RESERVE_GIB is not a whole number: $RESERVE_GIB"
[ -z "$EXPORT" ] || { [ -d "$(dirname "$EXPORT")" ] && { [ ! -e "$EXPORT" ] || [ -z "$(ls -A "$EXPORT")" ]; }; } \
    || refuse "TESTVM_EXPORT is a new or empty folder in one that exists"

[ -d "$ROOT" ] || refuse "TESTVM_ROOT is not a folder: $ROOT"
ROOT=$(realpath -- "$ROOT")
# the lock on that folder makes counting the runs and adding this one a single step
exec 8<"$ROOT"
flock 8
RUNNING=0
for other in "$ROOT"/stackshot-testvm.*/.lock; do
    [ -e "$other" ] || continue
    flock -n "$other" true || RUNNING=$((RUNNING + 1))
done
[ "$RUNNING" -lt "$MAX" ] || { echo "testvm: $RUNNING test VM run(s) up on this machine, TESTVM_MAX is $MAX" >&2; exit 75; }

BACKING=${TESTVM_BACKING:-}
DRIVE=    # under WSL, the mount table's line for the drive at BACKING
if uname -r | grep -qi microsoft; then
    drives=$(drive_mounts) || refuse "cannot read the mount table"
    want=
    [ -z "$BACKING" ] || want=$(absolute "$BACKING")
    found=
    while read -r from raw; do
        at=$(printf '%b' "$raw")
        if [ -n "$want" ]; then [ "$at" != "$want" ] || { found=$at; DRIVE="$from $raw"; }
        elif [[ "$from" == [Cc]:* ]] && [ -z "$found" ]; then found=$at; DRIVE="$from $raw"
        fi
    done <<<"$drives"
    why="no mount of the C: drive is in the mount table"
    [ -z "$want" ] || why="$BACKING is not the mount point of a Windows drive"
    [ -n "$found" ] || refuse "$why: set TESTVM_BACKING to the mount point of the drive that holds the Linux disk"
    BACKING=$found
fi
ROOMS=("$ROOT")
[ -z "$BACKING" ] || ROOMS+=("$BACKING")
[ -z "$EXPORT" ] || ROOMS+=("$(dirname "$EXPORT")")
need=$((TOTAL_GIB * (RUNNING + 1) + RESERVE_GIB))
for place in "${ROOMS[@]}"; do
    free=$(free_kib "$place") || free=
    [ -n "$free" ] || refuse "cannot read the free space of $place"
    [ "$free" -ge $((need * 1048576)) ] || refuse "$place has $((free / 1048576)) GiB free, $need GiB is needed"
done
# bash counts ulimit -f in KiB; a lower limit that was here already is kept
[ "$(ulimit -f)" != unlimited ] && [ "$(ulimit -f)" -lt $((FILE_GIB * 1048576)) ] || ulimit -f $((FILE_GIB * 1048576)) || refuse "cannot set the file size limit"
[ "$(ulimit -f)" != unlimited ] || refuse "the file size limit is not in force"
echo "testvm: disk cap $TOTAL_GIB GiB for the run ($DISK_GIB GiB guest disk, $FILE_GIB GiB a file); free space checked on ${ROOMS[*]}"
[ -z "$CHECK" ] || exit 0

D=$(mktemp -d "$ROOT/stackshot-testvm.XXXXXX")
exec 9>"$D/.lock"
flock 9
exec 8<&-
QPID=
WPID=
EXPORTING=
ours() { [ -n "$QPID" ] && [[ "$(readlink "/proc/$QPID/exe" 2>/dev/null)" == "$D"/* ]]; }
cleanup() {
    if [ -n "$WPID" ]; then kill "$WPID" 2>/dev/null || true; wait "$WPID" 2>/dev/null || true; fi
    if ours; then kill "$QPID"; wait "$QPID" 2>/dev/null || true; fi
    # a half-written export is not left to be imported
    if [ -n "$EXPORTING" ]; then rm -f -- "$EXPORT/disk.qcow2" "$EXPORT/seed.iso" "$EXPORT/vm.def" "$EXPORT/SHA256SUMS"; fi
    rm -rf -- "$D"
    [ ! -e "$D" ] && echo "testvm: VM and folder removed"
}
trap cleanup EXIT
trap 'exit 143' TERM INT HUP

mkdir "$D/deb" "$D/q"
cd "$D/deb"
pkgs=$(apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils genisoimage | awk '/^Inst /{print $2}')
if [ -n "$pkgs" ]; then
    # shellcheck disable=SC2086
    apt-get download $pkgs >/dev/null
    for f in *.deb; do dpkg -x "$f" "$D/q"; done
fi
cd "$D"
rm -rf -- "$D/deb"
export PATH="$D/q/usr/bin:$PATH" LD_LIBRARY_PATH="$D/q/usr/lib/x86_64-linux-gnu"
# the binary that runs is a copy inside the folder, so the cleanup knows it by its path
mkdir -p "$D/q/usr/bin"
[ -x "$D/q/usr/bin/qemu-system-x86_64" ] || cp "$(command -v qemu-system-x86_64)" "$D/q/usr/bin/qemu-system-x86_64"
FIRMWARE=()
for dir in "$D/q/usr/share/qemu" "$D/q/usr/share/seabios"; do
    if [ -d "$dir" ]; then FIRMWARE+=(-L "$dir"); fi
done

if [ -n "$IMPORT" ]; then
    cp --sparse=always "$IMPORT/disk.qcow2" disk.qcow2
    cp "$IMPORT/seed.iso" seed.iso
    # a disk that points at another file would have QEMU read this machine's files into the guest
    refers=$(timeout 60 qemu-img info -f qcow2 --output=json disk.qcow2) || refuse "cannot read what the imported disk refers to"
    if grep -qE '"(backing-filename|data-file)"' <<<"$refers"; then refuse "the imported disk refers to another file"; fi
else
    # downloads go into an empty folder of their own
    mkdir "$D/img"
    cd "$D/img"
    curl -fsSL --max-filesize $((2 * 1073741824)) -O "$IMG/$NAME" -O "$IMG/SHA256SUMS" -O "$IMG/SHA256SUMS.gpg"
    keyring=/usr/share/keyrings/ubuntu-cloudimage-keyring.gpg
    if [ -e "$keyring" ]; then
        gpgv --keyring "$keyring" SHA256SUMS.gpg SHA256SUMS 2>/dev/null
        echo "testvm: image checksums are signed by Ubuntu"
    else
        echo "testvm: no Ubuntu image keyring here, the checksum list is trusted over HTTPS only"
    fi
    grep " \*$NAME\$" SHA256SUMS | sha256sum -c --quiet
    cd "$D"
    qemu-img convert -O qcow2 "img/$NAME" disk.qcow2
    qemu-img resize -q disk.qcow2 "${DISK_GIB}G"
fi
qemu-img info -f qcow2 --output=json disk.qcow2 | grep -q "\"virtual-size\": $((DISK_GIB * 1073741824))[,}]*$" || refuse "the guest disk is not $DISK_GIB GiB"

if [ -n "$KEY" ]; then
    cp "$KEY" key
    cp "$KEY.pub" key.pub
    chmod 600 key
else
    ssh-keygen -q -t ed25519 -N '' -f key
fi
if [ -z "$IMPORT" ]; then
    printf '#cloud-config\nssh_authorized_keys:\n  - %s\n' "$(cat key.pub)" >user-data
    printf 'instance-id: testvm\nlocal-hostname: testvm\n' >meta-data
    genisoimage -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data
fi

if [ -w /dev/kvm ]; then ACCEL=(-accel kvm -cpu host); echo "testvm: KVM"; else ACCEL=(-accel tcg -cpu max); echo "testvm: no KVM here, the guest is EMULATED"; fi
PORT=$((20000 + RANDOM % 20000))
"$D/q/usr/bin/qemu-system-x86_64" "${FIRMWARE[@]}" -nodefaults "${ACCEL[@]}" -smp "$CPUS" -m "$MEM" -display none -monitor none \
    -drive file="$D/disk.qcow2",format=qcow2,if=virtio,discard=unmap -drive file="$D/seed.iso",if=virtio,format=raw,readonly=on \
    -serial stdio </dev/null > >(exec stdbuf -o0 head -c 8388608 >"$D/serial.log" 9>&-) \
    -netdev user,id=n0,hostfwd=tcp:127.0.0.1:$PORT-:22 -device virtio-net-pci,netdev=n0,romfile= 9>&- &
QPID=$!

# the watch: past the folder's cap, or with the reserve gone, the VM is killed and the job fails
(
    while sleep 5; do
        over=
        used=$(du -sk "$D" 2>/dev/null | cut -f1) || true    # a file that vanishes mid-count fails du, the total still counts
        [ -n "$used" ] && [ "$used" -le $((TOTAL_GIB * 1048576)) ] || over="the run's folder passed $TOTAL_GIB GiB or cannot be measured"
        for place in "${ROOMS[@]}"; do
            free=$(free_kib "$place") || free=
            [ -n "$free" ] && [ "$free" -ge $((RESERVE_GIB * 1048576)) ] || over="less than $RESERVE_GIB GiB free on $place"
        done
        # with the drive gone and its folder left, df answers for the Linux disk instead
        if [ -n "$DRIVE" ]; then
            drives=$(drive_mounts) && grep -qxF -- "$DRIVE" <<<"$drives" || over="the mount table no longer lists $BACKING as the Windows drive it was"
        fi
        [ -z "$over" ] && continue
        echo "testvm: DISK LIMIT: $over; killing the VM" >&2
        if ours; then kill "$QPID"; fi
        break
    done
) 9>&- &
WPID=$!

# no file of this user's, no agent and no other key has a say in the connection to the guest
S() { ssh -F /dev/null -i "$D/key" -p "$PORT" -o IdentitiesOnly=yes -o ForwardAgent=no -o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15 -o StrictHostKeyChecking=no -o UserKnownHostsFile="$D/known" -o LogLevel=ERROR ubuntu@127.0.0.1 "$@"; }
up() {
    for _ in $(seq 150); do
        S true 2>/dev/null && return 0
        ours || break
        sleep 2
    done
    echo "testvm: the guest did not come up"
    tail -30 "$D/serial.log"
    return 1
}
boot_id() { S cat /proc/sys/kernel/random/boot_id; }
run_job() { S "sudo bash /var/tmp/repo/$(printf %q "$JOB") $1"; }
up
S 'cloud-init status --wait >/dev/null 2>&1 || true; sudo rm -rf /var/tmp/repo; mkdir /var/tmp/repo'
git -C "$REPO" ls-files -z | tar -C "$REPO" --no-recursion --null --verbatim-files-from -T - -cf - | S 'tar -C /var/tmp/repo -xf -'

rc=0
if [ -z "$IMPORT" ]; then
    S 'cat >/var/tmp/image.img' <"$D/img/$NAME"
    rm -rf -- "$D/img"
    phase=1
    while :; do
        rc=0
        run_job "$phase" || rc=$?
        [ "$rc" = 100 ] || break
        before=$(boot_id)
        S 'sudo systemctl reboot' || true
        now=
        for _ in $(seq 120); do
            sleep 2
            now=$(boot_id 2>/dev/null || true)
            if [ -n "$now" ] && [ "$now" != "$before" ]; then break; fi
        done
        [ -n "$now" ] && [ "$now" != "$before" ] || { echo "testvm: the guest did not reboot"; exit 1; }
        echo "testvm: guest rebooted"
        phase=$((phase + 1))
    done
fi

if [ "$rc" = 0 ] && [ -n "$HOLD" ]; then
    echo "testvm: holding until $HOLD appears; the guest answers on port $PORT of the loopback address, key $D/key"
    until [ -e "$HOLD" ]; do
        ours || { echo "testvm: the guest is gone"; exit 1; }
        sleep 5
    done
fi
if [ "$rc" = 0 ] && { [ -n "$HOLD" ] || [ -n "$IMPORT" ]; }; then run_job verify || rc=$?; fi

if [ "$rc" = 0 ] && [ -n "$EXPORT" ]; then
    S 'sudo systemctl poweroff' >/dev/null 2>&1 || true
    for _ in $(seq 150); do
        ours || break
        sleep 2
    done
    if ours; then echo "testvm: the guest did not power off"; exit 1; fi
    wait "$QPID" || true
    mkdir -p "$EXPORT"
    EXPORTING=1
    qemu-img convert -f qcow2 -O qcow2 disk.qcow2 "$EXPORT/disk.qcow2"
    cp seed.iso "$EXPORT/seed.iso"
    printf 'cpus=%s\nmem=%s\ndisk_gib=%s\n' "$CPUS" "$MEM" "$DISK_GIB" >"$EXPORT/vm.def"
    (cd "$EXPORT" && sha256sum disk.qcow2 seed.iso vm.def >SHA256SUMS)
    EXPORTING=
    echo "testvm: exported to $EXPORT"
fi
echo "testvm: job rc=$rc"
exit "$rc"
