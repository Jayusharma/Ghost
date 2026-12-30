# The shapes of the token request and reply.
from pydantic import BaseModel, ConfigDict, Field


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=200)  # the ticket from the login redirect


class TokenReply(BaseModel):
    token: str  # the JWT
