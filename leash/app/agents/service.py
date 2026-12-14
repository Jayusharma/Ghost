import hashlib 
import secrets


def create_agent(conn , name , role ):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).digest()
    agent_id = conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES (%s, %s, %s) RETURNING id",
        (name, role, token_hash),
    ).fetchone()[0]
    return agent_id, token
