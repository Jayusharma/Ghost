import hashlib
import json
from datetime import timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

LOCK_KEY = 7001


def _hash(data):
    return hashlib.sha256(data).digest()


EMPTY_ROOT = _hash(b"")

LEAF_COLUMNS = "created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise"


def _text(value):
    return None if value is None else str(value)


def _leaf_hash(created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise):
    data = json.dumps(
        {
            "created_at": created_at.astimezone(timezone.utc).isoformat(),
            "decision": decision,
            "reason": reason,
            "agent_id": _text(agent_id),
            "user_label": user_label,
            "mandate_id": _text(mandate_id),
            "vendor_id": _text(vendor_id),
            "amount_paise": amount_paise,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return _hash(b"\x00" + data.encode())


def _node_hash(left, right):
    return _hash(b"\    " + left + right)


def tree_size(conn):
    return conn.execute("SELECT COALESCE(max(leaf_index) + 1, 0) FROM audit_log").fetchone()[0]




def _node(conn, level, idx):
    if level == 0:
        row = conn.execute("SELECT entry_hash FROM audit_log WHERE leaf_index = %s", (idx,)).fetchone()
    else:
        row = conn.execute("SELECT hash FROM audit_nodes WHERE level = %s AND idx = %s", (level, idx)).fetchone()
    if row is None:
        raise ValueError(f"audit node ({level}, {idx}) is missing")
    return bytes(row[0])


def _add_nodes(conn, index, leaf):
    current, level, pos = leaf, 0, index
    while pos & 1:
        current = _node_hash(_node(conn, level, pos - 1), current)
        level += 1
        pos >>= 1
        conn.execute("INSERT INTO audit_nodes (level, idx, hash) VALUES (%s, %s, %s)", (level, pos, current))

def append_audit(conn, decision, reason, agent_id=None, user_label=None, mandate_id=None, vendor_id=None, amount_paise=None):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        created_at = conn.execute("SELECT clock_timestamp()").fetchone()[0]
        leaf = _leaf_hash(created_at, decision, reason, agent_id, user_label, mandate_id, vendor_id, amount_paise)
        index = tree_size(conn)
        return conn.execute(
            "INSERT INTO audit_log (leaf_index, created_at, agent_id, user_label, mandate_id, vendor_id, amount_paise, decision, reason, entry_hash) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (index, created_at, agent_id, user_label, mandate_id, vendor_id, amount_paise, decision, reason, leaf),
            _add_nodes(conn , index , leaf)
        ).fetchone()[0]


def _split(n):
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def _subtree(conn, start, n):
    if n == 0:
        return EMPTY_ROOT
    if n & (n - 1) == 0:
        return _node(conn, n.bit_length() - 1, start // n)
    k = _split(n)
    return _node_hash(_subtree(conn, start, k), _subtree(conn, start + k, n - k))


def root(conn, size=None):
    size = tree_size(conn) if size is None else size
    return _subtree(conn, 0, size)

def checkpoint(conn):
    size = tree_size(conn)
    return size, _subtree(conn, 0, size)


def verify_checkpoint(conn, size, root_hash):
    actual = tree_size(conn)
    if actual < size:
        raise ValueError(f"audit log has {actual} entries, checkpoint says {size}")
    if _subtree(conn, 0, size) != root_hash:
        raise ValueError("audit log does not match the checkpoint")

def save_checkpoint(conn, path):
    size, root_hash = checkpoint(conn)
    line = json.dumps(
        {"size": size, "root": root_hash.hex(), "saved_at": datetime.now(timezone.utc).isoformat()},
        sort_keys=True, separators=(",", ":"),
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(line + "\n")
    return size, root_hash  