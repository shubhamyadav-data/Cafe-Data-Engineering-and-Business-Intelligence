from dataclasses import replace
from datetime import date

from src.load import warehouse as loader
from src.transform.sales import transform_snapshot
from tests.test_sales_transform import valid_snapshot


def test_load_is_insert_only_and_audits_rejects_with_sanitized_reason(monkeypatch):
    transformed = transform_snapshot(valid_snapshot())
    result = replace(
        transformed,
        rejects=[
            {
                "source_table": "order_items",
                "source_id": "2",
                "reason": "quantity must be a positive integer",
            }
        ],
        reject_counts={"order_items": 1},
    )
    executed = []

    class FakeCursor:
        rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=None):
            self.query = query.strip()
            executed.append((self.query, params))

        def fetchall(self):
            if self.query.startswith("SELECT date_key, date_value"):
                return [(20261201, date(2026, 12, 1))]
            if self.query.startswith("SELECT source_product_id, product_key"):
                return [(1, 10)]
            if self.query.startswith("SELECT payment_method, payment_key"):
                return [("Cash", 20)]
            if self.query.startswith("SELECT order_type, order_type_key"):
                return [("Takeaway", 30)]
            if self.query.startswith("SELECT source_order_id FROM"):
                return [(1,)]
            if self.query.startswith("SELECT source_item_id FROM"):
                return [(1,)]
            return []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return FakeCursor()

    monkeypatch.setattr(loader, "apply_ddl", lambda: None)
    monkeypatch.setattr(loader, "get_connection", FakeConnection)

    loader.load_snapshot(result, loader.UUID(int=1), result.orders[0]["source_order_timestamp"])

    sql = [query for query, _params in executed]
    assert any("INSERT INTO roddy.fact_orders" in query and "ON CONFLICT (source_order_id) DO NOTHING" in query for query in sql)
    assert any("INSERT INTO roddy.fact_sales" in query and "ON CONFLICT (source_item_id) DO NOTHING" in query for query in sql)
    assert any("GREATEST(" in query and "roddy.etl_watermark" in query for query in sql)
    assert not any(query.startswith("UPDATE roddy.fact_") or query.startswith("DELETE") for query in sql)
    reject_params = next(
        params for query, params in executed
        if query.startswith("INSERT INTO roddy.etl_rejects")
    )
    assert reject_params[2:4] == ("2", "quantity must be a positive integer")
    assert reject_params[4] is None
    assert any(
        query.startswith("INSERT INTO roddy.etl_audit_log")
        and "'RUNNING'" in query
        for query in sql
    )
    assert any(
        query.startswith("UPDATE roddy.etl_audit_log")
        and params[0] == "PARTIAL"
        for query, params in executed
    )
