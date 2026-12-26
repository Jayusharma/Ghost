from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.utils.crypto import load_private_key, new_key_pair
from app.user.service import create_admin


def test_key_pair_matches():
    private_bytes, public_bytes = new_key_pair()

    signature = load_private_key(private_bytes).sign(b"hello")

    Ed25519PublicKey.from_public_bytes(public_bytes).verify(signature, b"hello")

def test_create_admin_stores_no_key_in_the_database(conn):
    user_id, private_bytes = create_admin(conn, "Jayu", "jayu")

    role = conn.execute("SELECT role FROM users WHERE id = %s", (user_id,)).fetchone()["role"]
    columns = conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'users'").fetchall()
    assert role == "ADMIN"
    assert "public_key" not in [c["column_name"] for c in columns]
    assert len(private_bytes) == 32
