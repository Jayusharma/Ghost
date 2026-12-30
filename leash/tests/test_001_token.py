# Step 2: whose token is this?
from app.agents.service import authenticate_agent, create_agent


async def test_right_token_finds_the_agent(conn):
    agent_id, token = await create_agent(conn, "payer", "PAYER")

    agent = await authenticate_agent(conn, token)

    assert agent == {"id": agent_id, "role": "PAYER", "active": True}


async def test_made_up_token_finds_nobody(conn):
    await create_agent(conn, "payer", "PAYER")

    assert await authenticate_agent(conn, "made-up-token") is None


async def test_disabled_agent_is_still_identified(conn):
    agent_id, token = await create_agent(conn, "payer", "PAYER")
    await conn.execute("UPDATE agents SET active = false WHERE id = %s", (agent_id,))

    agent = await authenticate_agent(conn, token)

    assert agent["id"] == agent_id
    assert agent["active"] is False


async def test_stored_hash_is_not_a_password(conn):
    agent_id, _ = await create_agent(conn, "payer", "PAYER")
    stored = (await (await conn.execute("SELECT token_hash FROM agents WHERE id = %s", (agent_id,))).fetchone())["token_hash"]

    assert await authenticate_agent(conn, bytes(stored).hex()) is None
