import os 

from dotenv import load_dotenv
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

load_dotenv()

pool = ConnectionPool(os.environ["LEASH_DATABASE_URL"], min_size = 1, max_size = 5,  open = False , kwargs={"row_factory": dict_row})