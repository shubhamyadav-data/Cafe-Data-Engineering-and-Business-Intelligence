from copy import deepcopy
from decimal import Decimal

from src.transform.sales import transform_snapshot
from src.validate.warehouse import (
    WAREHOUSE_TABLES,
    WarehouseSnapshot,
    assess_incremental_state,
    compare_source_to_warehouse,
    inspect_warehouse,
)
from tests.test_sales_transform import valid_snapshot


def test_incremental_assessment_covers_first_load_rerun_and_new_rows():
    assert assess_incremental_state(set(), set(), set(), set(), 0, None)["status"] == "NOT_LOADED"

    first_load = assess_incremental_state({1}, {1}, {1}, {1}, 1, 1)
    assert first_load["status"] == "IN_SYNC"

    rerun = assess_incremental_state({1}, {1}, {1}, {1}, 1, 1)
    assert rerun["status"] == "IN_SYNC"
    assert rerun["source_orders_missing_in_warehouse"] == 0

    new_order = assess_incremental_state({1, 2}, {1, 2}, {1}, {1}, 2, 1)
    assert new_order["status"] == "PENDING_NEW_ORDERS"
    assert new_order["source_orders_missing_in_warehouse"] == 1


def test_incremental_assessment_flags_source_corrections_and_deletions():
    changed = assess_incremental_state(
        {1}, {1}, {1}, {1}, 1, 1, changed_order_count=1
    )
    removed = assess_incremental_state({1}, {1}, {1, 2}, {1}, 1, 1)
    regression = assess_incremental_state({1}, {1}, {1}, {1}, 1, 2)

    assert changed["status"] == "SOURCE_ROWS_CHANGED"
    assert removed["status"] == "SOURCE_ROWS_REMOVED"
    assert regression["status"] == "SOURCE_REGRESSION"


def test_empty_warehouse_is_reported_as_not_loaded_not_as_source_mismatch():
    snapshot = valid_snapshot()
    transformed = transform_snapshot(snapshot)
    warehouse = WarehouseSnapshot(
        table_counts={table: 0 for table in WAREHOUSE_TABLES},
        relationship_violations={
            "orders_without_date": 0,
            "orders_without_payment_method": 0,
            "orders_without_order_type": 0,
            "sales_without_order": 0,
            "sales_without_product": 0,
        },
        audit_status_counts={},
        watermark_order_id=None,
        order_rows=[],
        item_rows=[],
        product_rows=[],
    )

    report = compare_source_to_warehouse(snapshot, transformed, warehouse)

    assert report["status"] == "NOT_LOADED"
    assert report["incremental"]["source_orders_missing_in_warehouse"] == 1
    assert report["table_count_mismatches"] == {}


def test_source_warehouse_comparison_detects_changed_values_for_manual_reconciliation():
    snapshot = valid_snapshot()
    transformed = transform_snapshot(snapshot)
    order = deepcopy(transformed.orders[0])
    order["total_amount"] = Decimal("106.00")
    item = {
        key: value
        for key, value in transformed.items[0].items()
    }
    product = deepcopy(transformed.products[0])
    counts = {table: 0 for table in WAREHOUSE_TABLES}
    counts.update(
        dim_date=1,
        dim_product=1,
        dim_payment_method=1,
        dim_order_type=1,
        fact_orders=1,
        fact_sales=1,
    )
    warehouse = WarehouseSnapshot(
        table_counts=counts,
        relationship_violations={
            "orders_without_date": 0,
            "orders_without_payment_method": 0,
            "orders_without_order_type": 0,
            "sales_without_order": 0,
            "sales_without_product": 0,
        },
        audit_status_counts={"SUCCESS": 1},
        watermark_order_id=1,
        order_rows=[order],
        item_rows=[item],
        product_rows=[product],
    )

    report = compare_source_to_warehouse(snapshot, transformed, warehouse)

    assert report["status"] == "FAIL"
    assert report["incremental"]["status"] == "SOURCE_ROWS_CHANGED"
    assert report["source_warehouse_differences"]["orders_with_changed_values"] == 1


def test_warehouse_inspection_sets_read_only_before_selects(monkeypatch):
    executed = []

    class FakeCursor:
        description = None
        query = ""

        def execute(self, query):
            executed.append(query.strip())
            self.query = query.strip()
            self.description = []

        def fetchone(self):
            if self.query.startswith("SELECT last_order_id"):
                return None
            return (0,)

        def fetchall(self):
            return []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return FakeCursorContext()

    class FakeCursorContext(FakeCursor):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("src.validate.warehouse.get_connection", FakeConnection)

    result = inspect_warehouse()

    assert executed[0] == "SET TRANSACTION READ ONLY"
    assert all(query.startswith(("SET TRANSACTION READ ONLY", "SELECT")) for query in executed)
    assert result.table_counts == {table: 0 for table in WAREHOUSE_TABLES}
