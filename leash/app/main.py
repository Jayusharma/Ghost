# The Leash server. Run from leash/:
#   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --loop asyncio:SelectorEventLoop
# --loop is needed on Windows: async psycopg cannot run on the default (Proactor) event loop.
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.auth.dependencies import authenticate
from app.auth.login.router import router as login_router
from app.auth.register.router import router as register_router
from app.gate.router import router
from app.auth.token.router import router as token_router
from db import pool


@asynccontextmanager
async def lifespan(app):
    await pool.open(wait=True)  # fail at start-up, not on the first payment
    yield
    await pool.close()


app = FastAPI(title="Leash", lifespan=lifespan)
# every route an agent can reach is authenticated here, whether or not the route remembers to ask
app.include_router(router, dependencies=[Depends(authenticate)])
# for people, not agents, so no agent token. Still open: see the note on the route.
app.include_router(register_router)
app.include_router(login_router)
app.include_router(token_router)  # server to server: it checks the app's signature itself
