-- Human authentication: see designs/auth.md. Every expiry uses the database clock.

---------------------------------------------------------------- users

ALTER TABLE users ADD COLUMN email text;  -- empty only for users made before invites
CREATE UNIQUE INDEX users_email_unique ON users (lower(email));

-- One "may this person act?" column. A new user can do nothing until made ACTIVE.
ALTER TABLE users ADD COLUMN status text NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING', 'ACTIVE', 'DISABLED'));
UPDATE users SET status = CASE WHEN active THEN 'ACTIVE' ELSE 'DISABLED' END;
ALTER TABLE users DROP COLUMN active;

---------------------------------------------------------------- joining

CREATE TABLE invites (
    token_hash bytea PRIMARY KEY CHECK (length(token_hash) = 32),  -- the link itself is never stored
    email      text NOT NULL,
    role       text NOT NULL CHECK (role IN ('ADMIN', 'MANAGER', 'AUDIT')),
    created_by uuid NOT NULL REFERENCES users (id),
    expires_at timestamptz NOT NULL,
    used_at    timestamptz
);

CREATE TABLE passkeys (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       uuid NOT NULL REFERENCES users (id),
    credential_id bytea NOT NULL UNIQUE,
    public_key    bytea NOT NULL,
    sign_count    bigint NOT NULL DEFAULT 0 CHECK (sign_count >= 0),
    status        text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'ACTIVE', 'REVOKED')),
    created_at    timestamptz NOT NULL,  -- no default: the code needs the value to compute the stamp
    version       int NOT NULL DEFAULT 1 CHECK (version >= 1),
    stamp         bytea NOT NULL CHECK (length(stamp) = 32)  -- HMAC; its key is never in the database
);
CREATE INDEX passkeys_by_user ON passkeys (user_id);

---------------------------------------------------------------- login handoff

CREATE TABLE apps (
    app_id      text PRIMARY KEY,
    status      text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISABLED')),
    key_version int NOT NULL CHECK (key_version >= 1),  -- the public key itself lives in config
    return_url  text NOT NULL
);

CREATE TABLE pending_logins (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    app_id             text NOT NULL REFERENCES apps (app_id),
    state              text NOT NULL,
    session_public_key jsonb NOT NULL CHECK (jsonb_typeof(session_public_key) = 'object'),
    return_url         text NOT NULL,
    passkey_challenge  bytea NOT NULL,
    challenge_used_at  timestamptz,
    user_id            uuid REFERENCES users (id),  -- empty until the passkey is touched
    expires_at         timestamptz NOT NULL DEFAULT now() + interval '5 minutes'
);

CREATE TABLE tickets (
    code_hash        bytea PRIMARY KEY CHECK (length(code_hash) = 32),
    pending_login_id uuid NOT NULL REFERENCES pending_logins (id),
    user_id          uuid NOT NULL REFERENCES users (id),
    app_id           text NOT NULL REFERENCES apps (app_id),
    expires_at       timestamptz NOT NULL DEFAULT now() + interval '60 seconds',
    used_at          timestamptz
);

CREATE TABLE sessions (
    sid                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            uuid NOT NULL REFERENCES users (id),
    app_id             text NOT NULL REFERENCES apps (app_id),
    session_public_key jsonb NOT NULL CHECK (jsonb_typeof(session_public_key) = 'object'),
    created_at         timestamptz NOT NULL DEFAULT now(),
    expires_at         timestamptz NOT NULL,
    last_seen_at       timestamptz NOT NULL DEFAULT now(),
    revoked_at         timestamptz
);
CREATE INDEX sessions_by_user ON sessions (user_id);

---------------------------------------------------------------- per request

-- The primary keys are the replay check: inserting the same value twice fails.
CREATE TABLE nonces (
    app_id     text NOT NULL REFERENCES apps (app_id),
    nonce      text NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT now() + interval '2 minutes',
    PRIMARY KEY (app_id, nonce)
);

CREATE TABLE proof_jtis (
    jti        text PRIMARY KEY,
    expires_at timestamptz NOT NULL DEFAULT now() + interval '2 minutes'
);

CREATE TABLE idempotency (
    app_id       text NOT NULL REFERENCES apps (app_id),
    key          text NOT NULL,
    request_hash bytea NOT NULL CHECK (length(request_hash) = 32),
    result       jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (app_id, key)
);

CREATE TABLE approvals (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id   uuid NOT NULL REFERENCES payments (id),
    user_id      uuid NOT NULL REFERENCES users (id),
    payment_hash bytea NOT NULL CHECK (length(payment_hash) = 32),
    challenge    bytea NOT NULL,
    status       text NOT NULL DEFAULT 'PENDING'
                 CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
    expires_at   timestamptz NOT NULL DEFAULT now() + interval '10 minutes'
);
CREATE INDEX approvals_pending_by_user ON approvals (user_id) WHERE status = 'PENDING';

---------------------------------------------------------------- security events

-- What happened at the door. Money decisions stay in audit_log.
-- No foreign keys: a failed attempt must be recordable even if what it names does not exist.
CREATE TABLE auth_events (
    id         bigserial PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    event      text NOT NULL,
    user_id    uuid,
    app_id     text,
    session_id uuid,
    detail     text  -- never a secret, token or key
);

CREATE TRIGGER auth_events_no_update_delete
    BEFORE UPDATE OR DELETE ON auth_events
    FOR EACH ROW EXECUTE FUNCTION ledger_append_only();

CREATE TRIGGER auth_events_no_truncate
    BEFORE TRUNCATE ON auth_events
    FOR EACH STATEMENT EXECUTE FUNCTION ledger_append_only();
