# The Leash server. Run from leash/:  ..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.auth.dependencies import authenticate
from app.gate.router import router
from db import pool


@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)  # fail at start-up, not on the first payment
    yield
    pool.close()


app = FastAPI(title="Leash", lifespan=lifespan)
# every route an agent can reach is authenticated here, whether or not the route remembers to ask
app.include_router(router, dependencies=[Depends(authenticate)])
