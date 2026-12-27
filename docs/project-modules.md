# Project modules: the record, the verbs and moving pages

What this page covers: the module notes of `stackshot/projects/project_registry.py`, `project_verbs.py` and `move_pages.py`. The behavior they serve is told in [Projects](projects.md). Back to the [README](../README.md).

## project_registry.py

the projects of the project record: one entry per permanent project id, and the one place the registry's readers resolve a project.

A project is defined on its own. Its entry in `<store>/project-record.json` (the section `projects`, keyed by the permanent id `prj_<8 hex>`) holds what the
project is; the knowledge-base page it points at is one optional field of it. The page's own lines (`display-name:`, `agents:`, `status:`, `hub:`) are what the
registry was derived from until now; with an entry, the entry is read first and the page line is the fallback. A project with no entry is read exactly as before.

An entry (every field optional unless said):

    name           the project's name, the prefix of its agents' names (`<name>-<role>`)
    title, type    what the registry shows ("project")
    scope          one of [project_scopes] order
    status         "active" | "archived" (default active)
    agents         {agent name: {"role": "front" | "lead" | "builder" (absent: a background agent with no role), "mandate_line": str, "keeper": true, "surface": str}} in the order the project lists them (the first builder listed is the builder). `keeper: true` marks the
                   project's keeper: at most one agent of the entry carries it (a second flag is ignored and reported, never an error); with none the keeper is derived (keeper.py).
                   `surface` is where a front agent talks with him: absent means "sala" (the session list), and "slack" is an agent that answers his Slack app messages. Only a value other than
                   "sala" is stored. A non-sala agent is a front agent for the gates that guard front agents, but it is never the keeper, never a background agent and never named -main, and no
                   picker of "the project's front agent" (the -main agent, the keeper, a successor, a recipient of a router or audit notice) chooses it.
                   `role` is the agent's stored role on the project, the one source of its side and of the board roster (core/roster.py): a front agent holds `front`, a background agent `lead` or `builder` (at most one
                   agent of the entry holds each) or no role at all (a plain background agent; the roster reports it as `role-missing` drift and never guesses a role). No writer stores a `front` flag any more.
                   Only the record's own verbs write the role. Not the name-derived `role` the views show (`<name>-<role>`): that one is never stored.
                   The side an entry is on is read through `agent_is_front`: front exactly when the role is `front`. An entry that stores no role is a background agent. A leftover `front` flag is not read: parse still accepts one that agrees with the role and refuses one that disagrees, and a flag true with no role reads as a background agent.
    page_keepers   {sub-page key: agent name}: the sub-pages under this project's page that carry a keeper mark of their own (keeper.py). The agent need not be on this project's map, only listed by some
                   project; a name nobody lists, or a key that is no page under the project, is ignored and reported on this project's row (`keeper_problems`), never an error. An empty name hands the
                   page back to the page above it (its keeper follows that page's)
    hub            the page key of the project this one belongs to ("" = none)
    page           the pointer to the project's knowledge-base page: a page key of this instance's page store, or any link to another knowledge base; absent = the project has none
    former_keys    page keys the project's page had before ("projects/old-name"), so a stored key still finds the project
    former_names   names the project had before
    former_agents  names of agents a retire or a rename took off the agents map (at most the last 50; a keeper mark that names one is reported as `keeper-retired`)
    made, retired  {"at": ISO time, "by": who, "how": "made" | "adopted" | "migrated"}; `retired` only once the status is archived. `made.revision` (adopted only) is the revision of the page the entry was read from

The section is versioned (`projects_schema`, 1) and sits beside the older tables of the file (`ids`, `pending_agents`, `marks`) whose schema stays 1: a code that
does not know the section keeps it untouched when it rewrites the file (projects.py `_read` keeps every other top-level field).

The read path, in one place:

    entries()       every entry by id, read from the file when it changed; {} when there is none or the section is damaged (the readers then fall back to the pages)
    resolve(x)      an id, a page key (a current page or one of a project's former keys), a bare slug or a former name → the project's view, or None
    page_key_of(i)  the page key of the project with id i, "" when it has none (or none that is a key)
    pageless(x)     the view of a project the record says has no page, else None
    apply(reg)      the page registry with the entries laid over it (title, type, name → session/role, status, hub, agents, scope), page lines where an entry has no field

The registry as the server reads it, and the two files it keeps (the helpers that more than one part of the server reads):

    _registry(name)       a registry file of the store ([registries]); `projects` has the record's entries laid over the pages' lines
    _roles_sync()         <state>/roles.json, every session's role, rewritten when the roles changed or the file is ROLES_EVERY old (`_roles_sync_safe` also keeps projects.json)
    _projects_sync()      <state>/projects.json, the project record's published file

Stdlib only at load: config.py, readonly.py, store.py (core/) and keeper.py (itself stdlib only at load) are its imports. projects.py, anchors.py and renamed_agents.py are imported inside the functions that need them, since they import this module;
so is the router (router_live, with the anchors and routing modules it reads): keeper.derive imports it lazily, the first time a row's keeper is derived (apply, for the rows an entry changes), never at load.

## project_verbs.py

the verbs that write a project's identity: the record first, then the page mirror.

A project is defined by its entry in the project record (project_registry.py). Every write to what a project is goes through one of these verbs, so that the
record is always the one that is right and the page is a copy stackshot writes from it:

    create       a new project: name, scope, and optionally a page (made from the template only when asked to)
    adopt        a project from a page that never had one: the page is read once, the entry is written from it (`how: adopted`, with the page revision read), and from then on the page is only a pointer
    rename       the project's name: the id stays, the old name goes to `former_names`, the pending agents under the old name are dropped
    move_page    the project's page moves to another key (rename_page.py does the page half): the old key goes to `former_keys`
    set_page     points an existing project's entry at a page key (the entry's `page` and its id row only; no page is made or moved, no line written); another page already there needs `replace`, and the old key goes to `former_keys`
    archive      status archived, with who, when and how; reopen puts it back to active
    agent_move   an agent's entry from a project of one board to a project of another (the target first, then the source's retire; the target board's own tool writes its record)
    agent_add / agent_mandate / agent_background / agent_retire / agent_rename   the project's agents map, with its mandate lines (agent_mandate changes the line of an agent already listed;
                 agent_background turns a listed front agent into a background one, mark and status kept). The keeper is a mark
                 on one agent of the map (keeper.py): agent_add marks a project's first agent, agent_retire moves the mark of the agent that leaves (to the builder, else the -main agent, else nobody, said in
                 the answer), agent_rename makes it follow the new name, and the board's own fields (front, audit_agent, builder) that name the agent
    keeper       moves the mark to another listed agent: a dry run unless asked to apply, and the apply keeps an undo file (project_restore.py's, taken back with `restore --undo`)
    page_keeper  sets the own mark of sub-pages (`page_keepers` on the entry of the project above each page), or clears them so they follow the keeper above: the same dry run, undo file and record-only write as `keeper`
    restore      the record, or one project of it, put back from a past revision of the store's history in its repository (project_restore.py): a dry run unless asked to apply, with an undo file

Each verb is one atomic change of the record under the record's own lock (projects.locked: the same flock every writer of the file takes), then a write of the page mirror if
the project has a page in this instance's page store. The mirror is two lines of the page's frontmatter and nothing else: `display-name:` (the project's name) and `status:`;
the project's agents are in the record alone, and a page's `agents:` block is neither read nor written. It is computed from the record as it is when it is written, never from what an earlier step meant to write, so two
verbs at once leave the same page whichever writes last; a page edit by anyone else to one of the two lines is overwritten by the next mirror write. If the mirror cannot be
written the verb says so in its answer (`mirror.state` = "failed") and the record is already right: nothing is rolled back, and `mirror()` writes it again.

The copy is retired per page and everywhere: a page in a brain marked `shared` ([[brains]] shared = true, brains.shared_refusal) is never written, and `[pages] copy_project_lines = false` stops it on every brain; the
verb's answer then says `mirror.state` = "retired" with the reason, and the page store is not called. The switch retires the copied lines only: a page asked for with `make_page` is still made from the template on a brain not marked shared (`mirror.state` = "written", the template's own `display-name:` and `status:` lines), while a shared brain is never written, a new page included. The record is what readers use: `projects.fields` (python3 -m stackshot projects fields) reads it first and the page's lines
for a project the record does not hold yet.

A project with no entry yet (the migration has not run, or not reached it) gets its entry from the page lines the registry derives, with the migration's own function (`derive_entry`), at its
first verb; the project's pending agents (agents the form registered before this) are folded into the entry in the same write. A project with no page has no mirror and no page store call at all.

Every verb takes `dry=True`: the answer is what would be written (the new entry, the page text it would put as a diff summary), and nothing is written to the record or the page.
`restore` is the one verb that is a dry run unless `apply=True`, and the one that writes no page mirror: it puts the record back as it was saved, and `mirror` writes the page lines from it after.

Stdlib plus the repo's modules (config, projects, project_registry, pages, page_debt); no network, no gbrain call except through the page store the caller passes.

## move_pages.py

move a project's pages from one gbrain brain to another, same slugs, byte for byte (on the brain host, or where the CLI reaches the brain: a local-engine brain by its database settings, a thin client by its client secret).

A page is never retyped: each is read from the source brain and put into the target brain as it stands, its timeline and metadata with it. The
source keeps every page until a pointer replaces it, and nothing is ever deleted on the source. The default is a dry run: nothing is written
anywhere (no brain, no manifest, no ledger) until `--apply`.

    move_pages.py --from-home DIR --to-home DIR [--from-env FILE] [--to-env FILE] --phase plan|copy|verify|stub --prefix SLUG [--apply] [options]
    move_pages.py ... --phase stub --to-mirror URL --restub [--apply]   rewrite the link of a pointer page this tool already stubbed
    move_pages.py ... --undo-copy [--apply]     delete from the TARGET the pages the ledger lists (never the source)

Phases (run in this order, each one repeatable):

    plan    list the pages, their sizes, timeline-row and facts-row counts, the links that point outside the moved set and the mirror-URL count; writes nothing
    copy    put each page into the target and read it back (batches of 25, a read-back after each). A page the target already holds with the same content is
            skipped; a page whose source changed since the manifest is put again; a page that stands in the target and is not ours is refused. A source page that is already a pointer page (type: redirect) and was not stubbed by this tool is skipped by copy, verify and stub. Re-run after a
            failure: the finished pages are skipped.
    verify  source against target: pages, bytes, timeline rows and facts rows in total, and the body of each page byte for byte (frontmatter and trailing newlines left out: the brain stamps its own keys and trims trailing blank lines). A page that matches is
            marked verified in the manifest (with --apply).
    stub    only a page whose copy verified and whose source revision still equals the manifest's: the source page becomes a short pointer to the new
            brain. Its timeline section (marker, heading and every dated row) is kept as it stands and the "Moved to" row follows the last one, because the brain
            refuses a put that would drop timeline rows. A page that changed since the copy is refused and reported (copy it again, verify again).
            The brain refuses a put that shrinks a page over 256 KB to under half (page_shrink_refused); the stub then retries once with --allow-shrink (the revision guard stays) and says so, because the page is a verified copy.
            --restub (only with --phase stub and --to-mirror): a page the manifest marks `stubbed` is not skipped but gets its pointer's link rewritten to --to-mirror (the label is the target page's
            name or title); nothing else in the pointer changes, its timeline rows included. A page that is not stubbed is left alone. The live pointer is read first: one that already carries the
            link is not put again. The manifest entry records `restubbed` (the URL), so a second run skips the page. A dry run (the default) writes nothing.

Which pages: the slugs of the SOURCE brain's own list that are `--prefix` (required: the project's top page) or stand under it, compared with the
project record's page keys (pages the record lacks and record keys with no page are reported). `--keep SLUG` (repeatable) leaves a page out;
`--only SLUG` (repeatable) and `--limit N` narrow a run to part of the set (the moved set for the link report stays the whole set); with --restub, N counts the pages put or marked, not the pages listed.

Links: slugs stay the same, so a [[wikilink]] between moved pages stays valid. A [[link]] or a notes-repo mirror URL that points at a page
outside the moved set is only listed, never changed; mirror URLs inside a moved page stay as written (they are history).

--from-env / --to-env name env files with the database settings of each brain (read into the CLI's environment, never printed).

A brain that is a THIN CLIENT of a remote gbrain (the main brain on a client box: its CLI refuses `gbrain call <tool>` with `requires_local_engine` and forwards only the named commands) can be the SOURCE.
The side is recognised by that refusal and its later calls go straight to the named commands: `list --slug-prefix P --sort slug --limit 100 --offset N --json` (the page list, with each page's source_id),
`get SLUG --include-content --content-only --json` (the page; `get SLUG --json` for one too large for one response, which the CLI then pages),`timeline SLUG --limit N --json` (the timeline rows) and `put SLUG [--expected-revision REV]` (the stub). The client secret comes from the
`secret_file` of the configured brain ([gbrain] or [[brains]]) whose `home` is the side's `--from-home` / `--to-home`, read at each call through brains.prepare as rename_page does, and never printed; a thin
side with no readable secret is refused. A thin client's timeline answer can be cut at 100 rows: a page that reaches it is compared by its text only (verify says so). If a list names no source_id for a page,
the multi-source guard cannot check that page: a dry run says so, and `--apply` is refused unless `--assume-default-source` takes those pages as the default source's. `--undo-copy` deletes through
`call delete_page`, which a thin client refuses: use it on a local-engine target.
--manifest FILE (default <state>/move-pages/manifest.json) keeps what was copied and verified; the ledger of every put is beside it
(<manifest>.ledger.jsonl). --mirror-dir DIR also writes each page, once it reads back from the target, to DIR/<slug>.md (a dry run lists the files; a rerun writes the same bytes;
verify compares the files with the target). --to-mirror URL (with {slug}) and --to-name NAME are what the stub says about the new place.
