from copy import deepcopy
from decimal import Decimal

from src.transform.sales import transform_snapshot
from src.validate.quality import format_inr, validate_source
from tests.test_sales_transform import valid_snapshot


def test_quality_report_reconciles_source_and_splits_demo_records():
    snapshot = valid_snapshot()
    non_demo = deepcopy(snapshot.orders[0])
    non_demo.update(
        id=2,
        invoice_number="RC/0002",
        order_date="2026-12-02 10:00:00",
    )
    snapshot.orders.append(non_demo)
    non_demo_item = deepcopy(snapshot.order_items[0])
    non_demo_item.update(id=2, order_id=2)
    snapshot.order_items.append(non_demo_item)

    report = validate_source(snapshot, transform_snapshot(snapshot))

    assert report["overall_status"] == "PASS"
    assert report["source_counts"] == {"orders": 2, "order_items": 2, "products": 1}
    assert report["demo_groups"]["demo"]["orders"] == 1
    assert report["demo_groups"]["non_demo"]["orders"] == 1
    assert report["demo_groups"]["demo"]["financials"]["order_total"] == Decimal("105.00")
    assert report["payments"]["Cash"]["non_demo_total"] == Decimal("105.00")
    assert all(check["status"] in ("PASS", "INFO") for check in report["checks"])


def test_quality_report_preserves_pos_sgst_residual_and_warns_on_independent_rounding():
    snapshot = valid_snapshot(invoice_number="RC/0001")
    snapshot.orders[0].update(sgst=2.49, total=104.99)
    snapshot.order_items[0].update(total=104.99, price=104.99)

    report = validate_source(snapshot, transform_snapshot(snapshot))
    checks = {check["name"]: check for check in report["checks"]}

    assert checks["sgst_matches_pos_residual"]["status"] == "PASS"
    assert checks["sgst_independent_rate_rounding"]["status"] == "WARN"
    assert "₹0.01" in checks["sgst_independent_rate_rounding"]["detail"]
    assert format_inr(abs(Decimal("0.01"))) == "₹0.01"
    assert report["overall_status"] == "WARN"


def test_quality_report_identifies_duplicate_invoices_and_rejected_records():
    snapshot = valid_snapshot()
    duplicate = deepcopy(snapshot.orders[0])
    duplicate["id"] = 2
    snapshot.orders.append(duplicate)

    result = transform_snapshot(snapshot)
    report = validate_source(snapshot, result)
    checks = {check["name"]: check for check in report["checks"]}

    assert checks["duplicate_invoice_numbers"]["status"] == "FAIL"
    assert checks["transformation_rejections"]["status"] == "FAIL"
    assert report["rejected_total"] > 0
    assert report["overall_status"] == "FAIL"


def test_format_inr_uses_rupee_and_two_decimal_places():
    assert format_inr(Decimal("1234.5")) == "₹1,234.50"
