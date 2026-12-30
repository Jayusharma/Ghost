# The passkey row stamp (designs/auth.md section 7). Registration writes it; login will check it.
import hmac
import json
import os
from datetime import timezone


# Someone who can write to the database still cannot make a valid stamp: the key is not in it.
def passkey_stamp(user_id, credential_id, public_key, status, created_at, version) -> bytes:
    key = bytes.fromhex(os.environ["LEASH_STAMP_KEY"])  # no default: fail if it is missing

    # a JSON list keeps the six values apart, so two different rows never give the same text
    row = json.dumps([
        str(user_id),
        credential_id.hex(),
        public_key.hex(),
        status,
        created_at.astimezone(timezone.utc).isoformat(),  # same text whatever time zone it is read in
        version,
    ])
    return hmac.digest(key, row.encode(), "sha256")
