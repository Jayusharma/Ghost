# Registration, request 1: an admin creates an invite link.
from datetime import timedelta
from hashlib import sha256

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from db import get_conn

INVITE = {"email": "priya@example.com", "role": "MANAGER", "admin_username": "jayu"}


@pytest.fixture
async def client(conn):
    await conn.execute("INSERT INTO users (name, username, role, status) VALUES ('Jayu', 'jayu', 'ADMIN', 'ACTIVE')")
    app.dependency_overrides = {get_conn: lambda: conn}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides = {}


async def saved(conn):
    return await (await conn.execute("SELECT * FROM invites")).fetchall()


async def test_the_link_works_but_the_token_is_not_stored(conn, client):
    reply = await client.post("/invites", json=INVITE)

    assert reply.status_code == 201
    token = reply.json()["invite_link"].split("#token=")[1]
    [row] = await saved(conn)
    assert bytes(row["token_hash"]) == sha256(token.encode()).digest()
    assert token not in str(row)
    assert (row["email"], row["role"], row["used_at"]) == ("priya@example.com", "MANAGER", None)


async def test_the_invite_lasts_24_hours_by_the_database_clock(conn, client):
    await client.post("/invites", json=INVITE)

    [row] = await saved(conn)
    now = (await (await conn.execute("SELECT now() AS now")).fetchone())["now"]
    assert timedelta(hours=23, minutes=59) < row["expires_at"] - now <= timedelta(hours=24)


@pytest.mark.parametrize("change", [{"role": "OWNER"}, {"email": "not-an-email"}, {"status": "ACTIVE"}])
async def test_a_bad_request_is_refused(conn, client, change):
    reply = await client.post("/invites", json=INVITE | change)

    assert reply.status_code == 422
    assert await saved(conn) == []


@pytest.mark.parametrize("statement", [
    "UPDATE users SET status = 'DISABLED'",
    "UPDATE users SET role = 'MANAGER'",
    "UPDATE users SET username = 'someone-else'",
])
async def test_only_an_active_admin_can_invite(conn, client, statement):
    await conn.execute(statement)

    reply = await client.post("/invites", json=INVITE)

    assert reply.status_code == 403
    assert await saved(conn) == []
