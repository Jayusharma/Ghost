"""Plays an attacker who can write to the database. Uses leash_test only, wiped first.

Run from leash/:  ..\\.venv\\Scripts\\python.exe scripts\\demo_hack.py
"""
import asyncio
import json
import uuid

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from demo_mandate import check, demo_signer, fresh_test_db  # this also puts leash/ on the path

from app.mandates.service import SIGNATURE_TAG, create_mandate


# The attacker inserts their own "₹10,00,000" mandate, signed with their own key.
async def forge(conn, real_body, user_id, attacker):
    body = json.loads(real_body) | {
        "mandate_group_id": str(uuid.uuid4()),
        "created_by": str(user_id),
        "per_payment_limit_paise": 100_000_000,
        "total_cap_paise": 100_000_000,
    }
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return (await (await conn.execute(
        "INSERT INTO mandates (mandate_group_id, version, agent_id, body, signature, key_version, created_by) "
        "VALUES (%s, 1, %s, %s, %s, 1, %s) RETURNING id",
        (body["mandate_group_id"], body["agent_id"], text, attacker.sign(SIGNATURE_TAG + text.encode()), user_id),
    )).fetchone())["id"]


async def main():
    conn = await fresh_test_db()
    priya, priya_key, trusted, _ = await demo_signer(conn, "victim")
    agent = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES ('ap-bot', 'PAYER', '\\x01') RETURNING id"
    )).fetchone())["id"]
    genuine = await create_mandate(conn, agent, priya, priya_key, {
        "allowed_vendor_ids": [str(uuid.uuid4())],
        "per_payment_limit_paise": 1_000_000,
        "total_cap_paise": 2_500_000,
        "approval_above_paise": 800_000,
        "max_payments_per_day": 5,
        "not_before": "2026-01-01T00:00:00+00:00",
        "expires_at": "2027-01-01T00:00:00+00:00",
    }, trusted)
    real_body = (await (await conn.execute("SELECT body FROM mandates WHERE id = %s", (genuine,))).fetchone())["body"]

    print("\n1. Priya's genuine mandate (Rs 10,000 per payment)")
    await check(conn, "our check", genuine, trusted)

    attacker = Ed25519PrivateKey.generate()
    public = attacker.public_key().public_bytes_raw()

    print("\n2. Attacker writes a Rs 10,00,000 mandate in Priya's name, signed with THEIR key")
    forged = await forge(conn, real_body, priya, attacker)
    await check(conn, "our check (key from the trusted file)", forged, trusted)

    print("\n3. Attacker adds their OWN admin instead")
    mallory = (await (await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES ('Mallory', 'mallory', 'ADMIN', 'ACTIVE') RETURNING id"
    )).fetchone())["id"]
    forged = await forge(conn, real_body, mallory, attacker)
    await check(conn, "our check (key from the trusted file)", forged, trusted)

    print("\n4. Attacker breaks into the APP SERVER and edits the trusted keys")
    await check(conn, "our check", forged, trusted | {str(mallory): {"1": public.hex()}})
    print("    pinning cannot stop this; it needs server access, not just the database")
    await conn.close()


asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
