# Makes the key pair Leash signs login tokens with (auth.md section 5a). Run once, by hand:
#   .venv\Scripts\python.exe scripts\create_leash_key.py
# The private key stays with Leash. The agent server gets only the public key.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "leash"))

from app.mandates.keys import add_trusted_key
from app.utils.crypto import new_key_pair

PRIVATE_KEY = ROOT / "vault" / "leash_jwt.key"     # secret
PUBLIC_KEYS = ROOT / "config" / "leash_keys.json"  # what the agent server trusts


def main():
    if PRIVATE_KEY.exists() or PUBLIC_KEYS.exists():
        sys.exit("STOP: a Leash key already exists, refusing to overwrite")

    # 1. make the pair   2. private key to the vault   3. public key to config
    private_bytes, public_bytes = new_key_pair()
    PRIVATE_KEY.write_text(private_bytes.hex())
    PUBLIC_KEYS.write_text("{}\n")
    add_trusted_key(PUBLIC_KEYS, "leash", 1, public_bytes)

    print(f"private key -> {PRIVATE_KEY} (never printed, never committed)")
    print(f"public key  -> {PUBLIC_KEYS}")


main()
