import psycopg
import pytest


def test_entry_cannot_be_deleted(conn):
    # Arrange: OPERATING holds 50,000; one saved, balanced transfer
    conn.execute("INSERT INTO accounts (name, balance_paise) VALUES ('OPERATING', 5000000)")
    conn.execute("INSERT INTO accounts (name) VALUES ('RESERVED')")
    t = conn.execute(
        "INSERT INTO transfers (kind) VALUES ('RESERVE') RETURNING id"
    ).fetchone()["id"]
    with conn.transaction():
        conn.execute(
            "INSERT INTO entries (transfer_id, account_name, amount_paise) VALUES (%s, 'OPERATING', -1200000)",
            (t,),
        )
        conn.execute(
            "INSERT INTO entries (transfer_id, account_name, amount_paise) VALUES (%s, 'RESERVED', 1200000)",
            (t,),
        )

    # Act + Assert: deleting an entry must be refused
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("DELETE FROM entries WHERE transfer_id = %s", (t,))

    # Assert: both entries are still there
    count = conn.execute(
        "SELECT count(*) FROM entries WHERE transfer_id = %s", (t,)
    ).fetchone()["count"]
    assert count == 2