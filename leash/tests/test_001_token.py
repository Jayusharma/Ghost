# Step 2: whose token is this?
from app.agents.service import authenticate_agent, create_agent


def test_right_token_finds_the_agent(conn):
    agent_id, token = create_agent(conn, "payer", "PAYER")

    agent = authenticate_agent(conn, token)

    assert agent == {"id": agent_id, "role": "PAYER", "active": True}


def test_made_up_token_finds_nobody(conn):
    create_agent(conn, "payer", "PAYER")

    assert authenticate_agent(conn, "made-up-token") is None


def test_disabled_agent_is_still_identified(conn):
    agent_id, token = create_agent(conn, "payer", "PAYER")
    conn.execute("UPDATE agents SET active = false WHERE id = %s", (agent_id,))

    agent = authenticate_agent(conn, token)

    assert agent["id"] == agent_id
    assert agent["active"] is False


def test_stored_hash_is_not_a_password(conn):
    agent_id, _ = create_agent(conn, "payer", "PAYER")
    stored = conn.execute("SELECT token_hash FROM agents WHERE id = %s", (agent_id,)).fetchone()["token_hash"]

    assert authenticate_agent(conn, bytes(stored).hex()) is None
