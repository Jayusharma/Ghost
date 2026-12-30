# Steps 6-8: is the mandate genuine, current and this agent's?
import asyncio
import json
import os
import uuid

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.mandates.keys import add_trusted_key, load_trusted_keys
from app.mandates.service import SIGNATURE_TAG, create_mandate, revoke_mandate, verify_mandate
from app.user.service import create_admin
from app.utils.crypto import load_private_key, new_key_pair
from db import CONNECTION_KWARGS

VENDOR = "11111111-1111-4111-8111-111111111111"
TERMS = {
    "allowed_vendor_ids": [VENDOR],
    "per_payment_limit_paise": 1000000,
    "total_cap_paise": 2500000,
    "approval_above_paise": 800000,
    "max_payments_per_day": 5,
    "not_before": "2000-01-01T00:00:00+00:00",
    "expires_at": "2099-01-01T00:00:00+00:00",
}


def public_bytes(private_key):
    return private_key.public_key().public_bytes_raw()


async def add_admin(conn, username):
    return (await (await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES (%s, %s, 'ADMIN', 'ACTIVE') RETURNING id",
        (username, username),
    )).fetchone())["id"]


@pytest.fixture
async def world(conn):
    key = Ed25519PrivateKey.generate()
    user = await add_admin(conn, "priya")
    agent = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    )).fetchone())["id"]
    return {"key": key, "user": user, "agent": agent, "trusted": {str(user): {"1": public_bytes(key).hex()}}}


async def make(conn, world, terms=TERMS, **kwargs):
    return await create_mandate(conn, world["agent"], world["user"], world["key"], terms, world["trusted"], **kwargs)


async def column(conn, mandate_id, name):
    return (await (await conn.execute(f"SELECT {name} FROM mandates WHERE id = %s", (mandate_id,))).fetchone())[name]


async def test_valid_mandate_verifies(conn, world):
    signed = await verify_mandate(conn, await make(conn, world), world["trusted"])

    assert signed["per_payment_limit_paise"] == 1000000
    assert signed["allowed_vendor_ids"] == [VENDOR]


# --- the attack that pinning stops --------------------------------------

async def forge(conn, world, user_id, attacker):
    """What someone with only database access can do: write their own signed row."""
    body = json.loads(await column(conn, await make(conn, world), "body"))
    body |= {"mandate_group_id": str(uuid.uuid4()), "created_by": str(user_id), "per_payment_limit_paise": 100000000,
             "total_cap_paise": 100000000}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return (await (await conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, 1, %s, %s, %s, 1, %s) RETURNING id",
        (body["mandate_group_id"], world["agent"], text, attacker.sign(SIGNATURE_TAG + text.encode()), user_id),
    )).fetchone())["id"]


async def test_a_forged_mandate_in_a_real_admins_name_is_rejected(conn, world):
    attacker = Ed25519PrivateKey.generate()
    forged = await forge(conn, world, world["user"], attacker)

    with pytest.raises(ValueError, match="signature"):
        await verify_mandate(conn, forged, world["trusted"])


async def test_a_new_admin_row_is_not_trusted(conn, world):
    attacker = Ed25519PrivateKey.generate()
    fake = await add_admin(conn, "mallory")
    forged = await forge(conn, world, fake, attacker)

    with pytest.raises(ValueError, match="not trusted"):
        await verify_mandate(conn, forged, world["trusted"])


# the signature covers the whole text, so a few fields stand for all of them
@pytest.mark.parametrize("field", ["per_payment_limit_paise", "allowed_vendor_ids", "agent_id"])
async def test_changing_any_signed_field_is_detected(conn, world, field):
    mandate_id = await make(conn, world)
    body = json.loads(await column(conn, mandate_id, "body"))
    body[field] = "changed"
    await conn.execute("ALTER TABLE mandates DISABLE TRIGGER mandates_frozen")
    await conn.execute("UPDATE mandates SET body = %s WHERE id = %s", (json.dumps(body), mandate_id))

    with pytest.raises(ValueError, match="signature"):
        await verify_mandate(conn, mandate_id, world["trusted"])


async def test_signing_with_an_untrusted_private_key_is_refused(conn, world):
    world["key"] = Ed25519PrivateKey.generate()

    with pytest.raises(ValueError, match="does not match"):
        await make(conn, world)


async def test_dev_mandate_is_rejected_in_production(conn, world, monkeypatch):
    mandate_id = await make(conn, world)
    monkeypatch.setenv("LEASH_ENV", "prod")

    with pytest.raises(ValueError, match="env"):
        await verify_mandate(conn, mandate_id, world["trusted"])


# --- bad rules never get signed -----------------------------------------

@pytest.mark.parametrize("change", [
    {"per_payment_limit_paise": -500},
    {"per_payment_limit_paise": 10.5},
    {"total_cap_paise": 1},
    {"approval_above_paise": 2000000},
    {"max_payments_per_day": 0},
    {"allowed_vendor_ids": []},
    {"allowed_vendor_ids": ["acme"]},
    {"expires_at": "2099-01-01"},
    {"expires_at": "1999-01-01T00:00:00+00:00"},
    {"surprise": 1},
])
async def test_bad_terms_are_refused(conn, world, change):
    with pytest.raises(ValueError):
        await make(conn, world, {**TERMS, **change})


async def test_missing_term_is_refused(conn, world):
    with pytest.raises(ValueError, match="missing"):
        await make(conn, world, {k: v for k, v in TERMS.items() if k != "total_cap_paise"})


# --- time, status, signer -----------------------------------------------

@pytest.mark.parametrize("window, message", [
    ({"not_before": "2000-01-01T00:00:00+00:00", "expires_at": "2001-01-01T00:00:00+00:00"}, "expired"),
    ({"not_before": "2098-01-01T00:00:00+00:00"}, "not valid yet"),
])
async def test_outside_its_dates_is_rejected(conn, world, window, message):
    mandate_id = await make(conn, world, {**TERMS, **window})

    with pytest.raises(ValueError, match=message):
        await verify_mandate(conn, mandate_id, world["trusted"])


async def test_revoked_mandate_is_rejected_and_cannot_be_replaced(conn, world):
    mandate_id = await make(conn, world)
    await revoke_mandate(conn, mandate_id)

    with pytest.raises(ValueError, match="REVOKED"):
        await verify_mandate(conn, mandate_id, world["trusted"])
    with pytest.raises(ValueError, match="REVOKED"):
        await make(conn, world, mandate_group_id=await column(conn, mandate_id, "mandate_group_id"))


async def test_signer_who_is_no_longer_admin_is_rejected(conn, world):
    mandate_id = await make(conn, world)
    await conn.execute("UPDATE users SET role = 'MANAGER' WHERE id = %s", (world["user"],))

    with pytest.raises(ValueError, match="admin"):
        await verify_mandate(conn, mandate_id, world["trusted"])


# --- versions -------------------------------------------------------------

async def test_new_version_retires_the_old_one(conn, world):
    first = await make(conn, world)
    second = await make(conn, world, mandate_group_id=await column(conn, first, "mandate_group_id"))

    assert await column(conn, second, "version") == 2
    with pytest.raises(ValueError, match="RETIRED"):
        await verify_mandate(conn, first, world["trusted"])
    await verify_mandate(conn, second, world["trusted"])


async def test_two_replacements_at_once_both_succeed(conn, world):
    group = await column(conn, await make(conn, world), "mandate_group_id")

    async def replace():
        async with await psycopg.AsyncConnection.connect(os.environ["LEASH_TEST_DB"], **CONNECTION_KWARGS) as other:
            return await make(other, world, mandate_group_id=group)

    await asyncio.gather(replace(), replace())

    rows = await (await conn.execute("SELECT version, status FROM mandates ORDER BY version")).fetchall()
    assert [(r["version"], r["status"]) for r in rows] == [(1, "RETIRED"), (2, "RETIRED"), (3, "ACTIVE")]


# --- the trusted keys file ------------------------------------------------

def test_key_file_add_and_load(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text("{\n}")
    add_trusted_key(path, "u1", 1, b"a" * 32)
    add_trusted_key(path, "u1", 2, b"b" * 32)

    assert load_trusted_keys(path) == {"u1": {"1": (b"a" * 32).hex(), "2": (b"b" * 32).hex()}}
    with pytest.raises(ValueError, match="already"):
        add_trusted_key(path, "u1", 1, b"c" * 32)


@pytest.mark.parametrize("content", ["not json", "[]", '{"u1": {"1": "abcd"}}'])
def test_broken_key_file_stops_loading(tmp_path, content):
    path = tmp_path / "keys.json"
    path.write_text(content)

    with pytest.raises(ValueError):
        load_trusted_keys(path)


# --- admins and their keys ------------------------------------------------

def test_key_pair_matches():
    private_bytes, public_bytes = new_key_pair()

    signature = load_private_key(private_bytes).sign(b"hello")

    Ed25519PublicKey.from_public_bytes(public_bytes).verify(signature, b"hello")


async def test_create_admin_stores_no_key_in_the_database(conn):
    user_id, private_bytes = await create_admin(conn, "Jayu", "jayu")

    role = (await (await conn.execute("SELECT role FROM users WHERE id = %s", (user_id,))).fetchone())["role"]
    columns = await (await conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")).fetchall()
    assert role == "ADMIN"
    assert "public_key" not in [c["column_name"] for c in columns]
    assert len(private_bytes) == 32
