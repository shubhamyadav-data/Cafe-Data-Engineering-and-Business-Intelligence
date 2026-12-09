from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg import Connection

from src.config import DatabaseConfig


DDL_PATHS = (
    Path(__file__).resolve().parents[2] / "sql" / "ddl" / "001_analytics_schema.sql",
    Path(__file__).resolve().parents[2] / "sql" / "ddl" / "002_etl_fact_metadata.sql",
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


def apply_ddl(ddl_paths: tuple[Path, ...] = DDL_PATHS) -> None:
    missing = [path for path in ddl_paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"DDL file not found: {missing[0]}")

    with get_connection() as connection:
        with connection.cursor() as cursor:
            for ddl_path in ddl_paths:
                cursor.execute(ddl_path.read_text(encoding="utf-8"))
