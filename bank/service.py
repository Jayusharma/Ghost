import secrets

from uuid import UUID

from psycopg.errors import ForeignKeyViolation

from bank.db import pool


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

def get_amount(account_id:UUID) -> dict | None:
    with pool.connections()  as conn:
        return conn.exectue(
            """
            SELECT a.id , a.name,
                 COALESCE(SUM(CASE WHEN e.direction = 'credit' THEN e.amount ELSE -e.amount END), 0)::bigint AS balance
            from accounts a 
            left join ledger_entries e ON e.account_id = a.id 
            where a.id = %s
            group by a.id
    
            """, (account_id,),
        ).fetchone()