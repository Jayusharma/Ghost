# GET /authorize: the login page the agent app sends the browser to.
import json
import re
from html import unescape

import pytest
from httpx import ASGITransport, AsyncClient
from webauthn.helpers import base64url_to_bytes

from app.main import app
from db import get_conn

RETURN_URL = "http://localhost:3000/callback"
KEY = {"kty": "EC", "crv": "P-256", "x": "a" * 43, "y": "b" * 43}


@pytest.fixture
async def client(conn):
    await conn.execute(
        "INSERT INTO apps (app_id, return_url, key_version) VALUES ('agent-app', %s, 1)", (RETURN_URL,)
    )
    app.dependency_overrides = {get_conn: lambda: conn}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides = {}


def query(**changes):
    values = {"app_id": "agent-app", "return_url": RETURN_URL, "state": "s485",
              "session_public_key": json.dumps({**KEY, "ext": True, "key_ops": ["verify"]})}
    return {**values, **changes}


async def saved(conn):
    return await (await conn.execute("SELECT * FROM pending_logins")).fetchall()


async def test_shows_the_page_and_saves_the_login(conn, client):
    reply = await client.get("/authorize", params=query())

    assert reply.status_code == 200
    assert "script-src 'self'" in reply.headers["Content-Security-Policy"]
    [row] = await saved(conn)
    assert (row["app_id"], row["state"], row["return_url"]) == ("agent-app", "s485", RETURN_URL)
    assert row["session_public_key"] == KEY
    # the page holds the same id and challenge that were saved
    assert f'data-login-id="{row["id"]}"' in reply.text
    options = json.loads(unescape(re.search(r'data-options="([^"]*)"', reply.text).group(1)))
    assert base64url_to_bytes(options["challenge"]) == row["passkey_challenge"]
    assert options["userVerification"] == "required"


@pytest.mark.parametrize("changes", [
    {"app_id": "someone-else"},
    {"return_url": "http://evil.example/callback"},
    {"return_url": RETURN_URL + "/more"},  # a prefix is not a match
])
async def test_a_wrong_app_or_return_url_is_refused_without_a_redirect(conn, client, changes):
    reply = await client.get("/authorize", params=query(**changes))

    assert reply.status_code == 400
    assert "Location" not in reply.headers
    assert await saved(conn) == []


async def test_a_disabled_app_is_refused(conn, client):
    await conn.execute("UPDATE apps SET status = 'DISABLED'")

    assert (await client.get("/authorize", params=query())).status_code == 400


@pytest.mark.parametrize("key", ["not json", "{}", json.dumps({**KEY, "crv": "P-384"})])
async def test_a_bad_session_key_is_refused(conn, client, key):
    reply = await client.get("/authorize", params=query(session_public_key=key))

    assert reply.status_code == 422
    assert await saved(conn) == []
