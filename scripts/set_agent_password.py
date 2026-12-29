# Gives the agent_app database login a password and writes it into agent_server/.env.
#   python scripts/set_agent_password.py          random password
#   python scripts/set_agent_password.py --ask    type your own (hidden)
# Uses the owner login from leash/.env. The password is never printed.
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
ENV = ROOT / "agent_server" / ".env"


def main():
    password = getpass.getpass("new password: ") if "--ask" in sys.argv else secrets.token_hex(24)
    if not re.fullmatch(r"[A-Za-z0-9]{8,}", password):
        sys.exit("use at least 8 letters and digits only, so it fits in a connection URL")

    owner = dotenv_values(ROOT / "leash" / ".env")["LEASH_DATABASE_URL"]
    with psycopg.connect(owner, autocommit=True, connect_timeout=5) as conn:
        conn.execute(sql.SQL("ALTER ROLE agent_app LOGIN PASSWORD {}").format(sql.Literal(password)))

    where = conninfo_to_dict(owner)
    url = (f"postgresql://agent_app:{password}@{where.get('host', '127.0.0.1')}"
           f":{where.get('port', 5432)}/{where['dbname']}")

    text = (ENV if ENV.exists() else ENV.with_name(".env.example")).read_text(encoding="utf-8")
    ENV.write_text(re.sub(r"(?m)^AGENT_DATABASE_URL=.*$", f"AGENT_DATABASE_URL={url}", text), encoding="utf-8")

    with psycopg.connect(url, connect_timeout=5) as conn:  # prove the new login works
        conn.execute("SELECT 1 FROM agent.pre_logins LIMIT 1")
    print(f"password set; agent_app can log in to '{where['dbname']}'; wrote {ENV}")


if __name__ == "__main__":
    main()
