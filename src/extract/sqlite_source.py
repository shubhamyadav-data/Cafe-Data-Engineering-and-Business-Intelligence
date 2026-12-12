import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote


@dataclass(frozen=True)
class SourceSnapshot:
    orders: list[dict[str, Any]]
    order_items: list[dict[str, Any]]
    products: list[dict[str, Any]]
    settings: dict[str, Any] = field(default_factory=dict)


def _read_table(connection: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    rows = connection.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def extract_snapshot(database_path: Path) -> SourceSnapshot:
    if not database_path.is_file():
        raise FileNotFoundError(f"POS SQLite database not found: {database_path}")

    uri_path = quote(str(database_path.resolve()).replace("\\", "/"), safe="/:")
    connection = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA query_only = ON")
        connection.execute("BEGIN")
        orders = _read_table(connection, "orders")
        order_items = _read_table(connection, "order_items")
        products = _read_table(connection, "products")
        settings = dict(
            connection.execute(
                """
                SELECT key, value
                FROM settings
                WHERE key IN ('CGST_RATE', 'SGST_RATE')
                """
            ).fetchall()
        )
        return SourceSnapshot(
            orders=orders,
            order_items=order_items,
            products=products,
            settings=settings,
        )
    finally:
        connection.close()
