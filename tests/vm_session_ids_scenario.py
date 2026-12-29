"""Scenario: a member's VM reports the permanent session id of its own agents, and the server resolves them by it.

The puller reads the id from the fleet tool's session file on its own box and sends it as `sid` with each session. The server keeps it only from a member's machine and only
for a session named as one of that member's agents (service/member_scope.as_reported), and the fleet store's own rows always win (fleet/sessions_registry.py).

    tests/run-suite vm_session_ids        -> exit 0 / 1"""
import json, logging, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="vmsids-"); T = pathlib.Path(tmp)
OWNER, MEMBER = "owner@example.test", "second@example.test"
toml = _instance.apply(_instance.base_toml())
toml = (_instance.drop_members(toml) + f'\n[[members]]\nname = "Pat Example"\nadmin = true\nemails = ["{OWNER}"]\n'
        f'\n[[members]]\nname = "Sam Example"\nemails = ["{MEMBER}"]\nagents = ["sam-cos", "sam-cos-back"]\n')
_env.write(tmp, toml, timezone=None, home=True, sessions="sala")
for d in ("store/a", "fleet/a", "sala/a", "brain/projects", "secrets", "state"):
    (T / d).mkdir(parents=True)
(T / "secrets/clients.json").write_text(json.dumps({"sambox": {"member": "Sam Example"}, "patbox": {"member": "Pat Example"}}))


def uid(n): return f"00000000-0000-4000-8000-{n:012d}"


FLEET_SID = uid(100)
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {FLEET_SID: {"id": FLEET_SID, "name": "host-pane", "state": "live", "aliases": [], "transcripts": []}}}))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.fleet import clients, puller
from stackshot.fleet import sessions_registry as sr
from stackshot.service import member_scope as scope
sr.TTL = 0
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))


# the VM: the fleet tool's own session file, and the CLI's records the puller reads
mine = T / "vm-sessions.json"
mine.write_text(json.dumps({"schema": 1, "sessions": {
    uid(1): {"id": uid(1), "name": "sam-cos", "state": "live", "transcripts": [{"id": uid(11)}]},
    uid(2): {"id": uid(2), "name": "sam-cos-back", "state": "live", "transcripts": []},
    uid(3): {"id": uid(3), "name": "sam-cos", "state": "retired", "transcripts": []}}}))
os.environ["SALA_SESSIONS_FILE"] = str(mine)
sent = puller.report([{"sessionId": uid(11), "name": "sam-cos"}, {"sessionId": uid(12), "name": "sam-cos-back"}, {"sessionId": uid(13), "name": "no-row"}])
check("the report carries the id, by transcript and else by the live name", [x.get("sid") for x in sent] == [uid(1), uid(2), None], sent)


def checkin(box, rows):
    clients.checkin(box, [scope.as_reported("machine:" + box, x) for x in rows])
    sr.reset()


checkin("sambox", sent)
check("both agents resolve by name", [sr.resolve("sam-cos"), sr.resolve("sam-cos-back")] == [uid(1), uid(2)], [sr.resolve("sam-cos"), sr.resolve("sam-cos-back")])
check("and by transcript id", sr.resolve(uid(12)) == uid(2), sr.resolve(uid(12)))
check("and the id shows the name", sr.display_name(uid(2)) == "sam-cos-back", sr.display_name(uid(2)))

checkin("sambox", [{"uuid": uid(11), "name": "host-pane", "sid": uid(4)}])
check("a member's machine gives no id to a name that is not its member's agent", sr.resolve("host-pane") == FLEET_SID and not sr.is_perm_id(uid(4)), sr.resolve("host-pane"))
checkin("sambox", [{"uuid": uid(21), "name": "sam-cos", "sid": FLEET_SID}])
check("an id the fleet store holds keeps its name", sr.display_name(FLEET_SID) == "host-pane" and sr.resolve("host-pane") == FLEET_SID, sr.display_name(FLEET_SID))
checkin("patbox", [{"uuid": uid(31), "name": "sam-cos-back", "sid": uid(5)}])
check("a machine that is no held member's adds no id", not sr.is_perm_id(uid(5)))

print(f"vm_session_ids: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
