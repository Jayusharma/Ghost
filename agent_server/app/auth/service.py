# Login logic. No HTTP here: a database connection goes in, plain values come out.
import hmac
import secrets
from urllib.parse import urlencode
from uuid import UUID, uuid4
    
from app import config

PRE_LOGIN_SECONDS = 600  # the same 10 minutes as the column default in 001_auth.sql


# Starts a login: remember this browser, and say where to send it.
# Returns (pre_login_id, authorize_url). The id goes in the cookie, never in the URL.
async def start_login(conn):
    pre_login_id = str(uuid4())
    state = secrets.token_urlsafe(32)  # 32 random bytes, as auth.md asks

    await conn.execute(
        "INSERT INTO pre_logins (id, state) VALUES (%s, %s)",
        (pre_login_id, state),
    )

    query = urlencode({"app_id": config.APP_ID, "return_url": config.RETURN_URL, "state": state})
    return pre_login_id, f"{config.LEASH_URL}/authorize?{query}"


# Request 4: is this the same browser that pressed Login? Raises LookupError if not.
async def check_callback(conn, pre_login_id, state):
    # 1. the P9 cookie must be there and look like an id
    try:
        UUID(pre_login_id)
    except (TypeError, ValueError):
        raise LookupError("login could not be completed")

    # 2. find the row saved at Login
    cursor = await conn.execute(
        "SELECT state FROM pre_logins WHERE id = %s AND expires_at > now()",
        (pre_login_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise LookupError("login could not be completed")

    # 3. the state in the URL must be the one we saved
    if not hmac.compare_digest(row["state"].encode(), state.encode()):
        raise LookupError("login could not be completed")


# The login is done: the saved row is not needed again.
async def forget_login(conn, pre_login_id):
    await conn.execute("DELETE FROM pre_logins WHERE id = %s", (pre_login_id,))
