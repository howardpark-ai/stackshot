-- Stage 4: what a members entry holds besides its boards, aliases and addresses.
--
-- An entry the board registers carries an `invited` object (who invited, when, the Google account that joined first, the accounts it was taken off): the sign-in checks read it, so the database
-- that becomes the write target keeps it, whole, as one JSON object per member (`extra`: every key of the entry except boards, aliases and emails). Nothing here reads it as a column.

ALTER TABLE members ADD COLUMN extra jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(extra) = 'object');

UPDATE registry_state SET schema_version = 2 WHERE id = 1;
