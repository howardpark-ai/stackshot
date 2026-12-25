-- brains: one record for each board's brain, so that the jobs that back up, restart and check the brains loop over the records instead of a list kept by hand.
--
-- `mode` says whose process the brain is: `hosted` (the board's own database, login and `gbrain serve`, made by board-create) or `attached` (a brain that runs already, named by its
-- address). `cluster` is the database server as host:port. `daily_cap_usd` is the brain's model spend cap a day (NULL: none set). `maintenance` says whether the jobs keep this brain up.
-- `backup_destination` is a short name the backup maps to a place (NULL: none named; never guessed). The record holds no password, token or connection string.
-- The owner is not stored: it is the board's members with the role `owner` (member_boards), so it cannot drift from the memberships.
-- Only registry/brains.py writes it, with the registry password, on the server: no route and no tool does.
CREATE TABLE brains (
    board              text PRIMARY KEY REFERENCES boards(name),
    mode               text NOT NULL CHECK (mode IN ('hosted', 'attached')),
    cluster            text CHECK (cluster <> ''),
    database           text CHECK (database <> ''),
    login              text CHECK (login <> ''),
    port               integer CHECK (port BETWEEN 1 AND 65535),
    url                text CHECK (url <> ''),
    daily_cap_usd      numeric CHECK (daily_cap_usd > 0),
    maintenance        boolean NOT NULL,
    backup_destination text CHECK (backup_destination ~ '^[a-z0-9][a-z0-9_-]*$'),
    created            timestamptz NOT NULL DEFAULT now(),
    updated            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT brains_mode_shape CHECK (
        (mode = 'hosted' AND cluster IS NOT NULL AND database IS NOT NULL AND login IS NOT NULL AND port IS NOT NULL)
        OR (mode = 'attached' AND url IS NOT NULL))
);

-- GREATEST: a lower-numbered migration applied after this one must not be what decides the number.
UPDATE registry_state SET schema_version = GREATEST(schema_version, 10) WHERE id = 1;
