-- Trusted public keys live in keys.json. This column is no longer written or read.
ALTER TABLE users ALTER COLUMN public_key DROP NOT NULL;

COMMENT ON COLUMN users.public_key IS 'Unused. Never verify with it; trusted keys are in keys.json.';
