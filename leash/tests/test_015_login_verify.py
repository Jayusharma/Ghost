# POST /authorize/verify: the passkey signs the challenge, Leash checks it and makes a ticket.
import json
import re
from hashlib import sha256
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from test_013_register_verify import PRESENT, Device, body, client, new_invite  # noqa: F401 (client is a fixture)

RETURN_URL = "http://localhost:3000/callback"
KEY = json.dumps({"kty": "EC", "crv": "P-256", "x": "a" * 43, "y": "b" * 43})


# A registered person at the login page: (device, login id, challenge)
async def at_login_page(conn, client):
    await conn.execute(
        "INSERT INTO apps (app_id, return_url, key_version) VALUES ('agent-app', %s, 1)", (RETURN_URL,)
    )
    token, challenge = await new_invite(client)
    device = Device()
    await client.post("/register/verify", json=body(token, challenge, device))

    page = (await client.get("/authorize", params={
        "app_id": "agent-app", "return_url": RETURN_URL, "state": "s485", "session_public_key": KEY,
    })).text
    login_id = re.search(r'data-login-id="([^"]*)"', page).group(1)
    options = json.loads(unescape(re.search(r'data-options="([^"]*)"', page).group(1)))
    return device, login_id, options["challenge"]


# What login.js posts, taken from the device's reply
async def send(client, login_id, signed):
    return await client.post("/authorize/verify", json={
        "pending_login_id": login_id,
        "credential_id": signed["id"],
        "signature": signed["response"]["signature"],
        "authenticator_data": signed["response"]["authenticatorData"],
        "client_data": signed["response"]["clientDataJSON"],
    })


async def all_rows(conn, table):
    cursor = await conn.execute(f"SELECT * FROM {table}")
    return await cursor.fetchall()


async def events(conn):
    return [row["event"] for row in await all_rows(conn, "auth_events")]


async def test_a_good_signature_gives_a_code_and_the_state(conn, client):
    device, login_id, challenge = await at_login_page(conn, client)

    reply = await send(client, login_id, device.sign(challenge))

    assert reply.status_code == 200
    url = urlsplit(reply.json()["redirect_to"])
    query = parse_qs(url.query)
    assert f"{url.scheme}://{url.netloc}{url.path}" == RETURN_URL
    assert query["state"] == ["s485"]
    [ticket] = await all_rows(conn, "tickets")
    assert ticket["code_hash"] == sha256(query["code"][0].encode()).digest()  # the code itself is not stored
    [pending] = await all_rows(conn, "pending_logins")
    assert pending["user_id"] == ticket["user_id"] and pending["challenge_used_at"] is not None
    assert await events(conn) == ["LOGIN_OK"]


def wrong_origin(device, challenge):
    return device.sign(challenge, origin="http://evil.example")


def another_key(device, challenge):
    other = Device()
    other.id = device.id
    return other.sign(challenge)


def unknown_passkey(device, challenge):
    return Device().sign(challenge)


def not_verified(device, challenge):
    return device.sign(challenge, flags=PRESENT)


def garbage(device, challenge):
    return {"id": "a", "response": {"signature": "a", "authenticatorData": "a", "clientDataJSON": "a"}}


async def refused(conn, reply, event="LOGIN_FAILED"):
    assert reply.status_code == 400 and reply.json() == {"detail": "login could not be verified"}
    assert await all_rows(conn, "tickets") == []
    assert await events(conn) == [event]


@pytest.mark.parametrize("attack", [wrong_origin, another_key, unknown_passkey, not_verified, garbage])
async def test_a_bad_reply_is_refused(conn, client, attack):
    device, login_id, challenge = await at_login_page(conn, client)

    await refused(conn, await send(client, login_id, attack(device, challenge)))


async def test_a_passkey_row_edited_in_the_database_is_refused(conn, client):
    device, login_id, challenge = await at_login_page(conn, client)
    await conn.execute("UPDATE passkeys SET version = 2")

    await refused(conn, await send(client, login_id, device.sign(challenge)), "STAMP_FAILED")


async def test_a_disabled_user_is_refused(conn, client):
    device, login_id, challenge = await at_login_page(conn, client)
    await conn.execute("UPDATE users SET status = 'DISABLED' WHERE role = 'MANAGER'")

    await refused(conn, await send(client, login_id, device.sign(challenge)))


async def test_an_expired_login_is_refused(conn, client):
    device, login_id, challenge = await at_login_page(conn, client)
    await conn.execute("UPDATE pending_logins SET expires_at = now() - interval '1 second'")

    await refused(conn, await send(client, login_id, device.sign(challenge)))


async def test_a_login_page_gets_only_one_try(conn, client):
    device, login_id, challenge = await at_login_page(conn, client)
    await send(client, login_id, another_key(device, challenge))

    reply = await send(client, login_id, device.sign(challenge))

    assert reply.status_code == 400
    assert await all_rows(conn, "tickets") == []
