# Tests run on leash_test, logged in as agent_app, so a missing GRANT fails here and not in production.
import asyncio
import os
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values

ROOT = Path(__file__).parent.parent
OWNER_URL = dotenv_values(ROOT.parent / "vault" / "leash.env")["LEASH_TEST_DB"]  # only the owner can rebuild the schema

# fixed test settings, set before the app is imported
os.environ.update(AGENT_DATABASE_URL=OWNER_URL, APP_ID="agent-app",
                  LEASH_URL="http://leash.test", RETURN_URL="http://agent.test/callback")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from db import CONNECTION_KWARGS, get_conn  # noqa: E402


# A plain (sync) connection for the tests themselves: rebuild the schema, then look at rows.
@pytest.fixture
def conn():
    with psycopg.connect(OWNER_URL, **CONNECTION_KWARGS, connect_timeout=5) as c:
        assert c.info.dbname.endswith("_test"), "refusing to wipe a non-test database"
        c.execute("DROP SCHEMA IF EXISTS agent CASCADE")
        for file in sorted((ROOT / "migrations").glob("*.sql")):
            c.execute(file.read_text())
        c.execute("SET ROLE agent_app")
        yield c


# Takes the place of the pool: the app gets its own async connection, also as agent_app.
async def get_test_conn():
    async with await psycopg.AsyncConnection.connect(OWNER_URL, **CONNECTION_KWARGS, connect_timeout=5) as c:
        await c.execute("SET ROLE agent_app")
        yield c


@pytest.fixture
def client(conn):
    app.dependency_overrides = {get_conn: get_test_conn}
    # the same event loop type the server uses (see app/main.py)
    yield TestClient(app, backend_options={"loop_factory": asyncio.SelectorEventLoop})
    app.dependency_overrides = {}
