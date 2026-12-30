# CI runners in single-job VMs

Self-hosted GitHub Actions runners, each job in a KVM guest made for it and deleted when it ends (`tools/ci_vm/`). A host holds no
GitHub sign-in or token, and a job gets no key. Standard library only, Python 3.11 or later. **Nothing here has run on a real host yet**:
*What only a real host can show*, at the end, lists what is untried.

## What a job gets

- A fresh guest from the current image: Ubuntu with git, gh, jq, a C toolchain, Python, Node.js, PostgreSQL (installed, not running),
  tmux, qemu-utils and strace, and the runner. It runs as the user `runner`, which has no sudo.
- A public IPv4 connection with public DNS. No DHCP, no IPv6, no way to the host, to another guest or to a private, shared (tailnet),
  link-local or linked network. Another firewall on the host that drops forwarded packets cuts the guests off too.
- No shared folder, host device or graphics. Disk, seed and console are deleted with the guest.
- A job-started hook runs before the first step. It lets through only a listed repository's own code: it refuses a pull request from a
  fork, a `workflow_run` started by a fork, a comment on a pull request, and anything it cannot read. A refused job's hook never returns,
  because a failed hook would still let the job's `always()` and `failure()` steps run. Root inside the guest powers it off at once, and
  GitHub shows a failed job whose runner stopped answering.

## The spool, and minting

`tools/ci_vm/mint.py` runs where `gh` is signed in, never on a runner host. On each pass it asks every host for `spool-state`; where there
is a free slot and a proven image of the checkout's job scripts with a fresh proof, it asks GitHub for one just-in-time runner config per
free slot and pipes each to the host's `spool-put`. The host keeps each as one file (its folder 0700, the file 0600), at most one a slot,
deletes it when read, and deletes one unused after an hour.

- **The right it needs:** the organization permission "Self-hosted runners: write" (fine-grained token) or the `admin:org` scope
  (classic). No repository administration.
- **The runner group** must be limited to the listed repositories (organization settings, Actions, Runner groups), and must allow public
  repositories if one of them is public. Its number is `runner_group_id`.
- **Labels** on each runner: the host's own, `pair-<12 hex>` (the job scripts the image holds, read from inside a proof guest) and
  `checked-<yyyymmddThhmm>` (when it was proven, in Coordinated Universal Time). They are the host's own report. A reader finds them at
  `GET orgs/{org}/actions/runners`.
- **Age:** nothing is minted on a proof older than 30 hours (`max_proof_age_hours`).
- **The ssh account** `mint.py` uses runs the host's commands as root through `sudo -n`: guard its key as you would root's, and allow it
  no more than the two command lines it runs, written out in full (`... --config /etc/ci-vm/config.toml spool-state` and the same with
  `spool-put`). No wildcard: a second `--config` would win over the first, and `setup --apply` writes units as root.

Copy `tools/ci_vm/mint.example.toml`, edit it, and run it from a timer, for example:

```
* * * * * /usr/bin/python3 /opt/stackshot/tools/ci_vm/mint.py --config /etc/ci-vm/mint.toml
```

## The reviewed pair

`guest/job_started.sh` and `guest/run_one_job.sh` decide what may run and how a guest ends. Their digest is the first 12 hex digits of the
SHA-256 of the first file followed by the second; a runner carries it as `pair-<digest>`. Changing either file stops new runners on every
host until that host has built and proven a new image. The image also holds the config's repository list, and the pair proof compares it
byte for byte, so a changed list needs a new image too.

## A Linux host

It needs KVM, IPv4 forwarding (`net.ipv4.ip_forward = 1`), Python 3.11 or later, libvirt, QEMU, genisoimage and nftables (see
[user-vm.md](user-vm.md) for a libvirt host's packages). Put the checkout at `/opt/stackshot` and a copy of
`tools/ci_vm/config.example.toml` at `/etc/ci-vm/config.toml`, both writable by root alone. Then, as root, with
`ci_vm="python3 /opt/stackshot/tools/ci_vm/ci_vm.py --config /etc/ci-vm/config.toml"`:

1. `$ci_vm setup` prints the plan and changes nothing; `$ci_vm setup --apply` loads the firewall, defines the networks, installs the
   units and enables the daily image timer.
2. `$ci_vm image` builds the image and runs the five proofs on it; only an image that passes is used.
3. `systemctl enable --now ci-vm.service` starts the controller (setup does not).
4. Add the host to the mint config.

`slots` is how many jobs run at once: the host's fixed share, in places of 4 processors and 8 GiB. Test runs and CI guests share no count
and borrow nothing from each other.

| host | `slots` (CI) | places kept for test runs |
|---|---|---|
| the first host's first run | 1, one runner VM alone | as below |
| 12 processors, 24 GiB | 2 | 1 |
| 24 processors, 48 GiB | 4 | 2 |
| only CI | what it can spare | none |

**Before the first CI VM starts, shrink the host's test guest to its share** (its memory too: a guest does not hand memory back), and set
`reserve_cpus` and `reserve_memory_mib` to that share. A job guest starts only while the host keeps the reserves free and 3 processors and
5 GiB besides, for the build guest and the net proof's second guest. **So a share does not include the image build:** a host with no room
beyond its places and reserves runs one job guest fewer than `slots` and says why in the journal. A proof that finds no room leaves the
image and its record as they were. `pause` and `resume`
stop and restart jobs; `proof` reruns the proofs; `clean` removes every slot's guest and every waiting config.

## Guests stand ready, and what is measured

Every slot the host has room for holds a booted guest whose runner waits for a job; a job's VM is not booted when the job arrives. The one
gap is after a job, or after a guest idle for `idle_minutes` is replaced: the slot is filled again at the next pass of `mint.py` (every
minute in the line above) plus one boot. A job is one
VM, however many tests it runs. Which jobs come here is decided by the workflows' labels; short checks stay on hosted runners.

The controller prints `measure:` lines to its journal, to within its 5 s pass: from the start of a boot to the runner listening for a job;
from the end of a job's guest to the next one in that slot listening; the host memory the idle guest holds then; and, when a job's guest
is gone, what is left on the host before the next (guest, slot files, waiting configs, available memory, free disk).
Read the first ones of a new host with `journalctl -u ci-vm.service | grep measure:`.

## A Windows host

Job code never runs in a bare WSL distro, whose root can mount the Windows drives. A distro of its own holds the controller and the
firewall, with `host.lease = true`, and jobs run in KVM guests inside it.

By hand first: firmware virtualization on, administrator rights, WSL2 with a distro named `ci-vm`, the account's agreement to the
`.wslconfig` (it applies to every distro of that account), and an ssh server.

1. Copy `windows/wsl.conf.example` to the distro's `/etc/wsl.conf` and `windows/wslconfig.example` to `%UserProfile%\.wslconfig`; run
   `wsl --shutdown`, then check that `/dev/kvm` exists in the distro.
2. Do the Linux host's steps inside the distro, with `lease = true`.
3. Copy `windows/settings.example.json`, edit it, and run `windows\install.ps1 -Settings <file>` elevated.

While someone uses the computer the host takes no job, and a running one is stopped once `give_way_minutes` have passed. It keeps the
computer awake while a job runs, or while jobs wait and nobody is there; it never wakes the computer and does not stop a person putting it
to sleep. **Unproven:** that the task, with nobody signed in, can start WSL.

## The proofs

All five must pass on every host before its first real run, and run again on every new image. `setup --apply` deletes the old record.

| proof | what it shows |
|---|---|
| `net` | from inside a guest, every address of the host, `proof.lan`, `proof.tailnet` and each other `proof` entry are closed, as are IPv6 and a second guest that is listening; a public address and DNS are open. Each entry must first answer the host, and none may be the host's own |
| `keys` | no sign-in file, private key, `authorized_keys`, sshd or tailscale in the image |
| `clean` | the files, the running process and the changed tool (`git`) one guest leaves, the next does not see, and the base image is unchanged |
| `pair` | the image holds the checkout's two job scripts and the config's repository list, and the runner has no `.env` |
| `fork` | the image's job hook, run as `runner`: a listed repository's push passes; a fork's pull request and an unlisted repository are held |

The controller also compares the live firewall table with the rules file, rule by rule. When they differ, every guest is destroyed, the
build and proof guests included.

Stopping `ci-vm-firewall.service`, which stopping `nftables.service` does too, takes every guest bridge down; starting it brings them up
once the rules are loaded. When the controller ends, however it ends, its unit destroys the job guests, and the image unit does the same
for the build and proof guests. **A limit:** a `nft flush ruleset` run by another tool stops no unit. The bridges stay up until the
controller's next pass (5 s, longer while it is busy) destroys the guests, and with no controller running nothing does; do not flush the
ruleset on a runner host by hand.

The controller reads the repository list again on every pass. A list that differs from the one proven (or other job scripts in the
checkout) voids the proof: idle guests are destroyed, none starts and nothing is minted until a new image is built and proven.

## Switching jobs on, and back

The repository variables `HEAVY_RUNNER`, `LIGHT_RUNNER` and `QUEUE_RUNNER` each hold a JSON list of labels
([ci-operations.md](ci-operations.md), *Where CI runs*). Try a label of its own first, on one branch, before naming a label that running
jobs use. Delete the variables to return to hosted runners. To remove a host: take it out of the mint config, disable
`ci-vm.service` and `ci-vm-image.timer`, run `clean`, and on Windows `uninstall.ps1`. A runner exists only while its guest does.

## Limits

- A host runs one kind of guest, light or heavy.
- A workflow's `env` does not reach the job-started hook, so `BASH_ENV` or `LD_PRELOAD` set there cannot get round it. Read from the
  runner's source (`JobHookProvider.cs`, `StepsRunner.cs`, `ScriptHandler.cs`) on Dec 30th 2026; not tried on a host.
- The VM is the boundary; the hook is a second line.
- A merge-queue entry that holds a fork's code cannot be told apart by the hook.
- Jobs reach the public internet, your own public services included.

## What only a real host can show

Guest boot and cloud-init; the image build and its apt packages; libvirt's open-mode networks and the live firewall; the listing comparison
with the real nft; all five proofs; the measured times and memory; a runner registering and taking a job with the hook; the forced power-off; how GitHub treats the
just-in-time config and the runner group; nested virtualization under WSL2; the S4U task starting WSL; presence and keep-awake; and the
Windows installer and its permissions.
