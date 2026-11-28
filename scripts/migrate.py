import hashlib
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()
MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def main():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename   TEXT PRIMARY KEY,
                checksum   TEXT NOT NULL,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        applied = dict(
            conn.execute("SELECT filename, checksum FROM schema_migrations").fetchall()
        )

        for path in sorted(MIGRATIONS.glob("*.sql")):
            sql = path.read_text(encoding="utf-8")
            digest = hashlib.sha256(sql.encode()).hexdigest()

            if path.name in applied:
                if applied[path.name] != digest:
                    sys.exit(f"STOP: {path.name} was edited after it ran. Add a new file.")
                continue

            with conn.transaction():
                conn.execute(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (filename, checksum) VALUES (%s, %s)",
                    (path.name, digest),
                )
            print(f"applied {path.name}")

        print("up to date")


if __name__ == "__main__":
    main()