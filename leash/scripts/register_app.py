# Tells Leash which agent app it may send logins back to. Run once per app, by hand.
#   ..\.venv\Scripts\python.exe scripts\register_app.py agent-app http://localhost:3000/callback
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

LEASH = Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python scripts/register_app.py <app_id> <return_url>")
    app_id, return_url = sys.argv[1], sys.argv[2]

    # one row, once: an app that is already there is left as it is
    with psycopg.connect(dotenv_values(LEASH.parent / "vault" / "leash.env")["LEASH_DATABASE_URL"]) as conn:
        added = conn.execute(
            "INSERT INTO apps (app_id, return_url, key_version) VALUES (%s, %s, 1) ON CONFLICT (app_id) DO NOTHING",
            (app_id, return_url),
        ).rowcount
        status, saved_url = conn.execute(
            "SELECT status, return_url FROM apps WHERE app_id = %s", (app_id,)
        ).fetchone()

    print("added" if added else "already there, not changed", "|", app_id, "|", saved_url, "|", status)


main()
