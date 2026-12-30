# Invite and registration logic. No HTTP here.
import os
import secrets
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from webauthn import (
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.auth.stamp import passkey_stamp

PUBLIC_URL = os.getenv("LEASH_PUBLIC_URL", "http://localhost:8000")  # our pages: invite links and origin
RP_ID = os.getenv("LEASH_RP_ID", "localhost")  # the domain a passkey belongs to


# Creates an invite and returns (token, expires_at). The token exists only in this reply:
# the database keeps its hash, so reading the database gives nobody a usable link.
async def create_invite(conn, email, role, admin_username):
    admin = await (await conn.execute(
        "SELECT id FROM users WHERE username = %s AND role = 'ADMIN' AND status = 'ACTIVE'",
        (admin_username,),
    )).fetchone()
    if admin is None:
        raise PermissionError("not an active admin")

    token = secrets.token_urlsafe(32)
    row = await (await conn.execute(
        "INSERT INTO invites (token_hash, email, role, created_by, expires_at) "
        "VALUES (%s, %s, %s, %s, now() + interval '24 hours') RETURNING expires_at",
        (sha256(token.encode()).digest(), email, role, admin["id"]),
    )).fetchone()
    return token, row["expires_at"]


# Checks the invite and returns the options the browser needs to create a passkey.
async def register_options(conn, token):
    token_hash = sha256(token.encode()).digest()

    # One statement finds the invite and fixes the user id. COALESCE keeps the first id,
    # so a second click replaces the passkey on the device instead of adding another.
    invite = await (await conn.execute(
        "UPDATE invites SET new_user_id = COALESCE(new_user_id, %s) "
        "WHERE token_hash = %s AND used_at IS NULL AND expires_at > now() "
        "RETURNING email, new_user_id",
        (uuid4(), token_hash),
    )).fetchone()
    if invite is None:
        raise LookupError("this invite cannot be used")  # unknown, used or expired: never say which

    options = generate_registration_options(
        rp_id=RP_ID,
        rp_name="Leash",
        user_name=invite["email"],
        user_id=invite["new_user_id"].bytes,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,  # the device keeps the account, so login needs no username
            user_verification=UserVerificationRequirement.REQUIRED  # fingerprint or PIN, not just a tap
        ),
    )

    # saved so that /register/verify can check the passkey signed this exact value
    await conn.execute("UPDATE invites SET challenge = %s WHERE token_hash = %s", (options.challenge, token_hash))
    return options


# Checks what the page sent, then saves the user and the passkey. All of it, or nothing.
async def verify_registration(conn, token, registration, proof):
    token_hash = sha256(token.encode()).digest()

    async with conn.transaction():
        # 1. find the invite. FOR UPDATE: a second request waits here, then finds it used
        invite = await (await conn.execute(
            "SELECT email, role, new_user_id, challenge FROM invites "
            "WHERE token_hash = %s AND used_at IS NULL AND expires_at > now() AND challenge IS NOT NULL "
            "FOR UPDATE",
            (token_hash,),
        )).fetchone()
        if invite is None:
            raise LookupError("this invite cannot be used")

        # 2. check the new passkey: our challenge, our page, user verified. Gives the public key
        passkey = verify_registration_response(
            credential=registration,
            expected_challenge=invite["challenge"],
            expected_rp_id=RP_ID,
            expected_origin=PUBLIC_URL,
            require_user_verification=True,
        )

        # 3. check the signature with that public key: the private key exists and works
        signed = verify_authentication_response(
            credential=proof,
            expected_challenge=invite["challenge"],
            expected_rp_id=RP_ID,
            expected_origin=PUBLIC_URL,
            credential_public_key=passkey.credential_public_key,
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )

        # 4. save the user. No name or username yet, so the email stands in for both
        user_id = invite["new_user_id"]
        await conn.execute(
            "INSERT INTO users (id, name, username, email, role, status) VALUES (%s, %s, %s, %s, %s, 'ACTIVE')",
            (user_id, invite["email"], invite["email"], invite["email"], invite["role"]),
        )

        # 5. save the passkey with its stamp. ACTIVE at once until admin approval is added
        created_at = datetime.now(timezone.utc)
        stamp = passkey_stamp(
            user_id, passkey.credential_id, passkey.credential_public_key, "ACTIVE", created_at, 1
        )
        await conn.execute(
            "INSERT INTO passkeys (user_id, credential_id, public_key, sign_count, status, created_at, version, stamp) "
            "VALUES (%s, %s, %s, %s, 'ACTIVE', %s, 1, %s)",
            (user_id, passkey.credential_id, passkey.credential_public_key, signed.new_sign_count, created_at, stamp),
        )

        # 6. the link works only once
        await conn.execute("UPDATE invites SET used_at = now() WHERE token_hash = %s", (token_hash,))
