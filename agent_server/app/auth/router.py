# HTTP only: what comes in and what goes back. The logic is in service.py.
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response
from fastapi.responses import RedirectResponse

from app.auth.service import PRE_LOGIN_SECONDS, check_callback, forget_login, start_login
from app.auth.leash_client import request_token
from app.auth.tokens import verify_token
from app.auth.schemas import CallbackQuery, LoginStartReply
from db import get_conn

router = APIRouter(prefix="/login")
callback_router = APIRouter()  # /callback has no /login in front

COOKIE_NAME = "P9"
SESSION_COOKIE = "session"  # holds the JWT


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


# Request 4: Leash sent the browser back with a code.
@callback_router.get("/callback")
async def callback(
    query: Annotated[CallbackQuery, Query()],
    pre_login_id: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
    conn=Depends(get_conn),
):
    try:
        # 1. is this the browser that pressed Login?
        await check_callback(conn, pre_login_id, query.state)
        # 2. swap the code for a JWT (request 5, server to server)
        token = await request_token(query.code)
        # 3. trust it only after checking it
        claims = verify_token(token)
    except LookupError as error:
        raise HTTPException(400, str(error))

    # 4. done: forget the pre-login, give the browser the session cookie, go home
    await forget_login(conn, pre_login_id)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=claims["exp"] - claims["iat"],  # ends when the token ends
        path="/",
        httponly=True,   # page scripts cannot read it
        secure=True,
        samesite="lax",
    )
    response.delete_cookie(COOKIE_NAME, path="/callback")
    return response
