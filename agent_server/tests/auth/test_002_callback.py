# Request 4: the browser comes back from Leash. It swaps the code for a JWT and gets a cookie.
import asyncio
import json
import time
from base64 import urlsafe_b64decode
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from app.auth import leash_client, router, tokens
from app.auth.signing import signing_text


# Presses Login and returns (the P9 cookie value, the state Leash would send back)
def press_login(client):
    reply = client.post("/login/start")
    state = parse_qs(urlsplit(reply.json()["authorize_url"]).query)["state"][0]
    return reply.cookies["P9"], state


def come_back(client, cookie, state, code="T123"):
    client.cookies.clear()
    headers = {"Cookie": f"P9={cookie}"} if cookie else {}
    return client.get("/callback", params={"code": code, "state": state}, headers=headers, follow_redirects=False)


def test_the_text_is_the_same_as_leashs():
    text = signing_text("POST", "/token", b'{"code": "T123"}', 1798700000, "nonce-1")

    assert text == "POST\n/token\n\nagent-app\ntest\n1\n1798700000\nnonce-1\n\nlNY2Evhl_Vk-O_gqbUQfsad0O3EmosSxpFiTytRuJAE\n\n"


# A stand-in for Leash's key pair, and for the call to Leash.
@pytest.fixture
def leash(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    public_hex = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    (tmp_path / "leash_keys.json").write_text(json.dumps({"leash": {"1": public_hex}}))
    monkeypatch.setattr(tokens, "LEASH_KEYS", tmp_path / "leash_keys.json")

    def answer(signing_key=key, **changes):
        now = int(time.time())
        claims = {"iss": "http://leash.test", "aud": "agent-app", "sub": "u1", "sid": "s1", "cnf": {"jwk": {}},
                  "iat": now, "exp": now + 86400, "jti": "j1", **changes}
        token = jwt.encode(claims, signing_key, algorithm="EdDSA", headers={"kid": "1"})

        async def fake(code):
            return token

        monkeypatch.setattr(router, "request_token", fake)
        return token

    return answer


def test_a_good_return_sets_the_session_cookie(conn, client, leash):
    token = leash()
    cookie, state = press_login(client)

    reply = come_back(client, cookie, state)

    assert reply.status_code == 303 and reply.headers["location"] == "/"
    set_cookies = reply.headers.get_list("set-cookie")
    [session] = [c for c in set_cookies if c.startswith("session=")]
    assert session.startswith(f"session={token};")
    for flag in ("httponly", "secure", "samesite=lax", "path=/", "max-age=86400"):
        assert flag in session.lower()
    assert any(c.startswith('P9=""') for c in set_cookies)  # P9 is cleared
    assert conn.execute("SELECT count(*) AS n FROM pre_logins").fetchone()["n"] == 0


@pytest.mark.parametrize("bad", [
    {"signing_key": Ed25519PrivateKey.generate()},  # not signed by Leash
    {"aud": "another-app"},
    {"iss": "http://evil.example"},
    {"exp": 1},
])
def test_a_bad_token_gives_no_cookie(client, leash, bad):
    leash(**bad)
    cookie, state = press_login(client)

    reply = come_back(client, cookie, state)

    assert reply.status_code == 400 and "set-cookie" not in reply.headers


def test_the_request_to_leash_is_signed(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    (tmp_path / "app.key").write_text(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex())
    monkeypatch.setattr(leash_client, "PRIVATE_KEY", tmp_path / "app.key")
    sent = []

    def receive(request):
        sent.append(request)
        return httpx.Response(200, json={"token": "jwt"})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: real_client(transport=httpx.MockTransport(receive)))

    assert asyncio.run(leash_client.request_token("T123")) == "jwt"

    [request] = sent
    headers = request.headers
    text = signing_text("POST", "/token", request.content, headers["x-timestamp"], headers["x-nonce"])
    signature = urlsafe_b64decode(headers["x-signature"] + "==")
    key.public_key().verify(signature, text.encode())  # raises if it does not match


def test_the_wrong_state_is_refused(client):
    cookie, _ = press_login(client)

    assert come_back(client, cookie, "someone-elses-state").status_code == 400


@pytest.mark.parametrize("cookie", [None, "not-an-id", str(uuid4())])
def test_a_browser_that_did_not_press_login_is_refused(client, cookie):
    _, state = press_login(client)

    assert come_back(client, cookie, state).status_code == 400


def test_an_old_login_is_refused(conn, client):
    cookie, state = press_login(client)
    conn.execute("RESET ROLE")  # agent_app may not update this table
    conn.execute("UPDATE pre_logins SET expires_at = now() - interval '1 second'")

    assert come_back(client, cookie, state).status_code == 400
