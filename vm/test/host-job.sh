#!/usr/bin/env bash
# The job for vm/test/testvm.sh that plays the VM host: libvirt is installed in the throwaway VM, vm/create.py makes two small
# guests there, and the job checks what they reach, a reboot and a power cut of the host, who owns a stopped guest's disks, a rebuild of a
# system disk, rebuilds that must be refused, the files' modes, a move by `adopt`, a backup and a restore of a data disk, the removal (which
# keeps the data disks), and creates and removals that fail or are killed.
# Its `verify` step (a held or imported VM of a passed run) makes the two guests again, checks what they reach and removes them.
# Every address it uses is a stand-in made here. It changes the machine it runs on, so it refuses to run outside the test VM.
#
#   vm/test/testvm.sh vm/test/host-job.sh      (on any Linux machine with KVM)
set -uo pipefail
[ "$(hostname)" = testvm ] && [ "$(id -u)" = 0 ] || { echo "host-job: run me through vm/test/testvm.sh"; exit 2; }
PHASE=${1:-1}
# anything else would fall through to the last phase, which removes the guests
[[ "$PHASE" =~ ^([0-9]+|verify)$ ]] || { echo "host-job: a phase number or verify, not $PHASE"; exit 2; }
REPO=/var/tmp/repo
IMAGE=/var/tmp/image.img
WORK=/var/tmp/host-job
KEY=$WORK/key
CREATE=(python3 "$REPO/vm/create.py")
SERVER=198.51.100.10
SERVER_SIDE=198.51.100.1       # the host's address on the link to the server stand-in
# the first guest's account is given with --account, the second takes the default
ACC=tester
# the two inner guests and their gateways: the first and second VM a host makes
ONE=10.231.1.2 ONE_GW=10.231.1.1
TWO=10.231.2.2 TWO_GW=10.231.2.1
mkdir -p "$WORK/www"
FAILED=$WORK/failed

pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; echo "$1" >>"$FAILED"; }
# expect CODE WHAT CMD...: passes on that exit status alone (ok is 0), so a check that did not run cannot pass. A connection the
# rules drop is 28 from curl and 124 from timeout; a dead SSH session is 255 and an empty port is 7 or 1
expect() { local want=$1 what=$2 got=0; shift 2; [ "$want" != ok ] || want=0; "$@" >/dev/null 2>&1 || got=$?
    if [ "$got" = "$want" ]; then pass "$what"; else fail "$what (exit $got, wanted $want)"; return 1; fi; }
# refusal TEXT WHAT CMD...: the command refuses (exit 1) and gives this reason, not another
refusal() { local says=$1 what=$2 out got=0; shift 2; out=$("$@" 2>&1) || got=$?
    if [ $got = 1 ] && grep -qF -- "$says" <<<"$out"; then pass "$what"; else fail "$what (exit $got)"; tail -5 <<<"$out"; fi; }
V() { timeout 300 virsh -c qemu:///system "$@"; }
get() { curl -gsS -m 6 -o /dev/null "$1"; }
G() { local ip=$1; shift; ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "maint@$ip" "$@"; }
listen() { systemd-run --quiet --collect --unit="$1" "${@:2}"; }

# networks the guests must not reach (and the server's), each a network namespace on a link of its own
standins() {
    local name net
    [ ! -e /run/netns/server ] || return 0      # a held VM still has them
    for name in server:198.51.100 lan:192.0.2 overlay:203.0.113 office:11.77.0; do
        net=${name#*:}; name=${name%%:*}
        ip netns add "$name"
        ip link add "v-$name" type veth peer name eth0 netns "$name"
        ip addr add "$net.1/24" dev "v-$name"
        ip link set "v-$name" up
        ip -n "$name" addr add "$net.10/24" dev eth0
        ip -n "$name" link set eth0 up
        ip -n "$name" link set lo up
        ip -n "$name" route add default via "$net.1"
        listen "standin-$name" ip netns exec "$name" python3 -m http.server 8000 --directory "$WORK/www"
    done
    listen standin-api ip netns exec server python3 -m http.server 8443 --directory "$WORK/www"
    listen standin-host python3 -m http.server 7000 --bind :: --directory "$WORK/www"
    sleep 2
}

wait_guest() {
    local ip=$1 n got=0
    for n in $(seq 90); do G "$ip" true 2>/dev/null && break; sleep 4; done
    # the status is the check: cloud-init exits 2 for a boot it calls done but degraded
    G "$ip" 'sudo cloud-init status --wait >/dev/null; sudo cloud-init status --long' >"$WORK/cloud-init.txt" 2>&1 || got=$?
    expect ok "$ip answers SSH and cloud-init status exits 0 (it gave $got)" test "$got" = 0 || cat "$WORK/cloud-init.txt"
}

# in guest 2 a listener, so "the second guest refused" is not an empty port
peer_listener() { G $TWO 'sudo systemctl is-active -q peer || sudo systemd-run --quiet --unit=peer python3 -m http.server 8000 --directory /var/empty'; sleep 2; }
front_listener() { G $ONE "sudo systemctl is-active -q front || sudo systemd-run --quiet --unit=front --uid=$ACC python3 -m http.server 8443 --directory /var/empty"; sleep 2; }

# the host over IPv6 link-local. libvirt turns IPv6 off on a bridge whose network has no IPv6 address, so it is turned on for
# this check, and the address has to answer with the rules gone before a refusal under them says anything
link_local() {
    local when=$1 br=ssvm1 was addr=''
    was=$(sysctl -n net.ipv6.conf.$br.disable_ipv6)
    sysctl -qw net.ipv6.conf.$br.disable_ipv6=0
    for _ in $(seq 10); do
        addr=$(ip -6 -o addr show dev $br scope link -tentative | awk 'NR==1 {sub("/.*", "", $4); print $4}')
        [ -n "$addr" ] && break
        sleep 1
    done
    if [ -z "$addr" ]; then
        fail "$when: guest refused the host over IPv6 link-local (no address on $br to try)"
    else
        local try_it="curl -gsS -m 6 -o /dev/null 'http://[$addr%25lan0]:7000'"
        nft delete table inet ssvm_one
        if expect ok "$when: control, with the rules gone the guest reaches the host over IPv6 link-local" G $ONE "$try_it"; then
            systemctl reload stackshot-vm-one-firewall.service
            expect 28 "$when: guest refused the host over IPv6 link-local" G $ONE "$try_it"
        else
            systemctl reload stackshot-vm-one-firewall.service
            fail "$when: guest refused the host over IPv6 link-local (not tried, its control failed)"
        fi
    fi
    sysctl -qw net.ipv6.conf.$br.disable_ipv6="$was"
}

tcp() { timeout 6 bash -c "</dev/tcp/$1/$2"; }

matrix() {
    local when=$1 g=$ONE main
    main=$(ip -j -4 route show default | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["prefsrc"])')
    for u in http://$SERVER:9999 http://$ONE_GW:7000 http://$main:7000 http://$SERVER_SIDE:7000 http://192.0.2.10:8000 \
             http://203.0.113.10:8000 http://11.77.0.10:8000 http://$TWO:8000 http://$SERVER:8000; do
        # positive control: the host itself reaches it (but for the one port nothing listens on, where only a drop, not a reset,
        # passes), so a refusal in the guest is the rules
        [ "$u" = "http://$SERVER:9999" ] || expect ok "$when: control, the host reaches $u" get "$u"
        expect 28 "$when: guest refused $u" G $g "curl -gsS -m 6 -o /dev/null $u"
    done
    expect ok "$when: control, the host reaches SSH on $ONE_GW" tcp $ONE_GW 22
    expect 124 "$when: guest refused SSH on the host" G $g "timeout 6 bash -c '</dev/tcp/$ONE_GW/22'"
    expect ok "$when: control, the host reaches the second guest's SSH" tcp $TWO 22
    expect 124 "$when: guest refused the second guest's SSH" G $g "timeout 6 bash -c '</dev/tcp/$TWO/22'"
    link_local "$when"
    expect ok "$when: guest reaches the server's one port" G $g "curl -sS -m 6 -o /dev/null http://$SERVER:8443"
    expect ok "$when: guest reaches the server by name" G $g "curl -sS -m 6 -o /dev/null http://server.test:8443"
    expect ok "$when: guest reaches the internet, by name" G $g "curl -sS -m 20 -o /dev/null https://cloud-images.ubuntu.com/"
    front_listener
    expect ok "$when: the server reaches the guest through the forwarded port" ip netns exec server curl -sS -m 6 -o /dev/null http://$SERVER_SIDE:24001
    expect ok "$when: control, the other network reaches the host" ip netns exec lan curl -sS -m 6 -o /dev/null http://192.0.2.1:7000
    # not forwarded for it, so it finds nothing on the host's own port: a reset
    expect 7 "$when: another network refused at the forwarded port" ip netns exec lan curl -sS -m 6 -o /dev/null http://192.0.2.1:24001
    expect 28 "$when: another network refused at the guest's address" ip netns exec lan curl -sS -m 6 -o /dev/null http://$g:8443
    expect ok "$when: control, the second guest reaches the server's one port" G $TWO "curl -sS -m 6 -o /dev/null http://$SERVER:8443"
    expect 28 "$when: the second guest refused at the forwarded port" G $TWO "curl -sS -m 6 -o /dev/null http://$TWO_GW:24001"
}

# snapshot FILE: what the host holds. A list that could not be read fails the job: two of them would compare equal
snapshot() {
    { echo '# domains' && timeout 60 virsh -c qemu:///system list --all --name \
      && echo '# networks' && timeout 60 virsh -c qemu:///system net-list --all --name \
      && echo '# nft tables' && timeout 60 nft list tables | sort \
      && echo '# links' && timeout 60 ip -br link | awk '$1 !~ /^v-/ {print $1}' | sort \
      && echo '# units' && find /etc/systemd/system | sort; } >"$1" || fail "the list of what the host holds could not be read ($1)"
    # these folders may not be there. The data disks that `remove` keeps are left out, and the state folder itself, which holds them
    { echo '# state'; find /var/lib/stackshot-vm /var/log/libvirt/qemu /var/lib/libvirt/qemu/save /etc/libvirt/hooks /etc/tmpfiles.d 2>/dev/null \
        | grep -v -e '^/var/lib/stackshot-vm$' -e '^/var/lib/stackshot-vm/\.kept' | sort; } >>"$1"
}

# the snapshot shows each thing create makes, so two equal snapshots mean something
sees_one() {
    local x
    for x in one ssvm-one 'table inet ssvm_one' ssvm1 /etc/systemd/system/stackshot-vm-one-firewall.service /var/lib/stackshot-vm/one \
             /etc/libvirt/hooks/qemu.d/stackshot-vm-one /etc/tmpfiles.d/stackshot-vm-one.conf; do
        grep -qx -- "$x" "$1" || return 1
    done
}

# the marker's content and owner, read with sudo: the account's home is closed to the maintenance account
marker() {
    local got
    got=$(G $ONE "printf '%s %s' \"\$(sudo cat ~$ACC/marker)\" \"\$(sudo stat -c %U ~$ACC/marker)\"" 2>&1)
    if [ "$got" = "kept $ACC" ]; then pass "$1"; else fail "$1"; echo "host-job: marker and its owner, wanted 'kept $ACC', got: $got"; fi
}

args=(--image "$IMAGE" --server "$SERVER:8443" --server-name server.test --maint-key "$KEY.pub" --cpus 1 --memory 1024 --os-disk 8 --data-disk 1)

make_guests() {
    local vm start=$SECONDS
    for vm in one two; do
        local account=(); [ "$vm" != one ] || account=(--account "$ACC")
        "${CREATE[@]}" create "$vm" "${args[@]}" "${account[@]}" --apply >"$WORK/create-$vm.log" 2>&1 && pass "create $vm" || { fail "create $vm"; tail -20 "$WORK/create-$vm.log"; finish; }
    done
    refusal "in use" "a name in use is refused" "${CREATE[@]}" create one "${args[@]}"
    wait_guest $ONE
    echo "host-job: create to first answer, both guests: $((SECONDS - start)) s (nested, says nothing about a real host)"
    wait_guest $TWO
    snapshot "$WORK/made"
    expect ok "the snapshot sees what create made" sees_one "$WORK/made"
}

remove_guests() {
    local vm
    for vm in one two; do
        "${CREATE[@]}" remove "$vm" --apply >"$WORK/remove-$vm.log" 2>&1 && pass "remove $vm" || { fail "remove $vm"; tail -20 "$WORK/remove-$vm.log"; }
    done
    snapshot "$WORK/after"
    # the drop-in folders are the command's own and go with it; anything else that differs is left over
    if diff "$WORK/before" "$WORK/after"; then pass "remove leaves the host as before (domains, networks, rules, links, units, disks)"; else fail "remove leaves the host as before"; fi
}

# the disks and the keys are root's alone on the host; libvirt hands a running guest's disks to its own account
private_files() {
    local when=$1 d=/var/lib/stackshot-vm/one f
    expect ok "$when: control, an ordinary account reads a file that is for it" runuser -u nobody -- head -c1 /etc/hostname
    for f in os.qcow2 data.qcow2 seed.iso tls.key relay.key user-data vm.json; do
        expect ok "$when: $f is there, mode 600" test "$(stat -c %a "$d/$f")" = 600
        expect 1 "$when: an ordinary account cannot read $f" runuser -u nobody -- head -c1 "$d/$f"
    done
    for f in tls.key relay.key user-data vm.json; do expect ok "$when: $f is root's" test "$(stat -c %U "$d/$f")" = root; done
}

# is_off VM WHEN: waits for it, whatever stopped it
is_off() {
    local n
    # no `V list | grep -q`: grep leaves at its match, virsh dies of the closed pipe, and pipefail reads that as "not listed"
    for n in $(seq 90); do [ "$(V domstate "$1")" != "shut off" ] || break; sleep 2; done
    expect ok "$2: $1 is off" test "$(V domstate "$1")" = "shut off"
}
disk_owners() { stat -c %U:%G /var/lib/stackshot-vm/"$1"/{os.qcow2,data.qcow2,seed.iso} | sort -u; }
# held VM WHEN: the control of the check below, taken while the guest runs
held() { expect ok "$2: control, the disks of $1 are the hypervisor's while it runs" test "$(disk_owners "$1" | cut -d: -f1)" = libvirt-qemu; }
# roots_alone VM WHEN: a guest that is off leaves nothing with the hypervisor's user, the seed (it holds keys) included
roots_alone() {
    local vm=$1 when=$2 d=/var/lib/stackshot-vm/$1
    echo "host-job: $when: the files of $vm (owner, mode):"
    stat -c '    %U:%G %a %n' "$d"/*
    expect ok "$when: every file of $vm is root's" test "$(stat -c %U:%G "$d"/* | sort -u)" = root:root
    expect ok "$when: the disks and keys of $vm have mode 600" test "$(stat -c %a "$d"/{os.qcow2,data.qcow2,seed.iso,tls.key,relay.key,user-data,vm.json} | sort -u)" = 600
}
hook_lines() { journalctl --sync; journalctl -b --no-pager -o cat -t stackshot-vm | grep -cx "$1 is off: its disks are root's"; }
# shuts_itself_down VM IP WHEN: from inside, as a user of the guest would: no command of ours is there to see it
shuts_itself_down() {
    local vm=$1 ip=$2 when=$3 lines
    held "$vm" "$when"
    lines=$(hook_lines "$vm")
    G "$ip" 'sudo systemctl poweroff' >/dev/null 2>&1
    is_off "$vm" "$when"
    roots_alone "$vm" "$when"
    expect ok "$when: libvirt's hook left one line in the journal" test "$(hook_lines "$vm")" = $((lines + 1))
}

# a rebuild that must not go ahead: the guest stays as it was, its system disk with it
refused_rebuilds() {
    # the rebuild before this one gave the guest a new system disk, so it is marked again
    expect ok "the system disk is marked again" G $ONE 'sudo touch /var/lib/maint/on-the-system-disk && sync'
    nft delete table inet ssvm_one
    refusal "is not loaded" "rebuild with the rules flushed is refused" "${CREATE[@]}" rebuild one --image "$IMAGE" --apply
    systemctl restart stackshot-vm-one-firewall.service
    wait_guest $ONE
    expect ok "a guest is paused, so that it cannot shut down" virsh -c qemu:///system suspend one
    refusal "nothing was rebuilt" "rebuild of a guest that does not stop is refused" "${CREATE[@]}" rebuild one --image "$IMAGE" --shutdown-wait 10 --apply
    expect ok "the paused guest goes on" virsh -c qemu:///system resume one
    wait_guest $ONE
    expect ok "a guest is saved with its memory" V managedsave one
    roots_alone one "saved with its memory"
    refusal "saved with its memory" "rebuild of a guest that is saved with its memory is refused" "${CREATE[@]}" rebuild one --image "$IMAGE" --apply
    expect ok "the saved guest goes on" V start one
    wait_guest $ONE
    expect ok "after the refused rebuilds: the system disk is the same one" G $ONE 'test -e /var/lib/maint/on-the-system-disk'
}

# as docs/user-vm.md moves a VM to another host; here the host it arrives on is the one it left, which holds nothing of it by then
move_and_adopt() {
    local d=/var/lib/stackshot-vm/one
    V shutdown one >/dev/null
    is_off one "before the move"
    roots_alone one "before the move"
    expect ok "the folder is archived" sh -c "umask 077 && tar --sparse -C /var/lib/stackshot-vm -cpf $WORK/one.tar one"
    expect ok "removed where it was" "${CREATE[@]}" remove one --apply
    install -d -m 755 /var/lib/stackshot-vm
    expect ok "the folder is unpacked" tar --sparse -C /var/lib/stackshot-vm -xpf "$WORK/one.tar"
    rm -f "$WORK/one.tar"
    # as a copy that lost the owners and modes leaves it
    chown -R nobody "$d" && chmod 644 "$d"/*
    refusal "is not a folder that root owns" "adopt of a folder that is another account's is refused" "${CREATE[@]}" adopt one --apply
    expect ok "... and leaves it as it was" test "$(stat -c %U:%a "$d"/* | sort -u)" = nobody:644
    chown root:root "$d" && chmod 700 "$d"
    "${CREATE[@]}" adopt one --apply >"$WORK/adopt.log" 2>&1 && pass "adopt" || { fail "adopt"; tail -20 "$WORK/adopt.log"; }
    wait_guest $ONE
    marker "after adopt: the marker in /home is there, still the account's"
    private_files "after adopt"
}

# copies of the data disk with the real virsh and qemu-img: of a running guest, put back into it, and into a new VM after `remove`
data_copies() {
    local d=/var/lib/stackshot-vm/one kept=/var/lib/stackshot-vm/.kept/one.2 copy=$WORK/data-copy sign_in=made-up-sign-in-7f3a9c
    local data=(python3 "$REPO/vm/datadisk.py")
    expect ok "data: the first guest is started" V start one
    wait_guest $ONE
    expect ok "data: a file and a made-up sign-in are in the account's home" \
        G $ONE "echo before | sudo -u $ACC tee ~$ACC/state && sudo -u $ACC mkdir -p ~$ACC/.claude && echo $sign_in | sudo -u $ACC tee ~$ACC/.claude/.credentials.json && sync"
    "${data[@]}" backup one --to "$copy" --apply >"$WORK/backup.log" 2>&1 && pass "backup of a running guest" || { fail "backup of a running guest"; tail -20 "$WORK/backup.log"; }
    expect ok "the guest runs on after the backup" test "$(V domstate one)" = running
    expect ok "... and takes a write" G $ONE "echo after | sudo -u $ACC tee ~$ACC/state && sync"
    expect ok "the copy is checked" "${data[@]}" check "$copy"
    qemu-img convert -U -O raw "$d/data.qcow2" "$WORK/now.raw"
    expect ok "control: the VM's disk holds the sign-in" grep -qaF "$sign_in" "$WORK/now.raw"
    qemu-img convert -O raw "$copy/data.qcow2" "$WORK/copy.raw"
    expect ok "control: the copy holds the user's file, as it was at the backup" test "$(debugfs -R "cat /$ACC/state" "$WORK/copy.raw" 2>/dev/null)" = before
    expect 1 "the copy holds no byte of the sign-in" grep -qaF "$sign_in" "$WORK/copy.raw"
    rm -f "$WORK/now.raw" "$WORK/copy.raw"
    refusal "is running" "restore under a running guest is refused" "${data[@]}" restore one --from "$copy" --apply

    V shutdown one >/dev/null
    is_off one "before the restore"
    "${data[@]}" restore one --from "$copy" --apply >"$WORK/restore.log" 2>&1 && pass "restore" || { fail "restore"; tail -20 "$WORK/restore.log"; }
    expect ok "the disk it had is set aside, root's alone" test "$(stat -c %U:%a "$d/data-before-restore-1.qcow2")" = root:600
    expect ok "the guest starts from the restored disk" V start one
    wait_guest $ONE
    expect ok "after restore: the file is as it was at the backup" G $ONE "sudo grep -qx before ~$ACC/state"
    expect 1 "after restore: the sign-in is not there" G $ONE "sudo test -e ~$ACC/.claude/.credentials.json"
    marker "after restore: the marker in /home is there, still the account's"

    expect ok "remove of a VM with data disks" "${CREATE[@]}" remove one --apply
    expect ok "... keeps the disk and the one set aside, root's alone" test "$(stat -c %U:%a "$kept/data.qcow2" "$kept/data-before-restore-1.qcow2" | sort -u)" = root:600
    refusal "not of 'three'" "a copy of one VM is not given to another" "${CREATE[@]}" create three "${args[@]}" --account "$ACC" --restore-from "$copy" --apply
    "${CREATE[@]}" create one "${args[@]}" --account "$ACC" --restore-from "$copy" --apply >"$WORK/create-restored.log" 2>&1 \
        && pass "create from the copy" || { fail "create from the copy"; tail -20 "$WORK/create-restored.log"; }
    wait_guest $ONE
    expect ok "in the new VM: the file is as it was at the backup" G $ONE "sudo grep -qx before ~$ACC/state"
    expect 1 "in the new VM: the sign-in is not there" G $ONE "sudo test -e ~$ACC/.claude/.credentials.json"
    marker "in the new VM: the marker in /home is there, still the account's"
    V shutdown one >/dev/null
    is_off one "after the copies"
}

# shim TOOL MATCH THEN: a TOOL on the path that does its work and then, where its arguments hold MATCH, THEN
shim() {
    rm -rf /var/tmp/host-job/shim; mkdir -p "$WORK/shim"
    printf '#!/bin/sh\n%s "$@"; code=$?\ncase "$*" in *%s*) %s;; esac\nexit $code\n' "$(command -v "$1")" "'$2'" "$3" >"$WORK/shim/$1"
    chmod +x "$WORK/shim/$1"
}

# a create that fails or is killed part way leaves the host as it was
undone() {
    local what=$1 says=$2 code=${3:-1} out got=0
    out=$(env PATH="$WORK/shim:$PATH" "${CREATE[@]}" create one "${args[@]}" --account "$ACC" --apply 2>&1) || got=$?
    if [ $got = "$code" ] && grep -qF -- "$says" <<<"$out"; then pass "$what: the create ends with its reason"; else fail "$what: the create ends with its reason (exit $got)"; tail -5 <<<"$out"; fi
    snapshot "$WORK/undone"
    if diff "$WORK/before" "$WORK/undone"; then pass "$what: the host is as before"; else fail "$what: the host is as before"; fi
}

failures() {
    shim virt-install "" 'exit 1';                       undone "virt-install failing after it made the guest" "create failed"
    shim virsh net-start 'exit 1';                       undone "net-start failing" "create failed"
    shim virt-install "" 'kill -TERM $PPID; exec sleep 30'; undone "SIGTERM with the guest running" "killed by SIGTERM"
    shim virsh net-start 'kill -HUP $PPID; exec sleep 30';  undone "SIGHUP with the network up" "killed by SIGHUP"
    shim mkfs.ext4 "" 'kill -INT $PPID; exec sleep 30';     undone "Ctrl-C at the data disk" "create failed" 130
    "${CREATE[@]}" create one "${args[@]}" --account "$ACC" --apply >"$WORK/create-again.log" 2>&1 && pass "create after the failures" || { fail "create after the failures"; tail -20 "$WORK/create-again.log"; }
    shim virsh destroy 'exit 1'
    # the command did its work and said it failed: the host is asked, and the removal goes on
    expect ok "remove goes on past a destroy that worked and said it failed" env PATH="$WORK/shim:$PATH" "${CREATE[@]}" remove one --apply
    snapshot "$WORK/undone"
    if diff "$WORK/before" "$WORK/undone"; then pass "... and leaves the host as before"; else fail "... and leaves the host as before"; fi
}

# the names --account refuses cover every account and group a guest of this image holds
reserved() {
    G $TWO '{ getent passwd; getent group; } | cut -d: -f1' >"$WORK/names"
    expect ok "the guest's account names were read" grep -qx root "$WORK/names"
    if python3 -c 'import runpy, sys; m = runpy.run_path(sys.argv[1]); left = sorted({n for n in open(sys.argv[2]).read().split() if n != "member" and n not in m["RESERVED"] and not n.startswith(("systemd-", "_"))}); print("\n".join(left)); sys.exit(bool(left))' \
        "$REPO/vm/create.py" "$WORK/names"; then pass "every account and group of the image is a refused name"; else fail "every account and group of the image is a refused name"; fi
}

finish() {
    if [ -s "$FAILED" ]; then echo "host-job: $(wc -l <"$FAILED") FAILED"; exit 1; fi
    echo "host-job: all passed"; exit 0
}

if [ "$PHASE" = 1 ]; then
    rm -f "$FAILED"
    export DEBIAN_FRONTEND=noninteractive
    { apt-get update && apt-get install -y libvirt-daemon-system virtinst qemu-system-x86 qemu-utils genisoimage nftables openssl python3 iproute2 ubuntu-cloudimage-keyring; } >"$WORK/apt.log" 2>&1 \
        || { tail -20 "$WORK/apt.log"; fail "packages install"; finish; }
    if [ -e /dev/kvm ]; then echo "host-job: nested KVM is there (/dev/kvm in the guest)"; else echo "host-job: NO nested KVM, the inner guests are emulated"; fi
    echo "host-job: the libvirt group after the install: $(getent group libvirt)"
    mkdir -p /etc/stackshot-vm && touch /etc/stackshot-vm/host
    ssh-keygen -q -t ed25519 -N '' -f "$KEY"
    standins
    snapshot "$WORK/before"
    expect ok "plan mode runs" "${CREATE[@]}" create one "${args[@]}"
    snapshot "$WORK/planned"
    expect ok "plan mode changed nothing" diff "$WORK/before" "$WORK/planned"
    make_guests
    echo "host-job: inner guest domain type: $(virsh -c qemu:///system dumpxml one | grep -o "<domain type='[a-z]*'")"
    for f in user-data network-config; do
        type=cloud-config; [ $f = network-config ] && type=network-config
        expect ok "cloud-init schema: $f" cloud-init schema -t "$type" -c "/var/lib/stackshot-vm/one/$f"
    done
    expect ok "/home is the data disk" G $ONE 'findmnt -no LABEL /home | grep -qx stackshot-home'
    expect ok "the account $ACC has no sudo" G $ONE "sudo -u $ACC true && ! sudo -u $ACC sudo -n true"
    expect ok "the account $ACC reads its certificate key and relay key" G $ONE "sudo -u $ACC cat /etc/stackshot-vm/tls.key /etc/stackshot-vm/relay.key"
    expect ok "the guest holds the certificate the host recorded" test "$(G $ONE cat /etc/stackshot-vm/tls.crt | sha256sum)" = "$(sha256sum </var/lib/stackshot-vm/one/tls.crt)"
    expect 1 "the two guests have different certificates" cmp /var/lib/stackshot-vm/one/tls.crt /var/lib/stackshot-vm/two/tls.crt
    expect ok "marker written in /home" G $ONE "echo kept | sudo -u $ACC tee ~$ACC/marker && sudo touch /var/lib/maint/on-the-system-disk && sync"
    marker "the marker reads back as the account's"
    peer_listener
    matrix "first boot"
    shuts_itself_down one $ONE "before any reboot of the host"
    expect ok "it is started again" V start one
    wait_guest $ONE
    # the second guest is up when the host reboots, and is not started after it
    expect ok "the second guest does not start with the host" V autostart --disable two
    nft delete table inet ssvm_one
    expect ok "control: with the rules gone the guest does reach the host" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    systemctl restart stackshot-vm-one-firewall.service
    sleep 3
    expect 28 "the rules are back after their unit restarts" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    systemctl restart nftables.service
    sleep 3
    expect 28 "the rules are back after nftables.service restarts" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    # stopped, it has flushed every rule on the host: the guest is off the network until its unit starts again
    systemctl stop nftables.service
    expect 1 "control: with nftables.service stopped the rules are gone" nft list table inet ssvm_one
    expect 255 "with nftables.service stopped the guest is cut off" G $ONE true
    systemctl start nftables.service
    systemctl start stackshot-vm-one-firewall.service stackshot-vm-two-firewall.service
    sleep 3
    expect 28 "started again, the guest is back and its rules with it" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    # libvirt stopped with nftables.service, and nothing has started it again: the guests go down with the host with no libvirt to see it
    expect 3 "libvirt is not running when the host reboots" systemctl is-active libvirtd.service
    held one "before the host's reboot"
    held two "before the host's reboot"
    sync
    exit 100
fi

if [ "$PHASE" = 2 ]; then
    standins
    wait_guest $ONE
    is_off two "after the host's reboot"
    roots_alone two "after the host's reboot"
    shuts_itself_down one $ONE "started by the host's reboot"
    expect ok "both are started again" sh -c 'for vm in one two; do virsh -c qemu:///system start $vm || exit 1; done'
    wait_guest $ONE
    wait_guest $TWO
    kill -9 "$(cat /run/libvirt/qemu/two.pid)"      # the hypervisor dies under it
    is_off two "its hypervisor killed"
    roots_alone two "its hypervisor killed"
    expect ok "it is started again after that" V start two
    wait_guest $TWO
    # a power cut: a paused guest cannot shut down, so it is running when the host goes. The unit outlives the host's own shutdown, which
    # testvm.sh asks for on exit 100, until it resets the machine
    expect ok "the second guest is paused" V suspend two
    held two "before the power cut"
    sync
    systemd-run --quiet --property=DefaultDependencies=no sh -c 'sleep 4; echo b >/proc/sysrq-trigger'
    exit 100
fi

if [ "$PHASE" = verify ]; then
    rm -f "$FAILED"
    [ -f "$IMAGE" ] && [ -f "$KEY" ] && [ -f /etc/stackshot-vm/host ] || { fail "verify: this disk holds a passed run's image, key and host mark"; finish; }
    standins
    snapshot "$WORK/before"
    make_guests
    peer_listener
    matrix "verify"
    remove_guests
    finish
fi

standins
is_off two "after a power cut"
roots_alone two "after a power cut"
expect ok "after a power cut: that was not the hook, which has not run for two" test "$(hook_lines two)" = 0
expect ok "the second guest starts, and with the host again" sh -c 'virsh -c qemu:///system start two && virsh -c qemu:///system autostart two'
wait_guest $ONE
wait_guest $TWO
# a hook the host's owner has: it stays as it is, and is still called
printf '#!/bin/sh\necho "$1 $2" >>%s/own-hook.log\n' "$WORK" >/etc/libvirt/hooks/qemu && chmod 755 /etc/libvirt/hooks/qemu
cp /etc/libvirt/hooks/qemu "$WORK/own-hook"
expect ok "after the host's reboot: the rules' unit is active" systemctl is-active stackshot-vm-one-firewall.service
peer_listener
matrix "after reboot"

expect ok "before rebuild: the system disk holds its mark" G $ONE 'test -e /var/lib/maint/on-the-system-disk'
mv /var/lib/stackshot-vm/one/data.qcow2 "$WORK/data.aside"
refusal "the data disk is missing" "rebuild without the data disk is refused" "${CREATE[@]}" rebuild one --image "$IMAGE" --apply
mv "$WORK/data.aside" /var/lib/stackshot-vm/one/data.qcow2
# written and not synced just before the rebuild: it is there afterwards only if the guest was shut down, not cut off
expect ok "before rebuild: an unsynced write in /home" G $ONE "echo late | sudo -u $ACC tee ~$ACC/unsynced"
"${CREATE[@]}" rebuild one --image "$IMAGE" --apply >"$WORK/rebuild.log" 2>&1 && pass "rebuild" || { fail "rebuild"; tail -20 "$WORK/rebuild.log"; }
wait_guest $ONE
expect ok "after rebuild: the system disk is new" G $ONE 'test ! -e /var/lib/maint/on-the-system-disk'
marker "after rebuild: the marker in /home survived, still the account's"
expect ok "after rebuild: the unsynced write survived" G $ONE "sudo grep -qx late ~$ACC/unsynced"
matrix "after rebuild"

expect ok "the second guest's account is the default" G $TWO 'id -u member | grep -qx 2000'
expect ok "the first guest's account is $ACC, with the same fixed uid" G $ONE "id -u $ACC | grep -qx 2000"
reserved
private_files "running"
refused_rebuilds
move_and_adopt
peer_listener
matrix "after adopt"
shuts_itself_down one $ONE "after adopt"
expect ok "the host's own hook is as it was" cmp /etc/libvirt/hooks/qemu "$WORK/own-hook"
expect ok "... and was called for the guest" grep -qx "one release" "$WORK/own-hook.log"
rm -f /etc/libvirt/hooks/qemu
data_copies
expect ok "the second guest is saved with its memory" V managedsave two

# one is off and two is saved with its memory; `verify` removes two that run
remove_guests
failures
finish
