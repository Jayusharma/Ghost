import asyncio
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

LEASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LEASH))

from app.mandates.keys import add_trusted_key, load_trusted_keys
from app.user.service import create_admin
from app.utils.crypto import load_private_key
from db import CONNECTION_KWARGS

TRUSTED_KEYS = LEASH.parent / "config" / "admin_keys.json"
VAULT = LEASH.parent / "vault"


# Creates an admin: user row, private key file, and public key in the trusted list.
async def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python scripts/create_admin.py <name> <username>")
    name, username = sys.argv[1], sys.argv[2]
    if not username.replace("-", "").replace("_", "").isalnum():
        sys.exit("STOP: the username names a file, so use letters, digits, - and _ only")
    key_file = VAULT / f"{username}.key"  # private keys go to the vault

    if key_file.exists():
        sys.exit(f"STOP: {key_file} already exists, refusing to overwrite")
    load_trusted_keys(TRUSTED_KEYS)  # fail before creating anything if the list is broken

    url = dotenv_values(LEASH.parent / "vault" / "leash.env")["LEASH_DATABASE_URL"]
    async with await psycopg.AsyncConnection.connect(url, **CONNECTION_KWARGS) as conn:
        async with conn.transaction():
            user_id, private_bytes = await create_admin(conn, name, username)
            with key_file.open("x") as f:
                f.write(private_bytes.hex())
            public_bytes = load_private_key(private_bytes).public_key().public_bytes_raw()
            add_trusted_key(TRUSTED_KEYS, user_id, 1, public_bytes)

    print(f"admin created: {user_id}")
    print(f"private key saved to {key_file} - this is the only copy, keep it safe")
    print(f"public key added to {TRUSTED_KEYS} - review and commit that change")


asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)  # psycopg needs this loop on Windows
