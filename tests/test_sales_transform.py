from datetime import datetime
from decimal import Decimal

from src.extract.sqlite_source import SourceSnapshot
from src.transform.sales import transform_snapshot


def valid_snapshot(invoice_number="DEMO/0001"):
    return SourceSnapshot(
        products=[
            {
                "id": 1,
                "name": "Coffee",
                "category": "Hot Brews",
                "price": 105.0,
                "active": 1,
            }
        ],
        orders=[
            {
                "id": 1,
                "invoice_number": invoice_number,
                "order_date": "2026-12-01 10:00:00",
                "order_type": "Takeaway",
                "subtotal": 100.0,
                "discount": 0.0,
                "cgst": 2.5,
                "sgst": 2.5,
                "round_off": 0.0,
                "total": 105.0,
                "payment_method": "Cash",
                "gst_inclusive": 1,
            }
        ],
        order_items=[
            {
                "id": 1,
                "order_id": 1,
                "product_id": 1,
                "product_name": "Coffee (bill snapshot)",
                "quantity": 1,
                "price": 105.0,
                "total": 105.0,
                "taxable_total": 100.0,
            }
        ],
        settings={"CGST_RATE": 2.5, "SGST_RATE": 2.5},
    )


def test_transform_preserves_order_and_item_grains_and_demo_flag():
    result = transform_snapshot(valid_snapshot())

    assert result.transformed_counts == {"products": 1, "orders": 1, "order_items": 1}
    assert result.rejects == []
    assert result.orders[0]["is_demo"] is True
    assert result.orders[0]["date_key"] == 20261201
    assert result.orders[0]["subtotal"] == Decimal("100.00")
    assert result.items[0]["line_total"] == Decimal("105.00")
    assert result.items[0]["taxable_amount"] == Decimal("100.00")
    assert result.items[0]["source_product_name"] == "Coffee (bill snapshot)"
    assert result.orders[0]["source_order_timestamp"] == datetime(2026, 12, 1, 10, 0)
    assert result.dates[0]["date_key"] == 20261201


def test_transform_rejects_invalid_quantity_and_its_order():
    snapshot = valid_snapshot(invoice_number="RC/0001")
    snapshot.order_items[0]["quantity"] = 0

    result = transform_snapshot(snapshot)

    assert result.transformed_counts["orders"] == 0
    assert result.transformed_counts["order_items"] == 0
    assert result.reject_counts == {"order_items": 1, "orders": 1}


def test_transform_rejects_financially_unreconciled_order():
    snapshot = valid_snapshot(invoice_number="RC/0002")
    snapshot.orders[0]["total"] = 106.0

    result = transform_snapshot(snapshot)

    assert result.transformed_counts["orders"] == 0
    assert result.transformed_counts["order_items"] == 0
    assert result.reject_counts == {"orders": 1}


def test_transform_falls_back_to_line_total_for_legacy_null_taxable_value():
    snapshot = valid_snapshot(invoice_number="RC/0003")
    snapshot.order_items[0]["taxable_total"] = None
    snapshot.orders[0]["subtotal"] = 105.0
    snapshot.orders[0]["cgst"] = 0.0
    snapshot.orders[0]["sgst"] = 0.0

    result = transform_snapshot(snapshot)

    assert result.rejects == []
    assert result.items[0]["taxable_amount"] == Decimal("105.00")
