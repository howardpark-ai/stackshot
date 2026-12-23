-- agents' own facts: `role` (front is the front mark; NULL is a background agent with none), `keeper` (the project keeper flag) and `keeper_pages` (the sub-pages the agent keeps).
-- `keeper` NULL: no writer has written this row's facts, and the project record answers for them (every row until a record save or tools/registry_agents_backfill.py --apply).
ALTER TABLE agents
    ADD COLUMN role text CHECK (role IN ('front', 'lead', 'builder')),
    ADD COLUMN keeper boolean,
    ADD COLUMN keeper_pages text[] NOT NULL DEFAULT '{}',
    ADD CONSTRAINT agents_facts_written CHECK (keeper IS NOT NULL OR (role IS NULL AND keeper_pages = '{}'));

UPDATE registry_state SET schema_version = 7 WHERE id = 1;
