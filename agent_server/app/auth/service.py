# Login logic. No HTTP here: a database connection goes in, plain values come out.
import secrets
from urllib.parse import urlencode
from uuid import uuid4
    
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
