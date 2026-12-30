# Gives the agent_app database login a password and writes it into vault/agent.env.
#   python scripts/set_agent_password.py          random password
#   python scripts/set_agent_password.py --ask    type your own (hidden)
# Uses the owner login from vault/leash.env. The password is never printed.
import getpass
import re
import secrets
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / "vault" / "agent.env"


def main():
    password = getpass.getpass("new password: ") if "--ask" in sys.argv else secrets.token_hex(24)
    if not re.fullmatch(r"[A-Za-z0-9]{8,}", password):
        sys.exit("use at least 8 letters and digits only, so it fits in a connection URL")

    owner = dotenv_values(ROOT / "vault" / "leash.env")["LEASH_DATABASE_URL"]
    with psycopg.connect(owner, autocommit=True, connect_timeout=5) as conn:
        conn.execute(sql.SQL("ALTER ROLE agent_app LOGIN PASSWORD {}").format(sql.Literal(password)))

    where = conninfo_to_dict(owner)
    url = (f"postgresql://agent_app:{password}@{where.get('host', '127.0.0.1')}"
           f":{where.get('port', 5432)}/{where['dbname']}")

    # keep the other secrets in the file, replace only this line
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    lines = [line for line in text.splitlines() if not line.startswith("AGENT_DATABASE_URL=")]
    ENV.write_text("\n".join([f"AGENT_DATABASE_URL={url}", *lines]) + "\n", encoding="utf-8")

    with psycopg.connect(url, connect_timeout=5) as conn:  # prove the new login works
        conn.execute("SELECT 1 FROM agent.pre_logins LIMIT 1")
    print(f"password set; agent_app can log in to '{where['dbname']}'; wrote {ENV}")


if __name__ == "__main__":
    main()
