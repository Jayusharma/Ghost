# Run from agent_server/:
#   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001 --loop asyncio:SelectorEventLoop
# --loop is needed on Windows: async psycopg cannot run on the default (Proactor) event loop.
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.auth.router import callback_router, router as auth_router
from db import pool


# Opens the pool when the server starts and closes it when the server stops.
@asynccontextmanager
async def lifespan(app):
    await pool.open(wait=True)
    yield
    await pool.close()


app = FastAPI(title="Agent app server", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(callback_router)
