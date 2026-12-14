from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def new_key_pair():
    private_key = Ed25519PrivateKey.generate()
    private_bytes = private_key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption()
    )
    public_bytes = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    return private_bytes, public_bytes  

def load_private_key(private_bytes):
    return Ed25519PrivateKey.from_private_bytes(private_bytes)

def load_private_key_file(path):
    from pathlib import Path

    return load_private_key(bytes.fromhex(Path(path).read_text().strip()))