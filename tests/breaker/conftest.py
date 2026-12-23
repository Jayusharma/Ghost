"""Throwaway database for Breaker tests. Only ever wipes a database ending in _breaker_test."""
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parents[2]
LEASH = REPO / "leash"
sys.path[:0] = [str(LEASH), str(LEASH / "tests")]  # `app.*` and `helpers`

NAME = "leash_breaker_test"
_base = urlsplit(dotenv_values(LEASH / ".env")["LEASH_TEST_DB"])
assert _base.hostname in ("127.0.0.1", "localhost"), "breaker tests run on the local server only"
URL = urlunsplit(_base._replace(path="/" + NAME))


@pytest.fixture(scope="session")
def database():
    assert NAME.endswith("_breaker_test")
    with psycopg.connect(urlunsplit(_base), autocommit=True, connect_timeout=5) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (NAME,)).fetchone():
            c.execute(f"CREATE DATABASE {NAME}")


@pytest.fixture
def connect(database):
    """Opens extra connections and closes them all afterwards."""
    opened = []

    def _connect():
        c = psycopg.connect(URL, autocommit=True, connect_timeout=5)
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
