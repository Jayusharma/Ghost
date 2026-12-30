import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from cryptography.exceptions import InvalidSignature

LOCK_KEY = 7001
CHECKPOINT_TAG = b"leash.checkpoint.v1\n"  # stops this signature being reused for anything else
LEAF_COLUMNS = "created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise"


# SHA-256 of some bytes.
def _hash(data):
    return hashlib.sha256(data).digest()


EMPTY_ROOT = _hash(b"")


# One fixed byte form for a dict, so the same data always hashes the same.
def _canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


# One spelling for an ID, however the caller wrote it.
def _uuid(value):
    return None if value is None else str(UUID(str(value)))


# Fingerprint of one audit row, covering every field (0x00 marks a leaf).
def _leaf_hash(created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise):
    if amount_paise is not None and type(amount_paise) is not int:
        raise TypeError("amount_paise must be a whole number of paise")
    return _hash(b"\x00" + _canonical({
        "v": 1,
        "created_at": created_at.astimezone(timezone.utc).isoformat(),
        "decision": decision,
        "reason": reason,
        "agent_id": _uuid(agent_id),
        "user_label": user_label,
        "mandate_id": _uuid(mandate_id),
        "vendor_id": _uuid(vendor_id),
        "amount_paise": amount_paise,
    }))


# Fingerprint of two children (0x01 marks an inner node).
def _node_hash(left, right):
    return _hash(b"\x01" + left + right)


# Size of the left half: the largest power of two below n.
def _split(n):
    k = 1
    while k * 2 < n:
        k *= 2
    return k


# Root of a list of leaves, built from scratch.
def mth(leaves):
    n = len(leaves)
    if n == 0:
        return EMPTY_ROOT
    if n == 1:
        return leaves[0]
    k = _split(n)
    return _node_hash(mth(leaves[:k]), mth(leaves[k:]))


# Number of entries in the log.
async def tree_size(conn):
    return (await (await conn.execute("SELECT COALESCE(max(leaf_index) + 1, 0) AS size FROM audit_log")).fetchone())["size"]


# Reads one stored hash: level 0 is a leaf, higher levels are inner nodes.
async def _node(conn, level, idx):
    if level == 0:
        row = await (await conn.execute("SELECT entry_hash AS hash FROM audit_log WHERE leaf_index = %s", (idx,))).fetchone()
    else:
        row = await (await conn.execute("SELECT hash FROM audit_nodes WHERE level = %s AND idx = %s", (level, idx))).fetchone()
    if row is None:
        raise ValueError(f"audit node ({level}, {idx}) is missing")
    return bytes(row["hash"])


# Saves every inner node that the new leaf completes.
async def _add_nodes(conn, index, leaf):
    current, level, pos = leaf, 0, index
    while pos & 1:
        current = _node_hash(await _node(conn, level, pos - 1), current)
        level += 1
        pos >>= 1
        await conn.execute("INSERT INTO audit_nodes (level, idx, hash) VALUES (%s, %s, %s)", (level, pos, current))


# Writes one decision, its leaf and its nodes in a single transaction.
async def append_audit(conn, decision, reason, agent_id=None, user_label=None, mandate_id=None, vendor_id=None, amount_paise=None):
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))  # one writer at a time
        created_at = (await (await conn.execute("SELECT clock_timestamp() AS now")).fetchone())["now"]
        leaf = _leaf_hash(created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise)
        index = await tree_size(conn)
        audit_id = (await (await conn.execute(
            "INSERT INTO audit_log (leaf_index, created_at, agent_id, user_label, mandate_id, vendor_id, amount_paise, decision, reason, entry_hash) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (index, created_at, agent_id, user_label, mandate_id, vendor_id, amount_paise, decision, reason, leaf),
        )).fetchone())["id"]
        await _add_nodes(conn, index, leaf)
        return audit_id


# Root of n entries from position start, using stored hashes.
async def _subtree(conn, start, n):
    if n == 0:
        return EMPTY_ROOT
    if n & (n - 1) == 0:  # a full block is already stored
        return await _node(conn, n.bit_length() - 1, start // n)
    k = _split(n)
    return _node_hash(await _subtree(conn, start, k), await _subtree(conn, start + k, n - k))


# Root of the first `size` entries, using stored hashes.
async def root(conn, size=None):
    size = await tree_size(conn) if size is None else size
    return await _subtree(conn, 0, size)


# Current size and root.
async def checkpoint(conn):
    size = await tree_size(conn)
    return size, await _subtree(conn, 0, size)


# Recomputes leaves from the rows and fails if a row is missing or changed.
async def _row_leaves(conn, start, end):
    rows = await (await conn.execute(
        f"SELECT leaf_index, entry_hash, {LEAF_COLUMNS} FROM audit_log "
        "WHERE leaf_index >= %s AND leaf_index < %s ORDER BY leaf_index",
        (start, end),
    )).fetchall()
    if len(rows) != end - start:
        raise ValueError(f"audit rows are missing between {start} and {end}")
    leaves = []
    for row in rows:
        index, stored = row.pop("leaf_index"), row.pop("entry_hash")
        leaf = _leaf_hash(**row)  # the remaining columns are its arguments, by name
        if leaf != bytes(stored):
            raise ValueError(f"audit row {index} was changed")
        leaves.append(leaf)
    return leaves


# Root built on old stored blocks plus new leaves, checking every newly stored node.
async def _checked_root(conn, start, n, old_size, new_leaves):
    if n == 0:
        return EMPTY_ROOT
    if start + n <= old_size:
        return await _subtree(conn, start, n)
    if n == 1:
        return new_leaves[start - old_size]
    k = _split(n)
    value = _node_hash(
        await _checked_root(conn, start, k, old_size, new_leaves),
        await _checked_root(conn, start + k, n - k, old_size, new_leaves),
    )
    if n & (n - 1) == 0 and value != await _subtree(conn, start, n):  # only full blocks are stored
        raise ValueError(f"stored node over rows {start} to {start + n - 1} is wrong")
    return value


# Full check: rebuilds the root from the rows and compares it with a checkpoint.
async def verify_checkpoint(conn, size, root_hash):
    leaves = await _row_leaves(conn, 0, size)
    if mth(leaves) != root_hash:
        raise ValueError("audit log does not match the checkpoint")
    await _checked_root(conn, 0, size, 0, leaves)  # also catches damaged stored nodes


# Where each partner of a leaf sits, listed from the bottom up.
def _path(index, size):
    if not 0 <= index < size:
        raise ValueError(f"entry {index} is not in a log of size {size}")
    steps, start, n = [], 0, size
    while n > 1:
        k = _split(n)
        if index < start + k:
            steps.append((start + k, n - k, False))  # partner is on the right
            n = k
        else:
            steps.append((start, k, True))  # partner is on the left
            start, n = start + k, n - k
    return steps[::-1]


# Collects the partner hashes that link one entry to the root.
async def inclusion_proof(conn, index, size):
    return [await _subtree(conn, start, n) for start, n, _ in _path(index, size)]


# Climbs from a leaf to the root with the partners; needs no database.
def verify_inclusion(leaf, index, size, proof, root_hash):
    steps = _path(index, size)
    if len(proof) != len(steps):
        return False
    current = leaf
    for partner, (_, _, on_left) in zip(proof, steps):
        current = _node_hash(partner, current) if on_left else _node_hash(current, partner)
    return current == root_hash


# Checks one row against a checkpoint without reading the other rows.
async def verify_entry(conn, index, size, root_hash):
    proof = await inclusion_proof(conn, index, size)
    leaf = (await _row_leaves(conn, index, index + 1))[0]
    if not verify_inclusion(leaf, index, size, proof, root_hash):
        raise ValueError(f"audit row {index} does not match the checkpoint")


# Reads saved checkpoints and rejects any line with a bad signature.
def read_checkpoints(path, public_key):
    path = Path(path)
    if not path.exists():
        return []
    notes = []
    for line in path.read_text().splitlines():
        try:
            note = json.loads(line)
            signature = bytes.fromhex(note.pop("signature"))
            public_key.verify(signature, CHECKPOINT_TAG + _canonical(note))
            notes.append((note["size"], bytes.fromhex(note["root"])))
        except (InvalidSignature, KeyError) as error:
            raise ValueError("checkpoint file has a forged or broken line") from error
    return notes


# Checks the log against the last checkpoint, then signs and saves a new one.
async def save_checkpoint(conn, path, private_key):
    notes = read_checkpoints(path, private_key.public_key())
    old_size, old_root = notes[-1] if notes else (0, EMPTY_ROOT)
    size = await tree_size(conn)
    if size < old_size:
        raise ValueError(f"audit log has {size} entries, last checkpoint says {old_size}")
    if await _subtree(conn, 0, old_size) != old_root:
        raise ValueError("stored hashes no longer match the last checkpoint")

    root_hash = await _checked_root(conn, 0, size, old_size, await _row_leaves(conn, old_size, size))

    note = {"size": size, "root": root_hash.hex(), "saved_at": datetime.now(timezone.utc).isoformat()}
    note["signature"] = private_key.sign(CHECKPOINT_TAG + _canonical(note)).hex()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(_canonical(note).decode() + "\n")
    return size, root_hash
