

async def request_payment(conn, agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key):
    async with conn.transaction():
        row = await (await conn.execute(
            "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key),
        )).fetchone()
        if row is None:
            row = await (await conn.execute(
                "SELECT id, agent_id, vendor_id, amount_paise FROM payments WHERE idempotency_key = %s",
                (idempotency_key,),
            )).fetchone()
            # second line of defence: a reused key must never stand for a different payment
            if (str(row["agent_id"]), str(row["vendor_id"]), row["amount_paise"]) != (
                    str(agent_id), str(vendor_id), amount_paise):
                raise ValueError("idempotency key was already used for a different payment")
        return row["id"]