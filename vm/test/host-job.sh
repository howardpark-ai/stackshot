#!/usr/bin/env bash
# The job for vm/test/testvm.sh that plays the VM host: libvirt is installed in the throwaway VM, vm/create.py makes two small
# guests there, and the job checks what they reach, a reboot of the host, a rebuild of a system disk and the removal.
# Every address it uses is a stand-in made here. It changes the machine it runs on, so it refuses to run outside the test VM.
#
#   vm/test/testvm.sh vm/test/host-job.sh      (on any Linux machine with KVM)
set -uo pipefail
[ "$(hostname)" = testvm ] && [ "$(id -u)" = 0 ] || { echo "host-job: run me through vm/test/testvm.sh"; exit 2; }
PHASE=${1:-1}
# anything but a phase number would fall through to the second phase, which removes the guests
[[ "$PHASE" =~ ^[0-9]+$ ]] || { echo "host-job: this job has no verify step"; exit 2; }
REPO=/var/tmp/repo
IMAGE=/var/tmp/image.img
WORK=/var/tmp/host-job
KEY=$WORK/key
CREATE=(python3 "$REPO/vm/create.py")
SERVER=198.51.100.10
SERVER_SIDE=198.51.100.1       # the host's address on the link to the server stand-in
# the two inner guests and their gateways: the first and second VM a host makes
ONE=10.231.1.2 ONE_GW=10.231.1.1
TWO=10.231.2.2 TWO_GW=10.231.2.1
mkdir -p "$WORK/www"
FAILED=$WORK/failed

pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1"; echo "$1" >>"$FAILED"; }
expect() { local want=$1 what=$2; shift 2; if "$@" >/dev/null 2>&1; then got=0; else got=1; fi
    if [ "$want" = ok ] && [ $got = 0 ]; then pass "$what"; elif [ "$want" = no ] && [ $got = 1 ]; then pass "$what"; else fail "$what"; fi; }
get() { curl -gsS -m 6 -o /dev/null "$1"; }
G() { local ip=$1; shift; ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "maint@$ip" "$@"; }
listen() { systemd-run --quiet --collect --unit="$1" "${@:2}"; }

# networks the guests must not reach (and the server's), each a network namespace on a link of its own
standins() {
    local name net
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
    local ip=$1 n
    for n in $(seq 90); do G "$ip" true 2>/dev/null && break; sleep 4; done
    G "$ip" 'sudo cloud-init status --wait >/dev/null; sudo cloud-init status --long' >"$WORK/cloud-init.txt" 2>&1
    expect ok "$ip answers SSH and cloud-init ends without an error" grep -q '^status: done' "$WORK/cloud-init.txt"
    grep -q '^errors: \[\]' "$WORK/cloud-init.txt" || cat "$WORK/cloud-init.txt"
}

# in guest 2 a listener, so "the second guest refused" is not an empty port
peer_listener() { G $TWO 'sudo systemctl is-active -q peer || sudo systemd-run --quiet --unit=peer python3 -m http.server 8000 --directory /var/empty'; sleep 2; }
front_listener() { G $ONE 'sudo systemctl is-active -q front || sudo systemd-run --quiet --unit=front --uid=member python3 -m http.server 8443 --directory /var/empty'; sleep 2; }

matrix() {
    local when=$1 g=$ONE main mine
    main=$(ip -j -4 route show default | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["prefsrc"])')
    mine=$(ip -j -6 addr show dev ssvm1 scope link | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["addr_info"][0]["local"])')
    for u in http://$SERVER:9999 http://$ONE_GW:7000 http://$main:7000 http://$SERVER_SIDE:7000 http://192.0.2.10:8000 \
             http://203.0.113.10:8000 http://11.77.0.10:8000 http://$TWO:8000 http://$SERVER:8000; do
        # positive control: the host itself reaches it (but for the one port nothing listens on), so a refusal in the guest is the rules
        [ "$u" = "http://$SERVER:9999" ] || expect ok "$when: control, the host reaches $u" get "$u"
        expect no "$when: guest refused $u" G $g "curl -gsS -m 6 -o /dev/null $u"
    done
    expect no "$when: guest refused SSH on the host" G $g "timeout 6 bash -c '</dev/tcp/$ONE_GW/22'"
    expect no "$when: guest refused the second guest's SSH" G $g "timeout 6 bash -c '</dev/tcp/$TWO/22'"
    expect no "$when: guest refused the host over IPv6 link-local" G $g "curl -gsS -m 6 -o /dev/null 'http://[$mine%lan0]:7000'"
    expect ok "$when: guest reaches the server's one port" G $g "curl -sS -m 6 -o /dev/null http://$SERVER:8443"
    expect ok "$when: guest reaches the server by name" G $g "curl -sS -m 6 -o /dev/null http://server.test:8443"
    expect ok "$when: guest reaches the internet, by name" G $g "curl -sS -m 20 -o /dev/null https://cloud-images.ubuntu.com/"
    front_listener
    expect ok "$when: the server reaches the guest through the forwarded port" ip netns exec server curl -sS -m 6 -o /dev/null http://$SERVER_SIDE:24001
    expect no "$when: another network refused at the forwarded port" ip netns exec lan curl -sS -m 6 -o /dev/null http://192.0.2.1:24001
    expect no "$when: another network refused at the guest's address" ip netns exec lan curl -sS -m 6 -o /dev/null http://$g:8443
    expect no "$when: the second guest refused at the forwarded port" G $TWO "curl -sS -m 6 -o /dev/null http://$TWO_GW:24001"
}

snapshot() {
    { echo '# domains'; virsh -c qemu:///system list --all --name; echo '# networks'; virsh -c qemu:///system net-list --all --name
      echo '# nft tables'; nft list tables | sort; echo '# links'; ip -br link | awk '{print $1}' | grep -v '^v-' | sort
      echo '# units'; find /etc/systemd/system | sort; echo '# state'; find /var/lib/stackshot-vm /var/log/libvirt/qemu 2>/dev/null | sort; }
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
    snapshot >"$WORK/before"
    args=(--image "$IMAGE" --server "$SERVER:8443" --server-name server.test --maint-key "$KEY.pub" --cpus 1 --memory 1024 --os-disk 8 --data-disk 1)
    expect ok "plan mode runs" "${CREATE[@]}" create one "${args[@]}"
    snapshot >"$WORK/planned"
    expect ok "plan mode changed nothing" diff "$WORK/before" "$WORK/planned"
    start=$SECONDS
    for vm in one two; do
        "${CREATE[@]}" create "$vm" "${args[@]}" --apply >"$WORK/create-$vm.log" 2>&1 && pass "create $vm" || { fail "create $vm"; tail -20 "$WORK/create-$vm.log"; finish; }
    done
    expect no "a name in use is refused" "${CREATE[@]}" create one "${args[@]}"
    wait_guest $ONE
    echo "host-job: create to first answer, both guests: $((SECONDS - start)) s (nested, says nothing about a real host)"
    wait_guest $TWO
    echo "host-job: inner guest domain type: $(virsh -c qemu:///system dumpxml one | grep -o "<domain type='[a-z]*'")"
    for f in user-data network-config; do
        type=cloud-config; [ $f = network-config ] && type=network-config
        expect ok "cloud-init schema: $f" cloud-init schema -t "$type" -c "/var/lib/stackshot-vm/one/$f"
    done
    expect ok "/home is the data disk" G $ONE 'findmnt -no LABEL /home | grep -qx stackshot-home'
    expect no "the member account has no sudo" G $ONE 'sudo -u member sudo -n true'
    expect ok "the member account reads its certificate key and relay key" G $ONE 'sudo -u member cat /etc/stackshot-vm/tls.key /etc/stackshot-vm/relay.key'
    expect ok "the guest holds the certificate the host recorded" test "$(G $ONE cat /etc/stackshot-vm/tls.crt | sha256sum)" = "$(sha256sum </var/lib/stackshot-vm/one/tls.crt)"
    expect no "the two guests have different certificates" cmp /var/lib/stackshot-vm/one/tls.crt /var/lib/stackshot-vm/two/tls.crt
    expect ok "marker written in /home" G $ONE 'echo kept | sudo -u member tee ~member/marker; sudo touch /var/lib/maint/on-the-system-disk; sync'
    peer_listener
    matrix "first boot"
    nft delete table inet ssvm_one
    expect ok "control: with the rules gone the guest does reach the host" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    systemctl restart stackshot-vm-one-firewall.service
    sleep 3
    expect no "the rules are back after their unit restarts" G $ONE "curl -sS -m 6 -o /dev/null http://$ONE_GW:7000"
    sync
    exit 100
fi

standins
wait_guest $ONE
wait_guest $TWO
expect ok "after the host's reboot: the rules' unit is active" systemctl is-active stackshot-vm-one-firewall.service
peer_listener
matrix "after reboot"

mv /var/lib/stackshot-vm/one/data.qcow2 "$WORK/data.aside"
expect no "rebuild without the data disk is refused" "${CREATE[@]}" rebuild one --image "$IMAGE" --apply
mv "$WORK/data.aside" /var/lib/stackshot-vm/one/data.qcow2
"${CREATE[@]}" rebuild one --image "$IMAGE" --apply >"$WORK/rebuild.log" 2>&1 && pass "rebuild" || { fail "rebuild"; tail -20 "$WORK/rebuild.log"; }
wait_guest $ONE
expect ok "after rebuild: the system disk is new" G $ONE 'test ! -e /var/lib/maint/on-the-system-disk'
expect ok "after rebuild: the marker in /home survived, still the member's" G $ONE 'test "$(sudo cat ~member/marker)" = kept && test "$(stat -c %U ~member/marker)" = member'
matrix "after rebuild"

for vm in one two; do
    "${CREATE[@]}" remove "$vm" --apply >"$WORK/remove-$vm.log" 2>&1 && pass "remove $vm" || { fail "remove $vm"; tail -20 "$WORK/remove-$vm.log"; }
done
snapshot >"$WORK/after"
# the drop-in folders are the command's own and go with it; anything else that differs is left over
if diff "$WORK/before" "$WORK/after"; then pass "remove leaves the host as before (domains, networks, rules, links, units, disks)"; else fail "remove leaves the host as before"; fi
finish
