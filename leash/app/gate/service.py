import uuid


# The server's name for one bill, so the same invoice can't be paid twice under two spellings of the request.
def invoice_key(vendor_id, invoice_number):
    number = invoice_number.strip().upper()
    if not number:
        raise ValueError("invoice number is empty")
    return f"{uuid.UUID(str(vendor_id))}:{number}"


# None for a new invoice; otherwise the earlier payment, and whether this is the very same request.
async def find_repeat(conn, key, agent_id, mandate_group_id, amount_paise):
    row = await (await conn.execute(
        "SELECT p.id, p.state, p.agent_id, p.amount_paise, m.mandate_group_id "  # group, so a new version still matches
        "FROM payments p JOIN mandates m ON m.id = p.mandate_id WHERE p.idempotency_key = %s",
        (key,),
    )).fetchone()
    if row is None:
        return None
    same = (str(row["agent_id"]), str(row["mandate_group_id"]), row["amount_paise"]) == (
        str(agent_id), str(mandate_group_id), amount_paise)
    return {"payment_id": row["id"], "state": row["state"], "same": same}


# What a mandate has used: (total spent, payments made today), across all its versions.
async def spending(conn, mandate_group_id):
    row = await (await conn.execute(
        "SELECT coalesce(sum(p.amount_paise), 0)::bigint AS spent_paise, "  # sum of bigint is a Decimal without the cast
        "count(*) FILTER (WHERE p.created_at >= date_trunc('day', now(), 'Asia/Kolkata')) AS payments_today "
        "FROM payments p JOIN mandates m ON m.id = p.mandate_id "
        "WHERE m.mandate_group_id = %s AND p.state <> 'released'",  # released money came back
        (mandate_group_id,),
    )).fetchone()
    return row["spent_paise"], row["payments_today"]


# Does this payment follow the mandate's rules? No database or clock: the answer depends only on the arguments.
def evaluate(terms, vendor_id, vendor_approved, amount_paise, spent_paise, payments_today):
    if type(amount_paise) is not int or amount_paise <= 0:  # first, so the comparisons below are safe
        return "REFUSE", "bad_amount"
    if str(vendor_id) not in terms["allowed_vendor_ids"] or not vendor_approved:
        return "REFUSE", "vendor_not_allowed"
    if amount_paise > terms["per_payment_limit_paise"]:
        return "REFUSE", "over_payment_limit"
    if spent_paise + amount_paise > terms["total_cap_paise"]:
        return "REFUSE", "over_total_cap"
    if payments_today >= terms["max_payments_per_day"]:
        return "REFUSE", "daily_limit_reached"
    if amount_paise > terms["approval_above_paise"]:  # asked only once nothing forbids the payment
        return "ESCALATE", "needs_approval"
    return "ALLOW", "ok"
