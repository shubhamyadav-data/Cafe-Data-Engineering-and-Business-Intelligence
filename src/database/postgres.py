from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg import Connection

from src.config import DatabaseConfig


DDL_PATH = (
    Path(__file__).resolve().parents[2]
    / "sql"
    / "ddl"
    / "001_analytics_schema.sql"
)


@contextmanager
def get_connection() -> Iterator[Connection]:
    config = DatabaseConfig.from_env()
    with psycopg.connect(
        host=config.host,
        port=config.port,
        dbname=config.name,
        user=config.user,
        password=config.password,
        sslmode=config.sslmode,
        connect_timeout=10,
    ) as connection:
        yield connection


def test_connection() -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()


def apply_ddl(ddl_path: Path = DDL_PATH) -> None:
    if not ddl_path.is_file():
        raise FileNotFoundError(f"DDL file not found: {ddl_path}")

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(ddl_path.read_text(encoding="utf-8"))
