import logging
import uuid

import psycopg

from app.audit.service import append_audit
from app.ledger.service import reserve
from app.mandates.service import verify_mandate
from app.payments.service import request_payment

log = logging.getLogger(__name__)


# The server's name for one bill, so the same invoice can't be paid twice under two spellings of the request.
def invoice_key(vendor_id, invoice_number):
    number = invoice_number.strip().upper()
    if not number:
        raise ValueError("invoice number is empty")
    return f"{uuid.UUID(str(vendor_id))}:{number}"


# None for a new invoice; otherwise the earlier payment, and whether this is the very same request.
def find_repeat(conn, key, agent_id, mandate_group_id, amount_paise):
    row = conn.execute(
        "SELECT p.id, p.state, p.agent_id, p.amount_paise, m.mandate_group_id "  # group, so a new version still matches
        "FROM payments p JOIN mandates m ON m.id = p.mandate_id WHERE p.idempotency_key = %s",
        (key,),
    ).fetchone()
    if row is None:
        return None
    same = (str(row["agent_id"]), str(row["mandate_group_id"]), row["amount_paise"]) == (
        str(agent_id), str(mandate_group_id), amount_paise)
    return {"payment_id": row["id"], "state": row["state"], "same": same}


# What a mandate has used: (total spent, payments made today), across all its versions.
def spending(conn, mandate_group_id):
    row = conn.execute(
        "SELECT coalesce(sum(p.amount_paise), 0)::bigint AS spent_paise, "  # sum of bigint is a Decimal without the cast
        "count(*) FILTER (WHERE p.created_at >= date_trunc('day', now(), 'Asia/Kolkata')) AS payments_today "
        "FROM payments p JOIN mandates m ON m.id = p.mandate_id "
        "WHERE m.mandate_group_id = %s AND p.state <> 'released'",  # released money came back
        (mandate_group_id,),
    ).fetchone()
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


# Makes anyone else using the same name wait until this transaction ends.
def _lock(conn, name):
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(name),))


def _reply(status, reason_code, payment_id=None):
    return {"status": status, "reason_code": reason_code, "payment_id": payment_id}


# The gate. One transaction: check everything, hold the money, record the decision.
# A "no" is returned, never raised, so its audit entry commits. Anything unexpected raises and undoes it all.
def decide(conn, agent, mandate_group_id, vendor_id, invoice_number, amount_paise, trusted_keys):
    mandate_id = None

    def record(decision, reason_code, payment_id=None):
        append_audit(conn, decision, reason_code, agent_id=agent["id"], mandate_id=mandate_id,
                     vendor_id=vendor_id, amount_paise=amount_paise)
        status = {"ALLOW": "allowed", "REFUSE": "refused", "ESCALATE": "needs_approval"}[decision]
        return _reply(status, reason_code, payment_id)

    with conn.transaction():
        if not agent["active"] or agent["role"] != "PAYER":
            return record("REFUSE", "agent_not_allowed")

        key = invoice_key(vendor_id, invoice_number)
        # always invoice first, then mandate, so two requests can never wait on each other
        _lock(conn, key)
        _lock(conn, uuid.UUID(str(mandate_group_id)))  # the same lock name that replacing and revoking take

        repeat = find_repeat(conn, key, agent["id"], mandate_group_id, amount_paise)
        if repeat:
            if not repeat["same"]:
                return record("REFUSE", "invoice_already_used")
            # the same request again: the first answer, with nothing new held or recorded
            if repeat["state"] == "released":
                return _reply("refused", "payment_released", repeat["payment_id"])
            return _reply("allowed", "ok", repeat["payment_id"])

        row = conn.execute(
            "SELECT id FROM mandates WHERE mandate_group_id = %s AND agent_id = %s AND status = 'ACTIVE'",
            (mandate_group_id, agent["id"]),
        ).fetchone()
        if row is None:  # one answer for "no such mandate" and "someone else's", so ids can't be probed
            return record("REFUSE", "no_active_mandate")
        mandate_id = row["id"]
        try:
            terms = verify_mandate(conn, mandate_id, trusted_keys)
        except ValueError as error:
            log.warning("mandate %s failed verification: %s", mandate_id, error)
            return record("REFUSE", "mandate_invalid")

        vendor = conn.execute("SELECT status FROM vendors WHERE id = %s", (vendor_id,)).fetchone()
        approved = vendor is not None and vendor["status"] == "APPROVED"
        spent, today = spending(conn, mandate_group_id)
        decision, reason_code = evaluate(terms, vendor_id, approved, amount_paise, spent, today)
        if decision != "ALLOW":
            return record(decision, reason_code)

        try:
            with conn.transaction():  # savepoint: no money means no payment row either
                payment_id = request_payment(conn, agent["id"], vendor_id, mandate_id, amount_paise,
                                             invoice_number.strip().upper(), key)
                reserve(conn, payment_id)
        except psycopg.errors.CheckViolation:
            return record("REFUSE", "insufficient_funds")
        return record("ALLOW", "ok", payment_id)
