# The shape of what the login routes send back.
from pydantic import BaseModel


class LoginStartReply(BaseModel):
    authorize_url: str  # Leash's login page; the browser adds its public key and goes there
