# Step 12 and after: hold the money, then record what the bank did.
import psycopg
import pytest

from helpers import make_accounts, make_payment
from app.ledger.service import mark_paid, mark_sent, mark_unknown, payment_refused, reserve, topup


async def balance(conn, name):
    return (await (await conn.execute("SELECT balance_paise FROM accounts WHERE name = %s", (name,))).fetchone())["balance_paise"]


async def state(conn, payment_id):
    return (await (await conn.execute("SELECT state FROM payments WHERE id = %s", (payment_id,))).fetchone())["state"]


async def assert_books_balance(conn):
    total = (await (await conn.execute("SELECT sum(balance_paise) FROM accounts")).fetchone())["sum"]
    assert total == 0
    mismatches = await (await conn.execute(
        "SELECT a.name FROM accounts a "
        "LEFT JOIN (SELECT account_name, sum(amount_paise) AS s FROM entries GROUP BY account_name) e "
        "ON e.account_name = a.name WHERE a.balance_paise <> coalesce(e.s, 0)"
    )).fetchall()
    assert mismatches == []


async def funded_payment(conn):
    payment_id = await make_payment(conn, amount=1200000)
    await topup(conn, 5000000)
    return payment_id


# --- money comes in and is held ---------------------------------------------

async def test_topup_adds_money_to_operating(conn):
    await make_accounts(conn)

    await topup(conn, 5000000)

    assert await balance(conn, "OPERATING") == 5000000
    assert await balance(conn, "EXTERNAL") == -5000000
    total = (await (await conn.execute("SELECT sum(balance_paise) FROM accounts")).fetchone())["sum"]
    assert total == 0


async def test_reserve_moves_money_and_state(conn):
    payment_id = await make_payment(conn)
    await topup(conn, 5000000)

    await reserve(conn, payment_id)

    assert await balance(conn, "OPERATING") == 3800000
    assert await balance(conn, "RESERVED") == 1200000
    assert await balance(conn, "EXTERNAL") == -5000000
    assert await state(conn, payment_id) == "reserved"


async def test_overspend_is_refused_and_nothing_changes(conn):
    payment_id = await make_payment(conn, amount=6000000)
    await topup(conn, 5000000)    

    with pytest.raises(psycopg.errors.CheckViolation):
        await reserve(conn, payment_id)

    assert await balance(conn, "OPERATING") == 5000000
    assert await balance(conn, "RESERVED") == 0
    assert await state(conn, payment_id) == "requested"
    count = (await (await conn.execute("SELECT count(*) FROM transfers")).fetchone())["count"]
    assert count == 1


# --- what the bank can answer -------------------------------------------------

async def test_happy_path_is_paid(conn):
    payment_id = await funded_payment(conn)

    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_paid(conn, payment_id)

    assert await balance(conn, "OPERATING") == 3800000
    assert await balance(conn, "RESERVED") == 0
    assert await balance(conn, "PAID_OUT") == 1200000
    assert await state(conn, payment_id) == "posted"
    await assert_books_balance(conn)


async def test_bank_refuses_money_returns(conn):
    payment_id = await funded_payment(conn)

    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await payment_refused(conn, payment_id)

    assert await balance(conn, "OPERATING") == 5000000
    assert await balance(conn, "RESERVED") == 0
    assert await balance(conn, "PAID_OUT") == 0
    assert await state(conn, payment_id) == "released"
    await assert_books_balance(conn)


async def test_timeout_then_resolved_as_paid(conn):
    payment_id = await funded_payment(conn)

    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_unknown(conn, payment_id)
    assert await balance(conn, "RESERVED") == 1200000

    await mark_paid(conn, payment_id)

    assert await balance(conn, "PAID_OUT") == 1200000
    assert await state(conn, payment_id) == "posted"
    await assert_books_balance(conn)


async def test_timeout_then_resolved_as_refused(conn):
    payment_id = await funded_payment(conn)

    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_unknown(conn, payment_id)
    await payment_refused(conn, payment_id)

    assert await balance(conn, "OPERATING") == 5000000
    assert await state(conn, payment_id) == "released"
    await assert_books_balance(conn)


async def test_cannot_pay_without_being_sent(conn):
    payment_id = await funded_payment(conn)
    await reserve(conn, payment_id)

    with pytest.raises(ValueError):
        await mark_paid(conn, payment_id)

    assert await balance(conn, "PAID_OUT") == 0
    assert await state(conn, payment_id) == "reserved"


async def test_cannot_pay_twice(conn):
    payment_id = await funded_payment(conn)
    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_paid(conn, payment_id)

    with pytest.raises(ValueError):
        await mark_paid(conn, payment_id)

    assert await balance(conn, "PAID_OUT") == 1200000


async def test_cannot_refuse_after_paid(conn):
    payment_id = await funded_payment(conn)
    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_paid(conn, payment_id)

    with pytest.raises(ValueError):
        await payment_refused(conn, payment_id)

    assert await balance(conn, "OPERATING") == 3800000
    assert await balance(conn, "PAID_OUT") == 1200000


async def test_history_is_logged(conn):
    payment_id = await funded_payment(conn)

    await reserve(conn, payment_id)
    await mark_sent(conn, payment_id)
    await mark_paid(conn, payment_id)

    rows = await (await conn.execute(
        "SELECT from_state, to_state FROM payment_events WHERE payment_id = %s ORDER BY id",
        (payment_id,),
    )).fetchall()
    assert rows == [
        {"from_state": "requested", "to_state": "reserved"},
        {"from_state": "reserved", "to_state": "sent"},
        {"from_state": "sent", "to_state": "posted"},
    ]
