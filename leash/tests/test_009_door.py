# The request over HTTP. Built so far: step 1, who is calling.
import pytest
from httpx import ASGITransport, AsyncClient

from app.agents.service import create_agent
from app.main import app
from db import get_conn


@pytest.fixture
async def client(conn):
    app.dependency_overrides = {get_conn: lambda: conn}  # use the test database, not the real pool
    # calls the app on this test's own event loop, which the connection belongs to
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides = {}


async def send(client, authorization=None):
    return await client.post("/v1/payments", headers={"Authorization": authorization} if authorization else {})


@pytest.mark.parametrize("authorization", [None, "Bearer made-up", "Basic abc", "Bearer "])
async def test_no_known_token_is_401(client, authorization):
    reply = await send(client, authorization)

    assert reply.status_code == 401
    assert reply.headers["WWW-Authenticate"] == "Bearer"


async def test_no_route_can_be_reached_without_a_token(client):
    routes = [(method, path) for path, methods in app.openapi()["paths"].items() for method in methods]

    # open on purpose: admins cannot log in yet, and a new person has nothing to log in with
    routes = [r for r in routes if r not in {("post", "/invites"), ("post", "/register/options"), ("post", "/register/verify"), ("post", "/authorize/verify"), ("post", "/token")}]
    assert routes  # an empty list would make this test pass for nothing
    for method, path in routes:
        assert (await client.request(method, path)).status_code == 401, f"{method} {path} is open"


@pytest.mark.parametrize("role", ["READER", "PLANNER"])
async def test_an_agent_that_is_not_a_payer_is_403(conn, client, role):
    _, token = await create_agent(conn, "reader", role)

    assert (await send(client, f"Bearer {token}")).status_code == 403


async def test_a_disabled_payer_is_403(conn, client):
    agent_id, token = await create_agent(conn, "payer", "PAYER")
    await conn.execute("UPDATE agents SET active = false WHERE id = %s", (agent_id,))

    assert (await send(client, f"Bearer {token}")).status_code == 403


async def test_an_active_payer_gets_past_the_door(conn, client):
    _, token = await create_agent(conn, "payer", "PAYER")

    assert (await send(client, f"Bearer {token}")).status_code == 501  # nothing further is built
