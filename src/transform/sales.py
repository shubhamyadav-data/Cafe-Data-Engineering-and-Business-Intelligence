from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from src.extract.sqlite_source import SourceSnapshot


CENT = Decimal("0.01")
RECONCILIATION_TOLERANCE = Decimal("0.01")


@dataclass(frozen=True)
class TransformResult:
    dates: list[dict[str, Any]]
    products: list[dict[str, Any]]
    payment_methods: list[str]
    order_types: list[str]
    orders: list[dict[str, Any]]
    items: list[dict[str, Any]]
    rejects: list[dict[str, Any]]
    source_counts: dict[str, int]
    transformed_counts: dict[str, int]
    reject_counts: dict[str, int]
    watermark_order_id: int


def _reject(rejects: list[dict[str, Any]], table: str, source_id: Any, reason: str) -> None:
    rejects.append(
        {
            "source_table": table,
            "source_id": None if source_id is None else str(source_id),
            "reason": reason,
        }
    )


def _required_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("required text is missing")
    return value.strip()


def _source_id(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("identifier is invalid")
    result = int(value)
    if result <= 0 or result != value:
        raise ValueError("identifier is invalid")
    return result


def _money(value: Any, *, allow_negative: bool = False) -> Decimal:
    if value is None:
        raise ValueError("money value is missing")
    result = Decimal(str(value))
    if not result.is_finite() or (result < 0 and not allow_negative):
        raise ValueError("money value is invalid")
    return result.quantize(CENT, rounding=ROUND_HALF_UP)


def _source_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("order timestamp is missing or invalid")
    result = datetime.fromisoformat(value)
    if result.tzinfo is not None:
        raise ValueError("source timestamp must remain local, without timezone conversion")
    return result


def _date_dimension(value: date) -> dict[str, Any]:
    return {
        "date_key": int(value.strftime("%Y%m%d")),
        "date_value": value,
        "day_number": value.day,
        "month_number": value.month,
        "month_name": value.strftime("%B"),
        "quarter_number": (value.month - 1) // 3 + 1,
        "year_number": value.year,
        "weekday_name": value.strftime("%A"),
        "is_weekend": value.weekday() >= 5,
    }


def transform_snapshot(snapshot: SourceSnapshot) -> TransformResult:
    rejects: list[dict[str, Any]] = []
    products_by_id: dict[int, dict[str, Any]] = {}
    seen_product_ids: set[int] = set()

    for row in snapshot.products:
        source_id = row.get("id")
        try:
            product_id = _source_id(source_id)
            if product_id in seen_product_ids:
                raise ValueError("duplicate product identifier")
            name = _required_text(row.get("name"))
            category = _required_text(row.get("category"))
            price = _money(row.get("price"))
            if row.get("active") not in (0, 1):
                raise ValueError("active flag must be 0 or 1")
            product = {
                "source_product_id": product_id,
                "product_name": name,
                "category": category,
                "current_price": price,
                "active": bool(row["active"]),
            }
            products_by_id[product_id] = product
            seen_product_ids.add(product_id)
        except (InvalidOperation, TypeError, ValueError, OverflowError) as error:
            _reject(rejects, "products", source_id, str(error))

    orders_by_id: dict[int, dict[str, Any]] = {}
    seen_order_ids: set[int] = set()
    seen_invoices: set[str] = set()

    for row in snapshot.orders:
        source_id = row.get("id")
        try:
            order_id = _source_id(source_id)
            if order_id in seen_order_ids:
                raise ValueError("duplicate order identifier")
            invoice_number = _required_text(row.get("invoice_number"))
            if invoice_number in seen_invoices:
                raise ValueError("duplicate invoice number")
            timestamp = _source_timestamp(row.get("order_date"))
            order_type = _required_text(row.get("order_type"))
            payment_method = _required_text(row.get("payment_method"))
            if row.get("gst_inclusive") not in (0, 1):
                raise ValueError("GST-inclusive flag must be 0 or 1")
            order = {
                "source_order_id": order_id,
                "invoice_number": invoice_number,
                "date_key": int(timestamp.date().strftime("%Y%m%d")),
                "source_order_timestamp": timestamp,
                "order_type": order_type,
                "payment_method": payment_method,
                "subtotal": _money(row.get("subtotal")),
                "discount_amount": _money(row.get("discount")),
                "cgst_amount": _money(row.get("cgst")),
                "sgst_amount": _money(row.get("sgst")),
                "round_off": _money(row.get("round_off"), allow_negative=True),
                "total_amount": _money(row.get("total")),
                "gst_inclusive": bool(row["gst_inclusive"]),
                "is_demo": invoice_number.upper().startswith("DEMO/"),
            }
            orders_by_id[order_id] = order
            seen_order_ids.add(order_id)
            seen_invoices.add(invoice_number)
        except (InvalidOperation, TypeError, ValueError, OverflowError) as error:
            _reject(rejects, "orders", source_id, str(error))

    raw_item_counts: Counter[int] = Counter()
    for row in snapshot.order_items:
        try:
            raw_item_counts[_source_id(row.get("order_id"))] += 1
        except (TypeError, ValueError, OverflowError):
            continue

    items_by_order: dict[int, list[dict[str, Any]]] = defaultdict(list)
    seen_item_ids: set[int] = set()

    for row in snapshot.order_items:
        source_id = row.get("id")
        try:
            item_id = _source_id(source_id)
            if item_id in seen_item_ids:
                raise ValueError("duplicate item identifier")
            order_id = _source_id(row.get("order_id"))
            if order_id not in orders_by_id:
                raise ValueError("referenced order is missing or invalid")
            product_id = _source_id(row.get("product_id"))
            product = products_by_id.get(product_id)
            if product is None:
                raise ValueError("referenced product is missing or invalid")
            quantity = row.get("quantity")
            if isinstance(quantity, bool) or int(quantity) != quantity or int(quantity) <= 0:
                raise ValueError("quantity must be a positive integer")
            line_total = _money(row.get("total"))
            source_taxable = row.get("taxable_total")
            taxable_amount = (
                line_total if source_taxable is None else _money(source_taxable)
            )
            item = {
                "source_item_id": item_id,
                "source_order_id": order_id,
                "source_product_id": product_id,
                "source_product_name": _required_text(row.get("product_name")),
                "quantity": int(quantity),
                "unit_price": _money(row.get("price")),
                "line_total": line_total,
                "taxable_amount": taxable_amount,
            }
            items_by_order[order_id].append(item)
            seen_item_ids.add(item_id)
        except (InvalidOperation, TypeError, ValueError, OverflowError) as error:
            _reject(rejects, "order_items", source_id, str(error))

    rejected_order_ids: set[int] = set()
    for order_id, order in orders_by_id.items():
        items = items_by_order.get(order_id, [])
        if not items or len(items) != raw_item_counts[order_id]:
            _reject(rejects, "orders", order_id, "one or more order items are missing or invalid")
            rejected_order_ids.add(order_id)
            continue

        line_total = sum((item["line_total"] for item in items), Decimal("0.00"))
        taxable_total = sum((item["taxable_amount"] for item in items), Decimal("0.00"))
        expected_total = (
            order["subtotal"]
            - order["discount_amount"]
            + order["cgst_amount"]
            + order["sgst_amount"]
            + order["round_off"]
        )
        if (
            abs(line_total - order["total_amount"]) > RECONCILIATION_TOLERANCE
            or abs(taxable_total - order["subtotal"]) > RECONCILIATION_TOLERANCE
            or abs(expected_total - order["total_amount"]) > RECONCILIATION_TOLERANCE
        ):
            _reject(rejects, "orders", order_id, "order financial reconciliation failed")
            rejected_order_ids.add(order_id)

    orders = [
        order for order_id, order in orders_by_id.items()
        if order_id not in rejected_order_ids
    ]
    items = [
        item for order_id, order_items in items_by_order.items()
        if order_id not in rejected_order_ids
        for item in order_items
    ]
    dates = {
        order["date_key"]: _date_dimension(order["source_order_timestamp"].date())
        for order in orders
    }

    reject_counts = dict(Counter(reject["source_table"] for reject in rejects))
    return TransformResult(
        dates=[dates[key] for key in sorted(dates)],
        products=list(products_by_id.values()),
        payment_methods=sorted({order["payment_method"] for order in orders}),
        order_types=sorted({order["order_type"] for order in orders}),
        orders=orders,
        items=items,
        rejects=rejects,
        source_counts={
            "products": len(snapshot.products),
            "orders": len(snapshot.orders),
            "order_items": len(snapshot.order_items),
        },
        transformed_counts={
            "products": len(products_by_id),
            "orders": len(orders),
            "order_items": len(items),
        },
        reject_counts=reject_counts,
        watermark_order_id=max(
            (
                int(row["id"])
                for row in snapshot.orders
                if isinstance(row.get("id"), int) and row["id"] > 0
            ),
            default=0,
        ),
    )
