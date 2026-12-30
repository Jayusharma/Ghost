# HTTP only: what comes in and what goes back. The logic is in service.py.
from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth.token.schemas import TokenReply
from app.auth.token.service import issue_token
from db import get_conn

router = APIRouter()


# Login, request 5: the agent server swaps the code for a JWT.
# The body is read as raw bytes, because the signature covers exactly those bytes.
@router.post("/token", response_model=TokenReply)
async def token(request: Request, conn=Depends(get_conn)):
    body = await request.body()
    try:
        new_token = await issue_token(conn, request.headers, body)
    except LookupError as error:
        raise HTTPException(400, str(error))
    return TokenReply(token=new_token)
