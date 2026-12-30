# The shape of what the login routes send back.
from pydantic import BaseModel, Field


class LoginStartReply(BaseModel):
    authorize_url: str  # Leash's login page; the browser adds its public key and goes there


class CallbackQuery(BaseModel):
    code: str = Field(min_length=1, max_length=200)   # Leash's ticket
    state: str = Field(min_length=1, max_length=200)  # must be the one we made at Login
