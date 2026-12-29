# HTTP only: what comes in and what goes back. The logic is in service.py.
from fastapi import APIRouter, Depends, Response

from app.auth.service import PRE_LOGIN_SECONDS, start_login
from app.auth.schemas import LoginStartReply
from db import get_conn

router = APIRouter(prefix="/login")

COOKIE_NAME = "P9"


# POST /login/start. No body: the browser's public key never passes through this server.
@router.post("/start", response_model=LoginStartReply)
async def login_start(response: Response, conn=Depends(get_conn)):
    pre_login_id, authorize_url = await start_login(conn)

    response.set_cookie(
        COOKIE_NAME,
        pre_login_id,
        max_age=PRE_LOGIN_SECONDS,
        path="/callback",  # sent back only on the way home from Leash
        httponly=True,     # page scripts cannot read it
        secure=True,       # HTTPS only (browsers also allow http://localhost)
        samesite="lax",    # still sent when Leash redirects the browser back
    )
    return LoginStartReply(authorize_url=authorize_url)
