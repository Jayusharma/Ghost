import uuid

import psycopg
import pytest


def make_world(conn):
    user_id = conn.execute(
        "INSERT INTO users (name, username) VALUES ('Jayu', 'jayu') RETURNING id"
    ).fetchone()["id"]
    agent_id = conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    ).fetchone()["id"]
    vendor_id = conn.execute(
        "INSERT INTO vendors (name, bank_account, bank_ifsc, created_by) "
        "VALUES ('Ravi', '123456', 'TEST0001', %s) RETURNING id",
        (user_id,),
    ).fetchone()["id"]
    mandate_id = conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, 1, %s, '{\"limit\": 5000000}', '\\x02', 1, %s) RETURNING id",
        (uuid.uuid4(), agent_id, user_id),
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key) "
        "VALUES (%s, %s, %s, 1200000, 'inv-1', 'm1:inv-1')",
        (agent_id, vendor_id, mandate_id),
    )
    return mandate_id


def get_mandate(conn, mandate_id, column):
    return conn.execute(f"SELECT {column} FROM mandates WHERE id = %s", (mandate_id,)).fetchone()[column]


def test_mandate_body_cannot_change(conn):
    mandate_id = make_world(conn)

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE mandates SET body = '{\"limit\": 99999999}' WHERE id = %s", (mandate_id,))

    assert get_mandate(conn, mandate_id, "body") == '{"limit": 5000000}'


def test_mandate_can_be_revoked(conn):
    mandate_id = make_world(conn)

    conn.execute("UPDATE mandates SET status = 'REVOKED' WHERE id = %s", (mandate_id,))

    assert get_mandate(conn, mandate_id, "status") == "REVOKED"


def test_revoked_mandate_cannot_come_back(conn):
    mandate_id = make_world(conn)
    conn.execute("UPDATE mandates SET status = 'REVOKED' WHERE id = %s", (mandate_id,))

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE mandates SET status = 'ACTIVE' WHERE id = %s", (mandate_id,))

    assert get_mandate(conn, mandate_id, "status") == "REVOKED"


@pytest.mark.parametrize("table", ["users", "agents", "vendors", "mandates", "payments"])
def test_rows_cannot_be_deleted(conn, table):
    make_world(conn)

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(f"DELETE FROM {table}")

    assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()["count"] == 1


@pytest.mark.parametrize("table", ["users", "agents", "vendors", "mandates", "payments"])
def test_tables_cannot_be_truncated(conn, table):
    make_world(conn)

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(f"TRUNCATE {table} CASCADE")

    assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()["count"] == 1