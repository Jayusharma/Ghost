# HTTP only: what comes in and what goes back. The logic is in service.py.
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from psycopg.errors import UniqueViolation
from webauthn import options_to_json
from webauthn.helpers.exceptions import WebAuthnException

from app.auth.register.schemas import InviteReply, InviteRequest, RegisterOptions, RegisterVerify
from app.auth.register.service import PUBLIC_URL, create_invite, register_options, verify_registration
from db import get_conn

router = APIRouter()
PAGES = Path(__file__).parent / "pages"

# What the browser may do on our page: load and call Leash itself, and nothing else.
PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"  # frame-ancestors: no hidden iframe
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


# The same three files for everyone: no token, no database. A GET changes nothing.
@router.get("/register", include_in_schema=False)
async def register_page():
    return FileResponse(PAGES / "register.html", headers=PAGE_HEADERS)


@router.get("/register.js", include_in_schema=False)
async def register_script():
    return FileResponse(PAGES / "register.js", media_type="text/javascript", headers=PAGE_HEADERS)


@router.get("/register.css", include_in_schema=False)
async def register_style():
    return FileResponse(PAGES / "register.css", media_type="text/css", headers=PAGE_HEADERS)


# OPEN for now: nobody can log in yet. Make this admin-only once passkey login exists.
@router.post("/invites", response_model=InviteReply, status_code=201)
async def invite(body: InviteRequest, conn=Depends(get_conn)):
    try:
        token, expires_at = await create_invite(conn, body.email, body.role, body.admin_username)
    except PermissionError as error:
        raise HTTPException(403, str(error))
    # after "#" the token is never sent to a server with the page request, so it stays out of logs
    return InviteReply(invite_link=f"{PUBLIC_URL}/register#token={token}", expires_at=expires_at)


# Registration, request 2: the page sends the token from its link and gets the passkey options.
# No response_model: the library already writes the JSON in the shape the browser expects.
@router.post("/register/options")
async def options(body: RegisterOptions, conn=Depends(get_conn)):
    try:
        passkey_options = await register_options(conn, body.token)
    except LookupError as error:
        raise HTTPException(400, str(error))
    return Response(content=options_to_json(passkey_options), media_type="application/json")


# Registration, request 3: check what the device made, then save it.
@router.post("/register/verify", status_code=201)
async def verify(body: RegisterVerify, conn=Depends(get_conn)):
    try:
        await verify_registration(conn, body.token, body.registration, body.proof)
    except LookupError as error:
        raise HTTPException(400, str(error))
    except WebAuthnException:  # a check failed; the reason is not told to the caller
        raise HTTPException(400, "registration could not be verified")
    except UniqueViolation:
        raise HTTPException(409, "already registered")
    return {"status": "registered"}
