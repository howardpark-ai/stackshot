-- Stage 8, expand step one: boards, and the kind and role of each member on a board. Nothing is dropped or renamed.
--
-- A board is personal (one user, who is its owner) or shared (several users, at least one an owner when it has any). `boards` holds each board's kind; member_boards gets the kind and the
-- role of the link. The new member_boards.kind is nullable here: the rows that exist hold none until tools/registry_boards_backfill.py --apply has written them (it reads each board's
-- own config, which no SQL can). Migration 0004 then makes `kind` required and adds the two foreign keys, and refuses to run while a row has none.

CREATE TABLE boards (
    name text NOT NULL PRIMARY KEY CHECK (name = btrim(name) AND name <> ''),
    kind text NOT NULL CHECK (kind IN ('personal', 'shared')),
    UNIQUE (name, kind)
);

ALTER TABLE member_boards ADD COLUMN kind text CHECK (kind IN ('personal', 'shared'));
ALTER TABLE member_boards ADD COLUMN role text NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'member'));

-- a personal board's one user is its owner
ALTER TABLE member_boards ADD CONSTRAINT member_boards_personal_owner CHECK (kind IS DISTINCT FROM 'personal' OR role = 'owner');

-- one personal board per user, one user per personal board. A name ending in -brain is a board's brain access (team-brain), not a board of its own: it carries its board's kind and
-- roles but is never counted as another personal board.
CREATE UNIQUE INDEX member_boards_one_personal_per_user ON member_boards (member_id) WHERE kind = 'personal' AND board NOT LIKE '%-brain';
CREATE UNIQUE INDEX member_boards_one_user_per_personal_board ON member_boards (board) WHERE kind = 'personal' AND board NOT LIKE '%-brain';
CREATE INDEX member_boards_board ON member_boards (board);

-- a shared board that has members has an owner. Deferred to the commit, so a writer that deletes the links and inserts them again in one transaction is judged on what it leaves.
CREATE FUNCTION member_boards_need_owner(b text) RETURNS void LANGUAGE plpgsql AS $fn$
BEGIN
    IF EXISTS (SELECT 1 FROM member_boards WHERE board = b AND kind = 'shared')
       AND NOT EXISTS (SELECT 1 FROM member_boards WHERE board = b AND kind = 'shared' AND role = 'owner') THEN
        RAISE EXCEPTION 'a shared board has members and no owner' USING ERRCODE = 'check_violation', CONSTRAINT = 'member_boards_shared_has_owner';
    END IF;
END
$fn$;

CREATE FUNCTION member_boards_owner_trigger() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM member_boards_need_owner(OLD.board);
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM member_boards_need_owner(NEW.board);
    END IF;
    RETURN NULL;
END
$fn$;

CREATE CONSTRAINT TRIGGER member_boards_shared_has_owner AFTER INSERT OR UPDATE OR DELETE ON member_boards
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION member_boards_owner_trigger();

-- a personal board's brain access belongs to that board's one user and to nobody else. Deferred to the commit, like the owner rule below.
CREATE FUNCTION member_boards_personal_brain_trigger() RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE
    stem text := regexp_replace(NEW.board, '(.)-brain$', '\1');
    access text := stem || '-brain';
BEGIN
    IF (SELECT count(DISTINCT member_id) FROM member_boards WHERE board = access AND kind = 'personal') > 1
       OR EXISTS (SELECT 1 FROM member_boards own JOIN member_boards b ON b.board = access
                  WHERE own.board = stem AND own.kind = 'personal' AND b.member_id <> own.member_id) THEN
        RAISE EXCEPTION 'the brain access of a personal board is held by someone other than its user' USING ERRCODE = 'check_violation', CONSTRAINT = 'member_boards_personal_brain_user';
    END IF;
    RETURN NULL;
END
$fn$;

CREATE CONSTRAINT TRIGGER member_boards_personal_brain_user AFTER INSERT OR UPDATE ON member_boards
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION member_boards_personal_brain_trigger();

UPDATE registry_state SET schema_version = 3 WHERE id = 1;
