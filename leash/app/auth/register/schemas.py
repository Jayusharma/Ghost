# The shapes of the invite request and reply.
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an unknown field is an error, not ignored

    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)  # shape only
    role: Literal["ADMIN", "MANAGER", "AUDIT"]
    admin_username: str  # who is inviting; replaced by the logged-in admin once login exists


class InviteReply(BaseModel):
    invite_link: str
    expires_at: datetime


class RegisterOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=200)  # the part after #token= in the invite link


# /register/verify takes the same token (and the same "no unknown fields" rule), plus two more.
class RegisterVerify(RegisterOptions):
    registration: dict  # from create(): holds the public key
    proof: dict         # from get(): holds the signature
