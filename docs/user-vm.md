# A virtual machine for one user

`vm/create.py` makes, rebuilds, removes and takes in a moved virtual machine for one user on a libvirt host, and `vm/datadisk.py`, beside it,
backs its data disk up and restores it. The guest is Ubuntu Server 26.04
(the official cloud image, set up on first boot by cloud-init). Without `--apply` every command prints its plan, each file it would
write included, and changes nothing. The plan of a `create` or an `adopt` asks libvirt and systemd what they hold, so it needs both.

```
sudo vm/create.py create  NAME --image IMG --server IP:PORT --server-name HOST --maint-key KEY.pub [--account USER] [--no-keys | [--signins DIR] [--restore-from DIR]] [--apply]
sudo vm/create.py rebuild NAME --image IMG [--shutdown-wait SECONDS] [--signins DIR] [--apply]
sudo vm/create.py remove  NAME [--moved] [--apply]
sudo vm/create.py adopt   NAME [--apply]
```

`--server` is the one address and port the guest may reach besides the internet. `--server-name` is the name the guest resolves
to that address. `--cpus`, `--memory` (MiB), `--os-disk` and `--data-disk` (GiB) size it; the default is 2, 4096, 20 and 20.
A VM of 4 CPUs, 8 GB and 100 GB is `--cpus 4 --memory 8192 --os-disk 30 --data-disk 70`.

## What the VM holds

- Two disks. The system disk is made from the image and can be made again (`rebuild`). The data disk is mounted at `/home` and
  holds the user's state; `rebuild` never writes it and refuses to run without it. `remove` deletes the system disk and keeps the data disk
  ("Removing a VM" below).
- The disks and the keys are root's alone on the host (mode 600). While the VM runs, libvirt hands the disks to the hypervisor's account;
  once it is off, however it stopped, they are root's again ("A stopped VM's disks" below).
- `rebuild` asks a running guest to shut down and waits (180 seconds, `--shutdown-wait`). A guest that does not stop is left
  running and nothing is rebuilt; `virsh destroy` cuts it off, losing what it has not written yet, and is yours to run.
  A guest that `virsh managedsave` has put away with its memory is not rebuilt either: it would go on from that memory over a new disk.
- No command starts a guest unless the unit with its rules is active and their table is loaded (`nft list tables`; the unit stays
  active after a flush of the ruleset, below). `create` and `adopt` ask before the guest is first started; `rebuild` asks before it
  touches the guest and again before it starts it. The check reads that the table is there, not what is in it, and a flush after the
  start is not seen. A `virsh start` by hand checks neither.
- One command that changes a host runs at a time (`/etc/stackshot-vm/lock`); a second one is refused.
- A command that fails, is missing or does not answer says nothing about the VM ("What a failure means" below).
- The data disk is formatted once, by `create` on the host, before the guest first starts. Nothing formats it after that: the guest
  only mounts it, by its label. A disk without that filesystem is left as it is, cloud-init ends with an error, and `/home` is not
  the data disk until someone repairs or replaces it.
- Two accounts. The one that runs everything has no sudo and no SSH key. It is `member`, or the name `create --account` gave, which is
  kept in `vm.json` for `rebuild` and `adopt`; `default`, `root`, `maint` and the names of the system's own accounts and groups are refused.
  `maint` takes the operator's SSH key and has sudo.
- Its own TLS certificate and relay key, in `/etc/stackshot-vm/` in the guest (readable by the account that runs everything). The host keeps them in
  `/var/lib/stackshot-vm/NAME/`, mode 600, for the relay that pins the certificate.
  `create --no-keys` makes neither, on the host or in the guest, for a VM that serves no listener; `rebuild` and `adopt` keep that.
  `--no-keys` cannot be combined with `--restore-from`: a copy can hold credential files, and `create` refuses the pair.
  A VM made with `--no-keys` takes no sign-ins either: `create` and `rebuild` refuse `--signins` for it.
- A fixed address on a private network of its own. The host runs no DHCP or DNS for it; the guest asks public resolvers: 1.1.1.1,
  9.9.9.9 and 8.8.8.8, or the ones `create --dns` names. A VM recorded with exactly the first two, the former default, gets all three
  at its next `rebuild`; a running guest keeps what it has until then.
- The programs the agents run on, installed by the first boot of each system disk, so a `rebuild` installs them again: `tmux`, `python3`,
  `git`, `caddy` and `ttyd` from Ubuntu's archive; `claude` from Anthropic's apt repository at a pinned version, its signing key checked
  by SHA-256; `uv` from its release archive, checked by SHA-256. No install script of another party runs. The same first boot turns
  off the services the `caddy` and `ttyd` packages start and, after the installs, turns lingering on for the account, so that no unit of the
  account starts at boot without `claude` and `uv`. A failed download leaves cloud-init in
  error (`/var/log/cloud-init-output.log`), and `vm/start.py` names what is missing.

## The VM's sign-ins

A VM gets a machine token and two agent keys of its own, all held to one member (`vm/keys.py`). The board's host and the VM's host
have no way into each other: whoever runs them carries one folder across.

1. On the board's host, with that board's config (`STACKSHOT_CONFIG`). VM is the VM's name; `--url` is the board's address as the
   guest and the VM's host both reach it.

   ```
   python3 vm/keys.py issue --machine VM --member NAME --front A --back B --url URL --bundle DIR
   ```

   `--front` and `--back` are the member's two agents. The board's config needs `[agent_keys] mode` set to `"observe"` or
   `"enforce"` ([Agent keys](configuration-integrations.md#agent-keys-agent_keys-mode)). A new board has it `"off"`, and
   `issue` refuses with `[agent_keys] mode is off here`.

2. Carry DIR to the VM's host as the secret it is, its modes kept (folders 700, files 600), and delete the copy on the board's host.
3. `sudo vm/create.py create VM ... --signins DIR --apply` (or `rebuild`). Before anything is changed it asks the board whether the
   token is live, is this VM's and is held to a member's own; a folder that holds anything else than the token, the address and two
   keys is refused. The guest gets them in `/etc/stackshot-vm/signins/` (`client.token`, `client.url`, `agent-keys/AGENT.key`),
   readable by the account that runs everything, and DIR is deleted. A command that fails leaves DIR: run it again, or end them.
   The two keys are not asked about: a board takes a key only at its MCP sign-in, which not every board serves, so the VM's host
   has nothing to ask. A key that is dead, or was put into DIR from elsewhere, shows only in the guest.
   In the guest, `vm/agents.py` takes the two agent keys to the account ("The member's two agents" below). Nothing here installs the
   token or the address there.

The VM's host keeps the token and the address beside `vm.json` (root, mode 600). The seed image and `user-data` there hold the
token and the keys, mode 600: `user-data` is root's, and so is the seed while the guest is off, but while it runs libvirt gives the
seed to the hypervisor's account (below). To end the sign-ins, on the board's host: `python3 vm/keys.py revoke --machine VM`.
The two keys work only while the VM's token is on the board's record, so `client.py revoke` or a `mint --rotate` of it stops them too.
A key issued again by hand (`agent_keys.py issue`) stays tied to that token, and once the token is ended none is issued until
`agent_keys.py revoke AGENT`.
A `vm-held` key already in use, with no VM on record, can be given its canvas writes without a new key: `agent_keys.py tie AGENT --vm MACHINE --apply`, and back with `tie AGENT --off --apply`
([the key store](configuration-integrations.md#agent-keys-the-key-store)).

- `remove` and `rebuild` go on only once the board refuses the VM's token, so end the sign-ins first. A board that does not answer,
  or answers anything else, is no refusal, and neither is a board that cannot read its token record. The board calls a token ended only
  when it got a `Bearer` value of the exact shape `client.py mint` makes and its record holds no such token. So a proxy that drops the
  header, cuts the token, adds to it or sends another scheme ends nothing; one that puts another token of that shape in its place is
  not told from an ended token. If that board is gone for good, delete `client.token` and `client.url` in the VM's folder.
- A rebuild keeps the data disk, and with it whatever copies of the old sign-ins the account holds: they are dead once ended. For new
  ones, run `issue` again after `revoke` and give the folder to `rebuild --signins`.
- A VM that moved to another host keeps its sign-ins: remove the copy left behind with `remove --moved`, which asks nothing.
- A VM that was given sign-ins by hand is not checked: end them yourself when it goes.

## The member's two agents

A member's board has two agents, `NAME-cos` (front) and `NAME-cos-back`, which run in the member's VM on the member's own Claude
sign-in. The two keys are issued for those names (`--front NAME-cos --back NAME-cos-back` above). `vm/keys.py issue` refuses a
name that this board does not hold as the member's: a board whose record only names its front and back agents holds the front and
not the back, unless the members file lists both under the member's `agents`.

In the guest, as the account that runs everything:

```
git clone https://github.com/howardpark-ai/stackshot ~/stackshot
claude auth login --claudeai
python3 ~/stackshot/vm/agents.py --board NAME
python3 ~/stackshot/vm/start.py --board NAME --email ADDRESS --origin https://HOST
```

The account has no SSH key: `maint` reaches it with `sudo -u ACCOUNT -i`.

`vm/agents.py` makes `~/cos/front` and `~/cos/back` and puts the two keys in `<XDG state>/salamander/agent-keys/`, mode 600, where
salamander reads placed keys. It refuses, with nothing written, until `claude auth status` reports a claude.ai login, and when the
sign-ins hold other keys than these two. Run it again after a `rebuild` with new sign-ins. It prints the signed-in account's address
when `claude` gives one (check that it is yours), then the `vm/start.py` command to run next. It starts no agent.

It also refuses while one of these variables is set, in its own environment or in the `env` block of a settings file it checks:
any `ANTHROPIC_*` or `CLAUDE_CODE_USE_*`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`, `CLAUDE_CONFIG_DIR`,
`CLAUDE_SECURESTORAGE_CONFIG_DIR`, `CLAUDE_CODE_CUSTOM_OAUTH_URL`, `CLAUDE_CODE_HOST_CREDS_FILE`, or any `*_FILE_DESCRIPTOR`. It
refuses a checked file that names an `apiKeyHelper` or cannot be read as JSON, and one that holds a stored API key
(`primaryApiKey`): Claude Code fetches managed settings with that key even on a claude.ai login, and `claude auth login --claudeai`
removes it. The files checked are `~/.claude.json`, `~/.claude/.config.json` (read in place of the first when it is there),
`~/.claude/settings.json`, `~/.claude/remote-settings.json` (the copy of the settings managed from the claude.ai console),
`.claude/settings.json` and `.claude/settings.local.json` in `~/cos/front` and `~/cos/back` and at the root of any git repository
either is in (for a worktree, in its main checkout too), and `managed-settings.json` and
`managed-settings.d/*.json` in `/etc/claude-code`. It checks only at the time it runs: not a variable that a later shell or a
service file sets, a later change to those files, or console settings that are not yet in that copy.

### Starting them

`vm/start.py` takes the two values the VM cannot know: `--email`, the member's address, the only one the VM's web page lets in, and
`--origin`, the address the member's browser opens. It refuses, with nothing changed, without either, without a claude.ai sign-in,
before `vm/agents.py` has run, or while a program, the `~/stackshot` checkout or one of the VM's files is missing. Then:

1. `stackshot client install` with the board's address and the VM's token, read from its file. A puller that cannot be installed
   stops the step here, with the installer's lines in the log.
2. salamander, cloned to `~/salamander` at the commit `vm/start.py` names when it is not there, and its `contrib/member/install.sh`.
   From then on salamander's daily timer moves that checkout forward.
3. salamander's `tmux.service` and `sala-restore.service`, turned on so that the sessions come back after a restart.
4. `sala spawn NAME-cos` and `sala spawn NAME-cos-back`, each after marking Claude Code's onboarding done and its folder trusted.

It may be run again: an agent whose tmux session is there is not started again. One whose session holds no `claude` of its name (it ended,
or waits at a question) is reported as not up, left as it is, and the exit is not 0: look with `tmux attach -t =NAME-cos`, then answer it,
or end the session and run again. What it ran is in `<XDG state>/stackshot-vm/start.log` (mode 600); no key or token is written there or put
on a command line. The board's record has to name the two as its front and back agents, or `spawn` refuses.

### Paid through Amazon Bedrock

The default is the member's own claude.ai sign-in, and Bedrock is refused. To pay through Amazon Bedrock with the member's own
model-only AWS user instead, whoever sets the VM up first puts that user's key in the account's `~/.aws/credentials` (mode 600),
under a profile whose name does not hold `admin`. Nothing here places, copies or prints it: `vm/create.py --signins` does not carry it.
Then there is no `claude auth login`:

```
python3 ~/stackshot/vm/agents.py --board NAME --bedrock-profile PROFILE --bedrock-region REGION
python3 ~/stackshot/vm/start.py --board NAME --email ADDRESS --origin https://HOST --bedrock-profile PROFILE \
    --bedrock-region REGION --daily-model-usd USD --model-day-start HH:MM+HH:MM
```

Both refuse, with nothing written, while the profile is not in that file, the file is open to other accounts, or one of the
variables above or any `AWS_*` variable is set, and when a checked settings file sets one, names `awsAuthRefresh` or
`awsCredentialExport`, or turns off the daily stop, which is a hook: `disableAllHooks`, `allowManagedHooksOnly`,
`strictPluginOnlyCustomization` when it is `true` or lists `hooks`, and the variables `CLAUDE_CODE_SIMPLE`,
`CLAUDE_CODE_SAFE_MODE` and `CLAUDE_CODE_RESTRICTED`. `vm/start.py` also looks for those three variables in the user service manager's environment and a
running tmux server's, which the agents' panes take theirs from. It does not read shell startup files, and checks only at the
time it runs. The four Bedrock options of `vm/start.py` go together and none has a default. It gives salamander's install
the daily spend stop, writes the profile and region to `~/.config/salamander/config` with `SALA_LANE_FALLBACK_AUTO=off` (so
salamander never moves the agents to a claude.ai lane by itself), and runs `sala lane default bedrock` before
it starts an agent. Run `vm/start.py` from your own shell: salamander refuses the lane command to a Claude session. The salamander checkout must be one whose member install takes the stop without `--node`. An agent that is
already up keeps what it was started on. Give the same options when you run it again.

The daily stop is a guard against a session that runs away, and is no limit on the member. The member holds this account, so they
can edit `~/.claude/settings.json`, take the stop out, or use the AWS key with another program. Only the AWS side bounds that: what
the user may call (model calls only, on the models and regions you allow), an AWS budget with its alerts and actions, service
quotas, and ending the key. salamander's [member install](https://github.com/howardpark-ai/salamander/blob/main/contrib/member/README.md)
says what the stop counts.

#### Going back to the claude.ai sign-in

Running `vm/start.py` again without the Bedrock options does not switch a VM back: the default lane and the daily stop stay. In
your own shell, sign in (`claude auth login --claudeai`), then take the lines `vm/start.py` wrote out of salamander's config and
move the agents and the default lane:

```
sed -i '/^# >>> vm\/start.py bedrock >>>$/,/^# <<< vm\/start.py bedrock <<<$/d' ~/.config/salamander/config
sala lane subscription-1 --all
```

Then run `vm/start.py` without the Bedrock options, and take the stop out by running salamander's install again with the
arguments it has just saved:

```
mapfile -t args < ~/.config/sala-member/install-args
~/salamander/contrib/member/install.sh "${args[@]}" --daily-model-usd off
```

Last, remove the key from `~/.aws/credentials` and end it in AWS.

## A stopped VM's disks

libvirt gives a guest's disks to the hypervisor's account when it starts, and back when it stops. It gives back only what it noted: it notes
nothing for a read-only disk (the seed, which holds the keys and sign-ins), and it drops notes made before the host's last boot. Two files that `create`
and `adopt` write, and `remove` deletes, close both gaps:

| File | Read by | What it does |
|---|---|---|
| `/etc/libvirt/hooks/qemu.d/stackshot-vm-NAME` | libvirt, at each change of any guest | before this VM starts (`prepare`), refuses it without its firewall rules; after it is off (`release`), makes its three disks root's; one line in the journal (`journalctl -t stackshot-vm`) |
| `/etc/tmpfiles.d/stackshot-vm-NAME.conf` | systemd, at boot, before libvirt starts | makes them root's after a power cut, for a VM that is not started again |

Both name the three files in full and follow no symlink. A hook of the host's own, `/etc/libvirt/hooks/qemu` or another file in `qemu.d`, stays as
it is and still runs. `create` and `adopt` refuse if a file is there already under the VM's name. They reload libvirt once, because it
looks for hooks only when it starts or reloads; the reload touches no running guest, and starts a network that is set to autostart and was
stopped by hand.

`remove` deletes a folder only once it is empty and only if this command made it: the state folder, `qemu.d`, and the drop-in folders of
`libvirtd.service` and `virtqemud.service`. It marks each one it makes with the extended attribute `user.stackshot-vm.made`. A folder without
the mark stays, empty or not.

If the hook fails, the VM still counts as off: the journal line then says which disk is not root's, at priority `err`.

## What the guest may reach

The rules are on the host, so nothing inside the guest can change them. They are one nftables table for each VM, loaded by a
systemd unit at boot, before libvirt starts. Each VM depends on its own unit alone: its hook refuses the start when its rules are not loaded,
and libvirt and the other VMs start as usual.

| From the guest | |
|---|---|
| The internet (IPv4) | allowed |
| The server's address and port | allowed |
| The host itself, on any address | refused |
| Private networks, shared address space (RFC 6598, which overlay networks use), link-local, and every network the host was on at create time | refused |
| Another VM | refused |
| IPv6 | refused |

Inwards, one host port is forwarded to the guest's port 8443, for connections from the server's address alone. The rules do not
filter the host's own outbound traffic: any account on the host can reach every port the guest listens on.

The list of the host's own networks is read at create time. If the host later joins a network with public addresses, remove and
create the VM again, or add the range to the set in `firewall.nft` and restart the unit.

### Changing the server address, or letting one VM call another

```
sudo vm/create.py firewall NAME [--server IP:PORT] [--calls VM]... [--called-by VM]... [--no-peers] [--apply]
```

It makes the VM's rules again and loads them; the guest is not restarted. `--server` replaces the one server address. No VM reaches
another until both ends say so: `--calls B` on A lets A's guest call B's port 22 (ssh, nothing else), and `--called-by A` on B lets it in. Each
option replaces its list, one that is not given leaves it as recorded, and `--no-peers` empties both. The way back is the same command
with the old address and `--no-peers`. `remove` refuses a VM that another one still names, and `adopt` refuses a record with peers.
A `--server-name` entry in the guest's `/etc/hosts` is not rewritten.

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

4. A root-owned copy of the two commands, so that what runs as root is not a file an ordinary account can edit. The second reads the first,
   so they sit in one folder:

   ```
   sudo install -d -m 755 /usr/local/lib/stackshot-vm
   sudo install -m 755 vm/create.py vm/datadisk.py /usr/local/lib/stackshot-vm/
   sudo ln -sfn /usr/local/lib/stackshot-vm/create.py /usr/local/sbin/stackshot-vm
   sudo ln -sfn /usr/local/lib/stackshot-vm/datadisk.py /usr/local/sbin/stackshot-vm-data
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
(`ssvmN`) there.

No rules, no network: when the unit with the VM's rules stops, it takes the VM's bridge down first, and it brings the bridge up again after it has
loaded the rules.

- `systemctl restart nftables.service` restarts the unit with it. The guest is off the network for that moment.
- `systemctl reload nftables.service` flushes the whole ruleset (`/etc/nftables.conf` begins with a flush) before the unit reloads its
  rules. In between, the bridge is up **without rules**.
- `systemctl stop nftables.service` stops the unit too, and libvirt, which requires it. A running guest keeps running, cut off, until
  `systemctl start stackshot-vm-NAME-firewall.service`. Start libvirt again too (`systemctl start libvirtd.service`): while it is stopped, a
  shutdown of the host does not shut the guests down but cuts them off.
- Any other command that flushes the whole ruleset leaves the bridge up **without rules** until `systemctl restart
  stackshot-vm-NAME-firewall.service`: `nft flush ruleset` by hand, and the first `systemctl start nftables.service` on a host where it
  was not running, because Ubuntu's `/etc/nftables.conf` begins with a flush.

## What a failure means

Whether a VM, its network or its unit is there is read off the list libvirt gives, or off systemd's answer. A command that exits with an
error, is not installed, or gives no answer (60 seconds for a question, 5 minutes for a change, an hour for the tools that write a disk)
is never taken for "it is gone".

| The command | A question gets no answer | A change fails or hangs |
|---|---|---|
| `create`, `adopt` | refused, nothing is made | what it made is removed again, `adopt` keeping the folder. If the host stops answering during that, the rest stays together, the rules with the guest and the record with both, and the command prints what is still to do; after a `create`, `remove` does it |
| `rebuild` | refused; the guest and both disks stay as they are | before the guest is off: the same. After it: the data disk is as it was, and the same `rebuild` starts over |
| `remove` | refused, nothing is stopped, disabled or deleted | it stops there. The rules go only after libvirt lists neither the VM nor its network, the data disk is moved aside before the folder goes, and the record goes last, so running `remove` again finishes |

A command that is ended by SIGTERM or SIGHUP (a dropped SSH session) or by Ctrl-C counts as failed: a `create` or an `adopt` removes
what it made, as in the table. Further SIGTERM and SIGHUP are ignored while it does. SIGKILL or a power cut leaves no chance to:
after a `create`, `remove` clears what is there; after an `adopt`, `remove` would delete the system disk and the keys too, so clear it by hand
(the VM, its network, its unit with the two drop-ins, and the two files of "A stopped VM's disks").

## The firewall rules

`create` writes them to `/var/lib/stackshot-vm/NAME/firewall.nft` and loads them; nobody types them in. The plan prints the file
with the real values. Below, `N` is the VM's index (1 for a host's first VM), so the bridge is `ssvmN`, the guest `10.231.N.2` and the forwarded port
24000 plus `N`; the server is at 192.0.2.10:443:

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
        iifname != "ssvmN" return
        ct state established,related accept
        ip saddr 10.231.N.2 ip daddr 192.0.2.10 tcp dport 443 accept
        drop
    }
    chain forward {
        type filter hook forward priority filter - 5; policy accept;
        iifname "ssvmN" jump from_guest
        oifname "ssvmN" jump to_guest
    }
    chain from_guest {
        meta nfproto != ipv4 drop
        ip saddr != 10.231.N.2 drop
        ct state established,related accept
        ip daddr 192.0.2.10 tcp dport 443 accept
        ip daddr @blocked4 drop
        accept
    }
    chain to_guest {
        ct state established,related accept
        ip saddr 192.0.2.10 ip daddr 10.231.N.2 tcp dport 8443 ct status dnat accept
        drop
    }
    chain prerouting {
        type nat hook prerouting priority dstnat; policy accept;
        iifname != "ssvmN" ip saddr 192.0.2.10 fib daddr type local tcp dport <24000+N> dnat ip to 10.231.N.2:8443
    }
    chain postrouting {
        type nat hook postrouting priority srcnat; policy accept;
        ip saddr 10.231.N.2 oifname != "ssvmN" masquerade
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
sudo virsh -c qemu:///system domstate NAME --reason # wait for: shut off (shutdown). "(saved)" is a VM put away with its memory: start it, shut it down
sudo virsh -c qemu:///system autostart --disable NAME
sudo sh -c 'umask 077 && tar --sparse -C /var/lib/stackshot-vm -cpf NAME.tar NAME'     # readable by root alone
```

The archive holds the VM's keys and the user's files: carry it as a secret and delete it afterwards. On the new host, after its
setup:

```
sudo install -d -m 755 /var/lib/stackshot-vm
sudo tar --sparse -C /var/lib/stackshot-vm -xpf NAME.tar
sudo stackshot-vm adopt NAME                        # the plan
sudo stackshot-vm adopt NAME --apply
```

`adopt` refuses a VM whose subnet or forwarded port is taken there, a disk that refers to another file, a folder that root does not own or that
others can write, and one that holds anything but plain files. It makes the folder and all in it root's, with the modes `create` sets, whatever the
copy made of them. A failed one leaves the files' content as it was. Remove the old one with `remove` only after the new one answers. Where the VM
was given sign-ins, that is `remove --moved`: they go on with the copy.

To move the data disk alone, onto a new VM with its own system disk and keys: shut the VM down and disable its autostart as above, `backup`
it, carry the copy's folder across, and `create NAME ... --restore-from DIR` on the new host. The copy holds no credential files, so the user
signs in again.

Under WSL the host also needs systemd, nested virtualization and nftables in its kernel, and Windows has to pass the forwarded port
on if the server is to reach it from outside. No move has been run yet, in either direction.

## Backing up and restoring the data disk

```
sudo stackshot-vm-data backup  NAME --to DIR [--apply]      # DIR is made; nothing is ever written over
sudo stackshot-vm-data check   DIR
sudo stackshot-vm-data restore NAME --from DIR [--apply]    # the VM is shut off
sudo stackshot-vm create NAME ... --restore-from DIR [--apply]
```

A copy is a folder, root's alone: `data.qcow2`, the data disk's filesystem (the blocks in use, compressed), and `manifest.json`, which names
the VM, its account and the filesystem, holds each file's size and SHA-256, and lists what was left out. `check` reads all of it back, and
`restore` and `--restore-from` do the same before they use one.

A running guest is paused while its data disk is read, and goes on afterwards, also when the command fails or is told to end. The copy is
therefore as after a power cut: what the guest had not yet written out is not in it. Shut the guest down first for a copy with everything.
The journal is replayed on the copy, the credential files are taken out, and only the blocks still in use are kept, so an earlier or deleted
version of such a file is not in it either. e2fsprogs does this in the file: nothing of the guest's is mounted on the host.

Left out, wherever under `/home` they are:

- `.credentials.json*`, `.claude.json*` (Claude Code's sign-in, the connectors' tokens and settings)
- `client.token`, `client-tokens/*.token`, `agent-keys/` (machine tokens and agents' keys; `vm/keys.py` issues a VM's again)
- in an account's `.config/stackshot/`, stackshot's secrets folder: every file and folder but `*.toml*`, `client.url`, `plugin.json`,
  `test-launcher`, `clean-text-deny`, `frontdoor-members.json`, `translate-names.json`, `locales/`, `boards/` and `jobs/stackshot.toml`. That covers
  `github-tokens.json`, `clients.json`, `keys*.json`, `oauth.env`, `*.key`, `*.token`, `portal/`, `anchor-hub/`, `render-cookie*`
- `.config/stackshot/boards/<name>/secrets/`, whole (a hosted board's own secrets; the rest of the board's folder is kept)
- in any `.config/stackshot/`: `*.token`, `*.key`, `*.password`, `*.env`, `*secret*`, `portal-token`, `notifications-token`, `render-cookie*`
- each file directly in an account's `.cache/stackshot/` (`gh-token`)
- `.gbrain/config.json*`, `.gbrain-owner.json` (a database address, API keys, a token)
- `.config/gh/hosts.yml`, `.config/gws/`, `.config/gcloud/`, `.config/rclone/rclone.conf`, `.codex/auth.json`
- `.aws/credentials`, `.git-credentials`, `.netrc`, `.ssh/id_*`

A link where one of these files or folders is expected stops the backup. A secret anywhere else (a file written to a path of your own with `--out`, say), in a chat's transcript
or a project's `.env`, stays, so carry a copy as a secret.

`restore` takes only a copy of this VM's own disk: the same name, account and filesystem (recorded in the VM's folder, `data.id`, by its
first backup). It writes the new disk beside the present one, compares it with the copy, and renames the present one to
`data-before-restore-N.qcow2`, which stays until someone deletes it. A new VM (a lost host, another host) takes a copy with
`create --restore-from`, which asks for the same name and account and makes a data disk of the copy's size. Which user a name stands for is
yours to keep: do not give a removed user's name to another.

Root reads a copy to check it and again to write the disk, so `restore` and `--restore-from` take one only when no other account can
change it in between: the folder and its files are root's and not writable by others, and every folder above it is root's and not writable
by others (a sticky one such as `/tmp` will do). `backup` checks the folders above the destination before it starts and the finished copy as
`restore` will, and fails on either. A copy carried from another host is
made root's first (`sudo chown -R root:root DIR && sudo chmod -R go-w DIR`).

Where copies go, how long they are kept and a nightly timer are not decided, so none is set up.

## Removing a VM

`remove` deletes the VM, its system disk and its keys. The data disk, and any a restore set aside, move to `/var/lib/stackshot-vm/.kept/NAME/`
(`NAME.2` and so on after that) with a manifest: a copy with the credential files still in it, which `create --restore-from` takes. No command
deletes it. When nothing in it is wanted any more, delete that folder by hand. A VM that was given sign-ins is removed only as "The VM's
sign-ins" says.

A `remove` that was cut off, also between two disks or before the manifest, is finished by running it again: the disks end up in the folder
it had begun, noted in the VM's folder (`keeping`).

## What needs root after setup

| Operation | Root | How |
|---|---|---|
| Start, at boot or after a power cut | none to ask for | the system libvirt autostarts the VM and its network; systemd loads the rules first |
| Create | yes | a setup step. It takes free-form arguments, so it is run by an administrator and never offered as a unit |
| Remove, rebuild, adopt | yes, rarely | an administrator runs `sudo stackshot-vm remove NAME --apply` (or `rebuild`, `adopt`) |
| Backup, restore | yes (they read and write the data disk) | an administrator runs `sudo stackshot-vm-data`; a nightly unit on a timer is not built |

No account needs the `libvirt` group and no session needs sudo.

## Testing it

`tests/run-suite vm` checks the plan, the refusals and the clean-up without a VM, and runs each command once for every way a command it
starts can fail, hang or be missing. `tests/run-suite vm_data` checks the data disk's copies on real ext4 filesystems. `vm/test/testvm.sh JOB.sh` starts a throwaway
VM (4 CPUs, 4 GB, 20 GB, no sudo on the machine that runs it), runs one job inside and removes it. `vm/test/host-job.sh` is the
job that plays the host: two guests, what they reach, a reboot and a power cut, who owns a stopped guest's disks, a rebuild, a move and the removal.

The test VM's disk is capped: a 20 GiB guest disk, at most 21 GiB a file, at most 24 GiB for the whole run, an 8 MiB console log. It
refuses to start (exit 77) unless 64 GiB is free in `/var/tmp` (24 GiB more for each run already up) and, under WSL, on the Windows drive that holds the Linux disk
(the C: drive as the mount table shows it,
or the drive mounted at `TESTVM_BACKING`; `/mnt/c` need not be a drive mount, and a path that is not one is refused): that drive can
be full while Linux shows plenty free. `vm/test/testvm.sh --check JOB.sh` runs only these checks.

```
vm/test/testvm.sh vm/test/host-job.sh
```

| Setting | |
|---|---|
| `TESTVM_CPUS`, `TESTVM_MEM` | the guest's size (4 and `4G`) |
| `TESTVM_MAX` | how many runs may be up at once (1), counted in `TESTVM_ROOT`. Another account's runs are not counted: a run's folder is its owner's alone (mode 700) |
| `TESTVM_ROOT` | the folder the runs' own folders are made and counted in (`/var/tmp`); runs in another folder are not counted |
| `TESTVM_RESERVE_GIB` | free space to keep on top of the runs' 24 GiB (40) |
| `TESTVM_KEY` | an operator's private key file, its `.pub` beside it, instead of a key made for the run |
| `TESTVM_HOLD=FILE` | after the job, stay up until FILE appears, then run `JOB.sh verify` |
| `TESTVM_EXPORT=DIR` | after a passed job, power off and write `disk.qcow2`, `seed.iso`, `vm.def` and `SHA256SUMS` to DIR |
| `TESTVM_IMPORT=DIR` | boot such a folder, sizes from `vm.def`, without downloading an image, and run `JOB.sh verify`; needs `TESTVM_KEY` |

The `verify` step of `host-job.sh` runs on a held or imported VM of a passed run: it makes the two guests again from the image
kept on that disk, checks what they reach and removes them.

### Which firewall applies

The test VM's network is QEMU's user mode, run by an ordinary account, with no rules of its own. A guest there reaches whatever the
machine that runs it reaches: the internet, that machine's LAN and private networks, and its own services, its sshd among them, at
that network's host alias. That is acceptable only for a throwaway guest holding no real credential and no user's data. The script
copies in the files git tracks, never an untracked or ignored one, and refuses a job script git does not track. A VM that holds a
session needs the nftables rules `vm/create.py` writes: it is made with that command, on a libvirt host, never with this script.
