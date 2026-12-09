CREATE TABLE accounts (
    name           text    PRIMARY KEY,
    balance_paise  bigint  NOT NULL DEFAULT 0,
    allow_negative boolean NOT NULL DEFAULT false,
    CHECK (allow_negative OR balance_paise >= 0)
);


CREATE TABLE users (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text NOT NULL,
    username   text NOT NULL UNIQUE,
    role       text NOT NULL DEFAULT 'AUDIT' CHECK (role IN ('ADMIN', 'MANAGER', 'AUDIT')),
    public_key bytea NOT NULL,
    active     boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE role_permissions (
    role       text NOT NULL CHECK (role IN ('ADMIN', 'MANAGER', 'AUDIT')),
    permission text NOT NULL,
    PRIMARY KEY (role, permission)
);

CREATE TABLE agents (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text NOT NULL,
    role       text NOT NULL CHECK (role IN ('READER', 'PLANNER', 'PAYER')),
    token_hash bytea NOT NULL UNIQUE,
    active     boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE vendors (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name         text NOT NULL,
    bank_account text NOT NULL,
    bank_ifsc    text NOT NULL,
    status       text NOT NULL DEFAULT 'NEW' CHECK (status IN ('NEW', 'PENDING', 'APPROVED', 'DISABLED')),
    created_by   uuid NOT NULL REFERENCES users(id),
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mandates (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mandate_group_id uuid NOT NULL,
    version          int  NOT NULL CHECK (version >= 1),
    agent_id         uuid NOT NULL REFERENCES agents(id),
    body             text NOT NULL,
    signature        bytea NOT NULL,
    key_version      int  NOT NULL CHECK (key_version >= 1),
    status           text NOT NULL DEFAULT 'ACTIVE'
                     CHECK (status IN ('ACTIVE', 'RETIRED', 'REVOKED')),
    created_by       uuid NOT NULL REFERENCES users(id),
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (mandate_group_id, version)
);

CREATE UNIQUE INDEX one_active_per_group
    ON mandates (mandate_group_id)
    WHERE status = 'ACTIVE';

CREATE TABLE payments (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id        uuid NOT NULL REFERENCES agents(id),
    vendor_id       uuid NOT NULL REFERENCES vendors(id),
    mandate_id      uuid NOT NULL REFERENCES mandates(id),
    amount_paise    bigint NOT NULL CHECK (amount_paise > 0),
    invoice_number  text NOT NULL,
    state           text NOT NULL DEFAULT 'requested'
                    CHECK (state IN ('requested', 'reserved', 'sent', 'posted', 'released', 'unknown')),
    idempotency_key text NOT NULL UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE payment_events (
    id         bigserial PRIMARY KEY,
    payment_id uuid NOT NULL REFERENCES payments(id),
    from_state text,
    to_state   text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE transfers (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id uuid REFERENCES payments(id),
    kind       text NOT NULL CHECK (kind IN ('TOPUP', 'RESERVE', 'POST', 'RELEASE')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE entries (
    id            bigserial PRIMARY KEY,
    transfer_id   uuid NOT NULL REFERENCES transfers(id),
    account_name  text NOT NULL REFERENCES accounts(name),
    amount_paise  bigint NOT NULL CHECK (amount_paise <> 0)
);

CREATE TABLE audit_log (
    id           bigserial PRIMARY KEY,
    created_at   timestamptz NOT NULL DEFAULT now(),
    agent_id     uuid,
    user_label   text,
    mandate_id   uuid,
    vendor_id    uuid,
    amount_paise bigint,
    decision     text NOT NULL CHECK (decision IN ('ALLOW', 'REFUSE', 'ESCALATE')),
    reason       text NOT NULL,
    entry_hash   bytea NOT NULL
);

CREATE TABLE webhook_events (
    event_id    text PRIMARY KEY,
    payment_id  uuid REFERENCES payments(id),
    payload     jsonb NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now()
);