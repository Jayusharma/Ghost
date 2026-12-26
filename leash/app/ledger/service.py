import psycopg



def accounts(conn):
    conn.execute("INSERT INTO accounts(name , balance_paise , allow_negative)"
                  "Values('Operating' , 0 , true)"
                  "Values('Reserved' , 0 , false)"
                  "Values('Paid_out' , 0 , false)"
                  "Values('External' , 0 , false)"
                  )
def topup(conn, amount_paise):
    with conn.transaction():
        transfer_id = conn.execute(
            "INSERT INTO transfers (kind) VALUES ('TOPUP') RETURNING id"
        ).fetchone()["id"]

        # print("classic exmaple", transfer_id.fetchone())

        conn.execute(
            "INSERT INTO entries (transfer_id, account_name, amount_paise) "
            "VALUES (%s, 'EXTERNAL', %s), (%s, 'OPERATING', %s)",
            (transfer_id, -amount_paise, transfer_id, amount_paise),
        )
 

def _lock_payment(conn, payment_id, allowed):
    payment = conn.execute(
        "SELECT amount_paise, state FROM payments WHERE id = %s FOR UPDATE",
        (payment_id,),
    ).fetchone()
    if payment["state"] not in allowed:
        raise ValueError(f"payment {payment_id} is {payment['state']}, expected one of {allowed}")
    return payment["amount_paise"]

def _move(conn, payment_id, kind, from_account, to_account, amount):
    transfer_id = conn.execute(
        "INSERT INTO transfers (payment_id, kind) VALUES (%s, %s) RETURNING id",
        (payment_id, kind),
    ).fetchone()["id"]
    conn.execute(
        "INSERT INTO entries (transfer_id, account_name, amount_paise) "
        "VALUES (%s, %s, %s), (%s, %s, %s)",
        (transfer_id, from_account, -amount, transfer_id, to_account, amount),
    )


def _set_state(conn, payment_id, state):
    conn.execute("UPDATE payments SET state = %s WHERE id = %s", (state, payment_id))


def reserve(conn, payment_id):
    with conn.transaction():
        amount = _lock_payment(conn, payment_id, ("requested",))
        _move(conn, payment_id, "RESERVE", "OPERATING", "RESERVED", amount)
        _set_state(conn, payment_id, "reserved")


def mark_sent(conn , payment_id):
    with conn.transaction():
        _lock_payment(conn , payment_id , ("reserved", ))
        _set_state(conn , payment_id , "sent")

def mark_paid(conn, payment_id):
    with conn.transaction():
        amount = _lock_payment(conn, payment_id, ("sent", "unknown"))
        _move(conn, payment_id, "POST", "RESERVED", "PAID_OUT", amount)
        _set_state(conn, payment_id, "posted")


def payment_refused(conn, payment_id):
    with conn.transaction():
        amount = _lock_payment(conn, payment_id, ("sent", "unknown"))
        _move(conn, payment_id, "RELEASE", "RESERVED", "OPERATING", amount)
        _set_state(conn, payment_id, "released")


def mark_unknown(conn, payment_id):
    with conn.transaction():
        _lock_payment(conn, payment_id, ("sent",))
        _set_state(conn, payment_id, "unknown")