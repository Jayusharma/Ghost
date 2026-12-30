# HTTP only: what comes in and what goes back. The logic is in service.py.
from html import escape
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from webauthn import options_to_json

from app.auth.login.schemas import AuthorizeQuery, LoginVerify, LoginVerifyReply
from app.auth.login.service import start_authorize, verify_login
from app.auth.page_headers import PAGE_HEADERS
from db import get_conn

router = APIRouter()
PAGES = Path(__file__).parent / "pages"
LOGIN_PAGE = (PAGES / "login.html").read_text(encoding="utf-8")
ERROR_PAGE = (PAGES / "error.html").read_text(encoding="utf-8")


# Login, request 2: the browser arrives here from the agent app and gets Leash's login page.
@router.get("/authorize", include_in_schema=False)
async def authorize(query: Annotated[AuthorizeQuery, Query()], conn=Depends(get_conn)):
    try:
        pending_login_id, options = await start_authorize(
            conn, query.app_id, query.return_url, query.state, query.session_public_key.model_dump()
        )
    except LookupError:
        # never redirect on a failed check: the return_url may be an attacker's
        return HTMLResponse(ERROR_PAGE, status_code=400, headers=PAGE_HEADERS)

    # 4. return the html, with the login id and the challenge written into it
    page = LOGIN_PAGE.replace("$pending_login_id", str(pending_login_id))
    page = page.replace("$options", escape(options_to_json(options)))  # escape: it goes inside "..."
    return HTMLResponse(page, headers=PAGE_HEADERS)


@router.get("/login.js", include_in_schema=False)
async def login_script():
    return FileResponse(PAGES / "login.js", media_type="text/javascript", headers=PAGE_HEADERS)


# Login, request 3: the page sends the signature and is told where to go.
@router.post("/authorize/verify", response_model=LoginVerifyReply)
async def verify(body: LoginVerify, conn=Depends(get_conn)):
    try:
        redirect_to = await verify_login(conn, body)
    except LookupError as error:
        raise HTTPException(400, str(error))
    return LoginVerifyReply(redirect_to=redirect_to)
