import os 

from pathlib import Path
from dotenv import load_dotenv
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

load_dotenv(Path(__file__).parent.parent / "vault" / "bank.env")  # secrets

pool = ConnectionPool(os.environ["BANK_DATABASE_URL"], min_size = 1, max_size = 5,  open = False , kwargs={"row_factory": dict_row})