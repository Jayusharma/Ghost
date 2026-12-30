# The text the agent app signed (designs/auth.md section 6), built again from what arrived.
# agent_server/app/auth/signing.py builds the same text. Both must change together.
from base64 import urlsafe_b64encode
from hashlib import sha256


# SHA256 of some bytes, written as base64url text.
def body_hash(body):
    return urlsafe_b64encode(sha256(body).digest()).rstrip(b"=").decode()


# One value per line, always in this order. A value that does not exist yet is an empty line.
def signing_text(method, path, app_id, env, key_version, timestamp, nonce, body):
    lines = [
        method,
        path,
        "",               # query: none
        app_id,
        env,
        key_version,
        str(timestamp),
        nonce,
        "",               # idempotency key: only for payments
        body_hash(body),
        "",               # hash of the JWT: none yet
        "",               # hash of the session proof: none yet
    ]
    return "\n".join(lines)
