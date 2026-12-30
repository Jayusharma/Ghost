"""Creates one mandate in the throwaway `leash_test` database so you can inspect it.

Run from leash/:  ..\\.venv\\Scripts\\python.exe scripts\\demo_mandate.py          (leash_test, wiped first)
                  ..\\.venv\\Scripts\\python.exe scripts\\demo_mandate.py --main   (leash, config/admin_keys.json, rows are only added)
"""
import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path

import psycopg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dotenv import dotenv_values

LEASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LEASH))

from app.mandates.keys import add_trusted_key, load_trusted_keys
from app.mandates.service import create_mandate, verify_mandate
from app.user.service import create_admin
from app.utils.crypto import load_private_key, load_private_key_file
from db import CONNECTION_KWARGS

VAULT = LEASH.parent / "vault"
DEMO_KEYS = Path(tempfile.gettempdir()) / "leash_the demo key file"  # made-up keys for test runs
REAL_KEYS = LEASH.parent / "config" / "admin_config/admin_keys.json"  # your trusted admins, used by --main
MAIN_KEY_FILE = VAULT / "main_admin.key"  # private key for --main


# Wipes the test database and the demo key file together, then applies all migrations.
async def fresh_test_db():
    conn = await psycopg.AsyncConnection.connect(dotenv_values(VAULT / "leash.env")["LEASH_TEST_DB"], **CONNECTION_KWARGS)
    assert conn.info.dbname.endswith("_test"), "refusing to wipe a non-test database"
    await conn.execute("DROP SCHEMA public CASCADE")
    await conn.execute("CREATE SCHEMA public")
    for file in sorted((LEASH / "migrations").glob("*.sql")):
        await conn.execute(file.read_text())
    DEMO_KEYS.write_text("{}")  # old keys belong to rows that no longer exist
    return conn


# Connects to the real database; never wipes it.
async def main_db():
    return await psycopg.AsyncConnection.connect(dotenv_values(VAULT / "leash.env")["LEASH_DATABASE_URL"], **CONNECTION_KWARGS)


# Test run: a made-up admin, written to the demo key file.
async def demo_signer(conn, tag):
    private_key = Ed25519PrivateKey.generate()  # stays in memory, never saved
    public_bytes = private_key.public_key().public_bytes_raw()
    user_id = (await (await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES ('Priya (demo)', %s, 'ADMIN', 'ACTIVE') RETURNING id",
        (f"priya-demo-{tag}",),
    )).fetchone())["id"]
    add_trusted_key(DEMO_KEYS, user_id, 1, public_bytes)
    print(DEMO_KEYS.read_text())
    return user_id, private_key, load_trusted_keys(DEMO_KEYS), 1


# Real run: the admin behind main_admin.key, created on the first run.
async def main_signer(conn, tag):
    if not REAL_KEYS.exists():
        REAL_KEYS.write_text("{}")
    if not MAIN_KEY_FILE.exists():
        async with conn.transaction():
            user_id, private_bytes = await create_admin(conn, "Main admin", f"admin-{tag}")
            public_bytes = load_private_key(private_bytes).public_key().public_bytes_raw()
            with MAIN_KEY_FILE.open("x") as f:
                f.write(private_bytes.hex())
            add_trusted_key(REAL_KEYS, user_id, 1, public_bytes)
        print(f"  created your admin; private key saved in {MAIN_KEY_FILE.name}")

    private_key = load_private_key_file(MAIN_KEY_FILE)
    public_hex = private_key.public_key().public_bytes_raw().hex()
    trusted = load_trusted_keys(REAL_KEYS)
    for user_id, versions in trusted.items():
        for key_version, trusted_hex in versions.items():
            if trusted_hex == public_hex:
                return user_id, private_key, trusted, int(key_version)
    sys.exit(f"STOP: {MAIN_KEY_FILE.name} is not in {REAL_KEYS.name}")


# Runs verify and says what happened.
async def check(conn, label, mandate_id, trusted):
    try:
        await verify_mandate(conn, mandate_id, trusted)
        print(f"  {label}: ACCEPTED")
    except ValueError as error:
        print(f"  {label}: REJECTED - {error}")


# Tampers inside a transaction that is rolled back, so the saved data stays clean.
async def attack(conn, label, mandate_id, trusted, sql, params=()):
    async with conn.transaction():
        await conn.execute("ALTER TABLE mandates DISABLE TRIGGER mandates_frozen")
        await conn.execute(sql, params)
        await check(conn, label, mandate_id, trusted)
        raise psycopg.Rollback()


async def main():
    if sys.argv[1:] not in ([], ["--main"]):
        sys.exit("usage: python scripts/demo_mandate.py [--main]")
    use_main = sys.argv[1:] == ["--main"]
    conn = await main_db() if use_main else await fresh_test_db()
    tag = uuid.uuid4().hex[:6]  # keeps names unique when rows pile up
    print(f"database: {conn.info.dbname}")

    print(f"\n1. Signer: {'your admin in config/admin_keys.json' if use_main else 'a made-up admin in the demo key file'}")
    user_id, private_key, trusted, key_version = await (main_signer if use_main else demo_signer)(conn, tag)

    print("2. The admin signs a mandate for ap-bot")
    agent_id = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES (%s, 'PAYER', %s) RETURNING id",
        (f"ap-bot-{tag}", uuid.uuid4().bytes),
    )).fetchone())["id"]
    vendor_id = (await (await conn.execute(
        "INSERT INTO vendors (name, bank_account, bank_ifsc, created_by) "
        "VALUES (%s, '123456', 'TEST0001', %s) RETURNING id",
        (f"Acme-{tag}", user_id),
    )).fetchone())["id"]
    mandate_id = await create_mandate(conn, agent_id, user_id, private_key, {
        "allowed_vendor_ids": [str(vendor_id)],
        "per_payment_limit_paise": 1_000_000,
        "total_cap_paise": 2_500_000,
        "approval_above_paise": 800_000,
        "max_payments_per_day": 5,
        "not_before": "2026-01-01T00:00:00+00:00",
        "expires_at": "2027-01-01T00:00:00+00:00",
    }, trusted, key_version=key_version)

    row = await (await conn.execute("SELECT body, signature FROM mandates WHERE id = %s", (mandate_id,))).fetchone()
    body, signature = row["body"], row["signature"]
    print(f"  mandate id: {mandate_id}")
    print("  signed text:")
    print(json.dumps(json.loads(body), indent=4))
    print(f"  signature: {bytes(signature).hex()[:40]}... ({len(signature)} bytes)")

    print("\n3. Verify")
    await check(conn, "untouched mandate", mandate_id, trusted)

    if use_main:
        await conn.close()
        print("\nAttacks are skipped on the real database.")
        return

    print("\n4. Attacks (each one is undone afterwards)")
    await attack(conn, "limit raised in the database", mandate_id, trusted,
           "UPDATE mandates SET body = replace(body, '\"total_cap_paise\":2500000', '\"total_cap_paise\":99900000')")
    await attack(conn, "Priya made a manager", mandate_id, trusted, "UPDATE users SET role = 'MANAGER'")
    await attack(conn, "mandate revoked", mandate_id, trusted, "UPDATE mandates SET status = 'REVOKED'")
    await conn.close()


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
