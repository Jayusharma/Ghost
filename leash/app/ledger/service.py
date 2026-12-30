import psycopg



async def accounts(conn):
    await conn.execute("INSERT INTO accounts(name , balance_paise , allow_negative)"
                  "Values('Operating' , 0 , true)"
                  "Values('Reserved' , 0 , false)"
                  "Values('Paid_out' , 0 , false)"
                  "Values('External' , 0 , false)"
                  )
async def topup(conn, amount_paise):
    async with conn.transaction():
        transfer_id = (await (await conn.execute(
            "INSERT INTO transfers (kind) VALUES ('TOPUP') RETURNING id"
        )).fetchone())["id"]

        # print("classic exmaple", transfer_id.fetchone())

        await conn.execute(
            "INSERT INTO entries (transfer_id, account_name, amount_paise) "
            "VALUES (%s, 'EXTERNAL', %s), (%s, 'OPERATING', %s)",
            (transfer_id, -amount_paise, transfer_id, amount_paise),
        )
 

async def _lock_payment(conn, payment_id, allowed):
    payment = await (await conn.execute(
        "SELECT amount_paise, state FROM payments WHERE id = %s FOR UPDATE",
        (payment_id,),
    )).fetchone()
    if payment["state"] not in allowed:
        raise ValueError(f"payment {payment_id} is {payment['state']}, expected one of {allowed}")
    return payment["amount_paise"]

async def _move(conn, payment_id, kind, from_account, to_account, amount):
    transfer_id = (await (await conn.execute(
        "INSERT INTO transfers (payment_id, kind) VALUES (%s, %s) RETURNING id",
        (payment_id, kind),
    )).fetchone())["id"]
    await conn.execute(
        "INSERT INTO entries (transfer_id, account_name, amount_paise) "
        "VALUES (%s, %s, %s), (%s, %s, %s)",
        (transfer_id, from_account, -amount, transfer_id, to_account, amount),
    )


async def _set_state(conn, payment_id, state):
    await conn.execute("UPDATE payments SET state = %s WHERE id = %s", (state, payment_id))


async def reserve(conn, payment_id):
    async with conn.transaction():
        amount = await _lock_payment(conn, payment_id, ("requested",))
        await _move(conn, payment_id, "RESERVE", "OPERATING", "RESERVED", amount)
        await _set_state(conn, payment_id, "reserved")


async def mark_sent(conn , payment_id):
    async with conn.transaction():
        await _lock_payment(conn , payment_id , ("reserved", ))
        await _set_state(conn , payment_id , "sent")

async def mark_paid(conn, payment_id):
    async with conn.transaction():
        amount = await _lock_payment(conn, payment_id, ("sent", "unknown"))
        await _move(conn, payment_id, "POST", "RESERVED", "PAID_OUT", amount)
        await _set_state(conn, payment_id, "posted")


async def payment_refused(conn, payment_id):
    async with conn.transaction():
        amount = await _lock_payment(conn, payment_id, ("sent", "unknown"))
        await _move(conn, payment_id, "RELEASE", "RESERVED", "OPERATING", amount)
        await _set_state(conn, payment_id, "released")


async def mark_unknown(conn, payment_id):
    async with conn.transaction():
        await _lock_payment(conn, payment_id, ("sent",))
        await _set_state(conn, payment_id, "unknown")