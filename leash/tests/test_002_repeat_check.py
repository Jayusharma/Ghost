# Step 5: seen this invoice before?
import uuid

import pytest

from app.gate.service import find_repeat, invoice_key
from app.payments.service import request_payment
from helpers import add_mandate, make_parties


@pytest.fixture
async def world(conn):
    return await make_parties(conn)


@pytest.fixture
async def first(conn, world):
    """INV-42 for 6,000 rupees, already saved under version 1 of a mandate."""
    group = uuid.uuid4()
    row = await add_mandate(conn, world, group)
    key = invoice_key(world["vendor"], "INV-42")
    payment = await request_payment(conn, world["agent"], world["vendor"], row, 600_000, "INV-42", key)
    return {"group": group, "mandate": row, "key": key, "payment": payment}


async def test_a_new_invoice_is_not_a_repeat(conn, world, first):
    key = invoice_key(world["vendor"], "INV-43")

    assert await find_repeat(conn, key, world["agent"], first["group"], 600_000) is None


def test_spaces_and_capitals_do_not_make_a_new_invoice(world):
    assert invoice_key(world["vendor"], "  inv-42 ") == invoice_key(str(world["vendor"]).upper(), "INV-42")


def test_an_empty_invoice_number_is_refused(world):
    with pytest.raises(ValueError):
        invoice_key(world["vendor"], "   ")


async def test_the_same_request_gets_the_first_payment_back(conn, world, first):
    found = await find_repeat(conn, first["key"], world["agent"], first["group"], 600_000)

    assert found == {"payment_id": first["payment"], "state": "requested", "same": True}


async def test_a_retry_after_a_new_mandate_version_is_still_the_same(conn, world, first):
    await conn.execute("UPDATE mandates SET status = 'RETIRED' WHERE id = %s", (first["mandate"],))
    await add_mandate(conn, world, first["group"], version=2)

    assert (await find_repeat(conn, first["key"], world["agent"], first["group"], 600_000))["same"]


@pytest.mark.parametrize("change", ["amount", "agent", "mandate"])
async def test_any_changed_detail_is_not_the_same_request(conn, world, first, change):
    request = {"agent_id": world["agent"], "mandate_group_id": first["group"], "amount_paise": 600_000}
    request |= {"amount": {"amount_paise": 6_000_000}, "agent": {"agent_id": uuid.uuid4()},
                "mandate": {"mandate_group_id": uuid.uuid4()}}[change]

    assert (await find_repeat(conn, first["key"], **request))["same"] is False


async def test_saving_the_same_payment_twice_keeps_one(conn, world, first):
    again = await request_payment(conn, world["agent"], world["vendor"], first["mandate"], 600_000, "INV-42", first["key"])

    assert again == first["payment"]
    assert (await (await conn.execute("SELECT count(*) FROM payments")).fetchone())["count"] == 1


async def test_saving_refuses_a_reused_key_with_a_new_amount(conn, world, first):
    with pytest.raises(ValueError):
        await request_payment(conn, world["agent"], world["vendor"], first["mandate"], 6_000_000, "INV-42", first["key"])
