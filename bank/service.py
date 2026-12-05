import secrets

from uuid import UUID

from psycopg.errors import ForeignKeyViolation

from bank.db import pool

class AccountNotFound(Exception):
    pass


class InsufficientFunds(Exception):
    pass


class IdempotencyMismatch(Exception):
    pass

def create_customer(name: str) -> dict:
    with pool.connection() as conn:
        return conn.execute(
            "INSERT INTO customers (name) VALUES (%s) RETURNING id, name, created_at",
            (name,),
        ).fetchone()


def list_customers(limit: int = 50) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, name, created_at FROM customers ORDER BY created_at DESC LIMIT %s",
            (limit,),
        ).fetchall()


def get_customer(customer_id: UUID) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, name, created_at FROM customers WHERE id = %s",
            (customer_id,),
        ).fetchone()


def create_account(customer_id: UUID) -> dict | None:
    number = "AC" + "".join(str(secrets.randbelow(10)) for _ in range(10))
    try:
        with pool.connection() as conn:
            return conn.execute(
                """
                INSERT INTO accounts (customer_id, account_number)
                VALUES (%s, %s)
                RETURNING id, customer_id, account_number, opened_at
                """,
                (customer_id, number),
            ).fetchone()
    except ForeignKeyViolation:
        return None

def get_account_detail(account_id: UUID) -> dict | None:
    with pool.connection() as conn:
        return conn.execute(
            """
            SELECT a.id AS account_id,
                    a.account_number,
                    c.name,
                    COALESCE(SUM(CASE WHEN e.direction = 'credit'
                                        THEN e.amount ELSE -e.amount END), 0)::bigint AS balance
                FROM accounts a
            JOIN customers c ON c.id = a.customer_id
            LEFT JOIN ledger_entries e ON e.account_id = a.id
            WHERE a.id = %s
            GROUP BY a.id, a.account_number, c.name
            """,
            (account_id,),
        ).fetchone()


def create_transfer(key: str, from_id: UUID, to_id: UUID, amount: int) -> dict:
    with pool.connection() as conn:
        # 1. claim the key
        row = conn.execute(
            """
            INSERT INTO transfers (idempotency_key) VALUES (%s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id, status, created_at
            """,
            (key,),
        ).fetchone()
        if row is None:
            return _replay(conn, key, from_id, to_id, amount)

        # 2. lock the payer, check the payee exists
        src = conn.execute(
            "SELECT id, allow_overdraft FROM accounts WHERE id = %s FOR NO KEY UPDATE",
            (from_id,),
        ).fetchone()
        dst = conn.execute("SELECT id FROM accounts WHERE id = %s", (to_id,)).fetchone()
        if src is None or dst is None:
            raise AccountNotFound

        # 3. overdraft check
        if not src["allow_overdraft"]:
            balance = conn.execute(
                """
                SELECT COALESCE(SUM(CASE WHEN direction = 'credit'
                                         THEN amount ELSE -amount END), 0)::bigint AS balance
                FROM ledger_entries WHERE account_id = %s
                """,
                (from_id,),
            ).fetchone()["balance"]
            if balance < amount:
                raise InsufficientFunds

        # 4. the two entries
        conn.execute(
            """
            INSERT INTO ledger_entries (transfer_id, account_id, amount, direction)
            VALUES (%s, %s, %s, 'debit'), (%s, %s, %s, 'credit')
            """,
            (row["id"], from_id, amount, row["id"], to_id, amount),
        )
        return {
            "id": row["id"], "idempotency_key": key, "status": row["status"],
            "from_account_id": from_id, "to_account_id": to_id,
            "amount": amount, "created_at": row["created_at"], "replayed": False,
        }


def _replay(conn, key: str, from_id: UUID, to_id: UUID, amount: int) -> dict:
    rows = conn.execute(
        """
        SELECT t.id, t.status, t.created_at, e.account_id, e.amount, e.direction
        FROM transfers t JOIN ledger_entries e ON e.transfer_id = t.id
        WHERE t.idempotency_key = %s
        """,
        (key,),
    ).fetchall()
    debit = next((r for r in rows if r["direction"] == "debit"), None)
    credit = next((r for r in rows if r["direction"] == "credit"), None)
    if (debit is None or credit is None or debit["account_id"] != from_id
            or credit["account_id"] != to_id or debit["amount"] != amount):
        raise IdempotencyMismatch
    return {
        "id": debit["id"], "idempotency_key": key, "status": debit["status"],
        "from_account_id": from_id, "to_account_id": to_id,
        "amount": amount, "created_at": debit["created_at"], "replayed": True,
    }