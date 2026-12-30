import json
import os
import uuid
from datetime import datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCHEMA = "leash.mandate.v1"
SIGNATURE_TAG = b"leash.mandate.v1\n"  # a signature made for anything else won't verify here
TERM_FIELDS = {
    "allowed_vendor_ids",
    "per_payment_limit_paise",
    "total_cap_paise",
    "approval_above_paise",
    "max_payments_per_day",
    "not_before",
    "expires_at",
}


# Which deployment this is, so a dev mandate can't be used in production.
def _env():
    return os.environ.get("LEASH_ENV", "dev")


# Rejects anything that is not a whole number of at least `minimum`.
def _whole(terms, field, minimum):
    value = terms[field]
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field} must be a whole number, at least {minimum}")
    return value


# Reads a time that must say which time zone it is in.
def _time(terms, field):
    try:
        value = datetime.fromisoformat(terms[field])
    except (TypeError, ValueError):
        raise ValueError(f"{field} is not a valid time")
    if value.tzinfo is None:
        raise ValueError(f"{field} needs a time zone")
    return value


# Checks every rule in a mandate, both before signing and after verifying.
def validate_terms(terms):
    if set(terms) != TERM_FIELDS:
        raise ValueError(
            f"mandate terms missing {sorted(TERM_FIELDS - set(terms))}, unknown {sorted(set(terms) - TERM_FIELDS)}"
        )
    vendors = terms["allowed_vendor_ids"]
    if not isinstance(vendors, list) or not vendors:
        raise ValueError("allowed_vendor_ids must be a non-empty list")
    vendors = sorted({str(uuid.UUID(str(v))) for v in vendors})

    per_payment = _whole(terms, "per_payment_limit_paise", 1)
    if _whole(terms, "total_cap_paise", 1) < per_payment:
        raise ValueError("total_cap_paise is smaller than per_payment_limit_paise")
    if _whole(terms, "approval_above_paise", 0) > per_payment:
        raise ValueError("approval_above_paise is larger than per_payment_limit_paise")
    _whole(terms, "max_payments_per_day", 1)

    if _time(terms, "expires_at") <= _time(terms, "not_before"):
        raise ValueError("expires_at must be after not_before")
    return {**terms, "allowed_vendor_ids": vendors}


# Public key from the trusted list; the database has no say in this.
def _trusted_key(trusted_keys, user_id, key_version):
    public_hex = trusted_keys.get(str(user_id), {}).get(str(key_version))
    if public_hex is None:
        raise ValueError(f"signer key is not trusted: user {user_id}, key {key_version}")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex))


# Fails unless the user is an admin who is still active.
def _require_admin(role, active):
    if role != "ADMIN" or not active:
        raise ValueError("mandate was not signed by an active admin")


# Signs a new mandate, or the next version of one, and retires the old version.
async def create_mandate(conn, agent_id, created_by, private_key, terms, trusted_keys, mandate_group_id=None, key_version=1):
    terms = validate_terms(terms)
    agent_id, created_by = str(uuid.UUID(str(agent_id))), str(uuid.UUID(str(created_by)))
    group_id = str(uuid.UUID(str(mandate_group_id or uuid.uuid4())))

    async with conn.transaction():
        user = await (await conn.execute("SELECT role, status = 'ACTIVE' AS active FROM users WHERE id = %s", (created_by,))).fetchone()
        if user is None:
            raise ValueError("signer not found")
        _require_admin(user["role"], user["active"])

        version = 1
        if mandate_group_id is not None:
            # one replacement at a time per mandate
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (group_id,))
            latest = await (await conn.execute(
                "SELECT version, agent_id, status FROM mandates WHERE mandate_group_id = %s ORDER BY version DESC LIMIT 1",
                (group_id,),
            )).fetchone()
            if latest is None:
                raise ValueError("mandate group not found")
            if str(latest["agent_id"]) != agent_id:
                raise ValueError("a new version cannot move the mandate to another agent")
            if latest["status"] == "REVOKED":
                raise ValueError("a REVOKED mandate cannot be replaced")
            version = latest["version"] + 1

        body = json.dumps(
            {
                "schema": SCHEMA,
                "env": _env(),
                "mandate_group_id": group_id,
                "version": version,
                "agent_id": agent_id,
                "created_by": created_by,
                "key_version": key_version,
                **terms,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        signature = private_key.sign(SIGNATURE_TAG + body.encode())
        try:
            _trusted_key(trusted_keys, created_by, key_version).verify(signature, SIGNATURE_TAG + body.encode())
        except InvalidSignature:
            raise ValueError("private key does not match the trusted public key")

        await conn.execute(
            "UPDATE mandates SET status = 'RETIRED' WHERE mandate_group_id = %s AND status = 'ACTIVE'", (group_id,)
        )
        return (await (await conn.execute(
            "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (group_id, version, agent_id, body, signature, key_version, created_by),
        )).fetchone())["id"]


# Returns the signed rules only if the mandate is genuine, current and in date.
async def verify_mandate(conn, mandate_id, trusted_keys):
    row = await (await conn.execute(
        "SELECT m.mandate_group_id, m.version, m.agent_id, m.created_by, m.key_version, m.body, m.signature, "
        "m.status, u.role, u.status = 'ACTIVE' AS active, clock_timestamp() AS now "  # database time, not this server's
        "FROM mandates m JOIN users u ON u.id = m.created_by WHERE m.id = %s",
        (mandate_id,),
    )).fetchone()
    if row is None:
        raise ValueError("mandate not found")
    body, created_by, key_version = row["body"], row["created_by"], row["key_version"]

    # signature first: nothing in the body is believed before this passes
    try:
        _trusted_key(trusted_keys, created_by, key_version).verify(bytes(row["signature"]), SIGNATURE_TAG + body.encode())
    except InvalidSignature:
        raise ValueError("mandate signature is invalid")

    signed = json.loads(body)
    expected = {
        "schema": SCHEMA,
        "env": _env(),
        "mandate_group_id": str(row["mandate_group_id"]),
        "version": row["version"],
        "agent_id": str(row["agent_id"]),
        "created_by": str(created_by),
        "key_version": key_version,
    }
    for field, value in expected.items():
        if signed.get(field) != value:
            raise ValueError(f"mandate {field} does not match its signed body")

    _require_admin(row["role"], row["active"])
    if row["status"] != "ACTIVE":
        raise ValueError(f"mandate is {row['status']}")

    terms = validate_terms({k: v for k, v in signed.items() if k not in expected})
    if row["now"] < _time(terms, "not_before"):
        raise ValueError("mandate is not valid yet")
    if row["now"] >= _time(terms, "expires_at"):
        raise ValueError("mandate expired")
    return signed


# Cancels an active mandate for good.
async def revoke_mandate(conn, mandate_id):
    async with conn.transaction():
        found = await (await conn.execute("SELECT mandate_group_id FROM mandates WHERE id = %s", (mandate_id,))).fetchone()
        if found is None:
            raise ValueError("no active mandate with that id")
        # waits for a replacement or a payment in progress, so neither can slip past the revoke
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(found["mandate_group_id"]),))
        row = await (await conn.execute(
            "UPDATE mandates SET status = 'REVOKED' WHERE id = %s AND status = 'ACTIVE' RETURNING id", (mandate_id,)
        )).fetchone()
        if row is None:
            raise ValueError("no active mandate with that id")
