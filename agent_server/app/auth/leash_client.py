# Calls from the agent server to Leash, signed with the app's private key.
import json
import secrets
import time
from base64 import urlsafe_b64encode
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import config
from app.auth.signing import signing_text

PRIVATE_KEY = Path(__file__).parents[3] / "vault" / "agent_app.key"


# Swaps the code from the login redirect for a JWT. Raises LookupError if Leash says no.
async def request_token(code):
    # 1. the exact bytes that will be sent
    body = json.dumps({"code": code}).encode()
    timestamp = str(int(time.time()))
    nonce = secrets.token_urlsafe(16)  # new for every request

    # 2. sign the text with our private key
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(PRIVATE_KEY.read_text().strip()))
    text = signing_text("POST", "/token", body, timestamp, nonce)
    signature = urlsafe_b64encode(key.sign(text.encode())).rstrip(b"=").decode()

    # 3. send it: the values that were signed, and the signature. Never the key
    headers = {
        "Content-Type": "application/json",
        "X-App-Id": config.APP_ID,
        "X-Key-Version": config.APP_KEY_VERSION,
        "X-Env": config.LEASH_ENV,
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            reply = await http.post(f"{config.LEASH_URL}/token", content=body, headers=headers)
        reply.raise_for_status()
    except httpx.HTTPError:
        raise LookupError("login could not be completed")
    return reply.json()["token"]
