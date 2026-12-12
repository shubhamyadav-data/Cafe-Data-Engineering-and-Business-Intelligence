from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from src.database.postgres import get_connection
from src.extract.sqlite_source import SourceSnapshot
from src.transform.sales import TransformResult


WAREHOUSE_TABLES = (
    "dim_date",
    "dim_product",
    "dim_payment_method",
    "dim_order_type",
    "fact_orders",
    "fact_sales",
    "etl_audit_log",
    "etl_rejects",
    "etl_watermark",
)


@dataclass(frozen=True)
class WarehouseSnapshot:
    table_counts: dict[str, int]
    relationship_violations: dict[str, int]
    audit_status_counts: dict[str, int]
    watermark_order_id: int | None
    order_rows: list[dict[str, Any]]
    item_rows: list[dict[str, Any]]
    product_rows: list[dict[str, Any]]


def _rows_as_dicts(cursor: Any) -> list[dict[str, Any]]:
    names = [
        column.name if hasattr(column, "name") else column[0]
        for column in cursor.description
    ]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def inspect_warehouse() -> WarehouseSnapshot:
    """Read warehouse state only; no DDL, writes, or migration checks are performed."""
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            table_counts: dict[str, int] = {}
            for table in WAREHOUSE_TABLES:
                cursor.execute(f"SELECT COUNT(*) FROM roddy.{table}")
                table_counts[table] = int(cursor.fetchone()[0])

            relationship_queries = {
                "orders_without_date": """
                    SELECT COUNT(*) FROM roddy.fact_orders o
                    LEFT JOIN roddy.dim_date d ON d.date_key = o.date_key
                    WHERE d.date_key IS NULL
                """,
                "orders_without_payment_method": """
                    SELECT COUNT(*) FROM roddy.fact_orders o
                    LEFT JOIN roddy.dim_payment_method p ON p.payment_key = o.payment_key
                    WHERE p.payment_key IS NULL
                """,
                "orders_without_order_type": """
                    SELECT COUNT(*) FROM roddy.fact_orders o
                    LEFT JOIN roddy.dim_order_type t ON t.order_type_key = o.order_type_key
                    WHERE t.order_type_key IS NULL
                """,
                "sales_without_order": """
                    SELECT COUNT(*) FROM roddy.fact_sales s
                    LEFT JOIN roddy.fact_orders o ON o.source_order_id = s.source_order_id
                    WHERE o.source_order_id IS NULL
                """,
                "sales_without_product": """
                    SELECT COUNT(*) FROM roddy.fact_sales s
                    LEFT JOIN roddy.dim_product p ON p.product_key = s.product_key
                    WHERE p.product_key IS NULL
                """,
            }
            relationship_violations: dict[str, int] = {}
            for name, query in relationship_queries.items():
                cursor.execute(query)
                relationship_violations[name] = int(cursor.fetchone()[0])

            cursor.execute(
                """
                SELECT status, COUNT(*)
                FROM roddy.etl_audit_log
                GROUP BY status
                """
            )
            audit_status_counts = {
                str(status): int(count) for status, count in cursor.fetchall()
            }

            cursor.execute(
                """
                SELECT last_order_id
                FROM roddy.etl_watermark
                WHERE source_name = 'roddy_cafe_sqlite'
                """
            )
            watermark_row = cursor.fetchone()
            watermark_order_id = None if watermark_row is None else int(watermark_row[0])

            cursor.execute(
                """
                SELECT o.source_order_id, o.invoice_number, o.date_key,
                       p.payment_method, t.order_type, o.subtotal,
                       o.discount_amount, o.cgst_amount, o.sgst_amount,
                       o.round_off, o.total_amount, o.gst_inclusive,
                       o.source_order_timestamp, o.is_demo
                FROM roddy.fact_orders o
                JOIN roddy.dim_payment_method p ON p.payment_key = o.payment_key
                JOIN roddy.dim_order_type t ON t.order_type_key = o.order_type_key
                """
            )
            order_rows = _rows_as_dicts(cursor)

            cursor.execute(
                """
                SELECT s.source_item_id, s.source_order_id, p.source_product_id,
                       s.source_product_name, s.quantity, s.unit_price,
                       s.line_total, s.taxable_amount
                FROM roddy.fact_sales s
                JOIN roddy.dim_product p ON p.product_key = s.product_key
                """
            )
            item_rows = _rows_as_dicts(cursor)

            cursor.execute(
                """
                SELECT source_product_id, product_name, category, current_price, active
                FROM roddy.dim_product
                """
            )
            product_rows = _rows_as_dicts(cursor)

    return WarehouseSnapshot(
        table_counts=table_counts,
        relationship_violations=relationship_violations,
        audit_status_counts=audit_status_counts,
        watermark_order_id=watermark_order_id,
        order_rows=order_rows,
        item_rows=item_rows,
        product_rows=product_rows,
    )


def _normalize(value: Any) -> Any:
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"))
    return value


def _changed_ids(
    expected_rows: list[dict[str, Any]],
    actual_rows: list[dict[str, Any]],
    id_field: str,
    fields: tuple[str, ...],
) -> tuple[set[Any], set[Any], set[Any]]:
    expected = {row[id_field]: row for row in expected_rows}
    actual = {row[id_field]: row for row in actual_rows}
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = {
        row_id
        for row_id in expected.keys() & actual.keys()
        if any(
            _normalize(expected[row_id].get(field))
            != _normalize(actual[row_id].get(field))
            for field in fields
        )
    }
    return missing, extra, changed


def assess_incremental_state(
    source_order_ids: set[int],
    source_item_ids: set[int],
    warehouse_order_ids: set[int],
    warehouse_item_ids: set[int],
    source_max_order_id: int,
    watermark_order_id: int | None,
    changed_order_count: int = 0,
    changed_item_count: int = 0,
) -> dict[str, Any]:
    missing_orders = source_order_ids - warehouse_order_ids
    missing_items = source_item_ids - warehouse_item_ids
    extra_orders = warehouse_order_ids - source_order_ids
    extra_items = warehouse_item_ids - source_item_ids

    if not warehouse_order_ids and not warehouse_item_ids:
        status = "NOT_LOADED"
    elif changed_order_count or changed_item_count:
        status = "SOURCE_ROWS_CHANGED"
    elif extra_orders or extra_items:
        status = "SOURCE_ROWS_REMOVED"
    elif watermark_order_id is None:
        status = "MISSING_WATERMARK"
    elif watermark_order_id > source_max_order_id:
        status = "SOURCE_REGRESSION"
    elif missing_orders or missing_items:
        status = (
            "PENDING_NEW_ORDERS"
            if source_max_order_id > watermark_order_id
            else "WAREHOUSE_ROWS_MISSING"
        )
    elif watermark_order_id < source_max_order_id:
        status = "PENDING_NEW_ORDERS"
    else:
        status = "IN_SYNC"

    return {
        "status": status,
        "source_orders_missing_in_warehouse": len(missing_orders),
        "source_items_missing_in_warehouse": len(missing_items),
        "warehouse_orders_missing_in_source": len(extra_orders),
        "warehouse_items_missing_in_source": len(extra_items),
        "changed_orders": changed_order_count,
        "changed_items": changed_item_count,
        "source_max_order_id": source_max_order_id,
        "watermark_order_id": watermark_order_id,
    }


def compare_source_to_warehouse(
    snapshot: SourceSnapshot,
    transformed: TransformResult,
    warehouse: WarehouseSnapshot,
) -> dict[str, Any]:
    order_fields = (
        "invoice_number",
        "date_key",
        "payment_method",
        "order_type",
        "subtotal",
        "discount_amount",
        "cgst_amount",
        "sgst_amount",
        "round_off",
        "total_amount",
        "gst_inclusive",
        "source_order_timestamp",
        "is_demo",
    )
    item_fields = (
        "source_order_id",
        "source_product_id",
        "source_product_name",
        "quantity",
        "unit_price",
        "line_total",
        "taxable_amount",
    )
    product_fields = ("product_name", "category", "current_price", "active")

    missing_orders, extra_orders, changed_orders = _changed_ids(
        transformed.orders, warehouse.order_rows, "source_order_id", order_fields
    )
    missing_items, extra_items, changed_items = _changed_ids(
        transformed.items, warehouse.item_rows, "source_item_id", item_fields
    )
    missing_products, extra_products, changed_products = _changed_ids(
        transformed.products, warehouse.product_rows, "source_product_id", product_fields
    )

    incremental = assess_incremental_state(
        {row["source_order_id"] for row in transformed.orders},
        {row["source_item_id"] for row in transformed.items},
        {row["source_order_id"] for row in warehouse.order_rows},
        {row["source_item_id"] for row in warehouse.item_rows},
        transformed.watermark_order_id,
        warehouse.watermark_order_id,
        changed_order_count=len(changed_orders),
        changed_item_count=len(changed_items),
    )

    if incremental["status"] == "NOT_LOADED":
        overall = "NOT_LOADED"
    else:
        expected_dimension_counts = {
            "dim_date": len(transformed.dates),
            "dim_product": len(transformed.products),
            "dim_payment_method": len(transformed.payment_methods),
            "dim_order_type": len(transformed.order_types),
            "fact_orders": len(transformed.orders),
            "fact_sales": len(transformed.items),
        }
        count_mismatches = {
            table: {
                "expected": expected,
                "actual": warehouse.table_counts[table],
            }
            for table, expected in expected_dimension_counts.items()
            if warehouse.table_counts[table] != expected
        }
        mismatches = (
            missing_orders
            or extra_orders
            or changed_orders
            or missing_items
            or extra_items
            or changed_items
            or missing_products
            or extra_products
            or changed_products
            or count_mismatches
            or any(warehouse.relationship_violations.values())
            or warehouse.audit_status_counts.get("RUNNING", 0)
        )
        overall = "FAIL" if mismatches or incremental["status"] != "IN_SYNC" else "PASS"
        expected_counts = expected_dimension_counts
    if incremental["status"] == "NOT_LOADED":
        expected_counts = {
            "dim_date": len(transformed.dates),
            "dim_product": len(transformed.products),
            "dim_payment_method": len(transformed.payment_methods),
            "dim_order_type": len(transformed.order_types),
            "fact_orders": len(transformed.orders),
            "fact_sales": len(transformed.items),
        }
        count_mismatches = {}

    return {
        "status": overall,
        "source_counts": {
            "orders": len(snapshot.orders),
            "order_items": len(snapshot.order_items),
            "products": len(snapshot.products),
        },
        "transformed_counts": transformed.transformed_counts,
        "table_counts": warehouse.table_counts,
        "expected_fact_and_dimension_counts": expected_counts,
        "table_count_mismatches": count_mismatches,
        "relationship_violations": warehouse.relationship_violations,
        "audit_status_counts": warehouse.audit_status_counts,
        "incremental": incremental,
        "source_warehouse_differences": {
            "orders_missing_in_warehouse": len(missing_orders),
            "orders_only_in_warehouse": len(extra_orders),
            "orders_with_changed_values": len(changed_orders),
            "items_missing_in_warehouse": len(missing_items),
            "items_only_in_warehouse": len(extra_items),
            "items_with_changed_values": len(changed_items),
            "products_missing_in_warehouse": len(missing_products),
            "products_only_in_warehouse": len(extra_products),
            "products_with_changed_values": len(changed_products),
        },
    }
