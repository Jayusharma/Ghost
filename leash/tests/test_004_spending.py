# Step 10: how much of the mandate is already used?
import uuid

import pytest

from helpers import add_mandate, add_payment, make_parties
from app.gate.service import spending


@pytest.fixture
def world(conn):
    return make_parties(conn)


INDIA_MIDNIGHT = "date_trunc('day', now(), 'Asia/Kolkata')"


def test_no_payments_means_zero(conn, world):
    group = uuid.uuid4()
    add_mandate(conn, world, group)

    assert spending(conn, group) == (0, 0)


@pytest.mark.parametrize("state", ["reserved", "sent", "unknown", "posted"])
def test_money_held_or_gone_counts(conn, world, state):
    group = uuid.uuid4()
    add_payment(conn, world, add_mandate(conn, world, group), 500_000, state)

    assert spending(conn, group) == (500_000, 1)


def test_released_money_does_not_count(conn, world):
    group = uuid.uuid4()
    add_payment(conn, world, add_mandate(conn, world, group), 500_000, "released")

    assert spending(conn, group) == (0, 0)


def test_a_new_version_keeps_the_old_spend(conn, world):
    group = uuid.uuid4()
    old = add_mandate(conn, world, group, version=1, status="RETIRED")
    new = add_mandate(conn, world, group, version=2)
    add_payment(conn, world, old, 600_000)
    add_payment(conn, world, new, 300_000)

    assert spending(conn, group) == (900_000, 2)


def test_another_mandate_is_not_counted(conn, world):
    group, other = uuid.uuid4(), uuid.uuid4()
    add_mandate(conn, world, group)
    add_payment(conn, world, add_mandate(conn, world, other), 900_000)

    assert spending(conn, group) == (0, 0)


def test_today_starts_at_midnight_in_india(conn, world):
    group = uuid.uuid4()
    row = add_mandate(conn, world, group)
    add_payment(conn, world, row, 100_000, when=f"{INDIA_MIDNIGHT} - interval '1 second'")  # yesterday
    add_payment(conn, world, row, 200_000, when=INDIA_MIDNIGHT)  # today

    assert spending(conn, group) == (300_000, 1)
