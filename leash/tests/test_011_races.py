# Requests that arrive at the same instant, each on its own connection.
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from app.gate.service import decide
from db import CONNECTION_KWARGS
from helpers import make_gate_world


@pytest.fixture
def world(conn):
    return make_gate_world(conn, approval_above_paise=1_000_000, total_cap_paise=1_500_000)


def at_the_same_time(world, requests):
    start = threading.Barrier(len(requests))

    def one(request):
        invoice, amount = request
        with psycopg.connect(os.environ["LEASH_TEST_DB"], **CONNECTION_KWARGS) as conn:
            start.wait(timeout=10)
            return decide(conn, world["agent"], world["group"], world["vendor"], invoice, amount, world["trusted"])

    with ThreadPoolExecutor(max_workers=len(requests)) as threads:
        return list(threads.map(one, requests))


def total(conn):
    return conn.execute("SELECT coalesce(sum(amount_paise), 0)::bigint AS total FROM payments").fetchone()["total"]


def test_requests_at_once_cannot_break_the_cap(conn, world):
    replies = at_the_same_time(world, [(f"INV-{n}", 1_000_000) for n in range(6)])

    assert sorted(r["status"] for r in replies) == ["allowed"] + ["refused"] * 5
    assert total(conn) == 1_000_000


def test_one_invoice_sent_many_times_at_once_is_paid_once(conn, world):
    replies = at_the_same_time(world, [("INV-1", 600_000)] * 6)

    assert {r["status"] for r in replies} == {"allowed"}
    assert len({r["payment_id"] for r in replies}) == 1
    assert total(conn) == 600_000
