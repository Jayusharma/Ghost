

def request_payment(conn, agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key):
    with conn.transaction():
        row = conn.execute(
            "INSERT INTO payments (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
            (agent_id, vendor_id, mandate_id, amount_paise, invoice_number, idempotency_key),
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT id FROM payments WHERE idempotency_key = %s", (idempotency_key,)
            ).fetchone()
        return row["id"]