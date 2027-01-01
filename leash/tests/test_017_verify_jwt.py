# The one shared JWT check (designs/auth.md section 5b).
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.utils.jwt_check import verify_jwt


def test_a_login_token_is_not_accepted_as_an_app_token():
    key = Ed25519PrivateKey.generate()
    now = int(time.time())
    claims = {"aud": "leash", "iat": now, "exp": now + 60}
    app_token = jwt.encode(claims, key, algorithm="EdDSA", headers={"typ": "leash-req+jwt"})
    login_token = jwt.encode(claims, key, algorithm="EdDSA")  # typ is "JWT"

    assert verify_jwt(app_token, key.public_key(), "leash-req+jwt", "leash", 60) == claims
    with pytest.raises(LookupError):
        verify_jwt(login_token, key.public_key(), "leash-req+jwt", "leash", 60)
