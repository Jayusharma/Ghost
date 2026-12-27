# Under every step: what the database itself refuses, even if the code is wrong or bypassed.
import uuid

import psycopg
import pytest

from helpers import add_mandate, add_payment, make_parties


# One of everything, with a saved balanced transfer.
@pytest.fixture
def rows(conn):
    parties = make_parties(conn)
    mandate_id = add_mandate(conn, parties, uuid.uuid4())
    payment_id = add_payment(conn, parties, mandate_id, 1200000, state="requested", key="m1:inv-1")
    return {"mandate": mandate_id, "payment": payment_id}


def value(conn, table, column, row_id):
    return conn.execute(f"SELECT {column} FROM {table} WHERE id = %s", (row_id,)).fetchone()[column]


# --- the ledger ---------------------------------------------------------------

def make_transfer(conn):
    conn.execute("INSERT INTO accounts (name, balance_paise) VALUES ('OPERATING', 5000000)")
    conn.execute("INSERT INTO accounts (name) VALUES ('RESERVED')")
    return conn.execute(
        "INSERT INTO transfers (kind) VALUES ('RESERVE') RETURNING id"
    ).fetchone()["id"]


def add_entry(conn, transfer_id, account, amount):
    conn.execute(
        "INSERT INTO entries (transfer_id, account_name, amount_paise) VALUES (%s, %s, %s)",
        (transfer_id, account, amount),
    )


def test_balanced_transfer_accepted(conn):
    t = make_transfer(conn)
    with conn.transaction():
        add_entry(conn, t, "OPERATING", -1200000)
        add_entry(conn, t, "RESERVED", 1200000)


def test_unbalanced_transfer_rejected(conn):
    t = make_transfer(conn)
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            add_entry(conn, t, "OPERATING", -1200000)
            add_entry(conn, t, "RESERVED", 1000000)


def test_entry_cannot_be_deleted(conn):
    transfer = make_transfer(conn)
    with conn.transaction():
        add_entry(conn, transfer, "OPERATING", -1200000)
        add_entry(conn, transfer, "RESERVED", 1200000)

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM entries WHERE transfer_id = %s", (transfer,))

    assert conn.execute("SELECT count(*) FROM entries").fetchone()["count"] == 2


# --- payments -----------------------------------------------------------------

@pytest.mark.parametrize("moves, illegal", [
    (["reserved"], "requested"),
    (["reserved", "sent", "posted"], "released"),
])
def test_payment_state_cannot_go_back(conn, rows, moves, illegal):
    for state in moves:
        conn.execute("UPDATE payments SET state = %s WHERE id = %s", (state, rows["payment"]))

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE payments SET state = %s WHERE id = %s", (illegal, rows["payment"]))

    assert value(conn, "payments", "state", rows["payment"]) == moves[-1]


def test_payment_details_cannot_change(conn, rows):
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE payments SET amount_paise = 20 WHERE id = %s", (rows["payment"],))

    assert value(conn, "payments", "amount_paise", rows["payment"]) == 1200000


# --- mandates -----------------------------------------------------------------

def test_mandate_body_cannot_change(conn, rows):
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE mandates SET body = '{\"limit\": 99999999}' WHERE id = %s", (rows["mandate"],))

    assert value(conn, "mandates", "body", rows["mandate"]) == "{}"


def test_revoked_mandate_cannot_come_back(conn, rows):
    conn.execute("UPDATE mandates SET status = 'REVOKED' WHERE id = %s", (rows["mandate"],))

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE mandates SET status = 'ACTIVE' WHERE id = %s", (rows["mandate"],))

    assert value(conn, "mandates", "status", rows["mandate"]) == "REVOKED"


# --- nothing is ever erased -----------------------------------------------------

@pytest.mark.parametrize("statement", ["DELETE FROM {}", "TRUNCATE {} CASCADE"])
@pytest.mark.parametrize("table", ["users", "agents", "vendors", "mandates", "payments"])
def test_rows_cannot_be_erased(conn, rows, table, statement):
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(statement.format(table))

    assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()["count"] == 1
