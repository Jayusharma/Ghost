# The request over HTTP. Built so far: step 1, who is calling.
import pytest
from fastapi.testclient import TestClient

from app.agents.service import create_agent
from app.main import app
from db import get_conn


@pytest.fixture
def client(conn):
    app.dependency_overrides = {get_conn: lambda: conn}  # use the test database, not the real pool
    yield TestClient(app)
    app.dependency_overrides = {}


def send(client, authorization=None):
    return client.post("/v1/payments", headers={"Authorization": authorization} if authorization else {})


@pytest.mark.parametrize("authorization", [None, "Bearer made-up", "Basic abc", "Bearer "])
def test_no_known_token_is_401(client, authorization):
    reply = send(client, authorization)

    assert reply.status_code == 401
    assert reply.headers["WWW-Authenticate"] == "Bearer"


def test_no_route_can_be_reached_without_a_token(client):
    routes = [(method, path) for path, methods in app.openapi()["paths"].items() for method in methods]

    assert routes  # an empty list would make this test pass for nothing
    for method, path in routes:
        assert client.request(method, path).status_code == 401, f"{method} {path} is open"


@pytest.mark.parametrize("role", ["READER", "PLANNER"])
def test_an_agent_that_is_not_a_payer_is_403(conn, client, role):
    _, token = create_agent(conn, "reader", role)

    assert send(client, f"Bearer {token}").status_code == 403


def test_a_disabled_payer_is_403(conn, client):
    agent_id, token = create_agent(conn, "payer", "PAYER")
    conn.execute("UPDATE agents SET active = false WHERE id = %s", (agent_id,))

    assert send(client, f"Bearer {token}").status_code == 403


def test_an_active_payer_gets_past_the_door(conn, client):
    _, token = create_agent(conn, "payer", "PAYER")

    assert send(client, f"Bearer {token}").status_code == 501  # nothing further is built
