-- A stored record for each agent: the one board it is on, which it must have, and the project it works on, which it may not have. Nothing is dropped or renamed.
--
-- Nothing in the running system reads `agents` yet: tools/registry_agents_backfill.py fills it from each board's project record, and each save of a record keeps its board's rows (registry/agents.py). There is no projects table, so `project` is
-- held to the shape of a project id and not to a row.

CREATE TABLE agents (
    name    text PRIMARY KEY CHECK (name = btrim(name) AND name <> ''),
    board   text NOT NULL REFERENCES boards(name),
    project text CHECK (project IS NULL OR project ~ '^prj_[0-9a-f]{8}$')
);

-- two names that differ only in case are one agent
CREATE UNIQUE INDEX agents_name_fold ON agents (lower(name));

UPDATE registry_state SET schema_version = 5 WHERE id = 1;
