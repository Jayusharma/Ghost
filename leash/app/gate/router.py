# HTTP only: what comes in and what goes back. The decisions are in service.py.
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import require_payer

router = APIRouter(prefix="/v1")


@router.post("/payments")
async def create_payment(agent=Depends(require_payer)):
    raise HTTPException(501, "payments are not built yet")  # never say yes from a half-built gate
