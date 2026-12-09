import hashlib
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent

# project -> (its folder, its env variable)
PROJECTS = {
    "bank":  ("bank",  "DATABASE_URL"),
    "leash": ("leash", "LEASH_DATABASE_URL"),
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in PROJECTS:
        sys.exit(f"usage: migrate.py {{{'|'.join(PROJECTS)}}}")

    folder, var = PROJECTS[sys.argv[1]]
    migrations = ROOT / folder / "migrations"
    url = dotenv_values(ROOT / folder / ".env")[var]

    with psycopg.connect(url, autocommit=True) as conn:
        print(f"target database: {conn.info.dbname}")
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

        for path in sorted(migrations.glob("*.sql")):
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