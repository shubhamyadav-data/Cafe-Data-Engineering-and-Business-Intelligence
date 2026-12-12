import sqlite3
from pathlib import Path

import pytest

from src.extract.sqlite_source import extract_snapshot


def create_source_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE products (
            id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL, active INTEGER
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY, invoice_number TEXT, order_date TEXT,
            order_type TEXT, subtotal REAL, discount REAL, cgst REAL, sgst REAL,
            round_off REAL, total REAL, payment_method TEXT, gst_inclusive INTEGER
        );
        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER,
            product_name TEXT, quantity INTEGER, price REAL, total REAL,
            taxable_total REAL
        );
        CREATE TABLE settings (key TEXT PRIMARY KEY, value REAL NOT NULL);
        INSERT INTO products VALUES (1, 'Coffee', 'Hot Brews', 105, 1);
        INSERT INTO orders VALUES
            (1, 'TEST/0001', '2026-12-01 10:00:00', 'Takeaway',
             100, 0, 2.5, 2.5, 0, 105, 'Cash', 1);
        INSERT INTO order_items VALUES
            (1, 1, 1, 'Coffee', 1, 105, 105, 100);
        INSERT INTO settings VALUES ('CGST_RATE', 2.5);
        INSERT INTO settings VALUES ('SGST_RATE', 2.5);
        """
    )
    connection.commit()
    connection.close()


def test_extraction_reads_existing_tables_without_writing(tmp_path):
    source_path = tmp_path / "source.db"
    create_source_database(source_path)
    before = source_path.read_bytes()

    snapshot = extract_snapshot(source_path)

    assert len(snapshot.orders) == 1
    assert len(snapshot.order_items) == 1
    assert len(snapshot.products) == 1
    assert snapshot.settings == {"CGST_RATE": 2.5, "SGST_RATE": 2.5}
    assert source_path.read_bytes() == before

    read_only = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        read_only.execute("INSERT INTO products VALUES (2, 'Tea', 'Hot Brews', 10, 1)")
    read_only.close()


def test_extraction_fails_clearly_for_missing_source(tmp_path):
    with pytest.raises(FileNotFoundError, match="POS SQLite database not found"):
        extract_snapshot(tmp_path / "missing.db")
