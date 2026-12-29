-- The agent app's own tables, in their own schema of the same database.
-- The agent server is treated as hackable: its login gets these tables and nothing of Leash's.

CREATE SCHEMA IF NOT EXISTS agent;

-- Remembers which browser started a login, until it comes back from Leash.
CREATE TABLE agent.pre_logins (
    id         uuid PRIMARY KEY,  -- "P9": random, kept in the browser's cookie
    state      text NOT NULL,     -- must match the one in the return URL
    expires_at timestamptz NOT NULL DEFAULT now() + interval '10 minutes'
);

-- The server's login. It is shared by every database on this Postgres, so it may already exist.
-- No password here. Give it one by hand: ALTER ROLE agent_app LOGIN PASSWORD '...';
DO $$
BEGIN
    CREATE ROLE agent_app NOLOGIN;
EXCEPTION WHEN duplicate_object THEN
    NULL;
END;
$$;

GRANT USAGE ON SCHEMA agent TO agent_app;
GRANT SELECT, INSERT, DELETE ON agent.pre_logins TO agent_app;
