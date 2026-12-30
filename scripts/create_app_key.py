# Makes the agent app's key pair (auth.md section 6). Run once, by hand, from the project root:
#   .venv\Scripts\python.exe scripts\create_app_key.py agent-app
# The private key stays with the agent server. Only the public key is given to Leash.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "leash"))

from app.mandates.keys import add_trusted_key, load_trusted_keys
from app.utils.crypto import new_key_pair

PRIVATE_KEY = ROOT / "vault" / "agent_app.key"   # secret
PUBLIC_KEYS = ROOT / "config" / "app_keys.json"  # Leash's config, not its database


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/create_app_key.py <app_id>")
    app_id = sys.argv[1]
    if PRIVATE_KEY.exists():
        sys.exit(f"STOP: {PRIVATE_KEY} already exists, refusing to overwrite")
    if not PUBLIC_KEYS.exists():
        PUBLIC_KEYS.write_text("{}\n")
    if app_id in load_trusted_keys(PUBLIC_KEYS):
        sys.exit(f"STOP: {app_id} already has a public key in {PUBLIC_KEYS}")

    # 1. make the pair   2. private key to the agent server   3. public key to Leash
    private_bytes, public_bytes = new_key_pair()
    PRIVATE_KEY.write_text(private_bytes.hex())
    add_trusted_key(PUBLIC_KEYS, app_id, 1, public_bytes)

    print(f"private key -> {PRIVATE_KEY} (never printed, never committed)")
    print(f"public key  -> {PUBLIC_KEYS}")


main()
