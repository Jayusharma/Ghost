# The agent app's database pool. It logs in as agent_app, which cannot see Leash's tables.
# Async: while a query waits on Postgres, the event loop serves other requests.
import os
from pathlib import Path

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

load_dotenv(Path(__file__).parent.parent / "vault" / "agent.env")  # secrets

# autocommit: each statement saves itself unless wrapped in conn.transaction().
# search_path: "pre_logins" means agent.pre_logins.
CONNECTION_KWARGS = {"autocommit": True, "row_factory": dict_row, "options": "-c search_path=agent"}

# open=False: it is opened in main.py, once the event loop is running.
pool = AsyncConnectionPool(os.environ["AGENT_DATABASE_URL"], min_size=1, max_size=5, open=False, kwargs=CONNECTION_KWARGS)


# One connection for the length of a request, returned to the pool afterwards.
async def get_conn():
    async with pool.connection() as conn:
        yield conn
