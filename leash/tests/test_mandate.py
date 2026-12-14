import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.mandates.service import create_mandate, verify_mandate

LIMITS = {
    "expires_at": "2099-01-01T00:00:00+00:00",
    "per_payment_limit_paise": 2000000,
    "total_cap_paise": 10000000,
}


def make_signer(conn):
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    user_id = conn.execute(
        "INSERT INTO users (name, username, role, public_key) VALUES ('Jayu', 'jayu', 'ADMIN', %s) RETURNING id",
        (public_bytes,),
    ).fetchone()[0]
    agent_id = conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    ).fetchone()[0]
    return private_key, user_id, agent_id


def test_valid_mandate_verifies(conn):
    private_key, user_id, agent_id = make_signer(conn)
    mandate_id = create_mandate(conn, agent_id, user_id, private_key, LIMITS)

    signed = verify_mandate(conn, mandate_id)

    assert signed["per_payment_limit_paise"] == 2000000


def test_wrong_signer_is_rejected(conn):
    _, user_id, agent_id = make_signer(conn)
    impostor_key = Ed25519PrivateKey.generate()
    mandate_id = create_mandate(conn, agent_id, user_id, impostor_key, LIMITS)

    with pytest.raises(ValueError, match="signature"):
        verify_mandate(conn, mandate_id)


def test_expired_mandate_is_rejected(conn):
    private_key, user_id, agent_id = make_signer(conn)
    expired = {**LIMITS, "expires_at": "2000-01-01T00:00:00+00:00"}
    mandate_id = create_mandate(conn, agent_id, user_id, private_key, expired)

    with pytest.raises(ValueError, match="expired"):
        verify_mandate(conn, mandate_id)


def test_revoked_mandate_is_rejected(conn):
    private_key, user_id, agent_id = make_signer(conn)
    mandate_id = create_mandate(conn, agent_id, user_id, private_key, LIMITS)
    conn.execute("UPDATE mandates SET status = 'REVOKED' WHERE id = %s", (mandate_id,))

    with pytest.raises(ValueError, match="REVOKED"):
        verify_mandate(conn, mandate_id)


def test_signer_who_is_not_admin_is_rejected(conn):
    private_key, user_id, agent_id = make_signer(conn)
    conn.execute("UPDATE users SET role = 'MANAGER' WHERE id = %s", (user_id,))
    mandate_id = create_mandate(conn, agent_id, user_id, private_key, LIMITS)

    with pytest.raises(ValueError, match="admin"):
        verify_mandate(conn, mandate_id)