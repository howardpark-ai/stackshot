"""server._start_background run for real with each of its steps swapped for a recorder: → the steps' names in the order the start called them. No migration runs and no thread of the runner
starts. A suite that pins when one step of the start runs asks here, so it follows the calls and not the text of the function."""
import threading

class _Stop(Exception): pass

def start_order(server) -> list:
    events, saved, roles_ran = [], [], threading.Event()
    def put(obj, attr, val):
        saved.append((obj, attr, getattr(obj, attr))); setattr(obj, attr, val)
    def step(obj, attr, ret=None):
        def run(*_a, **_k): events.append(attr); return ret
        put(obj, attr, run)
    def roles(**_k): events.append("_roles_sync_safe"); roles_ran.set()
    def stamp():
        roles_ran.wait(0.5)      # a roles thread started ahead of the stamp writes its name first; with none started this only passes the time
        events.append("stamp_registry")
    def runner_start(): events.append("start"); raise _Stop()
    after = list(server._stopping.AFTER_START)
    try:
        put(server, "_roles_sync_safe", roles)
        put(server._prj, "stamp_registry", stamp)
        put(server._wc, "record", lambda *_a, **_k: "")
        step(server._stallsvc, "stall_pause_reload"); step(server._stallsvc, "stall_pause_check")
        step(server._cfg, "notes", []); step(server._wait_fixes, "_wait_alias_check")
        for n in ("migrate_holds", "migrate_needs", "_session_ids_pass", "migrate_owner_mover", "_retire_rank_pass", "_close_marks_pass", "_nested_steps_pass"):
            step(server._migrations, n)
        step(server._migrations, "_mover_backfill_pass", [])
        step(server._handoff, "handoff_repair_pass"); step(server._wakes, "wake_pass"); step(server._stamp_svc, "_phase_tick")
        step(server._board_pages, "first_draw")
        step(server._runner, "record_server_start"); put(server._runner, "start", runner_start)
        try: server._start_background()
        except _Stop: pass
    finally:
        for obj, attr, val in reversed(saved): setattr(obj, attr, val)
        server._stopping.AFTER_START[:] = after
    return events

def in_order(events, *names) -> bool:
    """Every name was called, and their first calls came in this order."""
    at = [events.index(n) if n in events else -1 for n in names]
    return -1 not in at and at == sorted(at)
