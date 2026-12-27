# Step 12 and after: hold the money, then record what the bank did.
import psycopg
import pytest

from helpers import make_accounts, make_payment
from app.ledger.service import mark_paid, mark_sent, mark_unknown, payment_refused, reserve, topup


def balance(conn, name):
    return conn.execute("SELECT balance_paise FROM accounts WHERE name = %s", (name,)).fetchone()["balance_paise"]


def state(conn, payment_id):
    return conn.execute("SELECT state FROM payments WHERE id = %s", (payment_id,)).fetchone()["state"]


def assert_books_balance(conn):
    total = conn.execute("SELECT sum(balance_paise) FROM accounts").fetchone()["sum"]
    assert total == 0
    mismatches = conn.execute(
        "SELECT a.name FROM accounts a "
        "LEFT JOIN (SELECT account_name, sum(amount_paise) AS s FROM entries GROUP BY account_name) e "
        "ON e.account_name = a.name WHERE a.balance_paise <> coalesce(e.s, 0)"
    ).fetchall()
    assert mismatches == []


def funded_payment(conn):
    payment_id = make_payment(conn, amount=1200000)
    topup(conn, 5000000)
    return payment_id


# --- money comes in and is held ---------------------------------------------

def test_topup_adds_money_to_operating(conn):
    make_accounts(conn)

    topup(conn, 5000000)

    assert balance(conn, "OPERATING") == 5000000
    assert balance(conn, "EXTERNAL") == -5000000
    total = conn.execute("SELECT sum(balance_paise) FROM accounts").fetchone()["sum"]
    assert total == 0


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


# --- what the bank can answer -------------------------------------------------

def test_happy_path_is_paid(conn):
    payment_id = funded_payment(conn)

    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_paid(conn, payment_id)

    assert balance(conn, "OPERATING") == 3800000
    assert balance(conn, "RESERVED") == 0
    assert balance(conn, "PAID_OUT") == 1200000
    assert state(conn, payment_id) == "posted"
    assert_books_balance(conn)


def test_bank_refuses_money_returns(conn):
    payment_id = funded_payment(conn)

    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    payment_refused(conn, payment_id)

    assert balance(conn, "OPERATING") == 5000000
    assert balance(conn, "RESERVED") == 0
    assert balance(conn, "PAID_OUT") == 0
    assert state(conn, payment_id) == "released"
    assert_books_balance(conn)


def test_timeout_then_resolved_as_paid(conn):
    payment_id = funded_payment(conn)

    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_unknown(conn, payment_id)
    assert balance(conn, "RESERVED") == 1200000

    mark_paid(conn, payment_id)

    assert balance(conn, "PAID_OUT") == 1200000
    assert state(conn, payment_id) == "posted"
    assert_books_balance(conn)


def test_timeout_then_resolved_as_refused(conn):
    payment_id = funded_payment(conn)

    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_unknown(conn, payment_id)
    payment_refused(conn, payment_id)

    assert balance(conn, "OPERATING") == 5000000
    assert state(conn, payment_id) == "released"
    assert_books_balance(conn)


def test_cannot_pay_without_being_sent(conn):
    payment_id = funded_payment(conn)
    reserve(conn, payment_id)

    with pytest.raises(ValueError):
        mark_paid(conn, payment_id)

    assert balance(conn, "PAID_OUT") == 0
    assert state(conn, payment_id) == "reserved"


def test_cannot_pay_twice(conn):
    payment_id = funded_payment(conn)
    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_paid(conn, payment_id)

    with pytest.raises(ValueError):
        mark_paid(conn, payment_id)

    assert balance(conn, "PAID_OUT") == 1200000


def test_cannot_refuse_after_paid(conn):
    payment_id = funded_payment(conn)
    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_paid(conn, payment_id)

    with pytest.raises(ValueError):
        payment_refused(conn, payment_id)

    assert balance(conn, "OPERATING") == 3800000
    assert balance(conn, "PAID_OUT") == 1200000


def test_history_is_logged(conn):
    payment_id = funded_payment(conn)

    reserve(conn, payment_id)
    mark_sent(conn, payment_id)
    mark_paid(conn, payment_id)

    rows = conn.execute(
        "SELECT from_state, to_state FROM payment_events WHERE payment_id = %s ORDER BY id",
        (payment_id,),
    ).fetchall()
    assert rows == [
        {"from_state": "requested", "to_state": "reserved"},
        {"from_state": "reserved", "to_state": "sent"},
        {"from_state": "sent", "to_state": "posted"},
    ]
