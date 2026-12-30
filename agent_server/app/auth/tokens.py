# Checks a JWT from Leash (designs/auth.md section 5a).
import json
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app import config

LEASH_KEYS = Path(__file__).parents[3] / "config" / "leash_keys.json"  # Leash's public key


# Returns what is inside the token. Raises LookupError if anything is wrong with it.
def verify_token(token):
    try:
        kid = jwt.get_unverified_header(token)["kid"]  # only picks which of our trusted keys to use
        public_hex = json.loads(LEASH_KEYS.read_text())["leash"][kid]
        public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex))
        return jwt.decode(
            token,
            public_key,
            algorithms=["EdDSA"],  # fixed here, never taken from the token
            audience=config.APP_ID,
            issuer=config.LEASH_URL,
            leeway=30,
            options={"require": ["iss", "aud", "sub", "sid", "cnf", "iat", "exp", "jti"]},
        )
    except (jwt.InvalidTokenError, KeyError, TypeError):
        raise LookupError("login could not be completed")
