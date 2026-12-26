import uuid

import psycopg
import pytest


def make_payment(conn):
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
        "VALUES (%s, 1, %s, '{}', '\\x02', 1, %s) RETURNING id",
        (uuid.uuid4(), agent_id, user_id),
    ).fetchone()["id"]
    return conn.execute(
        "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key) "
        "VALUES (%s, %s, %s, 1200000, 'inv-1', 'm1:inv-1') RETURNING id",
        (agent_id, vendor_id, mandate_id),
    ).fetchone()["id"]


def get_state(conn, payment_id):
    return conn.execute("SELECT state FROM payments WHERE id = %s", (payment_id,)).fetchone()["state"]


def test_legal_moves_work(conn):
    payment_id = make_payment(conn)

    conn.execute("UPDATE payments SET state = 'reserved' WHERE id = %s", (payment_id,))
    conn.execute("UPDATE payments SET state = 'sent' WHERE id = %s", (payment_id,))
    conn.execute("UPDATE payments SET state = 'posted' WHERE id = %s", (payment_id,))

    print("payment current state",get_state(conn , payment_id))
    
    assert get_state(conn, payment_id) == "posted"


def test_cannot_go_backwards(conn):
    payment_id = make_payment(conn)
    conn.execute("UPDATE payments SET state = 'reserved' WHERE id = %s", (payment_id,))

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE payments SET state = 'requested' WHERE id = %s", (payment_id,))

    assert get_state(conn, payment_id) == "reserved"


def test_posted_is_final(conn):
    payment_id = make_payment(conn)
    conn.execute("UPDATE payments SET state = 'reserved' WHERE id = %s", (payment_id,))
    conn.execute("UPDATE payments SET state = 'sent' WHERE id = %s", (payment_id,))
    conn.execute("UPDATE payments SET state = 'posted' WHERE id = %s", (payment_id,))

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE payments SET state = 'released' WHERE id = %s", (payment_id,))

    assert get_state(conn, payment_id) == "posted"

def test_state_change_is_logged(conn):
    payment_id = make_payment(conn)

    conn.execute("UPDATE payments SET state = 'reserved' WHERE id = %s", (payment_id,))

    rows = conn.execute(
        "SELECT from_state, to_state FROM payment_events WHERE payment_id = %s",
        (payment_id,),
    ).fetchall()
    assert rows == [{"from_state": "requested", "to_state": "reserved"}]


def test_payment_updates(conn):
    payment_id = make_payment(conn)


    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE payments SET idempotency_key = 'm1-inv23' , amount_paise = '20' WHERE id = %s" ,(payment_id ,))
        
    
    rows = conn.execute (    "SELECT idempotency_key , amount_paise from payments WHERE id = %s", (payment_id ,)).fetchall()
    assert rows == [{"idempotency_key": "m1:inv-1", "amount_paise": 1200000}]