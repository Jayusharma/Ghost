import asyncio
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

LEASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LEASH))

from app.agents.service import create_agent
from db import CONNECTION_KWARGS


async def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python scripts/create_agent.py <name> <READER|PLANNER|PAYER>")
    name, role = sys.argv[1], sys.argv[2]

    url = dotenv_values(LEASH.parent / "vault" / "leash.env")["LEASH_DATABASE_URL"]
    async with await psycopg.AsyncConnection.connect(url, **CONNECTION_KWARGS) as conn:
        agent_id, token = await create_agent(conn, name, role)

    print(f"agent created: {agent_id}")
    print(f"token: {token}")
    print("the token is shown once and only its hash is stored - give it to the agent now")


asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)  # psycopg needs this loop on Windows