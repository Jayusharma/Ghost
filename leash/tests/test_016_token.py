# POST /token: the agent app swaps a code for a JWT.
import json
import time
from base64 import urlsafe_b64encode
from hashlib import sha256
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import ASGITransport, AsyncClient
from psycopg.types.json import Jsonb

from app.auth.token import service
from app.auth.token.signing import signing_text
from app.main import app
from app.utils.crypto import new_key_pair
from db import get_conn

SESSION_KEY = {"kty": "EC", "crv": "P-256", "x": "a" * 43, "y": "b" * 43}


def test_the_text_is_the_same_as_the_agent_servers():
    text = signing_text("POST", "/token", "agent-app", "test", "1", 1798700000, "nonce-1", b'{"code": "T123"}')

    assert text == "POST\n/token\n\nagent-app\ntest\n1\n1798700000\nnonce-1\n\nlNY2Evhl_Vk-O_gqbUQfsad0O3EmosSxpFiTytRuJAE\n\n"


# Test keys in a temporary folder, a user who has logged in, and an unused ticket for "T123".
@pytest.fixture
async def setup(conn, tmp_path, monkeypatch):
    app_private, app_public = new_key_pair()
    leash_private, leash_public = new_key_pair()
    (tmp_path / "app_keys.json").write_text(json.dumps({"agent-app": {"1": app_public.hex()}}))
    (tmp_path / "leash_jwt.key").write_text(leash_private.hex())
    monkeypatch.setattr(service, "APP_KEYS", tmp_path / "app_keys.json")
    monkeypatch.setattr(service, "JWT_KEY", tmp_path / "leash_jwt.key")

    await conn.execute("INSERT INTO apps (app_id, return_url, key_version) VALUES ('agent-app', 'x', 1)")
    cursor = await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES ('P', 'p', 'MANAGER', 'ACTIVE') RETURNING id"
    )
    user_id = (await cursor.fetchone())["id"]
    cursor = await conn.execute(
        "INSERT INTO pending_logins (app_id, state, session_public_key, return_url, passkey_challenge, user_id) "
        "VALUES ('agent-app', 's485', %s, 'x', 'c', %s) RETURNING id",
        (Jsonb(SESSION_KEY), user_id),
    )
    pending_id = (await cursor.fetchone())["id"]
    await conn.execute(
        "INSERT INTO tickets (code_hash, pending_login_id, user_id, app_id) VALUES (%s, %s, %s, 'agent-app')",
        (sha256(b"T123").digest(), pending_id, user_id),
    )

    app.dependency_overrides = {get_conn: lambda: conn}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield {
            "http": http,
            "key": Ed25519PrivateKey.from_private_bytes(app_private),
            "leash_public": Ed25519PrivateKey.from_private_bytes(leash_private).public_key(),
            "user_id": str(user_id),
        }
    app.dependency_overrides = {}


# What the agent server sends. Each argument lets one test break one thing.
async def send(setup, key=None, code="T123", sent_code=None, age=0, env="test", nonce=None, extra=None):
    body = json.dumps({"code": code}).encode()
    timestamp = str(int(time.time()) - age)
    nonce = nonce or str(uuid4())
    text = signing_text("POST", "/token", "agent-app", env, "1", timestamp, nonce, body)
    signature = (key or setup["key"]).sign(text.encode())
    headers = {
        "X-App-Id": "agent-app", "X-Key-Version": "1", "X-Env": env, "X-Timestamp": timestamp,
        "X-Nonce": nonce, "X-Signature": urlsafe_b64encode(signature).decode().rstrip("="), **(extra or {}),
    }
    if sent_code:  # changed after signing
        body = json.dumps({"code": sent_code}).encode()
    return await setup["http"].post("/token", content=body, headers=headers)


async def one(conn, sql):
    cursor = await conn.execute(sql)
    return await cursor.fetchone()


async def refused(conn, reply):
    assert reply.status_code == 400 and reply.json() == {"detail": "token request refused"}
    assert (await one(conn, "SELECT count(*) AS n FROM sessions"))["n"] == 0


async def test_a_good_request_opens_a_session_and_returns_a_jwt(conn, setup):
    reply = await send(setup)

    assert reply.status_code == 200
    token = reply.json()["token"]
    assert jwt.get_unverified_header(token)["kid"] == "1"
    claims = jwt.decode(token, setup["leash_public"], algorithms=["EdDSA"], audience="agent-app")
    session = await one(conn, "SELECT * FROM sessions")
    assert claims["sub"] == setup["user_id"] and claims["sid"] == str(session["sid"])
    assert claims["cnf"] == {"jwk": SESSION_KEY} and session["session_public_key"] == SESSION_KEY
    assert claims["exp"] - claims["iat"] == 24 * 3600


@pytest.mark.parametrize("broken", [
    {"key": Ed25519PrivateKey.generate()},       # not the app's key
    {"sent_code": "T999"},                       # body changed on the way
    {"age": 120},                                # old request
    {"env": "prod"},                             # other environment
    {"nonce": "short"},
    {"extra": {"Origin": "http://evil.example"}},  # a browser
])
async def test_a_bad_request_is_refused_and_keeps_the_ticket(conn, setup, broken):
    await refused(conn, await send(setup, **broken))

    assert (await one(conn, "SELECT used_at FROM tickets"))["used_at"] is None  # not signed properly


async def test_a_nonce_works_once(conn, setup):
    await send(setup, nonce="the-same-nonce-twice", code="T000")

    await refused(conn, await send(setup, nonce="the-same-nonce-twice"))


async def test_a_code_works_once(conn, setup):
    await send(setup)

    reply = await send(setup)

    assert reply.status_code == 400
    assert (await one(conn, "SELECT count(*) AS n FROM sessions"))["n"] == 1


@pytest.mark.parametrize("change", [
    "UPDATE tickets SET expires_at = now() - interval '1 second'",
    "UPDATE users SET status = 'DISABLED'",
    "INSERT INTO apps (app_id, return_url, key_version) VALUES ('other', 'x', 1); UPDATE tickets SET app_id = 'other'",
])
async def test_a_bad_ticket_is_refused_and_used_up(conn, setup, change):
    await conn.execute(change)

    await refused(conn, await send(setup))

    assert (await one(conn, "SELECT used_at FROM tickets"))["used_at"] is not None
