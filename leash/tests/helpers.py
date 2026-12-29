import uuid


def make_accounts(conn):
    conn.execute("INSERT INTO accounts (name, allow_negative) VALUES ('EXTERNAL', true)")
    conn.execute("INSERT INTO accounts (name) VALUES ('OPERATING'), ('RESERVED'), ('PAID_OUT')")


# One admin, one payer agent and one vendor.
def make_parties(conn):
    user = conn.execute("INSERT INTO users (name, username, status) VALUES ('Jayu', 'jayu', 'ACTIVE') RETURNING id").fetchone()["id"]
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
