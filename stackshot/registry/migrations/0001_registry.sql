-- The board registry, as the JSON files hold it today. Stage 2: the tables are created empty and nothing reads them.
--
-- members.json (core/frontdoor_files.py: read_member_records) is {member: {boards, aliases, emails}}, in a file order that matters (the first
-- of two names that fold to one wins), so each list keeps an `ord`. The member's key is its identity (`members.name`).
-- board-addresses.json (core/board_addresses.py: read_strict, stored) is {board id: address}, the address trimmed and lower case.

CREATE TABLE members (
    id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text    NOT NULL CHECK (name = btrim(name) AND name <> ''),
    ord  integer NOT NULL CHECK (ord >= 0),
    UNIQUE (name),
    UNIQUE (ord) DEFERRABLE INITIALLY DEFERRED
);

-- the sign-in addresses of a member: lower case, each with an @, none in two members
CREATE TABLE member_emails (
    member_id bigint  NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    email     text    NOT NULL CHECK (email = lower(btrim(email)) AND strpos(email, '@') > 0),
    ord       integer NOT NULL CHECK (ord >= 0),
    PRIMARY KEY (member_id, email),
    UNIQUE (email)
);

-- the other names a line of a board's `next` may open with
CREATE TABLE member_aliases (
    member_id bigint  NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    alias     text    NOT NULL CHECK (alias = btrim(alias) AND alias <> ''),
    ord       integer NOT NULL CHECK (ord >= 0),
    PRIMARY KEY (member_id, alias),
    UNIQUE (alias)
);

-- the backends (boards) a member is on, by the board's name in the front door's table
CREATE TABLE member_boards (
    member_id bigint  NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    board     text    NOT NULL CHECK (board = btrim(board) AND board <> ''),
    ord       integer NOT NULL CHECK (ord >= 0),
    PRIMARY KEY (member_id, board)
);

-- {board id: address}: one address per board, no address on two boards, trimmed and lower case
CREATE TABLE board_addresses (
    board   text NOT NULL PRIMARY KEY CHECK (board <> ''),
    address text NOT NULL CHECK (address = lower(btrim(address)) AND address <> ''),
    UNIQUE (address)
);

-- exactly one row. `loaded` is false until a later stage loads the files into these tables: a reader treats a database that is not loaded as no source.
CREATE TABLE registry_state (
    id             smallint PRIMARY KEY CHECK (id = 1),
    loaded         boolean  NOT NULL DEFAULT false,
    schema_version integer  NOT NULL
);
INSERT INTO registry_state (id, loaded, schema_version) VALUES (1, false, 1);
