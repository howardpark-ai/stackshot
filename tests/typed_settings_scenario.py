"""Scenario test for the settings that config.py declares once: [runner], [wait_guard], [freshness], [steps], [registry_audit], [board_check], [items_api], [ladder], [answer_timeline], [presence], [locks], [ask], [background_agent], [green_pr], [waiting], [autospawn], [job_alert], [said], [terminal], [canvas], [for_you], [step_proof], [check], [stale_waits], [anchors], [caller_keys], [glossary], [idle], [registry_snapshot], [machines_panel], [portal], [close], [invites], [android_app_links], [health], [agent_state], [ui], [job_gap], [vm_github], [released], [front], [web], [pages], [crossing_report], [refusal_report], [rulebook_scan], [standby_copy], [page_rule], [page_gate], [project_scopes], [audit], [catch_report] and [registry_database].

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
from stackshot.tools import crossing_report as CR, refusal_report as RR, rulebook_scan as RB, standby_push as SP  # noqa: E402
from stackshot.projects import pages as PG, projects as PRJ  # noqa: E402
from stackshot.web import page_debts as PD  # noqa: E402
from stackshot.model import title_label as TI  # noqa: E402
from stackshot.tools import catch_report as CA  # noqa: E402
from stackshot.registry import connect as RC  # noqa: E402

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
for written, want in (("box-vm", ("box-vm",)), (" box-vm ", ("box-vm",)), ("host:primary", ("host:primary",)), (0, ()), ("", ()), ([], ()),
                      (["box-vm", " two-vm ", "", "box-vm"], ("box-vm", "two-vm"))):
    C.CFG["vm_github"] = {"machine": written, "token_machines": written, "app_dir": "/x"}
    check(f"[vm_github] token_machines = {written!r} reads {want!r} beside an app folder", VM.machines() == want, VM.machines())
C.CFG.pop("vm_github")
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

def tool(mod, name):
    return lambda: mod.settings()[name]
C.CFG.pop("audit", None)
summary = C.audit_summary_to()
for mod, table, sender in ((CR, "crossing_report", CR.SENDER), (RR, "refusal_report", RR.SENDER), (RB, "rulebook_scan", RB.SENDER)):
    on = table == "crossing_report"
    reads(table, "enabled", tool(mod, "enabled"), [(UNSET, on), (True, True), (" Yes ", True), ("on", False), (1, True), (False, False), ("off", False)])
    reads(table, "sender", tool(mod, "sender"), [(UNSET, sender), ("", sender), (" s ", "s"), (0, sender), (5, "5"), ("host:primary", "host:primary")])
for mod, table in ((CR, "crossing_report"), (RR, "refusal_report")):
    reads(table, "to", tool(mod, "to"), [(UNSET, summary), ("", summary), (" projects/desk ", "projects/desk"), ("host:primary", "host:primary")])
reads("refusal_report", "top", tool(RR, "top"), [(UNSET, 6), (1, 1), (20, 20), (True, True), (0, 6), (21, 6), ("7", 6), (2.0, 6)])
for key, field, default in (("keeper", None, None), ("terms", "terms", RB.CHECKOUT / "tests/retired_terms.toml"), ("server", "server", RB.CHECKOUT / "stackshot/web/server.py")):
    if field:
        reads("rulebook_scan", key, tool(RB, field), [(UNSET, default), ("", default), (" /x/a ", pathlib.Path("/x/a")), ("a/b", RB.CHECKOUT / "a/b")])
reads("rulebook_scan", "server", tool(RB, "server"), [("server.py", RB.CHECKOUT / "stackshot/web/server.py")])
reads("rulebook_scan", "sala", tool(RB, "sala"), [(UNSET, "sala"), (" /x/s ", "/x/s"), (0, "sala")])
reads("rulebook_scan", "sala_keeper", tool(RB, "sala_keeper"), [(UNSET, RB.SALA_KEEPER), (" k ", "k"), (0, RB.SALA_KEEPER)])
reads("rulebook_scan", "sala_lib", tool(RB, "sala_lib"), [(UNSET, pathlib.Path(os.path.expanduser(RB.SALA_LIB))), (" /x/lib ", pathlib.Path("/x/lib"))])
reads("rulebook_scan", "help_verbs", tool(RB, "help_verbs"), [(UNSET, ["op"]), ([], []), (["a", 5], ["a", "5"]), ("a", ["op"])])
reads("rulebook_scan", "files", tool(RB, "files"), [(UNSET, []), ([], []), ([{"glob": " a ", "keeper": " k "}, {"glob": ""}, "x", {"glob": "b"}], [{"glob": "a", "keeper": "k"}, {"glob": "b", "keeper": RB.KEEPER}])])
C.CFG["rulebook_scan"] = {"keeper": " mine ", "files": [{"glob": "b"}]}
check("[rulebook_scan] keeper is the keeper of a set that names none", RB.settings()["files"] == [{"glob": "b", "keeper": "mine"}], RB.settings()["files"])
C.CFG.pop("rulebook_scan")

key_file = T / "push_key"; key_file.write_text("")
push = {"push_to": "u@h", "push_key": str(key_file), "push_known_hosts": str(key_file)}
for written, want in ((UNSET, 300.0), (5, 5.0), ("7", 7.0), (540, 540.0)):
    C.CFG["standby_copy"] = dict(push, **({} if written is UNSET else {"push_timeout": written}))
    got = SP.settings(C)
    check(f"[standby_copy] push_timeout = {'unset' if written is UNSET else repr(written)} reads {want!r}", got == ("u@h", str(key_file), str(key_file), want), got)
for name, written in (("push_to", ""), ("push_to", "-x"), ("push_key", ""), ("push_known_hosts", " "), ("push_timeout", 0), ("push_timeout", True), ("push_timeout", 541)):
    C.CFG["standby_copy"] = dict(push, **{name: written})
    try:
        got = SP.settings(C)
    except SP.Refused as e:
        got = str(e)
    check(f"[standby_copy] {name} = {written!r} is refused by name", isinstance(got, str) and f"[standby_copy] {name}" in got, got)
C.CFG.pop("standby_copy")

for accessor in (PG._slack, PD._page_slack):
    reads("page_rule", "slack_seconds", accessor, [(UNSET, 300), (0, 300), (5, 5), ("7", 7), (2.9, 2)])
for written, want in (({}, 30), ({"grace_minutes": 0}, 0), ({"grace_minutes": "7"}, 7)):
    C.CFG["page_rule"] = written
    check(f"[page_rule] {written!r} reads a grace of {want}", PD._grace_min() == want, PD._grace_min())
C.CFG.pop("page_rule")
os.environ.pop("KEEPER_CURRENCY", None)
reads("page_gate", "keeper_currency", PG.currency, [(UNSET, "off"), (" keepers ", "keepers"), ("stewards", "keepers"), ("all", "all"), (["a", " "], {"a"}), ("a, b", {"a", "b"})])
reads("project_scopes", "order", PRJ.scopes, [(UNSET, ["general"]), ([], ["general"]), (["work", "home"], ["work", "home"])])
reads("project_scopes", "default", PRJ.default_scope, [(UNSET, "general"), ("", "general"), ("nope", "general")])
reads("project_scopes", "retired_statuses", PRJ.retired_statuses, [(UNSET, set(PRJ._RETIRED)), ([" Gone "], {"gone"}), ([], set()), ("gone", set(PRJ._RETIRED))])
C.CFG["project_scopes"] = {"order": ["work", "home"], "default": "home", "orgs": ["work"], "by_prefix": {"infra/": "work"}, "by_tag": {"w": "work"}}
check("[project_scopes] default, by_prefix and by_tag and orgs are read", (PRJ.default_scope(), PRJ.display_name_for("infra/x"), PRJ._own_scope({"tags": ["w"]}), PRJ.page_front("projects/x", "X", "home", now=0)["org"]) == ("home", "work-x", "work", "home"))
check("[project_scopes] order names the title tags", "[work] " in TI.prefixes() and "[home] " in TI.prefixes(), TI.prefixes())
C.CFG.pop("project_scopes")

for key in ("enabled",):
    reads("audit", key, C.audit_enabled, [(UNSET, False), (True, True), (" YES ", True), ("1", True), ("on", False), (False, False)])
reads("audit", "enabled", C.audit_registry_on, [(UNSET, True), (False, False), (0, True), ("false", True)])
reads("audit", "agent", C.audit_agent, [(" a1 ", "a1")])
reads("audit", "project", C.audit_project, [(UNSET, "demo/board"), ("", "demo/board"), (" a/b ", "a/b")])
reads("audit", "at", C.audit_at, [(UNSET, ["05:00"]), ("7:30", ["07:30"]), (["20:00", "05:00", "05:00", "x"], ["05:00", "20:00"]), ("hourly", ["05:00"])])
reads("audit", "at", C.audit_hourly, [(UNSET, False), (" Hourly ", True), (["05:00", "hourly"], True)])
for key, fn, d, low in (("max_calls", C.audit_max_calls, 40, 0), ("max_minutes", C.audit_max_minutes, 100, 1), ("threshold", C.audit_threshold, 5, 1)):
    reads("audit", key, fn, [(UNSET, d), (7, 7), ("8", 8), (-1, d), (True, d), (2.5, d), ("x", d), (low, low)])
reads("audit", "max_minutes", C.audit_max_minutes, [(500, 110)])
for key, fn, d in (("front_step_move_hours", C.audit_front_step_move_hours, 3.0), ("remind_hours", C.audit_remind_hours, 6.0), ("wait_end_settle_minutes", C.audit_wait_end_settle_minutes, 60.0)):
    reads("audit", key, fn, [(UNSET, d), ("", d), (0, 0.0), ("2.5", 2.5), (True, d), (-1, d), ("x", d), (float("inf"), d), (float("nan"), d)])
reads("audit", "mode", C.audit_mode, [(UNSET, "script"), (" Agent ", "agent"), ("x", "script")])
reads("audit", "wait_end", C.audit_wait_end, [(UNSET, "fix"), (" ASK ", "ask"), ("off", "off"), (False, "fix")])
reads("audit", "orphan_handover", C.audit_orphan_handover, [(UNSET, "report"), ("Apply", "apply"), ("off", "off"), ("x", "report")])
reads("audit", "pattern_review", C.audit_pattern_review, [(UNSET, "off"), (" Shadow", "shadow"), ("x", "off")])
for key, fn in (("hourly_line", C.audit_hourly_line), ("hand_idle", C.audit_hand_idle), ("mover_tell", C.audit_mover_tell), ("busy_tell", C.audit_busy_tell), ("balance", C.audit_balance)):
    reads("audit", key, fn, [(UNSET, True), (True, True), (False, False), ("true", False), (1, False)])
for key, fn, d in (("busy_tell_hours", C.audit_busy_tell_hours, 4.0), ("balance_minutes", C.audit_balance_minutes, 10.0)):
    reads("audit", key, fn, [(UNSET, d), (7, 7.0), (0, 1.0), ("7", d), (True, d), (float("inf"), d), (float("nan"), d)])
reads("audit", "builder", C.audit_builder, [(" b1 ", "b1")])
reads("audit", "main", C.audit_main, [(" m1 ", "m1")])
reads("audit", "stale_feed_project", C.audit_stale_feed_project, [(UNSET, ""), (" p ", "p"), (0, "")])
reads("audit", "summary_to", C.audit_summary_to, [(UNSET, C.REPORT_TO), (" a/b ", "a/b"), ("a b", C.REPORT_TO), (5, C.REPORT_TO)])
reads("audit", "model", C.audit_model, [(UNSET, ""), (" m ", "m")])
reads("audit", "lane", C.audit_lane, [(UNSET, ""), (" bed-rock ", "bed-rock"), ("A b", "")])

def whole(table, value, accessor):
    C.CFG[table] = value
    try: return accessor()
    finally: C.CFG.pop(table, None)

got = whole("catch_report", {}, CA.settings)
check("[catch_report] unset reads its defaults", (got["enabled"], got["top"], got["sender"]) == (False, 5, CA.SENDER), got)
got = whole("catch_report", {"enabled": "Yes", "to": "host:primary", "top": 20, "sender": " s "}, CA.settings)
check("[catch_report] reads what is written, a host word as written", got == {"enabled": True, "to": "host:primary", "top": 20, "sender": "s"}, got)
for top in (0, 21, "3", 2.0):
    got = whole("catch_report", {"top": top}, CA.settings)
    check(f"[catch_report] top = {top!r} reads 5", got["top"] == 5, got)

reg = {"host": " ~/sock ", "password_file": " /x/pw ", "port": 5433, "dbname": " d ", "user": " u ", "connect_timeout_seconds": 2, "cache_seconds": 7}
got = RC.settings({"registry_database": reg})
check("[registry_database] reads what is written", got == RC.Settings(os.path.expanduser("~/sock"), 5433, "d", "u", "/x/pw", 2.0, 7.0), got)
got = RC.settings({"registry_database": {"host": "h", "password_file": "/x/pw"}})
check("[registry_database] unset reads its defaults", (got.port, got.dbname, got.user, got.timeout, got.cache) == (5432, "registry", "registry", RC.DEFAULT_TIMEOUT, RC.DEFAULT_CACHE), got)
for bad in ({"port": 0}, {"port": True}, {"dbname": " "}, {"user": 5}, {"host": ""}):
    check(f"[registry_database] {bad} is no database", RC.settings({"registry_database": {**reg, **bad}}) is None)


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
             *(("crossing_report", k) for k in ("to", "sender")), *(("refusal_report", k) for k in ("to", "top", "sender")),   # commented there
             *(("rulebook_scan", k) for k in ("files", "keeper", "terms", "server", "sala", "help_verbs", "sender", "sala_lib", "sala_keeper")),
             ("page_gate", "keeper_currency"),   # set there; unset reads "off"
             *(("project_scopes", k) for k in ("order", "default", "orgs", "retired_statuses", "by_prefix", "by_tag")),   # their defaults are in projects/projects.py
             *(("audit", k) for k in ("agent", "project", "at", "builder", "main")),   # set to an instance's values there
             *(("catch_report", k) for k in ("to", "top", "sender")),   # commented there
             *(("registry_database", k) for k in ("host", "password_file", "port", "dbname", "user", "connect_timeout_seconds", "cache_seconds")),   # the whole table is commented: a table there is the registry
             ("released", "repos"), ("released", "last_good"), ("web", "path_prefix"), ("web", "legacy_redirects"), ("web", "client_api_under_name"), ("web", "page_token"),   # optional, commented there
             ("pages", "mirror_source"), ("pages", "mirror_checkout"), ("pages", "mirror_branch"),
             ("vm_github", "token_machines"), ("vm_github", "group"), ("vm_github", "delivery"),   # optional: with any of them left out, no VM is given a token
             ("release_state", "key"),
             *(("review_verdicts", k) for k in ("key", "repos", "alert_to"))}   # optional: off until written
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
slice10 = ["crossing_report", "refusal_report", "rulebook_scan", "standby_copy", "page_rule", "page_gate", "project_scopes",
          "audit", "catch_report", "registry_database"]
got = unused({table: {"no_such_key": 1} for table in slice10})
check("notes: a misspelt key of the report, standby copy, page, project scope, audit and registry database tables is named", sorted(line.split("]")[0][1:] for line in got) == sorted(slice10), got)
retired = {"registry_database": {"read_from_database": True, "write_to_database": True}, "page_rule": {"mode": "x"}, "page_gate": {"mode": "x", "block_after": 1, "steward_currency": "all"}}
check("notes: the retired [page_rule], [page_gate] and [registry_database] keys get no second line", unused(retired) == [], unused(retired))
got = C.notes({"runner": {"enabled": True}})
check("notes: the retired [runner] enabled keeps its own line and gets no second one", sum("[runner] enabled" in line for line in got) == 1 and unused({"runner": {"enabled": True}}) == [], got)
check("notes: a table with no typed settings yet is not judged", unused({"router": {"no_such_key": 1}, "freshness": "soon"}) == [], unused({"router": {"no_such_key": 1}}))

print(f"{n[0] - len(fails)}/{n[0]} checks passed")
sys.exit(1 if fails else 0)
