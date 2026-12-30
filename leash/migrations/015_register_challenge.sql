-- Registration, request 2: what Leash must remember between sending the passkey options and checking the answer.
ALTER TABLE invites ADD COLUMN challenge bytea;    -- the random bytes the new passkey must sign
ALTER TABLE invites ADD COLUMN new_user_id uuid;   -- the id given to the passkey; the users row is made with it
