import json
import logging
from datetime import datetime
from typing import Any
from uuid import UUID

from src.database.postgres import apply_ddl, get_connection
from src.transform.sales import TransformResult


logger = logging.getLogger(__name__)


def _insert_audit_start(
    run_id: UUID,
    started_at: datetime,
    result: TransformResult,
) -> None:
    extracted_count = sum(result.source_counts.values())
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO roddy.etl_audit_log (
                    run_id, phase, status, started_at, extracted_count
                )
                VALUES (%s, 'sqlite_to_warehouse', 'RUNNING', %s, %s)
                """,
                (run_id, started_at, extracted_count),
            )


def _insert_dimensions(cursor: Any, result: TransformResult) -> dict[str, Any]:
    inserted_count = 0
    for row in result.dates:
        cursor.execute(
            """
            INSERT INTO roddy.dim_date (
                date_key, date_value, day_number, month_number, month_name,
                quarter_number, year_number, weekday_name, is_weekend
            )
            VALUES (
                %(date_key)s, %(date_value)s, %(day_number)s, %(month_number)s,
                %(month_name)s, %(quarter_number)s, %(year_number)s,
                %(weekday_name)s, %(is_weekend)s
            )
            ON CONFLICT (date_key) DO NOTHING
            """,
            row,
        )
        inserted_count += cursor.rowcount

    for product in result.products:
        cursor.execute(
            """
            INSERT INTO roddy.dim_product (
                source_product_id, product_name, category, current_price, active
            )
            VALUES (
                %(source_product_id)s, %(product_name)s, %(category)s,
                %(current_price)s, %(active)s
            )
            ON CONFLICT (source_product_id) DO NOTHING
            """,
            product,
        )
        inserted_count += cursor.rowcount

    for payment_method in result.payment_methods:
        cursor.execute(
            """
            INSERT INTO roddy.dim_payment_method (payment_method)
            VALUES (%s)
            ON CONFLICT (payment_method) DO NOTHING
            """,
            (payment_method,),
        )
        inserted_count += cursor.rowcount

    for order_type in result.order_types:
        cursor.execute(
            """
            INSERT INTO roddy.dim_order_type (order_type)
            VALUES (%s)
            ON CONFLICT (order_type) DO NOTHING
            """,
            (order_type,),
        )
        inserted_count += cursor.rowcount

    cursor.execute("SELECT date_key, date_value FROM roddy.dim_date")
    date_keys = {
        row[1].strftime("%Y-%m-%d"): row[0]
        for row in cursor.fetchall()
    }
    cursor.execute("SELECT source_product_id, product_key FROM roddy.dim_product")
    product_keys = dict(cursor.fetchall())
    cursor.execute("SELECT payment_method, payment_key FROM roddy.dim_payment_method")
    payment_keys = dict(cursor.fetchall())
    cursor.execute("SELECT order_type, order_type_key FROM roddy.dim_order_type")
    order_type_keys = dict(cursor.fetchall())
    return {
        "date": date_keys,
        "product": product_keys,
        "payment": payment_keys,
        "order_type": order_type_keys,
        "inserted_count": inserted_count,
    }


def _load_facts(
    cursor: Any,
    result: TransformResult,
    keys: dict[str, dict[Any, Any]],
) -> int:
    inserted_count = 0
    for order in result.orders:
        cursor.execute(
            """
            INSERT INTO roddy.fact_orders (
                source_order_id, invoice_number, date_key, payment_key,
                order_type_key, subtotal, discount_amount, cgst_amount,
                sgst_amount, round_off, total_amount, gst_inclusive,
                source_order_timestamp, is_demo
            )
            VALUES (
                %(source_order_id)s, %(invoice_number)s, %(date_key)s,
                %(payment_key)s, %(order_type_key)s, %(subtotal)s,
                %(discount_amount)s, %(cgst_amount)s, %(sgst_amount)s,
                %(round_off)s, %(total_amount)s, %(gst_inclusive)s,
                %(source_order_timestamp)s, %(is_demo)s
            )
            ON CONFLICT (source_order_id) DO NOTHING
            """,
            {
                **order,
                "payment_key": keys["payment"][order["payment_method"]],
                "order_type_key": keys["order_type"][order["order_type"]],
            },
        )
        inserted_count += cursor.rowcount

    for item in result.items:
        cursor.execute(
            """
            INSERT INTO roddy.fact_sales (
                source_item_id, source_order_id, product_key, quantity,
                unit_price, line_total, taxable_amount, source_product_name
            )
            VALUES (
                %(source_item_id)s, %(source_order_id)s, %(product_key)s,
                %(quantity)s, %(unit_price)s, %(line_total)s,
                %(taxable_amount)s, %(source_product_name)s
            )
            ON CONFLICT (source_item_id) DO NOTHING
            """,
            {
                **item,
                "product_key": keys["product"][item["source_product_id"]],
            },
        )
        inserted_count += cursor.rowcount
    return inserted_count


def _write_rejects(cursor: Any, run_id: UUID, rejects: list[dict[str, Any]]) -> None:
    for reject in rejects:
        cursor.execute(
            """
            INSERT INTO roddy.etl_rejects (
                run_id, source_table, source_id, reason, payload
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                run_id,
                reject["source_table"],
                reject["source_id"],
                reject["reason"],
                None,
            ),
        )


def _target_drift(cursor: Any, result: TransformResult) -> dict[str, int]:
    source_order_ids = {row["source_order_id"] for row in result.orders}
    source_item_ids = {row["source_item_id"] for row in result.items}
    cursor.execute("SELECT source_order_id FROM roddy.fact_orders")
    target_order_ids = {row[0] for row in cursor.fetchall()}
    cursor.execute("SELECT source_item_id FROM roddy.fact_sales")
    target_item_ids = {row[0] for row in cursor.fetchall()}
    return {
        "target_only_orders": len(target_order_ids - source_order_ids),
        "target_only_items": len(target_item_ids - source_item_ids),
    }


def _finish_audit(
    run_id: UUID,
    finished_at: datetime,
    status: str,
    loaded_count: int,
    rejected_count: int,
    message: str | None,
) -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE roddy.etl_audit_log
                SET status = %s, finished_at = %s, loaded_count = %s,
                    rejected_count = %s, message = %s
                WHERE run_id = %s AND phase = 'sqlite_to_warehouse'
                """,
                (status, finished_at, loaded_count, rejected_count, message, run_id),
            )


def load_snapshot(result: TransformResult, run_id: UUID, started_at: datetime) -> None:
    apply_ddl()
    _insert_audit_start(run_id, started_at, result)
    rejected_count = len(result.rejects)
    loaded_count = 0
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                keys = _insert_dimensions(cursor, result)
                transaction_loaded_count = (
                    keys["inserted_count"] + _load_facts(cursor, result, keys)
                )
                _write_rejects(cursor, run_id, result.rejects)
                cursor.execute(
                    """
                    INSERT INTO roddy.etl_watermark (
                        source_name, last_order_id, last_order_timestamp
                    )
                    VALUES ('roddy_cafe_sqlite', %s, %s)
                    ON CONFLICT (source_name) DO UPDATE SET
                        last_order_id = GREATEST(
                            roddy.etl_watermark.last_order_id,
                            EXCLUDED.last_order_id
                        ),
                        last_order_timestamp = GREATEST(
                            roddy.etl_watermark.last_order_timestamp,
                            EXCLUDED.last_order_timestamp
                        ),
                        updated_at = now()
                    """,
                    (
                        result.watermark_order_id,
                        max(
                            (row["source_order_timestamp"] for row in result.orders),
                            default=None,
                        ),
                    ),
                )
                drift = _target_drift(cursor, result)
        loaded_count = transaction_loaded_count
        if drift["target_only_orders"] or drift["target_only_items"]:
            rejected_count += drift["target_only_orders"] + drift["target_only_items"]
        status = "PARTIAL" if rejected_count else "SUCCESS"
        message = json.dumps(drift, sort_keys=True) if any(drift.values()) else None
        _finish_audit(
            run_id,
            datetime.now(),
            status,
            loaded_count,
            rejected_count,
            message,
        )
        logger.info(
            "ETL run %s completed with status %s; loaded=%d rejected=%d",
            run_id,
            status,
            loaded_count,
            rejected_count,
        )
    except Exception as error:
        _finish_audit(
            run_id,
            datetime.now(),
            "FAILED",
            loaded_count,
            rejected_count,
            type(error).__name__,
        )
        logger.error("ETL run %s failed (%s)", run_id, type(error).__name__)
        raise
