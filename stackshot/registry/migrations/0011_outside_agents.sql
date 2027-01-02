-- outside_agents: the agents a member brings from outside the instance (a chat app, an assistant of another maker), one row for each. An agent of a board is a row of `agents`; these are not on a board:
-- a row belongs to a member, who may have several, two of one product among them, so the name tells them apart and `product` only says what it is.
--
-- `name` is unique over the whole instance and lower case: a line of a checklist opens with it, and that opener is one plain name with no owner in front. `ended` is when the member stopped it
-- (NULL: it is in use); the row stays, so the name does not go to another member.
-- `member` is a name with no foreign key: a registry write deletes and inserts the member rows again, so a key would refuse it or take these rows with it. The writer checks it
-- (registry/outside_agents.py) and the reader resolves it each time.
-- The row holds no key, token or address.
CREATE TABLE outside_agents (
    name    text PRIMARY KEY CHECK (name ~ '^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$'),
    member  text NOT NULL CHECK (member <> ''),
    product text NOT NULL CHECK (product <> ''),
    created timestamptz NOT NULL DEFAULT now(),
    updated timestamptz NOT NULL DEFAULT now(),
    ended   timestamptz
);

-- GREATEST: a lower-numbered migration applied after this one must not be what decides the number.
UPDATE registry_state SET schema_version = GREATEST(schema_version, 11) WHERE id = 1;
