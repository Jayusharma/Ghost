# Who is calling (authentication), and what they may do (authorization). Kept apart on purpose.
import logging

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.agents.service import authenticate_agent
from db import get_conn

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)  # reads "Authorization: Bearer <token>"; we send our own 401


# Authentication: whose token is this? One identical 401 for every failure, so nothing leaks.
async def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), conn=Depends(get_conn)):
    agent = await authenticate_agent(conn, credentials.credentials) if credentials else None
    if agent is None:
        log.warning("request with a missing or unknown token")
        raise HTTPException(401, "missing or unknown token", headers={"WWW-Authenticate": "Bearer"})
    return agent


# Authorization: may this known agent make payments?
def require_payer(agent=Depends(authenticate)):
    if not agent["active"] or agent["role"] != "PAYER":
        log.warning("agent %s may not pay (role %s, active %s)", agent["id"], agent["role"], agent["active"])
        raise HTTPException(403, "this agent may not make payments")
    return agent
