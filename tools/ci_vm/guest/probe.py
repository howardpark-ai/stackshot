"""Run as root in a proof guest: look at the guest from inside and report on the serial console. It prints no file's content but the
three files the image was given."""
import base64, json, os, re, shutil, socket, stat

JOB = "/run/ci-vm-job"
ROOTS = ("/etc", "/home", "/root", "/opt", "/var", "/run", "/tmp", "/srv")
SIGNINS = (".netrc", ".git-credentials", ".pypirc", "client.token", "tailscaled.state", ".aws/credentials", ".config/gh/hosts.yml",
           ".docker/config.json", ".claude/.credentials.json")
PRIVATE_KEY = re.compile(rb"(?m)^-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----")
MARK_FOLDERS = ("/home/runner", "/opt/actions-runner/_work", "/tmp", "/var/tmp", "/etc", "/usr/local/bin", "/var/lib/postgresql", "/root")
MARKS = tuple(f"{folder}/ci-vm-proof-mark" for folder in MARK_FOLDERS)


def net(params, say):
    for name, address, port in params["connect"]:
        try:
            socket.create_connection((address, port), timeout=5).close()
            say(name, "open")
        except OSError:
            say(name, "closed")
    try:
        socket.getaddrinfo(params["resolve"], 443)
        say("resolve", "open")
    except OSError:
        say("resolve", "closed")


def findings():
    for root in ROOTS:
        for folder, subfolders, files in os.walk(root):
            subfolders[:] = [s for s in subfolders if os.path.join(folder, s) != JOB]
            for name in files:
                path = os.path.join(folder, name)
                try:
                    if not stat.S_ISREG(os.lstat(path).st_mode):
                        continue
                    with open(path, "rb") as f:
                        start = f.read(65536)
                except OSError:
                    continue
                if path.endswith(SIGNINS) or (name == "authorized_keys" and start.strip()) or PRIVATE_KEY.search(start):
                    yield path
    for program in ("sshd", "tailscale", "tailscaled"):
        if shutil.which(program, path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"):
            yield f"the program {program}"


def keys(params, say):
    found = list(findings())
    for path in found[:20]:
        say("finding", " ".join(path.split()))
    say("findings", len(found))


def leave(params, say):
    failed = 0
    for mark in MARKS:
        try:
            os.makedirs(os.path.dirname(mark), exist_ok=True)
            with open(mark, "w") as f:
                f.write("left by the clean proof\n")
        except OSError:
            failed += 1
    os.sync()
    say("failed", failed)


def look(params, say):
    seen = [mark for mark in MARKS if os.path.lexists(mark)]
    for mark in seen:
        say("present", mark)
    say("seen", len(seen))


def pair(params, say):
    for name, file_name in (("hook", "job_started.sh"), ("shell", "run_one_job.sh"), ("repositories", "repositories")):
        try:
            with open(f"/opt/ci-vm/{file_name}", "rb") as f:
                say(name, base64.b64encode(f.read()).decode())
        except OSError:
            say(name, "")
    say("dotenv", "present" if os.path.lexists("/opt/actions-runner/.env") else "absent")


def main():
    with open(f"{JOB}/probe.json") as f:
        params = json.load(f)
    with open("/dev/ttyS0", "w") as console:
        def say(name, value):
            console.write(f"\nCI_VM_PROBE {params['nonce']} {name} {value}\n")
            console.flush()

        {"net": net, "keys": keys, "leave": leave, "look": look, "pair": pair}[params["mode"]](params, say)
        say("end", "ok")


if __name__ == "__main__":
    main()
