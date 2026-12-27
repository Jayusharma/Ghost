# Step 13: record the decision so it can't be quietly changed.
import hashlib
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.audit.service import (
    _node_hash,
    append_audit,
    checkpoint,
    inclusion_proof,
    mth,
    read_checkpoints,
    root,
    save_checkpoint,
    tree_size,
    verify_checkpoint,
    verify_entry,
    verify_inclusion,
)


def H(data):
    return hashlib.sha256(data).digest()


def node(left, right):
    # RFC 6962: interior node = SHA-256(0x01 || left || right)
    return H(b"\x01" + left + right)


def leaves(conn):
    rows = conn.execute("SELECT entry_hash FROM audit_log ORDER BY leaf_index").fetchall()
    return [bytes(r["entry_hash"]) for r in rows]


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
    idx = conn.execute("SELECT leaf_index FROM audit_log").fetchone()["leaf_index"]
    assert idx == 0


def test_leaf_indexes_are_dense(conn):
    fill(conn, 7)

    rows = conn.execute("SELECT leaf_index FROM audit_log ORDER BY leaf_index").fetchall()
    assert [r["leaf_index"] for r in rows] == list(range(7))


# --- the tree follows RFC 6962 ------------------------------------------

def test_interior_node_uses_0x01_prefix():
    a, b = H(b"a"), H(b"b")
    assert _node_hash(a, b) == node(a, b)


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_root_matches_hand_built_tree(conn, n):
    fill(conn, n)
    l = leaves(conn)

    # lambdas, so only the tree for this n is built
    expected = {
        1: lambda: l[0],
        2: lambda: node(l[0], l[1]),
        3: lambda: node(node(l[0], l[1]), l[2]),
        5: lambda: node(node(node(l[0], l[1]), node(l[2], l[3])), l[4]),
    }[n]()

    assert root(conn) == expected
    assert mth(l) == expected


def test_empty_log_has_the_hash_of_nothing():
    assert mth([]) == H(b"")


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


# --- one entry can be proved on its own ----------------------------------

def test_every_entry_has_a_valid_proof_at_every_size(conn):
    fill(conn, 17)
    l = leaves(conn)

    for size in range(1, 18):
        for index in range(size):
            proof = inclusion_proof(conn, index, size)
            assert verify_inclusion(l[index], index, size, proof, root(conn, size))
            assert len(proof) <= (size - 1).bit_length()


def test_proof_rejects_wrong_leaf_position_and_length(conn):
    fill(conn, 9)
    l, top = leaves(conn), root(conn)
    proof = inclusion_proof(conn, 4, 9)

    assert not verify_inclusion(l[5], 4, 9, proof, top)
    assert not verify_inclusion(l[4], 5, 9, proof, top)
    assert not verify_inclusion(l[4], 4, 9, proof[:-1], top)


def test_verify_entry_catches_only_the_changed_row(conn):
    fill(conn, 9)
    size, top = checkpoint(conn)
    disable_append_only(conn, "audit_log")
    conn.execute("UPDATE audit_log SET reason = 'edited' WHERE leaf_index = 4")

    verify_entry(conn, 5, size, top)
    with pytest.raises(ValueError):
        verify_entry(conn, 4, size, top)


def test_full_check_reports_a_damaged_stored_node(conn):
    fill(conn, 16)
    size, top = checkpoint(conn)
    disable_append_only(conn, "audit_nodes")
    conn.execute("UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 1")

    with pytest.raises(ValueError):
        verify_checkpoint(conn, size, top)


def test_id_spelling_does_not_look_like_tampering(conn):
    append_audit(conn, "ALLOW", "ok", agent_id="ABCDEF00-0000-4000-8000-000000000001")
    size, top = checkpoint(conn)

    verify_checkpoint(conn, size, top)


def test_fractional_amount_is_refused(conn):
    with pytest.raises(TypeError):
        append_audit(conn, "ALLOW", "ok", amount_paise=600000.0)
    assert tree_size(conn) == 0


# --- signed checkpoints leave the database -------------------------------

@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


def test_save_checkpoint_appends_signed_lines(conn, tmp_path, key):
    path = tmp_path / "checkpoints.jsonl"
    for n in (3, 1, 0, 13):
        fill(conn, n)
        save_checkpoint(conn, path, key)

    notes = read_checkpoints(path, key.public_key())
    assert notes == [(s, root(conn, s)) for s in (3, 4, 4, 17)]


def test_forged_checkpoint_is_rejected(conn, tmp_path, key):
    fill(conn, 3)
    path = tmp_path / "checkpoints.jsonl"
    save_checkpoint(conn, path, key)

    path.write_text(path.read_text().replace('"size":3', '"size":2'))

    with pytest.raises(ValueError):
        read_checkpoints(path, key.public_key())


@pytest.mark.parametrize("damage", [
    "UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 0",
    "UPDATE audit_log SET reason = 'edited' WHERE leaf_index = 10",
    "UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 1",
])
def test_no_new_checkpoint_over_a_damaged_log(conn, tmp_path, key, damage):
    path = tmp_path / "checkpoints.jsonl"
    fill(conn, 9)
    save_checkpoint(conn, path, key)
    fill(conn, 7)
    disable_append_only(conn, "audit_log")
    disable_append_only(conn, "audit_nodes")
    conn.execute(damage)

    with pytest.raises(ValueError):
        save_checkpoint(conn, path, key)
    assert len(path.read_text().splitlines()) == 1
