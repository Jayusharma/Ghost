# Under every step: what the database itself refuses, even if the code is wrong or bypassed.
import uuid

import psycopg
import pytest

from helpers import add_mandate, add_payment, make_parties


# One of everything, with a saved balanced transfer.
@pytest.fixture
async def rows(conn):
    parties = await make_parties(conn)
    mandate_id = await add_mandate(conn, parties, uuid.uuid4())
    payment_id = await add_payment(conn, parties, mandate_id, 1200000, state="requested", key="m1:inv-1")
    return {"mandate": mandate_id, "payment": payment_id}


async def value(conn, table, column, row_id):
    return (await (await conn.execute(f"SELECT {column} FROM {table} WHERE id = %s", (row_id,))).fetchone())[column]


# --- the ledger ---------------------------------------------------------------

async def make_transfer(conn):
    await conn.execute("INSERT INTO accounts (name, balance_paise) VALUES ('OPERATING', 5000000)")
    await conn.execute("INSERT INTO accounts (name) VALUES ('RESERVED')")
    return (await (await conn.execute(
        "INSERT INTO transfers (kind) VALUES ('RESERVE') RETURNING id"
    )).fetchone())["id"]


async def add_entry(conn, transfer_id, account, amount):
    await conn.execute(
        "INSERT INTO entries (transfer_id, account_name, amount_paise) VALUES (%s, %s, %s)",
        (transfer_id, account, amount),
    )


async def test_balanced_transfer_accepted(conn):
    t = await make_transfer(conn)
    async with conn.transaction():
        await add_entry(conn, t, "OPERATING", -1200000)
        await add_entry(conn, t, "RESERVED", 1200000)


async def test_unbalanced_transfer_rejected(conn):
    t = await make_transfer(conn)
    with pytest.raises(psycopg.errors.RaiseException):
        async with conn.transaction():
            await add_entry(conn, t, "OPERATING", -1200000)
            await add_entry(conn, t, "RESERVED", 1000000)


async def test_entry_cannot_be_deleted(conn):
    transfer = await make_transfer(conn)
    async with conn.transaction():
        await add_entry(conn, transfer, "OPERATING", -1200000)
        await add_entry(conn, transfer, "RESERVED", 1200000)

    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute("DELETE FROM entries WHERE transfer_id = %s", (transfer,))

    assert (await (await conn.execute("SELECT count(*) FROM entries")).fetchone())["count"] == 2


# --- payments -----------------------------------------------------------------

@pytest.mark.parametrize("moves, illegal", [
    (["reserved"], "requested"),
    (["reserved", "sent", "posted"], "released"),
])
async def test_payment_state_cannot_go_back(conn, rows, moves, illegal):
    for state in moves:
        await conn.execute("UPDATE payments SET state = %s WHERE id = %s", (state, rows["payment"]))

    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute("UPDATE payments SET state = %s WHERE id = %s", (illegal, rows["payment"]))

    assert await value(conn, "payments", "state", rows["payment"]) == moves[-1]


async def test_payment_details_cannot_change(conn, rows):
    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute("UPDATE payments SET amount_paise = 20 WHERE id = %s", (rows["payment"],))

    assert await value(conn, "payments", "amount_paise", rows["payment"]) == 1200000


# --- mandates -----------------------------------------------------------------

async def test_mandate_body_cannot_change(conn, rows):
    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute("UPDATE mandates SET body = '{\"limit\": 99999999}' WHERE id = %s", (rows["mandate"],))

    assert await value(conn, "mandates", "body", rows["mandate"]) == "{}"


async def test_revoked_mandate_cannot_come_back(conn, rows):
    await conn.execute("UPDATE mandates SET status = 'REVOKED' WHERE id = %s", (rows["mandate"],))

    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute("UPDATE mandates SET status = 'ACTIVE' WHERE id = %s", (rows["mandate"],))

    assert await value(conn, "mandates", "status", rows["mandate"]) == "REVOKED"


# --- nothing is ever erased -----------------------------------------------------

@pytest.mark.parametrize("statement", ["DELETE FROM {}", "TRUNCATE {} CASCADE"])
@pytest.mark.parametrize("table", ["users", "agents", "vendors", "mandates", "payments"])
async def test_rows_cannot_be_erased(conn, rows, table, statement):
    with pytest.raises(psycopg.errors.RaiseException):
        await conn.execute(statement.format(table))

    assert (await (await conn.execute(f"SELECT count(*) FROM {table}")).fetchone())["count"] == 1
