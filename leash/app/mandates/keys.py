"""Trusted public keys, kept in a file the database cannot change.

Format: {"<admin user id>": {"<key version>": "<public key as hex>"}}
"""
import json
import os
from pathlib import Path


# Loads and checks the trusted keys; a missing or broken file stops the caller.
def load_trusted_keys(path):
    keys = json.loads(Path(path).read_text())
    if not isinstance(keys, dict):
        raise ValueError("trusted keys file must hold an object")
    for user_id, versions in keys.items():
        for version, public_hex in versions.items():
            if len(bytes.fromhex(public_hex)) != 32:
                raise ValueError(f"key {version} of user {user_id} is not 32 bytes")
    return keys


# Adds one public key; run by a person through a script, never by the app.
def add_trusted_key(path, user_id, key_version, public_bytes):
    path = Path(path)
    keys = load_trusted_keys(path)
    versions = keys.setdefault(str(user_id), {})
    if str(key_version) in versions:
        raise ValueError(f"user {user_id} already has key {key_version}")
    versions[str(key_version)] = public_bytes.hex()
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(keys, indent=2) + "\n")
    os.replace(temp, path)  # swap in one step, so a crash can't leave half a file
