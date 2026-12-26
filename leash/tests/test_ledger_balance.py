import psycopg
import pytest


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