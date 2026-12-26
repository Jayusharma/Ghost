"""Breaker tests share the throwaway test database. Only ever wipes a database ending in _test."""
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parents[2]
LEASH = REPO / "leash"
sys.path[:0] = [str(LEASH), str(LEASH / "tests")]  # `app.*` and `helpers`

from db import CONNECTION_KWARGS

URL = dotenv_values(LEASH / ".env")["LEASH_TEST_DB"]
NAME = urlsplit(URL).path.lstrip("/")
assert urlsplit(URL).hostname in ("127.0.0.1", "localhost"), "breaker tests run on the local server only"
assert NAME.endswith("_test"), "refusing to wipe a non-test database"


@pytest.fixture
def connect():
    """Opens extra connections and closes them all afterwards."""
    opened = []

    def _connect():
        c = psycopg.connect(URL, **CONNECTION_KWARGS, connect_timeout=5)
        assert c.info.dbname == NAME
        opened.append(c)
        return c

    yield _connect
    for c in opened:
        c.close()


@pytest.fixture
def conn(connect):
    c = connect()
    c.execute("DROP SCHEMA public CASCADE")
    c.execute("CREATE SCHEMA public")
    for file in sorted((LEASH / "migrations").glob("*.sql")):
        c.execute(file.read_text(encoding="utf-8"))
    return c


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()
