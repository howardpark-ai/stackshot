-- Stage 8, expand step two: the constraints that need the backfill. Run it after tools/registry_boards_backfill.py --apply (on a database with no member or address rows it needs no backfill).
--
-- A link row with no kind, or a board name `boards` does not hold (in a link or in an address), stops this migration whole, and the database stays as it was.

DO $check$
BEGIN
    IF EXISTS (SELECT 1 FROM member_boards WHERE kind IS NULL) THEN
        RAISE EXCEPTION 'member_boards has rows with no kind: run tools/registry_boards_backfill.py --apply first';
    END IF;
    IF EXISTS (SELECT 1 FROM member_boards mb WHERE NOT EXISTS (SELECT 1 FROM boards b WHERE b.name = mb.board AND b.kind = mb.kind)) THEN
        RAISE EXCEPTION 'member_boards has a board that boards does not hold with that kind: run tools/registry_boards_backfill.py --apply first';
    END IF;
    IF EXISTS (SELECT 1 FROM board_addresses a WHERE NOT EXISTS (SELECT 1 FROM boards b WHERE b.name = a.board)) THEN
        RAISE EXCEPTION 'board_addresses has a board that boards does not hold: run tools/registry_boards_backfill.py --apply first';
    END IF;
END
$check$;

ALTER TABLE member_boards ALTER COLUMN kind SET NOT NULL;
ALTER TABLE member_boards ADD CONSTRAINT member_boards_board_kind_fk FOREIGN KEY (board, kind) REFERENCES boards (name, kind);
ALTER TABLE board_addresses ADD CONSTRAINT board_addresses_board_fk FOREIGN KEY (board) REFERENCES boards (name);

UPDATE registry_state SET schema_version = 4 WHERE id = 1;
