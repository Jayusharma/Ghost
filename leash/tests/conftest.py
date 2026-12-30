import asyncio
import os 
from pathlib import Path 

import psycopg
import pytest
from dotenv import load_dotenv
from db import CONNECTION_KWARGS

ROOT = Path(__file__).parent.parent
load_dotenv(ROOT.parent / "vault" / "leash.env")

DB = os.environ["LEASH_TEST_DB"]
MIGRATIONS = ROOT / "migrations"

# Async tests run on the same event loop type as the server (see app/main.py).
@pytest.fixture
def anyio_backend():
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def conn(anyio_backend):
    assert DB.endswith("_test"), "refusing to wipe a non-test database"
    async with await psycopg.AsyncConnection.connect(DB, **CONNECTION_KWARGS, connect_timeout=5) as c:
        await c.execute("DROP SCHEMA public CASCADE")
        await c.execute("CREATE SCHEMA public")
        for file in sorted(MIGRATIONS.glob("*.sql")):
            await c.execute(file.read_text())
        yield c