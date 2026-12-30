import os
from pathlib import Path

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

load_dotenv(Path(__file__).parent.parent / "vault" / "leash.env")  # secrets

# Every connection uses these: the services read rows by column name.
CONNECTION_KWARGS = {"autocommit": True, "row_factory": dict_row}  # a transaction exists only inside conn.transaction()

# open=False: it is opened in main.py, once the event loop is running.
pool = AsyncConnectionPool(
    os.environ["LEASH_DATABASE_URL"],
    min_size=1,
    max_size=5,
    open=False,
    kwargs=CONNECTION_KWARGS,
)


# One connection for the length of a request, returned to the pool afterwards.
async def get_conn():
    async with pool.connection() as conn:
        yield conn
