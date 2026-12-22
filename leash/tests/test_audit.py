import hashlib
import json

import pytest

from app.audit.service import (
    _node_hash,
    append_audit,
    checkpoint,
    root,
    save_checkpoint,
    tree_size,
    verify_checkpoint,
)


def H(data):
    return hashlib.sha256(data).digest()


def node(left, right):
    # RFC 6962: interior node = SHA-256(0x01 || left || right)
    return H(b"\x01" + left + right)


def leaves(conn):
    rows = conn.execute("SELECT entry_hash FROM audit_log ORDER BY leaf_index").fetchall()
    return [bytes(r[0]) for r in rows]


def fill(conn, n):
    for i in range(n):
        append_audit(conn, "ALLOW", f"payment {i} ok")


def disable_append_only(conn, table):
    # the table owner can do this; a real attacker with DB owner rights can too
    conn.execute(f"ALTER TABLE {table} DISABLE TRIGGER {table}_no_update_delete")


# --- append works at all -------------------------------------------------

def test_append_writes_one_row_with_leaf_index_zero(conn):
    append_audit(conn, "ALLOW", "first")

    assert tree_size(conn) == 1
    idx = conn.execute("SELECT leaf_index FROM audit_log").fetchone()[0]
    assert idx == 0


def test_leaf_indexes_are_dense(conn):
    fill(conn, 7)

    rows = conn.execute("SELECT leaf_index FROM audit_log ORDER BY leaf_index").fetchall()
    assert [r[0] for r in rows] == list(range(7))


# --- the tree follows RFC 6962 ------------------------------------------

def test_interior_node_uses_0x01_prefix():
    a, b = H(b"a"), H(b"b")
    assert _node_hash(a, b) == node(a, b)


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_root_matches_hand_built_tree(conn, n):
    fill(conn, n)
    l = leaves(conn)

    expected = {
        1: l[0],
        2: node(l[0], l[1]),
        3: node(node(l[0], l[1]), l[2]),
        5: node(node(node(l[0], l[1]), node(l[2], l[3])), l[4]),
    }[n]

    assert root(conn) == expected


def test_root_of_old_size_does_not_change_after_appends(conn):
    fill(conn, 5)
    old = root(conn, 5)

    fill(conn, 12)

    assert root(conn, 5) == old


# --- tampering is detected -----------------------------------------------

def test_clean_log_verifies(conn):
    fill(conn, 9)
    size, root_hash = checkpoint(conn)

    verify_checkpoint(conn, size, root_hash)


def test_edited_entry_hash_is_detected(conn):
    fill(conn, 4)
    size, root_hash = checkpoint(conn)

    disable_append_only(conn, "audit_log")
    conn.execute("UPDATE audit_log SET entry_hash = %s WHERE leaf_index = 1", (H(b"forged"),))

    with pytest.raises(ValueError):
        verify_checkpoint(conn, size, root_hash)


def test_edited_reason_is_detected(conn):
    # the attacker leaves entry_hash alone and edits the human-readable row
    fill(conn, 4)
    size, root_hash = checkpoint(conn)

    disable_append_only(conn, "audit_log")
    conn.execute("UPDATE audit_log SET reason = 'nothing to see here' WHERE leaf_index = 1")

    with pytest.raises(ValueError):
        verify_checkpoint(conn, size, root_hash)


def test_deleted_tail_is_detected(conn):
    fill(conn, 4)
    size, root_hash = checkpoint(conn)

    disable_append_only(conn, "audit_log")
    conn.execute("DELETE FROM audit_log WHERE leaf_index = 3")

    with pytest.raises(ValueError):
        verify_checkpoint(conn, size, root_hash)


# --- checkpoints leave the database -------------------------------------

def test_save_checkpoint_appends_a_line(conn, tmp_path):
    fill(conn, 3)
    path = tmp_path / "checkpoints.jsonl"

    save_checkpoint(conn, path)
    fill(conn, 1)
    save_checkpoint(conn, path)

    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert [x["size"] for x in lines] == [3, 4]
    assert lines[0]["root"] == root(conn, 3).hex()
