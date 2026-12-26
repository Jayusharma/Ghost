"""Attacks on the audit log.

Each test asserts what a secure log should do. FAILED = the loophole is reproduced.
Tests named test_holds_* are controls and should pass.
"""
import json
import threading

import psycopg
import pytest
from helpers import make_payment

from app.audit import service as audit
from app.audit.service import (
    append_audit,
    checkpoint,
    mth,
    root,
    save_checkpoint,
    tree_size,
    verify_checkpoint,
)
from app.ledger.service import reserve, topup


def fill(conn, n, reason="paid"):
    for i in range(n):
        append_audit(conn, "ALLOW", f"{reason} {i}")


def triggers_off(conn):
    """What a database admin can do."""
    conn.execute("ALTER TABLE audit_log DISABLE TRIGGER ALL")
    conn.execute("ALTER TABLE audit_nodes DISABLE TRIGGER ALL")


def cut_log(conn, keep):
    """Drop every row from `keep` onwards, plus the nodes that covered them."""
    triggers_off(conn)
    conn.execute("DELETE FROM audit_log WHERE leaf_index >= %s", (keep,))
    conn.execute("DELETE FROM audit_nodes WHERE (idx + 1) * (1 << level) > %s", (keep,))


# --- checkpoints ---------------------------------------------------------

def test_c1_deleted_checkpoint_file_is_not_a_fresh_start(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 5)
    save_checkpoint(conn, path, key)

    cut_log(conn, 0)
    fill(conn, 5, "rewritten")
    path.unlink()

    with pytest.raises(ValueError):
        save_checkpoint(conn, path, key)


def test_c2_cutting_newest_lines_and_rows_is_noticed(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 5)
    save_checkpoint(conn, path, key)
    fill(conn, 3)
    save_checkpoint(conn, path, key)

    cut_log(conn, 5)  # no signing key needed
    path.write_text(path.read_text().splitlines()[0] + "\n")

    with pytest.raises(ValueError):
        save_checkpoint(conn, path, key)


def test_c3_old_line_copied_to_the_end_is_rejected(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 3)
    save_checkpoint(conn, path, key)
    fill(conn, 5)
    save_checkpoint(conn, path, key)

    first = path.read_text().splitlines()[0]
    with path.open("a") as f:  # no signing key needed
        f.write(first + "\n")

    cut_log(conn, 3)  # rows 3 to 7 are gone

    with pytest.raises(ValueError):
        save_checkpoint(conn, path, key)


def test_c4_no_new_checkpoint_over_an_edited_old_row(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 4)
    save_checkpoint(conn, path, key)

    triggers_off(conn)
    conn.execute("UPDATE audit_log SET reason = 'edited' WHERE leaf_index = 1")
    fill(conn, 1)

    with pytest.raises(ValueError):
        save_checkpoint(conn, path, key)


def test_c5_half_written_line_does_not_block_checkpoints_forever(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 3)
    save_checkpoint(conn, path, key)
    with path.open("a") as f:
        f.write('{"root":"ab')  # crash or full disk during write

    fill(conn, 1)
    save_checkpoint(conn, path, key)


def test_c6_checkpoint_names_the_log_it_belongs_to(conn, key, tmp_path):
    path = tmp_path / "cp.jsonl"
    fill(conn, 1)
    save_checkpoint(conn, path, key)

    assert "log_id" in json.loads(path.read_text())


# --- missing or false entries -------------------------------------------

def test_m1_a_refused_reserve_is_logged(conn):
    payment_id = make_payment(conn, amount=6_000_000)
    topup(conn, 5_000_000)

    with pytest.raises(psycopg.errors.CheckViolation):
        reserve(conn, payment_id)

    assert tree_size(conn) == 1


def test_m2_refusal_survives_the_callers_rollback(conn):
    with pytest.raises(RuntimeError):
        with conn.transaction():
            append_audit(conn, "REFUSE", "over limit")
            raise RuntimeError("payment refused, roll back")

    assert tree_size(conn) == 1


@pytest.mark.parametrize("reason", ["invoice \x00 text", "vendor \ud800"], ids=["nul", "surrogate"])
def test_m3_hostile_text_cannot_stop_a_row_being_written(conn, reason):
    append_audit(conn, "REFUSE", reason)

    assert tree_size(conn) == 1


RAW_INSERT = (
    "INSERT INTO audit_log (leaf_index, decision, reason, entry_hash) "
    "VALUES (%s, 'ALLOW', 'forged', sha256('junk'))"
)


def test_m4_row_with_a_wrong_hash_is_refused_by_the_database(conn):
    fill(conn, 2)

    with pytest.raises(psycopg.Error):
        conn.execute(RAW_INSERT, (2,))  # plain INSERT, no triggers touched


def test_m5_one_insert_cannot_brick_the_log(conn):
    fill(conn, 2)
    conn.execute(RAW_INSERT, (1002,))

    with pytest.raises(psycopg.errors.RaiseException):  # it cannot be removed normally
        conn.execute("DELETE FROM audit_log WHERE leaf_index = 1002")

    append_audit(conn, "REFUSE", "next real decision")


def test_m6_one_junk_node_cannot_brick_the_log(conn):
    conn.execute("INSERT INTO audit_nodes VALUES (1, 0, sha256('junk'))")

    fill(conn, 2)


def test_m7_held_lock_does_not_stall_appends(conn, connect):
    other = connect()
    other.execute("SELECT pg_advisory_lock(%s)", (audit.LOCK_KEY,))
    conn.execute("SET statement_timeout = '2s'")  # stands in for "waits forever"

    append_audit(conn, "ALLOW", "ok")


def test_m8_app_role_cannot_switch_off_the_triggers(conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("ALTER TABLE audit_log DISABLE TRIGGER ALL")


def test_m9_repeatable_read_caller_can_still_append(conn, connect):
    late = connect()
    late.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ

    with late.transaction():
        late.execute("SELECT count(*) FROM audit_log")  # snapshot taken here
        append_audit(conn, "ALLOW", "first")
        append_audit(late, "ALLOW", "second")


# --- what an outside auditor needs --------------------------------------

def test_a1_changed_row_id_is_noticed(conn):
    fill(conn, 3)
    size, top = checkpoint(conn)

    triggers_off(conn)
    conn.execute("UPDATE audit_log SET id = 999 WHERE leaf_index = 1")

    with pytest.raises(ValueError):
        verify_checkpoint(conn, size, top)


# --- controls: these should pass ----------------------------------------

def test_holds_tree_matches_from_scratch_at_every_size(conn):
    assert root(conn) == mth([])
    leaves = []
    for n in range(1, 66):
        append_audit(conn, "ALLOW", f"row {n}")
        leaves.append(bytes(conn.execute(
            "SELECT entry_hash FROM audit_log WHERE leaf_index = %s", (n - 1,)).fetchone()["entry_hash"]))
        assert root(conn) == mth(leaves), n


def test_holds_parallel_appends(conn, connect):
    workers = [connect() for _ in range(8)]
    errors = []

    def work(c):
        try:
            fill(c, 25)
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=work, args=(c,)) for c in workers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert tree_size(conn) == 200
    verify_checkpoint(conn, *checkpoint(conn))


def test_holds_crash_between_row_and_nodes(conn, connect, monkeypatch):
    fill(conn, 1)
    victim = connect()
    pid = victim.info.backend_pid

    def die(c, index, leaf):
        conn.execute("SELECT pg_terminate_backend(%s)", (pid,))
        c.execute("SELECT 1")

    monkeypatch.setattr(audit, "_add_nodes", die)
    with pytest.raises(psycopg.OperationalError):
        append_audit(victim, "ALLOW", "dies half way")
    monkeypatch.undo()

    assert tree_size(conn) == 1
    fill(conn, 1)
    verify_checkpoint(conn, *checkpoint(conn))
