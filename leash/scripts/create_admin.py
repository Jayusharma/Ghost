import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

LEASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LEASH))

from app.user.service import create_admin


def main():
    if len(sys.argv) != 4:
        sys.exit("usage: python scripts/create_admin.py <name> <username> <private-key-file>")
    name, username, key_file = sys.argv[1], sys.argv[2], Path(sys.argv[3])

    if key_file.exists():
        sys.exit(f"STOP: {key_file} already exists, refusing to overwrite")

    url = dotenv_values(LEASH / ".env")["LEASH_DATABASE_URL"]
    with psycopg.connect(url, autocommit=True) as conn:
        with conn.transaction():
            user_id, private_bytes = create_admin(conn, name, username)
            key_file.write_text(private_bytes.hex())
            
    print(f"admin created: {user_id}")
    print(f"private key saved to {key_file} - this is the only copy, keep it safe")


main()