from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.utils.crypto import load_private_key, new_key_pair
from app.user.service import create_admin


def test_key_pair_matches():
    private_bytes, public_bytes = new_key_pair()

    signature = load_private_key(private_bytes).sign(b"hello")

    Ed25519PublicKey.from_public_bytes(public_bytes).verify(signature, b"hello")

def test_create_admin_stores_only_the_public_key(conn):
    user_id, private_bytes = create_admin(conn, "Jayu", "jayu")

    role, public_key = conn.execute(
        "SELECT role, public_key FROM users WHERE id = %s", (user_id,)
    ).fetchone()
    assert role == "ADMIN"
    assert bytes(public_key) != private_bytes

    signature = load_private_key(private_bytes).sign(b"hello")
    Ed25519PublicKey.from_public_bytes(bytes(public_key)).verify(signature, b"hello")