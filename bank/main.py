from contextlib import asynccontextmanager

from fastapi import FastAPI

from bank.db import pool 
from bank.router import router


@asynccontextmanager
async def lifespan(app:FastAPI):
    pool.open(wait=True , timeout=10)
    yield
    pool.close()

app = FastAPI(title="leash bank " , lifespan=lifespan) 

app.include_router(router)

@app.get("/health")
def health():
    with pool.connection() as conn:
        return conn.execute(
            "SELECT current_database() AS database, (SELECT count(*) FROM accounts) AS accounts"
        ).fetchone()