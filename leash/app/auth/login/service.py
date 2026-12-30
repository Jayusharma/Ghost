# Login logic. No HTTP here.
import hmac
import secrets
from hashlib import sha256
from urllib.parse import urlencode

from psycopg.types.json import Jsonb
from webauthn import generate_authentication_options, verify_authentication_response
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import UserVerificationRequirement

from app.auth.register.service import PUBLIC_URL, RP_ID
from app.auth.stamp import passkey_stamp


# GET /authorize: check the app, save this login, hand back the challenge.
async def start_authorize(conn, app_id, return_url, state, session_public_key):
    # 1. verify: is there an active app with this app_id and this return_url?
    cursor = await conn.execute(
        "SELECT 1 FROM apps WHERE app_id = %s AND return_url = %s AND status = 'ACTIVE'",
        (app_id, return_url),
    )
    app = await cursor.fetchone()
    if app is None:
        raise LookupError("this login link is not valid")

    # 2. make the challenge (options = the challenge plus our settings for the browser)
    options = generate_authentication_options(
        rp_id=RP_ID,
        user_verification=UserVerificationRequirement.REQUIRED,  # fingerprint or PIN
    )

    # 3. insert into pending_logins. The table sets expires_at to now + 5 minutes
    cursor = await conn.execute(
        "INSERT INTO pending_logins (app_id, state, session_public_key, return_url, passkey_challenge) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (app_id, state, Jsonb(session_public_key), return_url, options.challenge),
    )
    pending = await cursor.fetchone()

    return pending["id"], options


# Writes one line in the security log, then refuses. The caller is never told the reason.
async def refuse(conn, reason, event="LOGIN_FAILED", user_id=None, app_id=None):
    await conn.execute(
        "INSERT INTO auth_events (event, user_id, app_id, detail) VALUES (%s, %s, %s, %s)",
        (event, user_id, app_id, reason),
    )
    raise LookupError("login could not be verified")


# POST /authorize/verify: check the signature, then make the ticket. Returns where to go next.
async def verify_login(conn, reply):
    # 1. use up the challenge: one statement, so two requests cannot both get it
    cursor = await conn.execute(
        "UPDATE pending_logins SET challenge_used_at = now() "
        "WHERE id = %s AND challenge_used_at IS NULL AND expires_at > now() "
        "RETURNING app_id, state, return_url, passkey_challenge",
        (reply.pending_login_id,),
    )
    pending = await cursor.fetchone()
    if pending is None:
        await refuse(conn, "login unknown, used or expired")
    app_id = pending["app_id"]

    # 2. which passkey is this? find its row by the credential id
    try:
        credential_id = base64url_to_bytes(reply.credential_id)  # text back to bytes
    except ValueError:
        await refuse(conn, "unreadable credential id", app_id=app_id)

    cursor = await conn.execute(
        "SELECT passkeys.*, users.status AS user_status "
        "FROM passkeys JOIN users ON users.id = passkeys.user_id "
        "WHERE credential_id = %s",
        (credential_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        await refuse(conn, "unknown passkey", app_id=app_id)
    user_id = row["user_id"]

    # 3. check the stamp first: was this row written by Leash, and not changed since?
    stamp = passkey_stamp(
        user_id, row["credential_id"], row["public_key"], row["status"], row["created_at"], row["version"]
    )
    if not hmac.compare_digest(stamp, row["stamp"]):
        await refuse(conn, "stamp does not match", "STAMP_FAILED", user_id, app_id)

    # 4. the passkey and the person must both still be allowed
    if row["status"] != "ACTIVE" or row["user_status"] != "ACTIVE":
        await refuse(conn, "passkey or user not active", user_id=user_id, app_id=app_id)

    # 5. check the signature with the public key we saved at registration
    credential = {  # the shape the library reads
        "id": reply.credential_id,
        "rawId": reply.credential_id,
        "type": "public-key",
        "response": {
            "signature": reply.signature,
            "authenticatorData": reply.authenticator_data,
            "clientDataJSON": reply.client_data,
        },
    }
    try:
        signed = verify_authentication_response(
            credential=credential,
            expected_challenge=pending["passkey_challenge"],
            expected_rp_id=RP_ID,
            expected_origin=PUBLIC_URL,
            credential_public_key=row["public_key"],
            credential_current_sign_count=row["sign_count"],
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError) as error:
        await refuse(conn, str(error), user_id=user_id, app_id=app_id)

    # 6. save the result and make the ticket. Only the hash of the code is stored
    code = secrets.token_urlsafe(32)
    async with conn.transaction():
        await conn.execute(
            "UPDATE passkeys SET sign_count = %s WHERE id = %s", (signed.new_sign_count, row["id"])
        )
        await conn.execute(
            "UPDATE pending_logins SET user_id = %s WHERE id = %s", (user_id, reply.pending_login_id)
        )
        await conn.execute(
            "INSERT INTO tickets (code_hash, pending_login_id, user_id, app_id) VALUES (%s, %s, %s, %s)",
            (sha256(code.encode()).digest(), reply.pending_login_id, user_id, app_id),
        )
        await conn.execute(
            "INSERT INTO auth_events (event, user_id, app_id) VALUES ('LOGIN_OK', %s, %s)", (user_id, app_id)
        )

    # 7. back to the agent app, with the code and its own state
    query = urlencode({"code": code, "state": pending["state"]})
    return f"{pending['return_url']}?{query}"
