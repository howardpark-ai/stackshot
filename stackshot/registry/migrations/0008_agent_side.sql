-- front or back on every agent, and one front on a personal board.
-- `side` follows `role`, so no writer can leave the two apart: a row of role `front` is a front, every other row (no role, a project-less row) is a back agent.
ALTER TABLE agents ADD COLUMN side text NOT NULL GENERATED ALWAYS AS (CASE WHEN role = 'front' THEN 'front' ELSE 'back' END) STORED;

DO $$
DECLARE at text;
BEGIN
  SELECT string_agg(name, ', ' ORDER BY name) INTO at FROM (
    SELECT b.name FROM boards b JOIN agents a ON a.board = b.name AND a.side = 'front' WHERE b.kind = 'personal' GROUP BY b.name HAVING count(*) > 1) two;
  IF at IS NOT NULL THEN
    RAISE EXCEPTION 'a personal board has one front, these have more: %', at USING ERRCODE = 'unique_violation';
  END IF;
END $$;

-- Checked at commit, so one save may move the front from one agent to another. The lock on the board's row makes two writers take turns.
CREATE FUNCTION agents_one_front() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE at text; fronts text;
BEGIN
  IF TG_TABLE_NAME = 'boards' THEN at := NEW.name; ELSE at := NEW.board; END IF;
  PERFORM 1 FROM boards WHERE name = at AND kind = 'personal' FOR NO KEY UPDATE;
  IF FOUND THEN
    SELECT string_agg(name, ', ' ORDER BY name) INTO fronts FROM agents WHERE board = at AND side = 'front' HAVING count(*) > 1;
    IF fronts IS NOT NULL THEN
      RAISE EXCEPTION 'a personal board has one front: % would have %', at, fronts USING ERRCODE = 'unique_violation', CONSTRAINT = 'agents_one_front';
    END IF;
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER agents_one_front AFTER INSERT OR UPDATE ON agents DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.role = 'front') EXECUTE FUNCTION agents_one_front();
CREATE CONSTRAINT TRIGGER boards_one_front AFTER INSERT OR UPDATE OF kind ON boards DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.kind = 'personal') EXECUTE FUNCTION agents_one_front();

-- GREATEST: applied after a higher-numbered migration, this one must not lower the number.
UPDATE registry_state SET schema_version = GREATEST(schema_version, 8) WHERE id = 1;
