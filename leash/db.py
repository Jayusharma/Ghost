import os

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()

# Every connection uses these: the services read rows by column name.
CONNECTION_KWARGS = {"autocommit": True, "row_factory": dict_row}  # a transaction exists only inside conn.transaction()

pool = ConnectionPool(
    os.environ["LEASH_DATABASE_URL"],
    min_size=1,
    max_size=5,
    open=False,
    kwargs=CONNECTION_KWARGS,
)


# One connection for the length of a request, returned to the pool afterwards.
def get_conn():
    with pool.connection() as conn:
        yield conn
