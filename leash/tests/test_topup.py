from helpers import make_accounts
from app.ledger.service import topup

def balance(conn , name):
    return conn.execute("SELECT balance_paise FROM accounts WHERE name = %s", (name,)).fetchone()[0]

def test_topup_adds_money_to_operating(conn):
    make_accounts(conn)

    topup(conn, 5000000)

    assert balance(conn, "OPERATING") == 5000000
    assert balance(conn, "EXTERNAL") == -5000000
    total = conn.execute("SELECT sum(balance_paise) FROM accounts").fetchone()[0]
    assert total == 0