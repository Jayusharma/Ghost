# The Leash server. Run from leash/:  ..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.gate.router import router
from db import pool


@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)  # fail at start-up, not on the first payment
    yield
    pool.close()


app = FastAPI(title="Leash", lifespan=lifespan)
app.include_router(router)
