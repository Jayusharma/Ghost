"""Attacks on mandates.

Each test asserts what a secure system should do. FAILED = the loophole is reproduced.
Tests named test_holds_* are controls and should pass.
"""
import asyncio
import json
import threading
import uuid

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from conftest import URL
from db import CONNECTION_KWARGS
from psycopg.rows import dict_row

from app.audit.service import tree_size
from app.mandates import keys as keyfile
from app.mandates.service import (
    SIGNATURE_TAG,
    create_mandate,
    revoke_mandate,
    validate_terms,
    verify_mandate,
)


def public_hex(key):
    return key.public_key().public_bytes_raw().hex()


async def add_admin(conn, name):
    return (await (await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES (%s, %s, 'ADMIN', 'ACTIVE') RETURNING id", (name, name)
    )).fetchone())["id"]


async def add_vendor(conn, user, status="APPROVED"):
    return str((await (await conn.execute(
        "INSERT INTO vendors (name, bank_account, bank_ifsc, status, created_by) "
        "VALUES ('Acme', '111111', 'TEST0001', %s, %s) RETURNING id", (status, user)
    )).fetchone())["id"])


@pytest.fixture
async def world(conn):
    key = Ed25519PrivateKey.generate()
    user = await add_admin(conn, "priya")
    agent = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('payer', 'PAYER', '\\x01') RETURNING id"
    )).fetchone())["id"]
    vendor = await add_vendor(conn, user)
    terms = {
        "allowed_vendor_ids": [vendor],
        "per_payment_limit_paise": 1_000_000,
        "total_cap_paise": 2_500_000,
        "approval_above_paise": 800_000,
        "max_payments_per_day": 5,
        "not_before": "2000-01-01T00:00:00+00:00",
        "expires_at": "2099-01-01T00:00:00+00:00",
    }
    return {"key": key, "user": user, "agent": agent, "vendor": vendor, "terms": terms,
            "trusted": {str(user): {"1": public_hex(key)}}}


async def make(conn, world, **kwargs):
    return await create_mandate(conn, world["agent"], world["user"], kwargs.pop("key", world["key"]),
                          kwargs.pop("terms", world["terms"]), world["trusted"], **kwargs)


async def column(conn, mandate_id, name):
    return (await (await conn.execute(f"SELECT {name} FROM mandates WHERE id = %s", (mandate_id,))).fetchone())[name]


async def triggers_off(conn):
    """What a database admin can do."""
    await conn.execute("ALTER TABLE mandates DISABLE TRIGGER ALL")


async def refused(conn, world, mandate_id):
    with pytest.raises(ValueError):
        await verify_mandate(conn, mandate_id, world["trusted"])


# --- things the signature does not cover ---------------------------------

async def test_md01_vendor_bank_account_cannot_be_swapped(conn, world):
    await make(conn, world)

    with pytest.raises(psycopg.Error):
        await conn.execute("UPDATE vendors SET bank_account = '999999' WHERE id = %s", (world["vendor"],))


async def test_md02_disabled_agent_mandate_is_refused(conn, world):
    mandate_id = await make(conn, world)
    await conn.execute("UPDATE agents SET active = false WHERE id = %s", (world["agent"],))

    await refused(conn, world, mandate_id)


async def test_md03_agent_token_cannot_be_rewritten(conn, world):
    with pytest.raises(psycopg.Error):
        await conn.execute("UPDATE agents SET token_hash = '\\x99' WHERE id = %s", (world["agent"],))


async def test_md04_only_a_payer_agent_gets_a_mandate(conn, world):
    await conn.execute("UPDATE agents SET role = 'READER' WHERE id = %s", (world["agent"],))

    with pytest.raises(ValueError):
        await make(conn, world)


async def test_md05_mandate_of_a_removed_admin_stays_dead(conn, world):
    mandate_id = await make(conn, world)
    await conn.execute("UPDATE users SET status = 'DISABLED' WHERE id = %s", (world["user"],))
    await refused(conn, world, mandate_id)

    await conn.execute("UPDATE users SET status = 'ACTIVE' WHERE id = %s", (world["user"],))

    await refused(conn, world, mandate_id)


async def test_md06_revoked_mandate_cannot_be_switched_back_on(conn, world):
    mandate_id = await make(conn, world)
    await revoke_mandate(conn, mandate_id)
    await triggers_off(conn)
    await conn.execute("UPDATE mandates SET status = 'ACTIVE' WHERE id = %s", (mandate_id,))

    await refused(conn, world, mandate_id)


async def test_md07_old_version_cannot_be_restored(conn, world):
    first = await make(conn, world)
    second = await make(conn, world, mandate_group_id=await column(conn, first, "mandate_group_id"))
    await triggers_off(conn)
    await conn.execute("DELETE FROM mandates WHERE id = %s", (second,))
    await conn.execute("UPDATE mandates SET status = 'ACTIVE' WHERE id = %s", (first,))

    await refused(conn, world, first)


async def test_md08_row_id_is_covered_by_the_signature(conn, world):
    mandate_id = await make(conn, world)
    await triggers_off(conn)
    new_id = uuid.uuid4()
    await conn.execute("UPDATE mandates SET id = %s WHERE id = %s", (new_id, mandate_id))

    await refused(conn, world, new_id)


# --- two things at once ---------------------------------------------------

class RevokesWhileSigning:
    """Stands in for a revoke that arrives while a replacement is being signed."""

    def __init__(self, key, action):
        self.key, self.action = key, action

    def sign(self, data):
        self.action()
        return self.key.sign(data)


async def test_md09_revoke_during_a_replacement_is_not_lost(conn, world):
    first = await make(conn, world)
    group = await column(conn, first, "mandate_group_id")
    revoked = []

    async def revoke_elsewhere():
        async with await psycopg.AsyncConnection.connect(URL, **CONNECTION_KWARGS) as other:
            await other.execute("SET lock_timeout = '2s'")
            try:
                await revoke_mandate(other, first)
                revoked.append(True)
            except psycopg.errors.LockNotAvailable:
                pass  # a fixed version may make revoke wait

    # sign() is a plain function called mid-replacement, so the revoke runs on its own thread and loop
    def revoke():
        thread = threading.Thread(target=asyncio.run, args=(revoke_elsewhere(),),
                                  kwargs={"loop_factory": asyncio.SelectorEventLoop})
        thread.start()
        thread.join()

    try:
        await make(conn, world, mandate_group_id=group, key=RevokesWhileSigning(world["key"], revoke))
    except ValueError:
        pass  # refusing the replacement is also correct

    active = (await (await conn.execute("SELECT count(*) FROM mandates WHERE status = 'ACTIVE'")).fetchone())["count"]
    assert not (revoked and active), "revoke reported success, yet a mandate is still ACTIVE"


async def test_md11_held_lock_does_not_stall_a_replacement(conn, connect, world):
    group = await column(conn, await make(conn, world), "mandate_group_id")
    await (await connect()).execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (str(group),))
    await conn.execute("SET statement_timeout = '2s'")  # stands in for "waits forever"

    await make(conn, world, mandate_group_id=group)


# --- keys ------------------------------------------------------------------

async def test_md12_replaced_key_cannot_sign_any_more(conn, world):
    stolen = world["key"]
    genuine_body = await column(conn, await make(conn, world), "body")
    new_key = Ed25519PrivateKey.generate()
    world["trusted"][str(world["user"])]["2"] = public_hex(new_key)  # the only way to rotate

    body = json.loads(genuine_body) | {"mandate_group_id": str(uuid.uuid4()), "total_cap_paise": 900_000_000}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    forged = (await (await conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, 1, %s, %s, %s, 1, %s) RETURNING id",
        (body["mandate_group_id"], world["agent"], text, stolen.sign(SIGNATURE_TAG + text.encode()), world["user"]),
    )).fetchone())["id"]

    await refused(conn, world, forged)


@pytest.mark.parametrize("content", ['{"u1": "abcd"}', '{"u1": {"1": 5}}'], ids=["text", "number"])
def test_md13_broken_key_file_gives_a_clean_error(tmp_path, content):
    path = tmp_path / "keys.json"
    path.write_text(content)

    with pytest.raises(ValueError):
        keyfile.load_trusted_keys(path)


def test_md14_one_key_cannot_belong_to_two_admins(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text("{}")
    keyfile.add_trusted_key(path, "u1", 1, b"a" * 32)

    with pytest.raises(ValueError):
        keyfile.add_trusted_key(path, "u2", 1, b"a" * 32)


def test_md15_two_key_additions_at_once_keep_both(tmp_path, monkeypatch):
    path = tmp_path / "keys.json"
    path.write_text("{}")
    real_load = keyfile.load_trusted_keys

    def load_then_let_someone_else_write(p):
        keys = real_load(p)
        monkeypatch.setattr(keyfile, "load_trusted_keys", real_load)
        keyfile.add_trusted_key(p, "u2", 1, b"b" * 32)
        return keys

    monkeypatch.setattr(keyfile, "load_trusted_keys", load_then_let_someone_else_write)
    keyfile.add_trusted_key(path, "u1", 1, b"a" * 32)

    assert set(real_load(path)) == {"u1", "u2"}


# --- terms and configuration -----------------------------------------------

@pytest.mark.parametrize("change", [
    {"total_cap_paise": 10**30},
    {"expires_at": "9999-01-01T00:00:00+00:00"},
], ids=["cap", "expiry"])
def test_md16_absurd_terms_are_refused(world, change):
    with pytest.raises(ValueError):
        validate_terms(world["terms"] | change)


@pytest.mark.parametrize("kind", ["unknown", "not_approved"])
async def test_md17_only_approved_vendors_can_be_signed(conn, world, kind):
    vendor = str(uuid.uuid4()) if kind == "unknown" else await add_vendor(conn, world["user"], "NEW")

    with pytest.raises(ValueError):
        await make(conn, world, terms=world["terms"] | {"allowed_vendor_ids": [vendor]})


async def test_md18_missing_environment_setting_is_refused(conn, world, monkeypatch):
    monkeypatch.delenv("LEASH_ENV", raising=False)

    with pytest.raises((ValueError, KeyError, RuntimeError)):
        await make(conn, world)


# --- authority and records --------------------------------------------------

async def test_md19_revoke_needs_an_admin_signature(conn, world):
    mandate_id = await make(conn, world)

    with pytest.raises((TypeError, ValueError, PermissionError)):
        await revoke_mandate(conn, mandate_id)  # no admin, no key


async def test_md20_create_and_revoke_are_in_the_audit_log(conn, world):
    await revoke_mandate(conn, await make(conn, world))

    assert await tree_size(conn) == 2


async def test_md21_verify_works_with_the_apps_connection_setting(conn, connect, world):
    mandate_id = await make(conn, world)
    app_conn = await connect()
    app_conn.row_factory = dict_row  # what leash/db.py sets

    await verify_mandate(app_conn, mandate_id, world["trusted"])


# --- controls: these should pass --------------------------------------------

async def test_holds_one_admins_key_cannot_sign_as_another(conn, world):
    other_key = Ed25519PrivateKey.generate()
    other = await add_admin(conn, "ravi")
    world["trusted"][str(other)] = {"1": public_hex(other_key)}

    with pytest.raises(ValueError):
        await make(conn, world, key=other_key)


async def test_holds_mandate_cannot_be_moved_to_another_agent(conn, world):
    mandate_id = await make(conn, world)
    thief = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('thief', 'PAYER', '\\x02') RETURNING id"
    )).fetchone())["id"]
    await triggers_off(conn)
    await conn.execute("UPDATE mandates SET agent_id = %s WHERE id = %s", (thief, mandate_id))

    await refused(conn, world, mandate_id)
