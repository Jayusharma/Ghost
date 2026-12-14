import json
import uuid
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def create_mandate(conn, agent_id, created_by, private_key, limits, mandate_group_id=None, version=1, key_version=1):
    group_id = mandate_group_id or uuid.uuid4()
    body = json.dumps(
        {
            "mandate_group_id": str(group_id),
            "version": version,
            "agent_id": str(agent_id),
            **limits,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    signature = private_key.sign(body.encode())
    return conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (group_id, version, agent_id, body, signature, key_version, created_by),
    ).fetchone()[0]


def verify_mandate(conn, mandate_id):
    row = conn.execute(
        "SELECT m.mandate_group_id, m.version, m.agent_id, m.body, m.signature, m.status, u.public_key, u.role, u.active "
        "FROM mandates m JOIN users u ON u.id = m.created_by WHERE m.id = %s",
        (mandate_id,),
    ).fetchone()
    if row is None:
        raise ValueError("mandate not found")
    group_id, version, agent_id, body, signature, status, public_key, role, active = row

    if role != "ADMIN" or not active:
        raise ValueError("mandate was not signed by an active admin")

    if status != "ACTIVE":
        raise ValueError(f"mandate is {status}")

    try:
        Ed25519PublicKey.from_public_bytes(bytes(public_key)).verify(bytes(signature), body.encode())
    except InvalidSignature:
        raise ValueError("mandate signature is invalid")

    signed = json.loads(body)
    if (
        signed["mandate_group_id"] != str(group_id)
        or signed["version"] != version
        or signed["agent_id"] != str(agent_id)
    ):
        raise ValueError("mandate row does not match its signed body")

    if datetime.fromisoformat(signed["expires_at"]) <= datetime.now(timezone.utc):
        raise ValueError("mandate expired")

    return signed