import uuid

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.agents.service import create_agent
from app.ledger.service import topup
from app.mandates.service import create_mandate


def make_accounts(conn):
    conn.execute("INSERT INTO accounts (name, allow_negative) VALUES ('EXTERNAL', true)")
    conn.execute("INSERT INTO accounts (name) VALUES ('OPERATING'), ('RESERVED'), ('PAID_OUT')")


# One admin, one payer agent and one vendor.
def make_parties(conn):
    user = conn.execute("INSERT INTO users (name, username) VALUES ('Jayu', 'jayu') RETURNING id").fetchone()["id"]
    agent = conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    ).fetchone()["id"]
    vendor = conn.execute(
        "INSERT INTO vendors (name, bank_account, bank_ifsc, created_by) "
        "VALUES ('Acme', '123456', 'TEST0001', %s) RETURNING id",
        (user,),
    ).fetchone()["id"]
    return {"user": user, "agent": agent, "vendor": vendor}


# An unsigned mandate row, for tests that are not about signatures.
def add_mandate(conn, parties, group, version=1, status="ACTIVE"):
    return conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, status, created_by) "
        "VALUES (%s, %s, %s, '{}', '\\x02', 1, %s, %s) RETURNING id",
        (group, version, parties["agent"], status, parties["user"]),
    ).fetchone()["id"]


# `when` is an SQL time expression, so a test can place a payment before today.
def add_payment(conn, parties, mandate_id, amount, state="reserved", when="now()", key=None):
    return conn.execute(
        "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key, state, "
        f"created_at) VALUES (%s, %s, %s, %s, 'inv-1', %s, %s, {when}) RETURNING id",
        (parties["agent"], parties["vendor"], mandate_id, amount, key or str(uuid.uuid4()), state),
    ).fetchone()["id"]


# Accounts plus one requested payment, ready for the ledger.
def make_payment(conn, amount=1200000):
    make_accounts(conn)
    parties = make_parties(conn)
    mandate_id = add_mandate(conn, parties, uuid.uuid4())
    return add_payment(conn, parties, mandate_id, amount, state="requested", key="m1:inv-1")


TERMS = {
    "per_payment_limit_paise": 1_000_000,  # 10,000 rupees
    "total_cap_paise": 2_500_000,
    "approval_above_paise": 800_000,
    "max_payments_per_day": 3,
    "not_before": "2000-01-01T00:00:00+00:00",
    "expires_at": "2099-01-01T00:00:00+00:00",
}


# Everything the gate needs for real: money, a signed mandate, an approved vendor, an agent with a token.
def make_gate_world(conn, **terms):
    make_accounts(conn)
    topup(conn, 5_000_000)
    parties = make_parties(conn)
    conn.execute("UPDATE users SET role = 'ADMIN' WHERE id = %s", (parties["user"],))
    conn.execute("UPDATE vendors SET status = 'APPROVED' WHERE id = %s", (parties["vendor"],))
    agent_id, token = create_agent(conn, "gate-payer", "PAYER")
    key = Ed25519PrivateKey.generate()
    trusted = {str(parties["user"]): {"1": key.public_key().public_bytes_raw().hex()}}
    terms = TERMS | {"allowed_vendor_ids": [str(parties["vendor"])]} | terms
    mandate_id = create_mandate(conn, agent_id, parties["user"], key, terms, trusted)
    group = conn.execute("SELECT mandate_group_id FROM mandates WHERE id = %s", (mandate_id,)).fetchone()
    return {
        "admin": parties["user"], "key": key, "trusted": trusted, "terms": terms, "token": token,
        "agent": {"id": agent_id, "role": "PAYER", "active": True}, "mandate": mandate_id,
        "group": group["mandate_group_id"], "vendor": parties["vendor"],
    }
