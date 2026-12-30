# The text the agent app signs before calling Leash (designs/auth.md section 6).
# Leash builds the same text from the request it receives, so both sides must do exactly this.
from base64 import urlsafe_b64encode
from hashlib import sha256

from app import config


# SHA256 of some bytes, written as base64url text.
def body_hash(body):
    return urlsafe_b64encode(sha256(body).digest()).rstrip(b"=").decode()


# One value per line, always in this order. A value that does not exist yet is an empty line.
def signing_text(method, path, body, timestamp, nonce):
    lines = [
        method,
        path,
        "",                      # query: none
        config.APP_ID,
        config.LEASH_ENV,
        config.APP_KEY_VERSION,
        str(timestamp),
        nonce,
        "",                      # idempotency key: only for payments
        body_hash(body),
        "",                      # hash of the JWT: none yet
        "",                      # hash of the session proof: none yet
    ]
    return "\n".join(lines)
