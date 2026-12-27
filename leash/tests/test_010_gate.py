# decide(): what gets held, what gets refused, and that every new decision is recorded once.
import uuid

import pytest

from app.audit.service import checkpoint, verify_checkpoint
from app.gate.service import decide
from app.mandates.service import revoke_mandate
from helpers import make_gate_world


@pytest.fixture
def world(conn):
    return make_gate_world(conn)


def ask(conn, world, invoice="INV-1", amount=600_000, **changes):
    request = {"agent": world["agent"], "mandate_group_id": world["group"], "vendor_id": world["vendor"],
               "invoice_number": invoice, "amount_paise": amount, "trusted_keys": world["trusted"]} | changes
    return decide(conn, **request)


def held(conn):
    return conn.execute("SELECT balance_paise FROM accounts WHERE name = 'RESERVED'").fetchone()["balance_paise"]


def audit(conn):
    rows = conn.execute("SELECT decision, reason FROM audit_log ORDER BY leaf_index").fetchall()
    return [(r["decision"], r["reason"]) for r in rows]


def payments(conn):
    return conn.execute("SELECT count(*) FROM payments").fetchone()["count"]


def test_an_allowed_payment_holds_the_money_and_is_recorded(conn, world):
    reply = ask(conn, world)

    assert (reply["status"], reply["reason_code"]) == ("allowed", "ok")
    assert held(conn) == 600_000
    assert audit(conn) == [("ALLOW", "ok")]
    verify_checkpoint(conn, *checkpoint(conn))


@pytest.mark.parametrize("amount, decision, reason", [
    (900_000, "ESCALATE", "needs_approval"),
    (1_100_000, "REFUSE", "over_payment_limit"),
])
def test_anything_but_allow_holds_nothing_but_is_recorded(conn, world, amount, decision, reason):
    ask(conn, world, amount=amount)

    assert (held(conn), payments(conn)) == (0, 0)
    assert audit(conn) == [(decision, reason)]


def test_the_same_request_again_gets_the_same_answer_and_holds_no_more(conn, world):
    first = ask(conn, world)

    again = ask(conn, world, invoice=" inv-1 ")

    assert again == first
    assert (held(conn), payments(conn), len(audit(conn))) == (600_000, 1, 1)


def test_the_same_invoice_with_a_new_amount_is_refused(conn, world):
    ask(conn, world)

    reply = ask(conn, world, amount=700_000)

    assert reply == {"status": "refused", "reason_code": "invoice_already_used", "payment_id": None}
    assert held(conn) == 600_000


def test_a_payment_the_bank_refused_is_not_reported_as_allowed(conn, world):
    ask(conn, world)
    for state in ("sent", "released"):
        conn.execute("UPDATE payments SET state = %s", (state,))

    assert ask(conn, world)["reason_code"] == "payment_released"


def test_no_money_means_no_payment(conn, world):
    conn.execute("INSERT INTO accounts (name) VALUES ('ELSEWHERE')")
    with conn.transaction():
        transfer = conn.execute("INSERT INTO transfers (kind) VALUES ('TOPUP') RETURNING id").fetchone()["id"]
        conn.execute("INSERT INTO entries (transfer_id, account_name, amount_paise) "
                     "VALUES (%s, 'OPERATING', -5000000), (%s, 'ELSEWHERE', 5000000)", (transfer, transfer))

    reply = ask(conn, world)

    assert reply["reason_code"] == "insufficient_funds"
    assert (held(conn), payments(conn)) == (0, 0)
    assert audit(conn) == [("REFUSE", "insufficient_funds")]


def test_the_total_cap_holds_across_payments(conn, world):
    for number in (1, 2, 3):
        reply = ask(conn, world, invoice=f"INV-{number}", amount=800_000)
    assert reply["status"] == "allowed"  # 24,000 of 25,000 used

    assert ask(conn, world, invoice="INV-4", amount=200_000)["reason_code"] == "over_total_cap"


def test_a_vendor_that_is_no_longer_approved_is_refused(conn, world):
    conn.execute("UPDATE vendors SET status = 'DISABLED' WHERE id = %s", (world["vendor"],))

    assert ask(conn, world)["reason_code"] == "vendor_not_allowed"


@pytest.mark.parametrize("who", ["another agent", "unknown mandate", "revoked"])
def test_without_a_usable_mandate_it_is_refused(conn, world, who):
    changes = {}
    if who == "another agent":
        changes["agent"] = {"id": uuid.uuid4(), "role": "PAYER", "active": True}
    elif who == "unknown mandate":
        changes["mandate_group_id"] = uuid.uuid4()
    else:
        revoke_mandate(conn, world["mandate"])

    assert ask(conn, world, **changes)["reason_code"] == "no_active_mandate"
    assert held(conn) == 0


def test_a_mandate_that_fails_verification_is_refused(conn, world):
    reply = ask(conn, world, trusted_keys={})

    assert reply["reason_code"] == "mandate_invalid"
    assert audit(conn) == [("REFUSE", "mandate_invalid")]


def test_a_failure_halfway_leaves_nothing_behind(conn, world, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("audit log unavailable")

    monkeypatch.setattr("app.gate.service.append_audit", broken)

    with pytest.raises(RuntimeError):
        ask(conn, world)

    assert (held(conn), payments(conn)) == (0, 0)  # no record, so no payment
