# Step 11: do the rules allow this payment?
import pytest

from app.gate.service import evaluate

ACME = "11111111-1111-1111-1111-111111111111"
STRANGER = "22222222-2222-2222-2222-222222222222"

TERMS = {
    "allowed_vendor_ids": [ACME],
    "per_payment_limit_paise": 1_000_000,  # ₹10,000
    "total_cap_paise": 2_500_000,          # ₹25,000
    "approval_above_paise": 800_000,       # ₹8,000
    "max_payments_per_day": 3,
}


# A normal ₹6,000 payment; each test changes only what it is about.
def decide(**changes):
    request = {
        "vendor_id": ACME,
        "vendor_approved": True,
        "amount_paise": 600_000,
        "spent_paise": 0,
        "payments_today": 0,
    } | changes
    return evaluate(TERMS, **request)


def test_normal_payment_is_allowed():
    assert decide() == ("ALLOW", "ok")


@pytest.mark.parametrize("amount", [0, -1, 600_000.0, True, None])
def test_amount_must_be_a_whole_number_above_zero(amount):
    assert decide(amount_paise=amount) == ("REFUSE", "bad_amount")


def test_vendor_outside_the_mandate_is_refused():
    assert decide(vendor_id=STRANGER) == ("REFUSE", "vendor_not_allowed")


def test_vendor_that_is_not_approved_is_refused():
    assert decide(vendor_approved=False) == ("REFUSE", "vendor_not_allowed")


# --- the edges ----------------------------------------------------------

def test_exactly_the_approval_line_needs_no_approval():
    assert decide(amount_paise=800_000) == ("ALLOW", "ok")


def test_one_paisa_above_the_approval_line_needs_approval():
    assert decide(amount_paise=800_001) == ("ESCALATE", "needs_approval")


def test_exactly_the_payment_limit_is_within_it():
    # within the limit, but above the approval line
    assert decide(amount_paise=1_000_000) == ("ESCALATE", "needs_approval")


def test_one_paisa_over_the_payment_limit_is_refused():
    assert decide(amount_paise=1_000_001) == ("REFUSE", "over_payment_limit")


def test_reaching_the_total_cap_exactly_is_allowed():
    assert decide(spent_paise=1_900_000) == ("ALLOW", "ok")


def test_one_paisa_over_the_total_cap_is_refused():
    assert decide(spent_paise=1_900_001) == ("REFUSE", "over_total_cap")


def test_last_payment_of_the_day_is_allowed():
    assert decide(payments_today=2) == ("ALLOW", "ok")


def test_one_more_than_the_daily_maximum_is_refused():
    assert decide(payments_today=3) == ("REFUSE", "daily_limit_reached")


# --- order --------------------------------------------------------------

def test_a_refusal_wins_over_asking_for_approval():
    # a person must never be asked to approve something the rules forbid
    assert decide(amount_paise=900_000, spent_paise=2_000_000) == ("REFUSE", "over_total_cap")
