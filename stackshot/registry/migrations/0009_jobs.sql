-- jobs: the record of every scheduled job, one row for each job. `class` says whose it is: `user` (a member's, on a board, run by an agent of it), `operations` (a board's, with no member) or
-- `server` (the host's own: no board, no member, no agent). `trigger` says how it starts; a repeating job holds its timer's own lines in `schedule` (`OnCalendar=daily`), and with `description`,
-- `lane`, `project`, `repo`, `script` and `args` that is what a timer is made from. `sign_ins` holds the NAMES of the sign-ins the job may use, never a value. `archived` is when the job was
-- put away (NULL: it was not); a finished one-off keeps its row.
-- author, member, runs_as and switched_by are names with no foreign key: a registry write deletes and inserts member and agent rows again, so a key would refuse it or take the job with it.
-- The writer checks them (registry/jobs.py) and every read says which no longer hold.
CREATE TABLE jobs (
    name           text PRIMARY KEY CHECK (name <> '' AND name = btrim(name)),
    description    text NOT NULL CHECK (description <> ''),
    description_ko text,
    class          text NOT NULL CHECK (class IN ('user', 'operations', 'server')),
    trigger        text NOT NULL CHECK (trigger IN ('repeating', 'on-demand', 'one-off')),
    schedule       text[],
    board          text REFERENCES boards(name),
    author         text NOT NULL CHECK (author <> ''),
    member         text CHECK (member <> ''),
    runs_as        text CHECK (runs_as <> ''),
    lane           text,
    project        text,
    repo           text,
    script         text,
    args           text,
    sign_ins       text[] NOT NULL DEFAULT '{}',
    created        timestamptz NOT NULL DEFAULT now(),
    updated        timestamptz NOT NULL DEFAULT now(),
    archived       timestamptz,
    CONSTRAINT jobs_repeating_schedule CHECK (trigger <> 'repeating' OR (schedule IS NOT NULL AND cardinality(schedule) > 0)),
    CONSTRAINT jobs_class_shape CHECK (
        (class = 'user' AND board IS NOT NULL AND member IS NOT NULL AND runs_as IS NOT NULL)
        OR (class = 'operations' AND board IS NOT NULL AND member IS NULL)
        OR (class = 'server' AND board IS NULL AND member IS NULL AND runs_as IS NULL))
);

-- One row for each machine a job is on. `account` is the system account it runs as there (a system timer's is `root`); `switched_by` and `switched_at` say who last switched it on or off, and when.
CREATE TABLE job_machines (
    job         text NOT NULL REFERENCES jobs(name) ON DELETE CASCADE,
    machine     text NOT NULL CHECK (machine <> '' AND machine = lower(btrim(machine))),
    account     text NOT NULL CHECK (account <> '' AND account = btrim(account)),
    enabled     boolean NOT NULL,
    switched_by text,
    switched_at timestamptz,
    PRIMARY KEY (job, machine)
);

-- GREATEST: a lower-numbered migration applied after this one must not be what decides the number.
UPDATE registry_state SET schema_version = GREATEST(schema_version, 9) WHERE id = 1;
