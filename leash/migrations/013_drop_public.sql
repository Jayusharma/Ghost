-- Trusted public keys live in keys.json. This column is no longer written or read.
ALTER TABLE users DROP COLUMN public_key ;
