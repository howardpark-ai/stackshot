# A virtual machine for one user

`vm/create.py` makes, rebuilds, removes and takes in a moved virtual machine for one user on a libvirt host. The guest is Ubuntu Server 26.04
(the official cloud image, set up on first boot by cloud-init). Without `--apply` every command prints its plan, each file it would
write included, and changes nothing.

```
sudo vm/create.py create  NAME --image IMG --server IP:PORT --server-name HOST --maint-key KEY.pub [--apply]
sudo vm/create.py rebuild NAME --image IMG [--apply]
sudo vm/create.py remove  NAME [--apply]
sudo vm/create.py adopt   NAME [--apply]
```

`--server` is the one address and port the guest may reach besides the internet. `--server-name` is the name the guest resolves
to that address. `--cpus`, `--memory` (MiB), `--os-disk` and `--data-disk` (GiB) size it; the default is 2, 4096, 20 and 20.
A VM of 4 CPUs, 8 GB and 100 GB is `--cpus 4 --memory 8192 --os-disk 30 --data-disk 70`.

`--account NAME` names the account that runs everything (default `member`); `member` below stands for it. `--role sala` sets the VM up
for sala ("A sala VM" below). Both are recorded with the VM, so `rebuild` keeps them.

## What the VM holds

- Two disks. The system disk is made from the image and can be made again (`rebuild`). The data disk is mounted at `/home` and
  holds the user's state; `rebuild` never writes it and refuses to run without it. `remove` deletes both.
- Two accounts. `member` runs everything and has no sudo and no SSH key. `maint` takes the operator's SSH key and has sudo.
- Its own TLS certificate and relay key, in `/etc/stackshot-vm/` in the guest (readable by `member`). The host keeps them in
  `/var/lib/stackshot-vm/NAME/`, mode 600, for the relay that pins the certificate.
- A fixed address on a private network of its own. The host runs no DHCP or DNS for it; the guest asks public resolvers.

## A sala VM

With `--role sala` the first boot installs `tmux python3 git caddy ttyd`, turns off the `caddy` and `ttyd` services those packages start,
and lets the account's units run without a login. Nothing is signed in and no sala is installed. The account does the rest itself:
installs `uv` and `claude`, clones sala to `~/salamander` and runs `contrib/member/install.sh --node` there, with
`--proxy-key-file /etc/stackshot-vm/relay.key --tls-cert /etc/stackshot-vm/tls.crt --tls-key /etc/stackshot-vm/tls.key`; its README says
which of two machines also gets `--home-jobs`. sala then answers on port 8443, the port that is forwarded.

## What the guest may reach

The rules are on the host, so nothing inside the guest can change them. They are one nftables table for each VM, loaded by a
systemd unit at boot. libvirt requires that unit, so a host whose rules did not load starts no VM.

| From the guest | |
|---|---|
| The internet (IPv4) | allowed |
| The server's address and port | allowed |
| The host itself, on any address | refused |
| Private networks, shared address space (192.0.2.0/10, which overlay networks use), link-local, and every network the host was on at create time | refused |
| Another VM | refused |
| IPv6 | refused |

Inwards, one host port is forwarded to the guest's port 8443, for connections from the server's address alone.

The list of the host's own networks is read at create time. If the host later joins a network with public addresses, remove and
create the VM again, or add the range to the set in `firewall.nft` and restart the unit.

## Setting a host up

Once, by whoever administers the machine.

1. Packages:

   ```
   sudo apt-get install -y libvirt-daemon-system virtinst qemu-system-x86 qemu-utils genisoimage nftables openssl python3 iproute2 ubuntu-cloudimage-keyring
   ```

2. On Ubuntu the package install adds accounts of the `sudo` group to the `libvirt` group. That group amounts to root on the
   host, and nothing here needs it. Check `getent group libvirt` and take out each account: `sudo gpasswd -d ACCOUNT libvirt`.

3. IPv4 forwarding, and the mark that this machine may hold VMs:

   ```
   echo 'net.ipv4.ip_forward = 1' | sudo tee /etc/sysctl.d/90-stackshot-vm.conf
   sudo sysctl --system
   sudo install -d -m 755 /etc/stackshot-vm && sudo touch /etc/stackshot-vm/host
   ```

4. A root-owned copy of the command, so that what runs as root is not a file an ordinary account can edit:

   ```
   sudo install -m 755 vm/create.py /usr/local/sbin/stackshot-vm
   ```

5. The image, verified:

   ```
   cd /var/tmp
   curl -fsSLO https://cloud-images.ubuntu.com/resolute/current/resolute-server-cloudimg-amd64.img
   curl -fsSLO https://cloud-images.ubuntu.com/resolute/current/SHA256SUMS
   curl -fsSLO https://cloud-images.ubuntu.com/resolute/current/SHA256SUMS.gpg
   gpgv --keyring /usr/share/keyrings/ubuntu-cloudimage-keyring.gpg SHA256SUMS.gpg SHA256SUMS && sha256sum -c --ignore-missing SHA256SUMS
   ```

6. `sudo stackshot-vm create ...` to read the plan, then the same with `--apply`.

A firewall of the host's own that drops forwarded traffic (ufw, Docker) still drops the guest's: allow the VM's bridge
(`ssvmN`) there. Restarting `nftables.service` restarts the VM's rules with it; any other command that flushes the whole ruleset
removes them until `systemctl restart stackshot-vm-NAME-firewall.service`.

## The firewall rules

`create` writes them to `/var/lib/stackshot-vm/NAME/firewall.nft` and loads them; nobody types them in. The plan prints the file
with the real values. For the first VM on a host (bridge `ssvm1`, guest 198.51.100.2, port 24001) and a server at 192.0.2.10:443:

```
table inet ssvm_user1
delete table inet ssvm_user1
table inet ssvm_user1 {
    set blocked4 {
        type ipv4_addr
        flags interval
        elements = { <the blocked ranges, as the plan prints them> }
    }
    chain input {
        type filter hook input priority filter - 5; policy accept;
        iifname != "ssvm1" return
        ct state established,related accept
        ip saddr 198.51.100.2 ip daddr 192.0.2.10 tcp dport 443 accept
        drop
    }
    chain forward {
        type filter hook forward priority filter - 5; policy accept;
        iifname "ssvm1" jump from_guest
        oifname "ssvm1" jump to_guest
    }
    chain from_guest {
        meta nfproto != ipv4 drop
        ip saddr != 198.51.100.2 drop
        ct state established,related accept
        ip daddr 192.0.2.10 tcp dport 443 accept
        ip daddr @blocked4 drop
        accept
    }
    chain to_guest {
        ct state established,related accept
        ip saddr 192.0.2.10 ip daddr 198.51.100.2 tcp dport 8443 ct status dnat accept
        drop
    }
    chain prerouting {
        type nat hook prerouting priority dstnat; policy accept;
        iifname != "ssvm1" ip saddr 192.0.2.10 fib daddr type local tcp dport 24001 dnat ip to 198.51.100.2:8443
    }
    chain postrouting {
        type nat hook postrouting priority srcnat; policy accept;
        ip saddr 198.51.100.2 oifname != "ssvm1" masquerade
    }
}
```

## Moving a VM to another host

One VM moves whole between two hosts set up as above, a plain Linux one or Ubuntu under WSL, because nothing in its folder names
the host it was made on:

- The disks are standalone QCOW2 files with no backing file. Their sizes are fixed at create; the new host needs that much room.
- The network is `ssvm-NAME` on every host, on the bridge `ssvmN` and the subnet 10.231.N.0/24 recorded in `vm.json`.
- The domain is defined again on the new host, so it takes that host's machine type and CPU instead of the old one's.
- The firewall rules are written again on the new host, from that host's own networks.

On the old host, stop the VM and keep it from starting again, so that two copies never run:

```
sudo virsh -c qemu:///system shutdown NAME
sudo virsh -c qemu:///system domstate NAME          # wait for: shut off
sudo virsh -c qemu:///system autostart --disable NAME
sudo tar --sparse -C /var/lib/stackshot-vm -cpf NAME.tar NAME
```

The archive holds the VM's keys and the user's files: carry it as a secret and delete it afterwards. On the new host, after its
setup:

```
sudo install -d -m 755 /var/lib/stackshot-vm
sudo tar --sparse -C /var/lib/stackshot-vm -xpf NAME.tar
sudo stackshot-vm adopt NAME                        # the plan
sudo stackshot-vm adopt NAME --apply
```

`adopt` refuses a VM whose subnet or forwarded port is taken there, and a failed one leaves the folder as it was. Remove the old
one with `remove` only after the new one answers: `remove` deletes both disks.

Under WSL the host also needs systemd, nested virtualization and nftables in its kernel, and Windows has to pass the forwarded port
on if the server is to reach it from outside. No move has been run yet, in either direction.

## What needs root after setup

| Operation | Root | How |
|---|---|---|
| Start, at boot or after a power cut | none to ask for | the system libvirt autostarts the VM and its network; systemd loads the rules first |
| Create | yes | a setup step. It takes free-form arguments, so it is run by an administrator and never offered as a unit |
| Remove, rebuild, adopt | yes, rarely | an administrator runs `sudo stackshot-vm remove NAME --apply` (or `rebuild`, `adopt`) |
| Backup | yes (it reads the data disk) | not built yet; meant as a fixed root unit on a timer that takes no input |

No account needs the `libvirt` group and no session needs sudo.

## Testing it

`tests/run-suite vm` checks the plan, the refusals and the clean-up without a VM. `vm/test/testvm.sh JOB.sh` starts a throwaway
VM (4 CPUs, 4 GB, 20 GB, no sudo on the machine that runs it), runs one job inside and removes it. `vm/test/host-job.sh` is the
job that plays the host: two guests, what they reach, a reboot, a rebuild and the removal.

The test VM's disk is capped: a 20 GiB guest disk, at most 21 GiB a file, at most 24 GiB for the whole run, an 8 MiB console log. It
refuses to start (exit 77) unless 64 GiB is free in `/var/tmp` (24 GiB more for each run already up) and, under WSL, on the Windows drive that holds the Linux disk
(`/mnt/c`, or `TESTVM_BACKING`): that drive can be full while Linux shows plenty free. `vm/test/testvm.sh --check JOB.sh` runs only
these checks.

```
vm/test/testvm.sh vm/test/host-job.sh
```

| Setting | |
|---|---|
| `TESTVM_CPUS`, `TESTVM_MEM` | the guest's size (4 and `4G`) |
| `TESTVM_MAX` | how many runs may be up on the machine at once (1) |
| `TESTVM_RESERVE_GIB` | free space to keep on top of the runs' 24 GiB (40) |
| `TESTVM_KEY` | an operator's private key file, its `.pub` beside it, instead of a key made for the run |
| `TESTVM_HOLD=FILE` | after the job, stay up until FILE appears, then run `JOB.sh verify` |
| `TESTVM_EXPORT=DIR` | after a passed job, power off and write `disk.qcow2`, `seed.iso`, `vm.def` and `SHA256SUMS` to DIR |
| `TESTVM_IMPORT=DIR` | boot such a folder, sizes from `vm.def`, without downloading an image, and run `JOB.sh verify`; needs `TESTVM_KEY` |

`host-job.sh` has no `verify` step, so hold and import are for jobs that have one.

### Which firewall applies

The test VM's network is QEMU's user mode, run by an ordinary account, with no rules of its own. In that mode a guest reaches the
services of the machine that runs it at 203.0.113.2, its sshd at 203.0.113.2:22 among them. That is acceptable only for a throwaway guest
holding repository code and made-up data. A VM that holds a session needs the nftables rules `vm/create.py` writes: it is made with
that command, on a libvirt host, never with this script.
