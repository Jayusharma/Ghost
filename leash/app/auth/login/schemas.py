# The shape of what GET /authorize receives in its URL.
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, Json


# The browser's session public key (a JWK). Only these four parts are kept.
class SessionPublicKey(BaseModel):
    kty: Literal["EC"]
    crv: Literal["P-256"]
    x: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")  # 32 bytes in base64url
    y: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class AuthorizeQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_id: str = Field(min_length=1, max_length=100)
    return_url: str = Field(min_length=1, max_length=500)
    state: str = Field(min_length=1, max_length=200)
    session_public_key: Json[SessionPublicKey]  # arrives as JSON text, checked as the model above


# What login.js posts to /authorize/verify.
class LoginVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending_login_id: UUID   # which login this is; the page was given it
    credential_id: str       # which passkey signed; used to find its row
    signature: str           # made with the private key
    authenticator_data: str  # signed too: our domain, "user verified", sign count
    client_data: str         # signed too: the challenge and the page's address


class LoginVerifyReply(BaseModel):
    redirect_to: str  # back to the agent app, with code and state
