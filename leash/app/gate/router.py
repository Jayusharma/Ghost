# HTTP only: who is calling, what they sent, what goes back. The decisions are in service.py.
import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.agents.service import authenticate_agent
from app.gate.schemas import PaymentReply, PaymentRequest
from app.gate.service import decide
from app.mandates.keys import load_trusted_keys
from db import pool

KEYS_FILE = Path(__file__).resolve().parents[2] / "keys.json"  # fixed here; a caller can't choose it

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1")
bearer = HTTPBearer(auto_error=False)


def get_conn():
    with pool.connection() as conn:
        yield conn


def get_trusted_keys():
    return load_trusted_keys(KEYS_FILE)  # read every time, so a removed key stops working at once


def get_agent(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), conn=Depends(get_conn)):
    agent = authenticate_agent(conn, credentials.credentials) if credentials else None
    if agent is None:
        log.warning("payment request with a missing or unknown token")  # logged, not audited: anyone can send these
        raise HTTPException(401, "missing or unknown token", headers={"WWW-Authenticate": "Bearer"})
    return agent


@router.post("/payments", response_model=PaymentReply)
def create_payment(body: PaymentRequest, response: Response, agent=Depends(get_agent),
                   conn=Depends(get_conn), trusted_keys=Depends(get_trusted_keys)):
    reply = decide(conn, agent, **body.model_dump(), trusted_keys=trusted_keys)
    if reply["reason_code"] == "agent_not_allowed":
        response.status_code = 403
    return reply
