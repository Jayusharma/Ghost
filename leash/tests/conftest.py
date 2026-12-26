import os 
from pathlib import Path 

import psycopg
import pytest
from dotenv import load_dotenv
from db import CONNECTION_KWARGS

ROOT = Path(__file__).parent.parent
load_dotenv(ROOT / ".env")

DB = os.environ["LEASH_TEST_DB"]
MIGRATIONS = ROOT / "migrations"

@pytest.fixture
def conn():
    assert DB.endswith("_test"), "refusing to wipe a non-test database"
    with psycopg.connect(DB, **CONNECTION_KWARGS, connect_timeout=5) as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        for file in sorted(MIGRATIONS.glob("*.sql")):
            c.execute(file.read_text())
        yield c