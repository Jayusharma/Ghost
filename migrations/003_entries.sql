CREATE TABLE ledger_entries (
  id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  transfer_id UUID   NOT NULL REFERENCES transfers(id),
  account_id  UUID   NOT NULL REFERENCES accounts(id),
  amount      BIGINT NOT NULL CHECK (amount > 0),
  direction   TEXT   NOT NULL CHECK (direction IN ('debit', 'credit')),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_entries_account  ON ledger_entries(account_id);
CREATE INDEX idx_entries_transfer ON ledger_entries(transfer_id);       