from helpers import make_accounts
from app.ledger.service import topup

def balance(conn , name):
    return conn.execute("SELECT balance_paise FROM accounts WHERE name = %s", (name,)).fetchone()

def test_topup_adds_money_to_operating(conn):
    make_accounts(conn)

    topup(conn, 5000000)
