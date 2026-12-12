from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from src.extract.sqlite_source import SourceSnapshot
from src.transform.sales import TransformResult


CENT = Decimal("0.01")
TOLERANCE = CENT


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def format_inr(value: Decimal | int | float) -> str:
    amount = _decimal(value)
    if amount is None:
        raise ValueError("Cannot format a non-numeric amount as INR")
    return f"₹{amount:,.2f}"


def _duplicate_count(values: list[Any]) -> int:
    duplicates = Counter(value for value in values if value is not None)
    return sum(count - 1 for count in duplicates.values() if count > 1)


def _required_missing(row: dict[str, Any], fields: tuple[str, ...]) -> bool:
    return any(row.get(field) is None or not str(row[field]).strip() for field in fields)


def _add_check(checks: list[dict[str, Any]], name: str, failures: int, detail: str) -> None:
    checks.append(
        {
            "name": name,
            "status": "PASS" if failures == 0 else "FAIL",
            "failures": failures,
            "detail": detail,
        }
    )


def validate_source(
    snapshot: SourceSnapshot,
    transformed: TransformResult,
) -> dict[str, Any]:
    orders = snapshot.orders
    items = snapshot.order_items
    products = snapshot.products
    checks: list[dict[str, Any]] = []

    order_ids = [row.get("id") for row in orders]
    item_ids = [row.get("id") for row in items]
    product_ids = [row.get("id") for row in products]
    invoices = [row.get("invoice_number") for row in orders]
    valid_order_ids = {value for value in order_ids if value is not None}
    valid_product_ids = {value for value in product_ids if value is not None}

    _add_check(checks, "duplicate_order_ids", _duplicate_count(order_ids), "Source orders must have unique IDs.")
    _add_check(checks, "duplicate_invoice_numbers", _duplicate_count(invoices), "Invoice numbers must be unique.")
    _add_check(checks, "duplicate_item_ids", _duplicate_count(item_ids), "Order-item IDs must be unique.")
    _add_check(checks, "duplicate_product_ids", _duplicate_count(product_ids), "Product IDs must be unique.")

    missing_orders = sum(
        _required_missing(row, ("id", "invoice_number", "order_date", "order_type", "payment_method"))
        for row in orders
    )
    missing_items = sum(
        _required_missing(row, ("id", "order_id", "product_id", "product_name", "quantity"))
        for row in items
    )
    missing_products = sum(
        _required_missing(row, ("id", "name", "category", "price"))
        for row in products
    )
    _add_check(checks, "missing_required_order_fields", missing_orders, "Required order identifiers and labels must be present.")
    _add_check(checks, "missing_required_item_fields", missing_items, "Required item and reference fields must be present.")
    _add_check(checks, "missing_required_product_fields", missing_products, "Required product fields must be present.")

    invalid_timestamps = 0
    for row in orders:
        try:
            timestamp = datetime.fromisoformat(str(row.get("order_date")))
            invalid_timestamps += timestamp.tzinfo is not None
        except (TypeError, ValueError):
            invalid_timestamps += 1
    _add_check(checks, "invalid_order_timestamps", invalid_timestamps, "POS timestamps must parse and remain local wall time.")

    invalid_quantities = 0
    for row in items:
        quantity = row.get("quantity")
        try:
            invalid_quantities += (
                isinstance(quantity, bool)
                or int(quantity) != quantity
                or int(quantity) <= 0
            )
        except (TypeError, ValueError, OverflowError):
            invalid_quantities += 1
    _add_check(checks, "invalid_quantities", invalid_quantities, "Order-item quantities must be positive integers.")

    invalid_money_rows = 0
    order_money_fields = ("subtotal", "discount", "cgst", "sgst", "round_off", "total")
    for record in orders:
        values = [_decimal(record.get(field)) for field in order_money_fields]
        if any(value is None for value in values):
            invalid_money_rows += 1
        elif any(
            value < 0
            for field, value in zip(order_money_fields, values)
            if field != "round_off"
        ):
            invalid_money_rows += 1
    for record in items:
        values = [_decimal(record.get(field)) for field in ("price", "total")]
        taxable = record.get("taxable_total")
        if taxable is not None:
            values.append(_decimal(taxable))
        if any(value is None for value in values) or any(value < 0 for value in values if value is not None):
            invalid_money_rows += 1
    _add_check(checks, "invalid_financial_values", invalid_money_rows, "Amounts must be finite and non-negative, except signed round-off.")

    invalid_product_prices = 0
    for row in products:
        price = _decimal(row.get("price"))
        invalid_product_prices += price is None or price < 0
    invalid_product_flags = sum(row.get("active") not in (0, 1, False, True) for row in products)
    invalid_gst_flags = sum(
        row.get("gst_inclusive") not in (0, 1, False, True)
        for row in orders
    )
    _add_check(checks, "invalid_product_prices", invalid_product_prices, "Current product prices must be finite and non-negative.")
    _add_check(checks, "invalid_product_active_flags", invalid_product_flags, "Product active flags must be boolean.")
    _add_check(checks, "invalid_gst_inclusive_flags", invalid_gst_flags, "Order GST-inclusive flags must be boolean.")

    missing_taxable = sum(row.get("taxable_total") is None for row in items)
    checks.append(
        {
            "name": "missing_taxable_totals",
            "status": "WARN" if missing_taxable else "PASS",
            "failures": missing_taxable,
            "detail": "Legacy nulls use line total as the documented fallback.",
        }
    )

    missing_parent = sum(row.get("order_id") not in valid_order_ids for row in items)
    missing_product = sum(row.get("product_id") not in valid_product_ids for row in items)
    _add_check(checks, "items_without_parent_order", missing_parent, "Every item must reference an order.")
    _add_check(checks, "items_without_product", missing_product, "Every item must reference a product.")

    item_counts = Counter(row.get("order_id") for row in items)
    orders_without_items = sum(not item_counts.get(row.get("id"), 0) for row in orders)
    _add_check(checks, "orders_without_items", orders_without_items, "Every order must have at least one item.")

    product_names = {row.get("id"): row.get("name") for row in products}
    name_mismatches = sum(
        row.get("product_id") in product_names
        and row.get("product_name") != product_names[row.get("product_id")]
        for row in items
    )
    checks.append(
        {
            "name": "item_product_name_snapshot_differences",
            "status": "INFO",
            "failures": name_mismatches,
            "detail": "Differences may represent historical product-name snapshots.",
        }
    )

    checks.append(
        {
            "name": "transformation_rejections",
            "status": "PASS" if not transformed.rejects else "FAIL",
            "failures": len(transformed.rejects),
            "detail": "Records rejected by the ETL transformer.",
        }
    )

    item_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in transformed.items:
        item_groups[item["source_order_id"]].append(item)

    settings_cgst = _decimal(snapshot.settings.get("CGST_RATE"))
    settings_sgst = _decimal(snapshot.settings.get("SGST_RATE"))
    rates_valid = (
        settings_cgst is not None
        and settings_sgst is not None
        and Decimal("0") <= settings_cgst <= Decimal("100")
        and Decimal("0") <= settings_sgst <= Decimal("100")
    )
    _add_check(
        checks,
        "gst_rate_settings_present",
        0 if rates_valid else 1,
        "CGST_RATE and SGST_RATE must be finite numeric percentages from 0 to 100.",
    )

    groups: dict[str, dict[str, Any]] = {}
    independent_sgst_difference = Decimal("0.00")
    independent_sgst_mismatches = 0
    all_checks = Counter()
    for label in ("demo", "non_demo"):
        group_orders = [
            order for order in transformed.orders
            if order["is_demo"] == (label == "demo")
        ]
        group_items = [
            item for order in group_orders
            for item in item_groups.get(order["source_order_id"], [])
        ]
        totals = {
            "subtotal": Decimal("0.00"),
            "discount": Decimal("0.00"),
            "cgst": Decimal("0.00"),
            "sgst": Decimal("0.00"),
            "total_tax": Decimal("0.00"),
            "order_total": Decimal("0.00"),
            "item_total": Decimal("0.00"),
            "taxable_item_total": Decimal("0.00"),
        }
        matches = Counter()
        for order in group_orders:
            lines = item_groups.get(order["source_order_id"], [])
            item_total = sum((line["line_total"] for line in lines), Decimal("0.00"))
            taxable_total = sum((line["taxable_amount"] for line in lines), Decimal("0.00"))
            formula_total = (
                order["subtotal"]
                - order["discount_amount"]
                + order["cgst_amount"]
                + order["sgst_amount"]
                + order["round_off"]
            )
            matches["order_total_vs_items"] += abs(item_total - order["total_amount"]) <= TOLERANCE
            matches["subtotal_vs_taxable_items"] += abs(taxable_total - order["subtotal"]) <= TOLERANCE
            matches["order_total_formula"] += abs(formula_total - order["total_amount"]) <= TOLERANCE
            if rates_valid:
                expected_cgst = _money(order["subtotal"] * settings_cgst / Decimal(100))
                expected_sgst_residual = _money(
                    order["total_amount"]
                    - order["subtotal"]
                    + order["discount_amount"]
                    - order["round_off"]
                    - order["cgst_amount"]
                )
                matches["cgst_rate"] += expected_cgst == order["cgst_amount"]
                matches["sgst_residual"] += expected_sgst_residual == order["sgst_amount"]
                expected_sgst_independent = _money(
                    order["subtotal"] * settings_sgst / Decimal(100)
                )
                independent_sgst_difference += expected_sgst_independent - order["sgst_amount"]
                independent_sgst_mismatches += order["sgst_amount"] != expected_sgst_independent
            values = {
                "subtotal": order["subtotal"],
                "discount": order["discount_amount"],
                "cgst": order["cgst_amount"],
                "sgst": order["sgst_amount"],
                "total_tax": order["cgst_amount"] + order["sgst_amount"],
                "order_total": order["total_amount"],
                "item_total": item_total,
                "taxable_item_total": taxable_total,
            }
            for key, value in values.items():
                totals[key] += value

        for key, matched in matches.items():
            all_checks[key] += matched
        groups[label] = {
            "orders": len(group_orders),
            "order_items": len(group_items),
            "units": sum(item["quantity"] for item in group_items),
            "financials": totals,
            "reconciliation_matches": dict(matches),
        }

    expected_orders = len(transformed.orders)
    for key, title in (
        ("order_total_vs_items", "order_total_matches_item_totals"),
        ("subtotal_vs_taxable_items", "subtotal_matches_taxable_item_totals"),
        ("order_total_formula", "order_total_matches_financial_formula"),
    ):
        failures = expected_orders - all_checks[key]
        _add_check(checks, title, failures, f"{all_checks[key]} of {expected_orders} orders matched.")
    if rates_valid:
        _add_check(
            checks,
            "cgst_matches_configured_rate",
            expected_orders - all_checks["cgst_rate"],
            f"{all_checks['cgst_rate']} of {expected_orders} orders matched the configured rate.",
        )
        _add_check(
            checks,
            "sgst_matches_pos_residual",
            expected_orders - all_checks["sgst_residual"],
            f"{all_checks['sgst_residual']} of {expected_orders} orders matched the POS residual calculation.",
        )
        checks.append(
            {
                "name": "sgst_independent_rate_rounding",
                "status": "WARN" if independent_sgst_mismatches else "PASS",
                "failures": independent_sgst_mismatches,
                "detail": (
                    f"{independent_sgst_mismatches} per-order values differ from independent "
                    f"rounding; independently rounded minus saved SGST is "
                    f"{format_inr(_money(independent_sgst_difference))}."
                ),
            }
        )

    payment_groups: dict[str, dict[str, Any]] = {}
    for method in sorted({order["payment_method"] for order in transformed.orders}):
        method_orders = [
            order for order in transformed.orders
            if order["payment_method"] == method
        ]
        demo_orders = [order for order in method_orders if order["is_demo"]]
        non_demo_orders = [order for order in method_orders if not order["is_demo"]]
        payment_groups[method] = {
            "orders": len(method_orders),
            "demo_orders": len(demo_orders),
            "demo_total": sum((order["total_amount"] for order in demo_orders), Decimal("0.00")),
            "non_demo_orders": len(non_demo_orders),
            "non_demo_total": sum((order["total_amount"] for order in non_demo_orders), Decimal("0.00")),
            "total": sum((order["total_amount"] for order in method_orders), Decimal("0.00")),
        }

    statuses = {check["status"] for check in checks}
    overall = "FAIL" if "FAIL" in statuses else "WARN" if "WARN" in statuses else "PASS"
    return {
        "overall_status": overall,
        "source_counts": {
            "orders": len(orders),
            "order_items": len(items),
            "products": len(products),
        },
        "transformed_counts": transformed.transformed_counts,
        "reject_counts": transformed.reject_counts,
        "rejected_total": len(transformed.rejects),
        "demo_groups": groups,
        "payments": payment_groups,
        "gst_rates": {
            "cgst": settings_cgst,
            "sgst": settings_sgst,
        },
        "checks": checks,
    }
