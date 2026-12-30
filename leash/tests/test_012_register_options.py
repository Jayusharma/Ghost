# Registration, request 2: the invite token buys the passkey options.
from base64 import urlsafe_b64decode

import pytest
from httpx import ASGITransport, AsyncClient

from app.auth.register.service import create_invite
from app.main import app
from db import get_conn


def decode(text):
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


@pytest.fixture
async def client(conn):
    await conn.execute("INSERT INTO users (name, username, role, status) VALUES ('Jayu', 'jayu', 'ADMIN', 'ACTIVE')")
    app.dependency_overrides = {get_conn: lambda: conn}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides = {}


@pytest.fixture
async def token(conn, client):
    value, _ = await create_invite(conn, "priya@example.com", "MANAGER", "jayu")
    return value


async def invite(conn):
    return await (await conn.execute("SELECT * FROM invites")).fetchone()


async def test_a_good_token_gets_the_options(conn, client, token):
    reply = await client.post("/register/options", json={"token": token})

    assert reply.status_code == 200
    body = reply.json()
    assert body["rp"]["id"] == "localhost"
    assert body["user"]["name"] == "priya@example.com"
    assert body["authenticatorSelection"]["userVerification"] == "required"
    assert body["authenticatorSelection"]["residentKey"] == "required"  # login has no username field
    row = await invite(conn)
    assert decode(body["challenge"]) == bytes(row["challenge"])
    assert decode(body["user"]["id"]) == row["new_user_id"].bytes
    assert row["used_at"] is None  # used only when the passkey is saved


async def test_each_try_gets_a_new_challenge(client, token):
    first = await client.post("/register/options", json={"token": token})
    second = await client.post("/register/options", json={"token": token})

    assert first.json()["challenge"] != second.json()["challenge"]


@pytest.mark.parametrize("damage", [
    "UPDATE invites SET expires_at = now() - interval '1 second'",
    "UPDATE invites SET used_at = now()",
    "UPDATE invites SET token_hash = sha256('another token')",
])
async def test_a_bad_invite_is_refused(conn, client, token, damage):
    await conn.execute(damage)

    reply = await client.post("/register/options", json={"token": token})

    assert reply.status_code == 400
    assert reply.json() == {"detail": "this invite cannot be used"}
