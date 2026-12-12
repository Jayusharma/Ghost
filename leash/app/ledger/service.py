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
        ).fetchone()[0]

        # print("classic exmaple", transfer_id.fetchone())

        conn.execute(
            "INSERT INTO entries (transfer_id, account_name, amount_paise) "
            "VALUES (%s, 'EXTERNAL', %s), (%s, 'OPERATING', %s)",
            (transfer_id, -amount_paise, transfer_id, amount_paise),
        )
 