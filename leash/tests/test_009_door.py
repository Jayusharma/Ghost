# The whole request over HTTP: shape (422), token (401), agent (403), then the gate's answer (200).
import uuid

import pytest
from fastapi.testclient import TestClient

from app.gate.router import get_conn, get_trusted_keys
from app.main import app
from helpers import make_gate_world


@pytest.fixture
def world(conn):
    return make_gate_world(conn)


@pytest.fixture
def client(conn, world):
    app.dependency_overrides = {get_conn: lambda: conn, get_trusted_keys: lambda: world["trusted"]}
    yield TestClient(app)
    app.dependency_overrides = {}


def body(world, **changes):
    return {"mandate_group_id": str(world["group"]), "vendor_id": str(world["vendor"]),
            "invoice_number": "INV-42", "amount_paise": 600_000} | changes


def send(client, payload, token):
    return client.post("/v1/payments", json=payload, headers={"Authorization": f"Bearer {token}"} if token else {})


@pytest.mark.parametrize("change", [
    {"amount_paise": "600000"},
    {"amount_paise": 600000.0},
    {"amount_paise": True},
    {"amount_paise": -5},
    {"amount_paise": 10**30},
    {"vendor_id": "acme"},
    {"invoice_number": "   "},
    {"invoice_number": "INV\x0042"},
    {"agent_id": str(uuid.uuid4())},  # the caller must not say who they are
])
def test_a_bad_body_is_refused(client, world, change):
    assert send(client, body(world, **change), world["token"]).status_code == 422


@pytest.mark.parametrize("token", [None, "made-up"])
def test_no_known_token_is_401(client, world, token):
    reply = send(client, body(world), token)

    assert reply.status_code == 401
    assert reply.headers["WWW-Authenticate"] == "Bearer"


def test_a_stranger_learns_nothing_about_the_body(client, world):
    assert send(client, {"junk": 1}, "made-up").status_code == 401


def test_a_disabled_agent_is_403(conn, client, world):
    conn.execute("UPDATE agents SET active = false WHERE id = %s", (world["agent"]["id"],))

    reply = send(client, body(world), world["token"])

    assert reply.status_code == 403
    assert reply.json() == {"status": "refused", "reason_code": "agent_not_allowed", "payment_id": None}


@pytest.mark.parametrize("amount, status, reason", [
    (600_000, "allowed", "ok"),
    (900_000, "needs_approval", "needs_approval"),
    (1_100_000, "refused", "over_payment_limit"),
])
def test_the_three_answers(client, world, amount, status, reason):
    reply = send(client, body(world, amount_paise=amount), world["token"])

    assert reply.status_code == 200
    assert (reply.json()["status"], reply.json()["reason_code"]) == (status, reason)
    assert set(reply.json()) == {"status", "reason_code", "payment_id"}
    assert (reply.json()["payment_id"] is not None) == (status == "allowed")
