# POST /token logic: check the agent app, use up the ticket, open a session, sign the JWT.
import os
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from dotenv import load_dotenv
from psycopg.types.json import Jsonb
from pydantic import ValidationError
from webauthn.helpers import base64url_to_bytes

from app.auth.register.service import PUBLIC_URL
from app.auth.token.schemas import TokenRequest
from app.auth.token.signing import signing_text
from app.mandates.keys import load_trusted_keys
from app.utils.crypto import load_private_key_file

ROOT = Path(__file__).parents[4]
load_dotenv(ROOT / "config" / "leash.env")  # settings that are not secret

LEASH_ENV = os.environ["LEASH_ENV"]                # "test" or "prod"
SESSION_HOURS = int(os.environ["SESSION_HOURS"])   # no refresh tokens yet, so this is the whole login
APP_KEYS = ROOT / "config" / "app_keys.json"       # public keys of the apps allowed to call
JWT_KEY = ROOT / "vault" / "leash_jwt.key"         # our private key
JWT_KID = "1"                                      # which of our keys signed, see config/leash_keys.json


# Writes one line in the security log, then refuses. The caller is never told the reason.
async def refuse(conn, reason, app_id=None, user_id=None):
    await conn.execute(
        "INSERT INTO auth_events (event, user_id, app_id, detail) VALUES ('TOKEN_REFUSED', %s, %s, %s)",
        (user_id, app_id, reason),
    )
    raise LookupError("token request refused")


# Returns the JWT. headers and body are exactly what arrived.
async def issue_token(conn, headers, body):
    app_id = headers.get("x-app-id", "")
    version = headers.get("x-key-version", "")
    env = headers.get("x-env", "")
    timestamp = headers.get("x-timestamp", "")
    nonce = headers.get("x-nonce", "")

    # 1. server to server only: a browser always adds Origin to a POST
    if "origin" in headers:
        await refuse(conn, "request from a browser")
    if len(body) > 1000:
        await refuse(conn, "body too large")

    # 2. a known, active app, using its current key
    cursor = await conn.execute(
        "SELECT key_version FROM apps WHERE app_id = %s AND status = 'ACTIVE'", (app_id,)
    )
    app = await cursor.fetchone()
    if app is None or version != str(app["key_version"]):
        await refuse(conn, "unknown app or key version")

    # 3. sent just now, and meant for this environment
    if not timestamp.isdecimal() or abs(time.time() - int(timestamp)) > 60:
        await refuse(conn, "timestamp too old or too new", app_id)
    if env != LEASH_ENV:
        await refuse(conn, "wrong environment", app_id)

    # 4. the signature: build the same text and check it with the app's public key
    public_hex = load_trusted_keys(APP_KEYS).get(app_id, {}).get(version)
    if public_hex is None:
        await refuse(conn, "no public key for this app", app_id)
    public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex))
    text = signing_text("POST", "/token", app_id, env, version, timestamp, nonce, body)
    try:
        public_key.verify(base64url_to_bytes(headers.get("x-signature", "")), text.encode())
    except (InvalidSignature, ValueError):
        await refuse(conn, "bad signature", app_id)

    # 5. a nonce works once, so a copied request cannot be sent again
    if not 16 <= len(nonce) <= 100:
        await refuse(conn, "bad nonce", app_id)
    cursor = await conn.execute(
        "INSERT INTO nonces (app_id, nonce) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING nonce",
        (app_id, nonce),
    )
    if await cursor.fetchone() is None:
        await refuse(conn, "nonce used before", app_id)

    # 6. use up the ticket first, then check it: a failed try burns it too
    try:
        code = TokenRequest.model_validate_json(body).code
    except ValidationError:
        await refuse(conn, "unreadable body", app_id)
    cursor = await conn.execute(
        "UPDATE tickets SET used_at = now() WHERE code_hash = %s AND used_at IS NULL "
        "RETURNING pending_login_id, user_id, app_id, expires_at > now() AS live",
        (sha256(code.encode()).digest(),),
    )
    ticket = await cursor.fetchone()
    if ticket is None:
        await refuse(conn, "ticket unknown or used", app_id)
    user_id = ticket["user_id"]
    if not ticket["live"] or ticket["app_id"] != app_id:
        await refuse(conn, "ticket expired or for another app", app_id, user_id)

    cursor = await conn.execute(
        "SELECT pending_logins.session_public_key, users.status "
        "FROM pending_logins JOIN users ON users.id = %s "
        "WHERE pending_logins.id = %s",
        (user_id, ticket["pending_login_id"]),
    )
    login = await cursor.fetchone()
    if login["status"] != "ACTIVE":
        await refuse(conn, "user not active", app_id, user_id)

    # 7. open the session, keeping the browser's public key
    async with conn.transaction():
        cursor = await conn.execute(
            "INSERT INTO sessions (user_id, app_id, session_public_key, expires_at) "
            "VALUES (%s, %s, %s, now() + make_interval(hours => %s)) "
            "RETURNING sid, created_at, expires_at",
            (user_id, app_id, Jsonb(login["session_public_key"]), SESSION_HOURS),
        )
        session = await cursor.fetchone()
        await conn.execute(
            "INSERT INTO auth_events (event, user_id, app_id, session_id) VALUES ('TOKEN_ISSUED', %s, %s, %s)",
            (user_id, app_id, session["sid"]),
        )

    # 8. sign the JWT
    claims = {
        "iss": PUBLIC_URL,  # who made it
        "aud": app_id,      # who it is for
        "sub": str(user_id),
        "sid": str(session["sid"]),
        "cnf": {"jwk": login["session_public_key"]},  # the browser key this token is locked to
        "iat": int(session["created_at"].timestamp()),
        "exp": int(session["expires_at"].timestamp()),
        "jti": str(uuid4()),
    }
    return jwt.encode(claims, load_private_key_file(JWT_KEY), algorithm="EdDSA", headers={"kid": JWT_KID})
