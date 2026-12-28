"""Scenario test for the settings that config.py declares once: [runner], [wait_guard], [freshness], [steps], [registry_audit], [board_check], [items_api], [ladder], [answer_timeline], [presence], [locks], [ask], [background_agent], [green_pr], [waiting], [autospawn], [job_alert], [said], [terminal], [canvas], [for_you], [step_proof], [check], [stale_waits], [anchors], [caller_keys], [glossary], [idle], [registry_snapshot], [machines_panel], [portal], [close], [invites], [android_app_links], [health], [agent_state], [ui], [job_gap], [vm_github], [released], [front], [web] and [pages].

Pins what each accessor answers for the value a file holds (unset, well formed and malformed), over a config file in a scratch folder. No server, no network.
Also: notes() names a key of one of those tables that no declaration holds.

    tests/run-suite typed_settings  -> exit 0 / 1"""
import os, sys, pathlib, tomllib
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(SCR)); sys.path.insert(0, SCR)
import _scratch, _env, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="typedsettings-"))
_env.write(T, _instance.apply(_instance.base_toml()))
from stackshot.core import config as C  # noqa: E402
from stackshot.core import config_notes  # noqa: E402,F401
from stackshot.model import step_commands as SC  # noqa: E402
from stackshot.core import xlock  # noqa: E402
from stackshot.service import answer_timeline as AT, ladder as LD, telling as TL  # noqa: E402
from stackshot.service import background_want as BW, green_tick as GT  # noqa: E402
from stackshot.waits import waiting as WT  # noqa: E402
from stackshot.audit import stale_waits as SA, stale_waits_judge as SJ  # noqa: E402
from stackshot.core import registry_snapshot as RS  # noqa: E402
from stackshot.service import anchor_offers as AO, pane_recovery as PR, stale_wait_close as SW  # noqa: E402
from stackshot.service import autospawn as AU, canvas as CV, canvas_write as CW, checks as CK, terminal_prompt as TP  # noqa: E402
from stackshot.core import drive_open as DO  # noqa: E402
from stackshot.service import job_gap as JG, vm_github as VM  # noqa: E402
from stackshot.service import front_turn as FT, released_live as RL, request_item as RI  # noqa: E402
from stackshot.web import i18n as I18N  # noqa: E402

fails = []; n = [0]
def check(name, cond, got=None):
    n[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

UNSET = object()
def reads(table, key, accessor, cases):
    for written, want in cases:
        C.CFG.pop(table, None)
        if written is not UNSET: C.CFG[table] = {key: written}
        got = accessor()
        check(f"[{table}] {key} = {'unset' if written is UNSET else repr(written)} reads {want!r}", got == want and type(got) is type(want), got)
    C.CFG.pop(table, None)

reads("runner", "process", C.runner_process, [(UNSET, "unit"), ("", "unit"), ("  ", "unit"), (False, "unit"), (" UNIT ", "unit"), ("inline", "inline"), ("daemon", "inline"), (5, "inline")])
reads("runner", "process", C.runner_process_is_default, [(UNSET, True), ("", True), ("  ", True), ("unit", False), ("daemon", False)])
reads("wait_guard", "enabled", C.wait_guard_on, [(UNSET, True), (True, True), (1, True), ("yes", True), ("", True), (False, False), (0, False), ("false", False), (" No ", False), ("off", False), ("0", False)])
reads("wait_guard", "max_calls", C.wait_guard_max_calls, [(UNSET, 30), (0, 0), (5, 5), ("7", 7), (-1, 30), (True, 30), (2.9, 30), ("x", 30), ([1], 30)])
reads("wait_guard", "timeout_seconds", C.wait_guard_timeout, [(UNSET, 30.0), (1, 1.0), (45, 45.0), ("12", 12.0), (True, 1.0), (0.5, 30.0), ("x", 30.0), (float("nan"), 30.0)])
reads("wait_guard", "model", C.wait_guard_model, [(UNSET, ""), ("", ""), ("  m1 ", "m1"), (0, ""), (5, "5")])
for key in ("call_days", "agent_days", "external_days"):
    default = 3.0 if key == "external_days" else 1.0
    reads("freshness", key, lambda key=key: C.freshness_days()[key], [(UNSET, default), (5, 5.0), (0.5, 0.5), ("2", 2.0), (0, default), (-1, default), ("x", default), ([2], default), (float("nan"), default)])
check("[freshness] answers the three lanes and nothing else", C.freshness_days() == {"call_days": 1.0, "agent_days": 1.0, "external_days": 3.0}, C.freshness_days())

reads("steps", "owner_shell", C.owner_shell_mode, [(UNSET, ""), ("", ""), ("powershell", "powershell"), (" PWSH ", "powershell"), ("sala-shell", "sala-shell"), ("sala_shell", "sala-shell"), ("salashell", "sala-shell"), ("bash", ""), (5, "")])
for key, accessor in (("bash_host", SC.bash_host), ("shell_name", SC.shell_name)):
    reads("steps", key, accessor, [(UNSET, ""), ("", ""), ("  box-a ", "box-a"), (0, ""), (False, ""), (5, "5")])
reads("steps", "shell_url", C.shell_url, [(UNSET, ""), ("", ""), (" /shell ", "/shell"), ("https://shell.example.com/terminal", "https://shell.example.com/terminal"), ("//other", ""), ("shell", ""), (5, "")])
reads("registry_audit", "send", C.registry_audit_send, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("registry_audit", "keeper_debts", C.registry_keeper_debts, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("board_check", "mode", C.board_check_mode, [(UNSET, "off"), ("", "off"), ("  ", "off"), (" Block ", "block"), ("note", "note"), ("warn", "off"), (True, "off")])
instance, members = C.CFG.get("instance"), C.CFG.pop("members", None)
C.CFG["instance"] = {"owner": "Sam Example"}
reads("items_api", "owner_mover_kind", C.owner_mover_kind, [(UNSET, "sam"), ("", "sam"), ("legacy", "sam"), (" Owner ", "owner"), ("other", "sam"), (5, "sam")])
C.CFG["instance"], C.CFG["members"] = instance, members
for key, accessor in (("enabled", LD.ladder_on),):
    reads("ladder", key, accessor, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("ladder", "look_minutes", LD.ladder_look, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 1.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
for key, accessor in (("enabled", AT.enabled), ("second_brain", AT.second_brain)):
    reads("answer_timeline", key, accessor, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("presence", "minutes", TL.presence_minutes, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 30.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
reads("locks", "cross_process", xlock.enabled, [(UNSET, True), (True, True), (False, False), (0, True), ("false", True)])
reads("ask", "leaves", C.ask_leaves_on, [(UNSET, True), (True, True), (False, False), (0, True), ("false", True)])
reads("ask", "refuse_after", C.ask_refuse_after, [(UNSET, ""), ("", ""), (" 2030-01-02 ", "2030-01-02"), (tomllib.loads("d = 2030-01-02")["d"], "2030-01-02"), ("soon", ""), (5, "")])
link = "https://notes.example.invalid/projects/"
reads("ask", "refuse_link_prefixes", C.ask_refuse_link_prefixes, [(UNSET, ()), ([], ()), (link, (link,)), ([" " + link, "ftp://x.example.invalid/", "https://a b/c", 7], (link,)), (7, ()), ({"a": 1}, ())])
reads("background_agent", "enabled", C.background_agent_enabled, [(UNSET, False), (True, True), (" Yes ", True), ("on", True), (1, True), (False, False), ("off", False), ("", False), (2, False)])
reads("background_agent", "max_open", BW.max_open, [(UNSET, 3), (0, 0), (5, 5), ("7", 7), (2.9, 2), (True, 1), (-1, 3), ("x", 3), ([1], 3), (float("nan"), 3)])
reads("background_agent", "cooldown_minutes", BW.cooldown_seconds, [(UNSET, 3600.0), (0, 0.0), (2, 120.0), ("3", 180.0), (-1, 3600.0), ("x", 3600.0)])
reads("green_pr", "repos", GT.green_repos, [(UNSET, []), ([], []), (["Sam/One", " sam/two/ ", "sam/one", "bare", 5], ["sam/one", "sam/two"]), ("sam/one", []), (5, [])])
reads("green_pr", "minutes", GT.green_minutes, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 1.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
for key, accessor, default in (("cap_days", WT.cap_days, 7.0), ("dated_wait_min_hours", WT.dated_wait_min_hours, 1.0)):
    reads("waiting", key, accessor, [(UNSET, default), (20, 20.0), (0.5, 0.5), ("2", 2.0), (True, 1.0), (0, default), (-1, default), ("x", default), ([2], default), (float("nan"), default)])
reads("waiting", "cap_needs_owner", WT.cap_needs_owner, [(UNSET, True), (True, True), (1, True), ("yes", True), ("", True), (False, False), (0, False), ([], False), (" No ", False), ("off", False), ("0", False), ("false", False)])
reads("waiting", "basis_weekday", WT.basis_weekday, [(UNSET, 0), (3, 3), (-1, -1), (6, 6), (2.9, 2), ("4", 4), ("2.5", 2), (True, 1), (7, 0), (-2, 0), ("x", 0), ([1], 0), (float("nan"), 0)])
reads("autospawn", "enabled", AU.enabled, [(UNSET, False), (True, True), (False, False), (1, False), ("yes", False)])
reads("autospawn", "idle_minutes", C.AUTOSPAWN_IDLE_MINUTES.value, [(UNSET, 60.0), (5, 5.0), (0.5, 0.5), ("7", 7.0), (True, 1.0), (0, 60.0), (-1, 60.0), ("x", 60.0), ([2], 60.0), (float("nan"), 60.0)])
reads("autospawn", "busy_over", C.AUTOSPAWN_BUSY_OVER.value, [(UNSET, 6), (0, 0), (8, 8), ("7", 7), (2.9, 2), (-1, 0), (True, 6), ("x", 6), ([1], 6), (float("nan"), 6)])
for key, setting, default in (("per_project", C.AUTOSPAWN_PER_PROJECT, 3), ("total", C.AUTOSPAWN_TOTAL, 9), ("per_pass", C.AUTOSPAWN_PER_PASS, 2)):
    reads("autospawn", key, setting.value, [(UNSET, default), (5, 5), ("7", 7), (2.9, 2), (0, default), (-1, default), (True, default), ("x", default), ([1], default)])
reads("autospawn", "sala", C.AUTOSPAWN_SALA.value, [(UNSET, ""), ("", ""), (" /opt/sala ", "/opt/sala"), (0, "")])
reads("autospawn", "escalate_project", C.AUTOSPAWN_ESCALATE_PROJECT.value, [(UNSET, ""), (" projects/desk ", "projects/desk"), (False, "")])
reads("autospawn", "sala_timeout", C.AUTOSPAWN_SALA_TIMEOUT.value, [(UNSET, 30.0), (0.5, 0.5), ("7", 7.0), (0, 30.0), ("x", 30.0)])
for key, setting in (("projects", C.JOB_ALERT_PROJECTS), ("intervals", C.JOB_ALERT_INTERVALS)):
    reads("job_alert", key, setting.value, [(UNSET, {}), ({"a": "b"}, {"a": "b"}), ("x", {}), ([1], {})])
reads("job_alert", "fallback_project", C.JOB_ALERT_FALLBACK_PROJECT.value, [(UNSET, ""), (" made-up/page ", "made-up/page"), (0, "")])
reads("job_alert", "grace_minutes", C.JOB_ALERT_GRACE_MINUTES.value, [(UNSET, 10.0), (0, 0.0), (2, 2.0), ("3", 3.0), (-1, 0.0), ("", 10.0), ("x", 10.0), ([1], 10.0)])
reads("said", "transcripts", C.SAID_TRANSCRIPTS.value, [(UNSET, ("~/.claude/projects",)), ("/srv/a", ("/srv/a",)), (["/srv/a", "", 5], ("/srv/a", "5")), ([], ()), (7, ("~/.claude/projects",))])
for key, setting in (("injected_prefixes", C.SAID_INJECTED_PREFIXES), ("injected_phrases", C.SAID_INJECTED_PHRASES)):
    reads("said", key, setting.value, [(UNSET, ()), ("[note]", ("[note]",)), (["a", ""], ("a",)), (7, ())])
reads("said", "injected_marker", C.SAID_INJECTED_MARKER.value, [(UNSET, ""), ("", ""), (" <!-- m --> ", " <!-- m --> "), (0, ""), (5, "5")])
reads("terminal", "fallback_project", TP._terminal_fallback, [(UNSET, ""), (" projects/desk ", "projects/desk"), (0, "")])
for key, accessor in (("import", CV.import_on), ("write", CW.write_on)):
    reads("canvas", key, accessor, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("for_you", "slack_command", C.FOR_YOU_SLACK_COMMAND.value, [(UNSET, ""), ("", ""), (" post.sh ", "post.sh"), (0, "")])
reads("step_proof", "live", C.STEP_PROOF_LIVE.value, [(UNSET, None), (True, True), (False, False), (0, False), ("false", True), ("", False)])
reads("check", "github_minutes", CK.check_gh_every, [(UNSET, 300.0), ("", 300.0), (0, 0.0), (2, 120.0), ("3", 180.0), (True, 60.0), (-1, 0.0), ("x", 300.0), ([1], 300.0)])
reads("stale_waits", "mode", SW.mode, [(UNSET, "report"), ("", "report"), (" CLOSE ", "close"), ("off", "off"), ("clsoe", "report"), (False, "report")])
reads("stale_waits", "keeper", SW.keeper, [(UNSET, ""), (" my-keeper ", "my-keeper"), (0, "")])
reads("stale_waits", "never_close", C.STALE_WAITS_NEVER_CLOSE.value, [(UNSET, []), (["a"], ["a"]), ("a", []), ({"a": 1}, [])])
reads("stale_waits", "max_calls", SA.max_calls, [(UNSET, 10), (0, 0), (3, 3), (-1, 10), ("3", 10), (True, 10), (2.0, 10)])
reads("stale_waits", "model", SJ.model_name, [(UNSET, None), (" ", None), (" m ", "m")])
reads("anchors", "offers", AO.enabled, [(UNSET, True), (False, False), (True, True), ("false", True), (0, True)])
reads("caller_keys", "item_project", C.CALLER_KEYS_ITEM_PROJECT.value, [(UNSET, ""), (" ops/x ", "ops/x"), (0, "")])
reads("glossary", "terms", C.GLOSSARY_TERMS.value, [(UNSET, ""), ("", ""), (" a ", " a "), (0, "")])
reads("idle", "park_days", PR._idle_park_days, [(UNSET, 3), ("", 3), (7, 7), ("5", 5), (2.9, 2), (0, 1), (-4, 1), ("x", 3), ([1], 3)])
reads("registry_snapshot", "max_age_seconds", RS.max_age, [(UNSET, 259200.0), (0, 0.0), (60, 60.0), (-1, 259200.0), ("60", 259200.0), (True, 259200.0), (float("nan"), 259200.0)])
reads("machines_panel", "latest_lookups", C.MACHINES_PANEL_LATEST_LOOKUPS.value, [(UNSET, True), (True, True), (False, False), (0, 0), ("", "")])
reads("machines_panel", "packages", C.MACHINES_PANEL_PACKAGES.value, [(UNSET, []), ([], []), ([{"name": "x"}], [{"name": "x"}])])
for raw, want in ((UNSET, 120), (0, 0), ("", 0), (80, 80), ("7", 7)):
    reads("close", "reason_max", C.CLOSE_REASON_MAX.value, [(raw, want)])
for s in (C.PORTAL_ACCOUNT_ID, C.PORTAL_SERVER_ID):
    reads("portal", s.key, s.value, [(UNSET, ""), ("", ""), (0, ""), (" a ", " a "), (5, "5")])
reads("portal", "catalog_commit", C.PORTAL_CATALOG_COMMIT.value, [(UNSET, False), (True, True), (False, False), ("false", True), (0, False)])
reads("health", "mode", C.health_mode, [(UNSET, "on"), ("", "on"), (" Shadow ", "shadow"), ("off", "off"), ("of", "on"), (False, "on")])
reads("health", "judge", C.health_judge, [(UNSET, "model"), ("", "model"), (" Code ", "code"), ("x", "model"), (0, "model")])
for key, default in (("progress_minutes", 60), ("unanswered_minutes", 30), ("raise_after_minutes", 60), ("max_calls", 10), ("max_minutes", 20), ("max_calls_per_day", 60), ("max_raises_per_day", 5)):
    reads("health", key, getattr(C, f"health_{key}"), [(UNSET, default), (7, 7), ("8", 8), (1, 1), (0, default), (-1, default), (True, default), (2.5, default), (float("inf"), default), ("x", default), ([1], default)])
reads("health", "lane", C.health_lane, [(UNSET, ""), (" cheap-1 ", "cheap-1"), ("No", ""), (0, ""), (5, "")])
reads("health", "model", C.health_model, [(UNSET, ""), (" m ", "m"), (0, ""), (5, "5")])
reads("health", "skip_test_items", C.health_skip_test_items, [(UNSET, True), (True, True), (False, False), (0, True), ("false", True)])
reads("agent_state", "shared_path", C.agent_state_shared_path, [(UNSET, ""), ("", ""), (" /x/a.json ", "/x/a.json"), (5, ""), (True, "")])
reads("ui", "drive_scheme", DO.scheme, [(UNSET, ""), (" Drive-Open ", "drive-open"), ("https", ""), (5, "")])
reads("ui", "locale_dir", I18N._folder, [(UNSET, None), ("", None), ("/x/locale", pathlib.Path("/x/locale"))])
reads("job_gap", "repos", JG._jobgap_repos, [(UNSET, {}), ("x", {}), ({"Acme/Alpha": " projects/alpha ", "acme/odd": 7, "acme/none": " "}, {"acme/alpha": "projects/alpha"})])
for written, want in (("box-vm", "box-vm"), (" box-vm ", "box-vm"), ("host:primary", "host:primary"), (0, "")):
    C.CFG["vm_github"] = {"machine": written, "app_dir": "/x", "write": ["acme/site"]}
    check(f"[vm_github] machine = {written!r} reads {want!r} beside an app folder and a repository", VM.machine() == want, VM.machine())
C.CFG.pop("vm_github")
reads("vm_github", "write", lambda: VM._grants().get("acme", (None, []))[1], [(UNSET, []), (["acme/site"], ["site"]), ([], [])])
reads("vm_github", "read", lambda: VM._grants().get("acme", (None, []))[1], [(UNSET, []), (["acme/docs"], ["docs"])])
# The tables below also hold keys this scenario's own setup reads, so each is put back afterwards.
kept = {table: C.CFG.get(table) for table in ("released", "front", "web", "pages")}
reads("web", "legacy_redirects", C.web_legacy_redirects, [(UNSET, True), (False, False), ("no", False), ("", True), (1, True)])
reads("web", "client_api_under_name", C.web_client_api_under_name, [(UNSET, False), (True, True), (1, False), ("true", False)])
reads("web", "path_prefix", C.path_prefix, [(UNSET, ""), (" /team-a/ ", "/team-a"), (5, "")])
reads("pages", "dirs", C.page_dirs, [(UNSET, ["projects"]), ("infra", ["infra"]), (["/areas/", " "], ["areas"]), ([], ["projects"])])
reads("pages", "flavor", C.page_flavor, [(UNSET, "plain"), (" GBrain ", "gbrain"), ("x", "plain"), (0, "plain")])
reads("pages", "copy_project_lines", C.copy_project_lines, [(UNSET, True), (False, False), (0, True), ("false", True)])
for key, at in (("mirror_source", 0), ("mirror_checkout", 1)):
    reads("pages", key, lambda at=at: C.pages_mirror()[at], [(UNSET, ""), (" /srv/m ", "/srv/m"), (5, "")])
reads("pages", "mirror_branch", lambda: C.pages_mirror()[2], [(UNSET, "main"), (" up ", "up"), (" ", "main"), (5, "main")])
reads("released", "last_good", RL.last_good_path, [(UNSET, C.state("releases", "last-good")), (" /srv/last ", pathlib.Path("/srv/last")), (5, C.state("releases", "last-good"))])
reads("released", "repos", lambda: sorted(C.released_repos()), [(UNSET, []), ("x", [])])
for key, accessor in (("to_background_senders", FT.to_background_senders), ("request_item_senders", FT.request_item_senders), ("result_turn_agents", FT.result_turn_agents), ("turn_senders", FT.turn_senders)):
    reads("front", key, accessor, [(UNSET, []), ("me", []), ([" Me ", 5, ""], ["me"])])
reads("front", "result_turn_hours", FT.result_turn_hours, [(UNSET, 24.0), (2, 2.0), (0, 24.0), (True, 24.0), ("2", 24.0), (float("nan"), 24.0)])
for key, accessor in (("result_turn_cap_per_hour", FT.result_turn_cap_per_hour), ("turn_sender_cap_per_hour", FT.turn_sender_cap_per_hour)):
    reads("front", key, accessor, [(UNSET, 6), (0, 0), (9, 9), (-1, 6), (True, 6), (2.5, 6)])
reads("front", "request_stand_in_page", RI.stand_in_page, [(UNSET, ""), ("  projects/a ", "projects/a")])
C.CFG.update({table: value for table, value in kept.items() if value is not None})

def presence_notes(value):
    return [line for line in C.notes({"presence": {"minutes": value}}) if line.startswith("[presence] minutes")]
check("notes: [presence] minutes is judged from the config passed in, not the loaded one",
      [len(presence_notes(v)) for v in ("x", 0, True, 5, "7")] == [1, 1, 1, 0, 0], [presence_notes(v) for v in ("x", 0, True, 5, "7")])

def shell_notes(steps):
    return [line for line in C.notes({"steps": steps}) if line.startswith("[steps] shell_url")]
check("notes: [steps] shell_url is judged from the config passed in, not the loaded one",
      len(shell_notes({"shell_url": "shell"})) == 1 and len(shell_notes({"shell_url": "/shell"})) == 1 and shell_notes({"shell_url": "/shell", "owner_shell": "sala-shell"}) == [] and shell_notes({"shell_url": " "}) == [],
      shell_notes({"shell_url": "shell"}))

def unused(cfg):
    return [line for line in C.notes(cfg) if " is not read by this version, so it is unused" in line]

example = tomllib.loads(pathlib.Path(os.path.dirname(SCR), "stackshot.example.toml").read_text(encoding="utf-8"))
check("notes: the example config holds no unknown key", unused(example) == [], unused(example))
COMMENTED = {("green_pr", "repos"),   # commented in the example: the scenarios patch [runners] repos by its `repos = []` line, which must stay the only one
             *(("job_alert", k) for k in ("projects", "intervals", "fallback_project", "grace_minutes")), ("step_proof", "live"),   # optional there, so a copied example sets none of them
             *(("stale_waits", k) for k in ("mode", "keeper", "never_close", "max_calls", "model")), ("registry_snapshot", "max_age_seconds"),   # not set there
             ("machines_panel", "packages"),   # an array of tables there, not the default
             ("invites", "admins"), ("invites", "mcp_url"), ("android_app_links", "package_name"), ("android_app_links", "sha256_cert_fingerprints"),   # optional tables, commented there
             ("ui", "locale_dir"), ("ui", "drive_scheme"), ("job_gap", "repos"),   # optional, commented there
             ("portal", "server_id"), ("portal", "token_file"),   # set to this instance's values there
             ("released", "repos"), ("released", "last_good"), ("web", "path_prefix"), ("web", "legacy_redirects"), ("web", "client_api_under_name"),   # optional, commented there
             ("pages", "mirror_source"), ("pages", "mirror_checkout"), ("pages", "mirror_branch")}
for s in C.SETTINGS:
    if (s.table, s.key) not in COMMENTED:
        check(f"notes: the example config documents [{s.table}] {s.key} at its declared default", s.key in example.get(s.table, {}) and s.read(example[s.table][s.key], s.default) == s.default, example.get(s.table))
got = unused({"runner": {"proces": "inline"}, "wait_guard": {"max_call": 1, "enabled": True}, "freshness": {"call_day": 2}})
check("notes: a key no declaration holds is named with its table and the keys that are read", got == [
    "[runner] proces is not read by this version, so it is unused: the keys are process",
    "[wait_guard] max_call is not read by this version, so it is unused: the keys are enabled, max_calls, model, timeout_seconds",
    "[freshness] call_day is not read by this version, so it is unused: the keys are agent_days, call_days, external_days"], got)
got = unused({"ladder": {"look_minute": 1}, "answer_timeline": {"secondbrain": True}, "presence": {"minute": 1}, "locks": {"cross_proces": False}})
check("notes: a misspelt ladder, answer timeline, presence or locks key is named", [line.split(" is not read")[0] for line in got] == ["[ladder] look_minute", "[answer_timeline] secondbrain", "[presence] minute", "[locks] cross_proces"], got)
check("notes: the retired [ladder] keys stay unsaid", unused({"ladder": {"main_hours": 4, "silence": True}}) == [], unused({"ladder": {"main_hours": 4, "silence": True}}))
got = unused({"ask": {"leave": 1}, "background_agent": {"max_opened": 1}, "green_pr": {"minute": 1}, "waiting": {"cap_day": 1}})
check("notes: a misspelt ask, background agent, green pull request or waiting key is named", [line.split(" is not read")[0] for line in got] == ["[ask] leave", "[background_agent] max_opened", "[green_pr] minute", "[waiting] cap_day"], got)
check("notes: the retired [waiting] keys stay unsaid", unused({"waiting": {"default_days": 3, "agent_hours": 3}}) == [], unused({"waiting": {"default_days": 3, "agent_hours": 3}}))
slice5 = ("autospawn", "job_alert", "said", "terminal", "canvas", "for_you", "step_proof", "check")
got = unused({t: {"no_such_key": 1} for t in slice5})
check("notes: a misspelt key of the pass, job alert, trailer and canvas tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice5), got)
slice6 = ["stale_waits", "anchors", "caller_keys", "glossary", "idle", "registry_snapshot", "machines_panel"]
got = unused({table: {"no_such_key": 1} for table in slice6})
check("notes: a misspelt key of the stale waits, offers, caller key, glossary, park, last-good copy and machines panel tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice6), got)
check("notes: the retired [idle] hours and stuck_to and [machines_panel] ssh_hosts get no second line", unused({"idle": {"hours": 2, "stuck_to": "x"}, "machines_panel": {"ssh_hosts": {}}}) == [], unused({"idle": {"hours": 2, "stuck_to": "x"}, "machines_panel": {"ssh_hosts": {}}}))
slice7 = ["portal", "close", "invites", "android_app_links"]
got = unused({table: {"no_such_key": 1} for table in slice7})
check("notes: a misspelt key of the portal, close, invites and app links tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice7), got)
slice8 = ["health", "agent_state", "ui", "job_gap", "vm_github"]
got = unused({table: {"no_such_key": 1} for table in slice8})
check("notes: a misspelt key of the health check, agent state, pages, job gap and VM token tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice8), got)
check("notes: the removed [ui] answer_frame_origins stays unsaid", unused({"ui": {"answer_frame_origins": []}}) == [], unused({"ui": {"answer_frame_origins": []}}))
slice9 = ["released", "front", "web", "pages"]
got = unused({table: {"no_such_key": 1} for table in slice9})
check("notes: a misspelt key of the released, front, web and project page tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice9), got)
check("notes: the retired [front] back and idle_peers_to_background get no unread-key line", unused({"front": {"back": "x", "idle_peers_to_background": True}}) == [], unused({"front": {"back": "x", "idle_peers_to_background": True}}))
got = C.notes({"runner": {"enabled": True}})
check("notes: the retired [runner] enabled keeps its own line and gets no second one", sum("[runner] enabled" in line for line in got) == 1 and unused({"runner": {"enabled": True}}) == [], got)
check("notes: a table with no typed settings yet is not judged", unused({"router": {"no_such_key": 1}, "freshness": "soon"}) == [], unused({"router": {"no_such_key": 1}}))

print(f"{n[0] - len(fails)}/{n[0]} checks passed")
sys.exit(1 if fails else 0)
