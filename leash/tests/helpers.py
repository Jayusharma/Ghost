import uuid


def make_accounts(conn):
    conn.execute("INSERT INTO accounts (name, allow_negative) VALUES ('EXTERNAL', true)")
    conn.execute("INSERT INTO accounts (name) VALUES ('OPERATING'), ('RESERVED'), ('PAID_OUT')")


def make_payment(conn, amount=1200000):
    make_accounts(conn)

    user_id = conn.execute(
        "INSERT INTO users (name, username, public_key) VALUES ('Jayu', 'jayu', '\\x00') RETURNING id"
    ).fetchone()[0]
    agent_id = conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    ).fetchone()[0]
    vendor_id = conn.execute(
        "INSERT INTO vendors (name, bank_account, bank_ifsc, created_by) "
        "VALUES ('Ravi', '123456', 'TEST0001', %s) RETURNING id",
        (user_id,),
    ).fetchone()[0]
    mandate_id = conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, 1, %s, '{}', '\\x02', 1, %s) RETURNING id",
        (uuid.uuid4(), agent_id, user_id),
    ).fetchone()[0]
    return conn.execute(
        "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key) "
        "VALUES (%s, %s, %s, %s, 'inv-1', 'm1:inv-1') RETURNING id",
        (agent_id, vendor_id, mandate_id, amount),
    ).fetchone()[0]