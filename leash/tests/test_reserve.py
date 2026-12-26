from helpers import make_payment
from app.ledger.service import reserve, topup
import pytest
import psycopg


def balance(conn, name):
    return conn.execute("SELECT balance_paise FROM accounts WHERE name = %s", (name,)).fetchone()["balance_paise"]


def state(conn, payment_id):
    return conn.execute("SELECT state FROM payments WHERE id = %s", (payment_id,)).fetchone()["state"]


def test_reserve_moves_money_and_state(conn):
    payment_id = make_payment(conn)
    topup(conn, 5000000)

    reserve(conn, payment_id)

    assert balance(conn, "OPERATING") == 3800000
    assert balance(conn, "RESERVED") == 1200000
    assert balance(conn, "EXTERNAL") == -5000000
    assert state(conn, payment_id) == "reserved"


def test_overspend_is_refused_and_nothing_changes(conn):
    payment_id = make_payment(conn, amount=6000000)
    topup(conn, 5000000)    

    with pytest.raises(psycopg.errors.CheckViolation):
        reserve(conn, payment_id)

    assert balance(conn, "OPERATING") == 5000000
    assert balance(conn, "RESERVED") == 0
    assert state(conn, payment_id) == "requested"
    count = conn.execute("SELECT count(*) FROM transfers").fetchone()["count"]
    assert count == 1