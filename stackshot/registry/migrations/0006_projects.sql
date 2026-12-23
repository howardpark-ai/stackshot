-- Every project has a board, and an agent's project is on the agent's board. A project is a permanent id of one board's project record; the records stay where the rest of a project is held.
-- Seeded from the rows of `agents`: an id that agents of two boards hold fails the whole migration. tools/registry_agents_backfill.py --apply adds the projects that have no agent.

CREATE TABLE projects (
    id    text PRIMARY KEY CHECK (id ~ '^prj_[0-9a-f]{8}$'),
    board text NOT NULL REFERENCES boards(name),
    UNIQUE (id, board)
);

INSERT INTO projects (id, board) SELECT DISTINCT project, board FROM agents WHERE project IS NOT NULL;

-- an agent with no project passes: a foreign key with a NULL column is not checked
ALTER TABLE agents ADD CONSTRAINT agents_project_board FOREIGN KEY (project, board) REFERENCES projects (id, board);

UPDATE registry_state SET schema_version = 6 WHERE id = 1;
