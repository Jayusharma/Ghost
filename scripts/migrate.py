import hashlib
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent

# project -> (migrations folder, vault file that holds the owner login, its variable, schema)
PROJECTS = {
    "bank":  ("bank",         "bank.env",  "BANK_DATABASE_URL",  "public"),
    "leash": ("leash",        "leash.env", "LEASH_DATABASE_URL", "public"),
    "agent": ("agent_server", "leash.env", "LEASH_DATABASE_URL", "agent"),  # same database, own schema
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in PROJECTS:
        sys.exit(f"usage: migrate.py {{{'|'.join(PROJECTS)}}}")

    folder, env_file, var, schema = PROJECTS[sys.argv[1]]
    migrations = ROOT / folder / "migrations"
    url = dotenv_values(ROOT / "vault" / env_file)[var]

    with psycopg.connect(url, autocommit=True) as conn:
        print(f"target database: {conn.info.dbname}, schema: {schema}")
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")  # schema comes from PROJECTS, never from input
        conn.execute(f"SET search_path TO {schema}")  # so each project keeps its own schema_migrations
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