import hashlib 
import secrets


# The one place a token is hashed, so creating and checking can't drift apart.
def _hash_token(token):
    return hashlib.sha256(token.encode()).digest()


async def create_agent(conn , name , role ):
    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)
    agent_id = (await (await conn.execute(
        "INSERT INTO agents (name, role, token_hash) VALUES (%s, %s, %s) RETURNING id",
        (name, role, token_hash),
    )).fetchone())["id"]
    return agent_id, token

# Says who holds this token, or None. Whether they may pay is the gate's decision.
async def authenticate_agent(conn , token):
    return await (await conn.execute(
        "SELECT id, role, active FROM agents WHERE token_hash = %s",
        (_hash_token(token),),
    )).fetchone()
