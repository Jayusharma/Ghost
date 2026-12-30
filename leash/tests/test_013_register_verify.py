# The page sends the new passkey and a signature; Leash checks both and saves them.
import json
import os
from hashlib import sha256

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import ASGITransport, AsyncClient
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url as b64

from app.auth.stamp import passkey_stamp
from app.main import app
from db import get_conn

ORIGIN = "http://localhost:8000"
PRESENT, VERIFIED, HAS_KEY = 0x01, 0x04, 0x40  # flag bits a real device sets


# A passkey made in software, answering the way a browser and device would.
class Device:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(16)

    def client_data(self, kind, challenge, origin):
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin}).encode()

    def auth_data(self, flags):
        return sha256(b"localhost").digest() + bytes([flags]) + (0).to_bytes(4, "big")

    def reply(self, response):
        return {"id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "response": response}

    def register(self, challenge, origin=ORIGIN, flags=PRESENT | VERIFIED):
        point = self.key.public_key().public_numbers()
        public_key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32, "big"), -3: point.y.to_bytes(32, "big")})
        attested = bytes(16) + len(self.id).to_bytes(2, "big") + self.id + public_key
        attestation = {"fmt": "none", "attStmt": {}, "authData": self.auth_data(flags | HAS_KEY) + attested}
        return self.reply({
            "clientDataJSON": b64(self.client_data("webauthn.create", challenge, origin)),
            "attestationObject": b64(cbor2.dumps(attestation)),
        })

    def sign(self, challenge, origin=ORIGIN, flags=PRESENT | VERIFIED):
        client_data = self.client_data("webauthn.get", challenge, origin)
        auth_data = self.auth_data(flags)
        signature = self.key.sign(auth_data + sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        return self.reply({
            "clientDataJSON": b64(client_data),
            "authenticatorData": b64(auth_data),
            "signature": b64(signature),
        })


@pytest.fixture
async def client(conn, monkeypatch):
    monkeypatch.setenv("LEASH_STAMP_KEY", "11" * 32)  # a test key, never the real one
    app.dependency_overrides[get_conn] = lambda: conn
    await conn.execute(
        "INSERT INTO users (name, username, role, status) VALUES ('Jayu', 'jayu', 'ADMIN', 'ACTIVE')"
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides.clear()


# An invite that has already been through /register/options: (token, challenge)
async def new_invite(client, email="priya@example.com"):
    reply = await client.post("/invites", json={"email": email, "role": "MANAGER", "admin_username": "jayu"})
    token = reply.json()["invite_link"].split("#token=")[1]
    options = (await client.post("/register/options", json={"token": token})).json()
    return token, options["challenge"]


async def saved(conn):
    row = await (await conn.execute(
        "SELECT (SELECT count(*) FROM users WHERE role = 'MANAGER') AS users, "
        "(SELECT count(*) FROM passkeys) AS passkeys, "
        "(SELECT count(*) FROM invites WHERE used_at IS NOT NULL) AS used"
    )).fetchone()
    return row["users"], row["passkeys"], row["used"]


def body(token, challenge, device):
    return {"token": token, "registration": device.register(challenge), "proof": device.sign(challenge)}


async def test_a_good_registration_saves_an_active_user_and_a_stamped_passkey(conn, client):
    token, challenge = await new_invite(client)
    device = Device()

    reply = await client.post("/register/verify", json=body(token, challenge, device))

    assert reply.status_code == 201 and reply.json() == {"status": "registered"}
    assert await saved(conn) == (1, 1, 1)
    user = await (await conn.execute("SELECT * FROM users WHERE email = 'priya@example.com'")).fetchone()
    key = await (await conn.execute("SELECT * FROM passkeys")).fetchone()
    assert (user["status"], user["role"], user["username"]) == ("ACTIVE", "MANAGER", "priya@example.com")
    assert key["user_id"] == user["id"] and key["status"] == "ACTIVE"
    assert key["credential_id"] == device.id
    # the stamp can be worked out again from the row as read back, which is what login will do
    assert key["stamp"] == passkey_stamp(
        key["user_id"], key["credential_id"], key["public_key"], key["status"], key["created_at"], key["version"]
    )


def wrong_origin(device, challenge):
    return device.register(challenge, origin="http://evil.example"), device.sign(challenge)


def wrong_challenge(device, challenge):
    other = b64(base64url_to_bytes(challenge)[::-1])
    return device.register(other), device.sign(other)


def signed_by_another_key(device, challenge):
    return device.register(challenge), Device().sign(challenge)


def user_not_verified(device, challenge):
    return device.register(challenge, flags=PRESENT), device.sign(challenge, flags=PRESENT)


def empty_answers(device, challenge):
    return {}, {}


@pytest.mark.parametrize("attack", [wrong_origin, wrong_challenge, signed_by_another_key, user_not_verified, empty_answers])
async def test_a_failed_check_saves_nothing(conn, client, attack):
    token, challenge = await new_invite(client)
    registration, proof = attack(Device(), challenge)

    reply = await client.post("/register/verify", json={"token": token, "registration": registration, "proof": proof})

    assert reply.status_code == 400
    assert reply.json() == {"detail": "registration could not be verified"}
    assert await saved(conn) == (0, 0, 0)


async def test_the_link_works_only_once(conn, client):
    token, challenge = await new_invite(client)
    await client.post("/register/verify", json=body(token, challenge, Device()))

    again = await client.post("/register/verify", json=body(token, challenge, Device()))

    assert again.status_code == 400 and again.json() == {"detail": "this invite cannot be used"}
    assert await saved(conn) == (1, 1, 1)


async def test_an_email_cannot_register_twice(conn, client):
    token, challenge = await new_invite(client)
    await client.post("/register/verify", json=body(token, challenge, Device()))
    token, challenge = await new_invite(client, email="PRIYA@example.com")

    reply = await client.post("/register/verify", json=body(token, challenge, Device()))

    assert reply.status_code == 409
    assert await saved(conn) == (1, 1, 1)
