CREATE TABLE transfers (
  id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key      TEXT NOT NULL UNIQUE,
  status               TEXT NOT NULL DEFAULT 'completed'
                       CHECK (status IN ('pending', 'completed', 'failed')),
  reverses_transfer_id UUID REFERENCES transfers(id),
  created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);