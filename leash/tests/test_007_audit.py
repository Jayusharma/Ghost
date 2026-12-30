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


async def leaves(conn):
    rows = await (await conn.execute("SELECT entry_hash FROM audit_log ORDER BY leaf_index")).fetchall()
    return [bytes(r["entry_hash"]) for r in rows]


async def fill(conn, n):
    for i in range(n):
        await append_audit(conn, "ALLOW", f"payment {i} ok")


async def disable_append_only(conn, table):
    # the table owner can do this; a real attacker with DB owner rights can too
    await conn.execute(f"ALTER TABLE {table} DISABLE TRIGGER {table}_no_update_delete")


# --- append works at all -------------------------------------------------

async def test_append_writes_one_row_with_leaf_index_zero(conn):
    await append_audit(conn, "ALLOW", "first")

    assert await tree_size(conn) == 1
    idx = (await (await conn.execute("SELECT leaf_index FROM audit_log")).fetchone())["leaf_index"]
    assert idx == 0


async def test_leaf_indexes_are_dense(conn):
    await fill(conn, 7)

    rows = await (await conn.execute("SELECT leaf_index FROM audit_log ORDER BY leaf_index")).fetchall()
    assert [r["leaf_index"] for r in rows] == list(range(7))


# --- the tree follows RFC 6962 ------------------------------------------

def test_interior_node_uses_0x01_prefix():
    a, b = H(b"a"), H(b"b")
    assert _node_hash(a, b) == node(a, b)


@pytest.mark.parametrize("n", [1, 2, 3, 5])
async def test_root_matches_hand_built_tree(conn, n):
    await fill(conn, n)
    l = await leaves(conn)

    # lambdas, so only the tree for this n is built
    expected = {
        1: lambda: l[0],
        2: lambda: node(l[0], l[1]),
        3: lambda: node(node(l[0], l[1]), l[2]),
        5: lambda: node(node(node(l[0], l[1]), node(l[2], l[3])), l[4]),
    }[n]()

    assert await root(conn) == expected
    assert mth(l) == expected


def test_empty_log_has_the_hash_of_nothing():
    assert mth([]) == H(b"")


async def test_root_of_old_size_does_not_change_after_appends(conn):
    await fill(conn, 5)
    old = await root(conn, 5)

    await fill(conn, 12)

    assert await root(conn, 5) == old


# --- tampering is detected -----------------------------------------------

async def test_clean_log_verifies(conn):
    await fill(conn, 9)
    size, root_hash = await checkpoint(conn)

    await verify_checkpoint(conn, size, root_hash)


async def test_edited_entry_hash_is_detected(conn):
    await fill(conn, 4)
    size, root_hash = await checkpoint(conn)

    await disable_append_only(conn, "audit_log")
    await conn.execute("UPDATE audit_log SET entry_hash = %s WHERE leaf_index = 1", (H(b"forged"),))

    with pytest.raises(ValueError):
        await verify_checkpoint(conn, size, root_hash)


async def test_edited_reason_is_detected(conn):
    # the attacker leaves entry_hash alone and edits the human-readable row
    await fill(conn, 4)
    size, root_hash = await checkpoint(conn)

    await disable_append_only(conn, "audit_log")
    await conn.execute("UPDATE audit_log SET reason = 'nothing to see here' WHERE leaf_index = 1")

    with pytest.raises(ValueError):
        await verify_checkpoint(conn, size, root_hash)


async def test_deleted_tail_is_detected(conn):
    await fill(conn, 4)
    size, root_hash = await checkpoint(conn)

    await disable_append_only(conn, "audit_log")
    await conn.execute("DELETE FROM audit_log WHERE leaf_index = 3")

    with pytest.raises(ValueError):
        await verify_checkpoint(conn, size, root_hash)


# --- one entry can be proved on its own ----------------------------------

async def test_every_entry_has_a_valid_proof_at_every_size(conn):
    await fill(conn, 17)
    l = await leaves(conn)

    for size in range(1, 18):
        for index in range(size):
            proof = await inclusion_proof(conn, index, size)
            assert verify_inclusion(l[index], index, size, proof, await root(conn, size))
            assert len(proof) <= (size - 1).bit_length()


async def test_proof_rejects_wrong_leaf_position_and_length(conn):
    await fill(conn, 9)
    l, top = await leaves(conn), await root(conn)
    proof = await inclusion_proof(conn, 4, 9)

    assert not verify_inclusion(l[5], 4, 9, proof, top)
    assert not verify_inclusion(l[4], 5, 9, proof, top)
    assert not verify_inclusion(l[4], 4, 9, proof[:-1], top)


async def test_verify_entry_catches_only_the_changed_row(conn):
    await fill(conn, 9)
    size, top = await checkpoint(conn)
    await disable_append_only(conn, "audit_log")
    await conn.execute("UPDATE audit_log SET reason = 'edited' WHERE leaf_index = 4")

    await verify_entry(conn, 5, size, top)
    with pytest.raises(ValueError):
        await verify_entry(conn, 4, size, top)


async def test_full_check_reports_a_damaged_stored_node(conn):
    await fill(conn, 16)
    size, top = await checkpoint(conn)
    await disable_append_only(conn, "audit_nodes")
    await conn.execute("UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 1")

    with pytest.raises(ValueError):
        await verify_checkpoint(conn, size, top)


async def test_id_spelling_does_not_look_like_tampering(conn):
    await append_audit(conn, "ALLOW", "ok", agent_id="ABCDEF00-0000-4000-8000-000000000001")
    size, top = await checkpoint(conn)

    await verify_checkpoint(conn, size, top)


async def test_fractional_amount_is_refused(conn):
    with pytest.raises(TypeError):
        await append_audit(conn, "ALLOW", "ok", amount_paise=600000.0)
    assert await tree_size(conn) == 0


# --- signed checkpoints leave the database -------------------------------

@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


async def test_save_checkpoint_appends_signed_lines(conn, tmp_path, key):
    path = tmp_path / "checkpoints.jsonl"
    for n in (3, 1, 0, 13):
        await fill(conn, n)
        await save_checkpoint(conn, path, key)

    notes = read_checkpoints(path, key.public_key())
    assert notes == [(s, await root(conn, s)) for s in (3, 4, 4, 17)]


async def test_forged_checkpoint_is_rejected(conn, tmp_path, key):
    await fill(conn, 3)
    path = tmp_path / "checkpoints.jsonl"
    await save_checkpoint(conn, path, key)

    path.write_text(path.read_text().replace('"size":3', '"size":2'))

    with pytest.raises(ValueError):
        read_checkpoints(path, key.public_key())


@pytest.mark.parametrize("damage", [
    "UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 0",
    "UPDATE audit_log SET reason = 'edited' WHERE leaf_index = 10",
    "UPDATE audit_nodes SET hash = sha256('x') WHERE level = 3 AND idx = 1",
])
async def test_no_new_checkpoint_over_a_damaged_log(conn, tmp_path, key, damage):
    path = tmp_path / "checkpoints.jsonl"
    await fill(conn, 9)
    await save_checkpoint(conn, path, key)
    await fill(conn, 7)
    await disable_append_only(conn, "audit_log")
    await disable_append_only(conn, "audit_nodes")
    await conn.execute(damage)

    with pytest.raises(ValueError):
        await save_checkpoint(conn, path, key)
    assert len(path.read_text().splitlines()) == 1
