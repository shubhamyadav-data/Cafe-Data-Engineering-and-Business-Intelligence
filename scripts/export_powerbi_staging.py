"""Create an isolated, local Power BI staging export from the POS snapshot.

This script does not load to a warehouse or import the POS application. The
source SQLite connection is read-only through ``extract_snapshot``. Synthetic
DEMO overlay rows are generated independently and are never written to SQLite.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from src.extract.sqlite_source import SourceSnapshot, extract_snapshot
from src.transform.sales import TransformResult, transform_snapshot
from src.validate.quality import validate_source


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = Path(r"C:\Users\KING\Downloads\RoddysCoffee-Windows-v5\roddy_cafe.db")
DEFAULT_OUTPUT = (
    REPOSITORY_ROOT
    / "powerbi"
    / "staging"
    / "roddy_coffee_2026-02-01_to_2026-12-06"
)
CENT = Decimal("0.01")
CGST_RATE = Decimal("2.5")
SGST_RATE = Decimal("2.5")
TOTAL_GST_RATE = CGST_RATE + SGST_RATE
SYNTHETIC_ORDER_ID_BASE = 1_000_000_000_000
SYNTHETIC_ITEM_ID_BASE = 2_000_000_000_000

SCHEMAS: dict[str, tuple[str, ...]] = {
    "dim_date": (
        "date_key", "date_value", "day_number", "month_number", "month_name",
        "quarter_number", "year_number", "weekday_name", "is_weekend",
    ),
    "dim_product": (
        "product_key", "source_product_id", "product_name", "category",
        "current_price", "active", "last_updated_at",
    ),
    "dim_payment_method": ("payment_key", "payment_method"),
    "dim_order_type": ("order_type_key", "order_type"),
    "fact_orders": (
        "order_key", "source_order_id", "invoice_number", "date_key",
        "payment_key", "order_type_key", "subtotal", "discount_amount",
        "cgst_amount", "sgst_amount", "round_off", "total_amount",
        "gst_inclusive", "source_order_timestamp", "loaded_at", "is_demo",
    ),
    "fact_sales": (
        "sales_key", "source_item_id", "source_order_id", "product_key",
        "quantity", "unit_price", "line_total", "taxable_amount", "loaded_at",
        "source_product_name",
    ),
}


def _money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iso_date(value: date) -> str:
    return value.isoformat()


def _bool(value: Any) -> str:
    return "true" if bool(value) else "false"


def _date_row(value: date) -> dict[str, Any]:
    return {
        "date_key": int(value.strftime("%Y%m%d")),
        "date_value": _iso_date(value),
        "day_number": value.day,
        "month_number": value.month,
        "month_name": value.strftime("%B"),
        "quarter_number": (value.month - 1) // 3 + 1,
        "year_number": value.year,
        "weekday_name": value.strftime("%A"),
        "is_weekend": _bool(value.weekday() >= 5),
    }


def _write_csv(path: Path, table: str, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCHEMAS[table], extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: "" if row.get(key) is None
                else _bool(row[key]) if isinstance(row[key], bool)
                else row[key]
                for key in SCHEMAS[table]
            })


def _base_tables(
    snapshot: SourceSnapshot,
    transformed: TransformResult,
    loaded_at: str,
) -> dict[str, list[dict[str, Any]]]:
    payment_keys = {label: index for index, label in enumerate(transformed.payment_methods, 1)}
    order_type_keys = {label: index for index, label in enumerate(transformed.order_types, 1)}
    product_keys = {row["source_product_id"]: row["source_product_id"] for row in transformed.products}

    products = [
        {
            "product_key": product_keys[row["source_product_id"]],
            **row,
            "last_updated_at": "",
        }
        for row in transformed.products
    ]
    orders = [
        {
            "order_key": row["source_order_id"],
            **row,
            "payment_key": payment_keys[row["payment_method"]],
            "order_type_key": order_type_keys[row["order_type"]],
            "loaded_at": loaded_at,
        }
        for row in transformed.orders
    ]
    sales = [
        {
            "sales_key": row["source_item_id"],
            **row,
            "product_key": product_keys[row["source_product_id"]],
            "loaded_at": loaded_at,
        }
        for row in transformed.items
    ]
    dates = [
        {**row, "date_value": _iso_date(row["date_value"]), "is_weekend": _bool(row["is_weekend"])}
        for row in transformed.dates
    ]
    return {
        "dim_date": dates,
        "dim_product": products,
        "dim_payment_method": [
            {"payment_key": payment_keys[label], "payment_method": label}
            for label in transformed.payment_methods
        ],
        "dim_order_type": [
            {"order_type_key": order_type_keys[label], "order_type": label}
            for label in transformed.order_types
        ],
        "fact_orders": orders,
        "fact_sales": sales,
    }


def _make_synthetic_overlay(
    snapshot: SourceSnapshot,
    source_ids: dict[str, set[int]],
    loaded_at: str,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Mirror the POS billing.price_cart calculation without POS imports.

    POS MRP prices are inclusive. For each item it rounds gross / 1.05 to a
    taxable amount using ROUND_HALF_UP. CGST is rounded from the order taxable
    subtotal; SGST is the POS residual (gross - subtotal - CGST). Discounts and
    round-off are zero, matching save_order's current checkout defaults.
    """
    menu = sorted(
        (row for row in snapshot.products if row.get("active") == 1),
        key=lambda row: int(row["id"]),
    )
    if not menu:
        raise ValueError("The source menu has no active products for the DEMO overlay.")
    payment_methods = sorted({str(row["payment_method"]) for row in snapshot.orders})
    order_types = sorted({str(row["order_type"]) for row in snapshot.orders})
    if not payment_methods or not order_types:
        raise ValueError("Source orders do not provide payment methods and order types.")

    payment_keys = {label: index for index, label in enumerate(payment_methods, 1)}
    order_type_keys = {label: index for index, label in enumerate(order_types, 1)}
    product_keys = {int(row["id"]): int(row["id"]) for row in menu}

    order_id = SYNTHETIC_ORDER_ID_BASE
    while any(order_id + offset in source_ids["orders"] for offset in range(10)):
        order_id += 1
    item_id = SYNTHETIC_ITEM_ID_BASE
    # Each of the ten generated orders receives exactly two item rows.
    while any(item_id + offset in source_ids["items"] for offset in range(20)):
        item_id += 1

    # Ten deterministic orders are distributed twice per requested business
    # date. The overlay calendar contains each date from Dec 7 through Dec 11.
    period_start = date(2026, 12, 7)
    period_end = date(2026, 12, 11)
    order_dates = [
        period_start + timedelta(days=offset)
        for offset in range((period_end - period_start).days + 1)
        for _ in range(2)
    ]
    if len(order_dates) != 10 or order_dates[0] != period_start or order_dates[-1] != period_end:
        raise AssertionError("Synthetic date plan must contain two orders on each date Dec 7–11.")

    order_rows: list[dict[str, Any]] = []
    item_rows: list[dict[str, Any]] = []
    for index, day in enumerate(order_dates):
        # Two existing menu items per DEMO bill, using current source MRP and
        # no product-level discount allocation. Selection is deterministic.
        selected = (menu[(index * 3) % len(menu)], menu[(index * 3 + 11) % len(menu)])
        line_values: list[dict[str, Any]] = []
        subtotal = Decimal("0.00")
        gross_total = Decimal("0.00")
        for line_no, product in enumerate(selected):
            quantity = 1 + ((index + line_no) % 2)
            price = _money(product["price"])
            line_total = _money(price * quantity)
            taxable_total = _money(line_total / (Decimal("1") + TOTAL_GST_RATE / Decimal("100")))
            subtotal += taxable_total
            gross_total += line_total
            line_values.append({
                "product_id": int(product["id"]),
                "product_name": str(product["name"]),
                "quantity": quantity,
                "price": price,
                "line_total": line_total,
                "taxable_amount": taxable_total,
            })

        subtotal = _money(subtotal)
        gross_total = _money(gross_total)
        cgst = _money(subtotal * CGST_RATE / Decimal("100"))
        sgst = _money(gross_total - subtotal - cgst)
        discount = Decimal("0.00")
        round_off = Decimal("0.00")
        total = gross_total
        if _money(subtotal - discount + cgst + sgst + round_off) != total:
            raise ValueError(f"Synthetic order on {day} does not reconcile to POS total rules.")

        current_order_id = order_id + index
        invoice = f"DEMO/SYNTHETIC-{day:%Y%m%d}-{index + 1:03d}"
        timestamp = datetime.combine(day, time(10 + index % 8, 15))
        payment = payment_methods[index % len(payment_methods)]
        order_type = order_types[index % len(order_types)]
        order_rows.append({
            "order_key": current_order_id,
            "source_order_id": current_order_id,
            "invoice_number": invoice,
            "date_key": int(day.strftime("%Y%m%d")),
            "payment_key": payment_keys[payment],
            "order_type_key": order_type_keys[order_type],
            "subtotal": subtotal,
            "discount_amount": discount,
            "cgst_amount": cgst,
            "sgst_amount": sgst,
            "round_off": round_off,
            "total_amount": total,
            "gst_inclusive": True,
            "source_order_timestamp": timestamp.isoformat(sep=" "),
            "loaded_at": loaded_at,
            "is_demo": True,
        })

        for line_no, line in enumerate(line_values):
            current_item_id = item_id + index * len(line_values) + line_no
            item_rows.append({
                "sales_key": current_item_id,
                "source_item_id": current_item_id,
                "source_order_id": current_order_id,
                "product_key": product_keys[line["product_id"]],
                "quantity": line["quantity"],
                "unit_price": line["price"],
                "line_total": line["line_total"],
                "taxable_amount": line["taxable_amount"],
                "loaded_at": loaded_at,
                "source_product_name": line["product_name"],
            })

    overlay_dates = [
        _date_row(period_start + timedelta(days=offset))
        for offset in range((period_end - period_start).days + 1)
    ]
    overlay_products = [
        {
            "product_key": int(row["id"]),
            "source_product_id": int(row["id"]),
            "product_name": str(row["name"]),
            "category": str(row["category"]),
            "current_price": _money(row["price"]),
            "active": _bool(row["active"]),
            "last_updated_at": "",
        }
        for row in menu
    ]
    overlay = {
        "dim_date": overlay_dates,
        "dim_product": overlay_products,
        "dim_payment_method": [
            {"payment_key": payment_keys[label], "payment_method": label}
            for label in payment_methods
        ],
        "dim_order_type": [
            {"order_type_key": order_type_keys[label], "order_type": label}
            for label in order_types
        ],
        "fact_orders": order_rows,
        "fact_sales": item_rows,
    }
    validation = _validate_overlay(overlay, source_ids)
    metadata = {
        "classification": "synthetic DEMO only; not genuine transactions",
        "orders": len(order_rows),
        "order_items": len(item_rows),
        "products_referenced": len({row["product_key"] for row in item_rows}),
        "demo_orders": sum(row["is_demo"] for row in order_rows),
        "date_coverage": {"start": _iso_date(period_start), "end": _iso_date(period_end)},
        "order_dates": [row["source_order_timestamp"][:10] for row in order_rows],
        "orders_per_date": {
            _iso_date(day): sum(order["source_order_timestamp"].startswith(_iso_date(day)) for order in order_rows)
            for day in sorted(set(order_dates))
        },
        "date_dimension_days": len(overlay_dates),
        "gst_method": "POS billing.price_cart inclusive-MRP extraction; CGST on subtotal; SGST residual",
        "taxable_subtotal_total": str(sum((row["subtotal"] for row in order_rows), Decimal("0.00"))),
        "cgst_total": str(sum((row["cgst_amount"] for row in order_rows), Decimal("0.00"))),
        "sgst_total": str(sum((row["sgst_amount"] for row in order_rows), Decimal("0.00"))),
        "discount_total": str(sum((row["discount_amount"] for row in order_rows), Decimal("0.00"))),
        "round_off_total": str(sum((row["round_off"] for row in order_rows), Decimal("0.00"))),
        "item_taxable_total": str(sum((row["taxable_amount"] for row in item_rows), Decimal("0.00"))),
        "item_gross_total": str(sum((row["line_total"] for row in item_rows), Decimal("0.00"))),
        "bill_total": str(sum((row["total_amount"] for row in order_rows), Decimal("0.00"))),
        "validation": validation,
    }
    return overlay, metadata


def _validate_overlay(
    overlay: dict[str, list[dict[str, Any]]],
    source_ids: dict[str, set[int]],
) -> dict[str, Any]:
    orders = overlay["fact_orders"]
    items = overlay["fact_sales"]
    item_ids = [int(row["source_item_id"]) for row in items]
    order_ids = [int(row["source_order_id"]) for row in orders]
    dates = {int(row["date_key"]) for row in overlay["dim_date"]}
    products = {int(row["product_key"]) for row in overlay["dim_product"]}
    payment_keys = {int(row["payment_key"]) for row in overlay["dim_payment_method"]}
    type_keys = {int(row["order_type_key"]) for row in overlay["dim_order_type"]}
    item_by_order: dict[int, list[dict[str, Any]]] = {}
    for item in items:
        item_by_order.setdefault(int(item["source_order_id"]), []).append(item)

    failures: list[str] = []
    if len(orders) != 10:
        failures.append(f"expected 10 synthetic orders, found {len(orders)}")
    if len(set(order_ids)) != len(order_ids) or set(order_ids) & source_ids["orders"]:
        failures.append("synthetic source_order_id values are not unique from source IDs")
    if len(set(item_ids)) != len(item_ids) or set(item_ids) & source_ids["items"]:
        failures.append("synthetic source_item_id values are not unique from source IDs")
    if any(not row["invoice_number"].upper().startswith("DEMO/") or not row["is_demo"] for row in orders):
        failures.append("all synthetic invoices must be DEMO/ and is_demo=true")
    if any(int(row["date_key"]) not in dates for row in orders):
        failures.append("synthetic order date references are missing from overlay date dimension")
    if any(int(row["product_key"]) not in products for row in items):
        failures.append("synthetic item product references are missing from overlay product dimension")
    if any(int(row["payment_key"]) not in payment_keys for row in orders):
        failures.append("synthetic payment references are missing from overlay payment dimension")
    if any(int(row["order_type_key"]) not in type_keys for row in orders):
        failures.append("synthetic order type references are missing from overlay order type dimension")

    tolerance = CENT
    for order in orders:
        lines = item_by_order.get(int(order["source_order_id"]), [])
        if not lines:
            failures.append(f"synthetic order {order['source_order_id']} has no item rows")
            continue
        line_gross = _money(sum((row["line_total"] for row in lines), Decimal("0.00")))
        line_taxable = _money(sum((row["taxable_amount"] for row in lines), Decimal("0.00")))
        formula_total = _money(
            order["subtotal"] - order["discount_amount"] + order["cgst_amount"]
            + order["sgst_amount"] + order["round_off"]
        )
        expected_cgst = _money(order["subtotal"] * CGST_RATE / Decimal("100"))
        if line_gross != order["total_amount"]:
            failures.append(f"synthetic order {order['source_order_id']} item gross does not equal bill total")
        if abs(line_taxable - order["subtotal"]) > tolerance:
            failures.append(f"synthetic order {order['source_order_id']} item taxable base does not equal subtotal")
        if formula_total != order["total_amount"]:
            failures.append(f"synthetic order {order['source_order_id']} subtotal/tax/discount/round-off formula does not reconcile")
        if order["cgst_amount"] != expected_cgst:
            failures.append(f"synthetic order {order['source_order_id']} CGST differs from POS rule")
        if order["sgst_amount"] != _money(order["total_amount"] - order["subtotal"] - order["cgst_amount"]):
            failures.append(f"synthetic order {order['source_order_id']} SGST differs from POS residual rule")
        if not order["gst_inclusive"]:
            failures.append(f"synthetic order {order['source_order_id']} is missing GST-inclusive flag")
        if order["discount_amount"] != Decimal("0.00") or order["round_off"] != Decimal("0.00"):
            failures.append(f"synthetic order {order['source_order_id']} has unexpected discount or round-off")

    result = {"status": "FAIL" if failures else "PASS", "failures": failures}
    if failures:
        raise ValueError("Synthetic overlay validation failed: " + "; ".join(failures))
    return result


def _source_validation(snapshot: SourceSnapshot, result: TransformResult) -> dict[str, Any]:
    report = validate_source(snapshot, result)

    expected_counts = {
        "orders": len(snapshot.orders),
        "order_items": len(snapshot.order_items),
        "products": len(snapshot.products),
    }

    if report["source_counts"] != expected_counts:
        raise ValueError(
            f"Source counts mismatch: {report['source_counts']}"
        )

    if report["transformed_counts"] != expected_counts or report["rejected_total"]:
        raise ValueError(
            "Source transform would omit records; refusing to stage. "
            f"transformed={report['transformed_counts']} "
            f"rejects={report['rejected_total']}"
        )

    genuine = [row for row in result.orders if not row["is_demo"]]
    demo = [row for row in result.orders if row["is_demo"]]

    if len(demo) + len(genuine) != len(snapshot.orders):
        raise ValueError(
            f"Source DEMO/genuine split mismatch: {len(demo)}/{len(genuine)}"
        )

    if report["overall_status"] == "FAIL":
        failed = [
            check["name"]
            for check in report["checks"]
            if check["status"] == "FAIL"
        ]
        raise ValueError(
            "Original source quality checks failed: " + ", ".join(failed)
        )

    return report


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def regenerate_overlay_only(output: Path) -> dict[str, Any]:
    """Regenerate only overlay CSVs, manifest, and README from staged source CSVs."""
    output = output.resolve(strict=True)
    source_dir = output / "source"
    overlay_dir = output / "demo_overlay"
    manifest_path = output / "manifest.json"
    if not source_dir.is_dir() or not overlay_dir.is_dir() or not manifest_path.is_file():
        raise FileNotFoundError("Expected source/, demo_overlay/, and manifest.json in staging directory.")

    source_files = sorted(source_dir.glob("*.csv"))
    source_hashes_before = {path.name: _sha256(path) for path in source_files}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    products_csv = _read_csv(source_dir / "dim_product.csv")
    payment_csv = _read_csv(source_dir / "dim_payment_method.csv")
    type_csv = _read_csv(source_dir / "dim_order_type.csv")
    order_csv = _read_csv(source_dir / "fact_orders.csv")
    item_csv = _read_csv(source_dir / "fact_sales.csv")
    if (len(order_csv), len(item_csv), len(products_csv)) != (3005, 5840, 32):
        raise ValueError("Staged original CSV counts do not match 3,005 orders, 5,840 items, and 32 products.")

    payment_labels = {int(row["payment_key"]): row["payment_method"] for row in payment_csv}
    type_labels = {int(row["order_type_key"]): row["order_type"] for row in type_csv}
    snapshot = SourceSnapshot(
        orders=[{
            "id": int(row["source_order_id"]),
            "invoice_number": row["invoice_number"],
            "order_date": row["source_order_timestamp"],
            "payment_method": payment_labels[int(row["payment_key"])],
            "order_type": type_labels[int(row["order_type_key"])],
        } for row in order_csv],
        order_items=[],
        products=[{
            "id": int(row["source_product_id"]),
            "name": row["product_name"],
            "category": row["category"],
            "price": row["current_price"],
            "active": 1 if row["active"].strip().lower() == "true" else 0,
        } for row in products_csv],
    )
    source_ids = {
        "orders": {int(row["source_order_id"]) for row in order_csv},
        "items": {int(row["source_item_id"]) for row in item_csv},
    }
    loaded_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    overlay, overlay_metadata = _make_synthetic_overlay(snapshot, source_ids, loaded_at)

    if len(source_ids["orders"] & {int(row["source_order_id"]) for row in overlay["fact_orders"]}):
        raise ValueError("Generated order IDs collide with staged source IDs.")
    if len(source_ids["items"] & {int(row["source_item_id"]) for row in overlay["fact_sales"]}):
        raise ValueError("Generated item IDs collide with staged source IDs.")
    for table, rows in overlay.items():
        _write_csv(overlay_dir / f"{table}.csv", table, rows)

    source_hashes_after = {path.name: _sha256(path) for path in source_files}
    if source_hashes_before != source_hashes_after:
        raise RuntimeError("An original source CSV changed during overlay regeneration.")

    manifest["output"]["overlay_table_row_counts"] = {
        table: len(rows) for table, rows in overlay.items()
    }
    manifest["synthetic_demo_overlay"] = overlay_metadata
    manifest["safety"]["original_source_csvs_modified"] = False
    manifest["safety"]["source_csv_hashes_unchanged_during_overlay_regeneration"] = True
    manifest["source"]["staged_csv_sha256"] = source_hashes_after
    manifest_path.write_text(
        json.dumps(_json_safe(manifest), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output / "README.md").write_text(
        "# Roddy Coffee Power BI staging export\n\n"
        "This is a local staging export only. The PBIP import definitions reference these files, but no data refresh/import has been run. It is not connected to Supabase or the POS application.\n\n"
        "- `source/` contains all validated original database records mapped to the six Power BI table schemas. These CSVs were not changed during this overlay regeneration.\n"
        "- `demo_overlay/` contains exactly 10 additional synthetic DEMO orders (two per day, December 7–11, 2026) and 20 item rows, plus reference dimensions.\n"
        "- Synthetic invoice numbers start with `DEMO/SYNTHETIC-`; all overlay orders have `is_demo=true`. They are not genuine transactions.\n"
        "- The overlay date dimension is continuous from December 7 through December 11, 2026.\n"
        "- Overlay dimensions are self-contained reference rows and intentionally reuse source dimension keys. Combine dimensions by key and retain one row per key; do not blindly append duplicate keys.\n"
        "- Generated bills follow the POS MRP-inclusive rule in `billing.price_cart`: tax is extracted from each inclusive item amount, CGST is rounded from the order taxable subtotal, and SGST is the residual. Discounts and round-off are zero, matching current POS checkout defaults.\n"
        "- Read `manifest.json` for source hash, counts, date coverage, validation details, key rules, and the current PBIP amount-type compatibility note.\n",
        encoding="utf-8",
    )
    return manifest


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def export(source: Path, output: Path) -> dict[str, Any]:
    source = source.resolve(strict=True)
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing staging output: {output}")
    if not source.is_file():
        raise FileNotFoundError(source)

    source_hash_before = _sha256(source)
    snapshot = extract_snapshot(source)
    transformed = transform_snapshot(snapshot)
    source_quality = _source_validation(snapshot, transformed)
    source_hash_after_extract = _sha256(source)
    if source_hash_before != source_hash_after_extract:
        raise RuntimeError("Source database SHA-256 changed during extraction; no files were staged.")

    source_ids = {
        "orders": {int(row["id"]) for row in snapshot.orders},
        "items": {int(row["id"]) for row in snapshot.order_items},
    }
    now = datetime.now(timezone.utc).replace(microsecond=0)
    loaded_at = now.isoformat()
    base = _base_tables(snapshot, transformed, loaded_at)
    overlay, overlay_metadata = _make_synthetic_overlay(snapshot, source_ids, loaded_at)
    original_dates = [datetime.fromisoformat(str(row["order_date"])).date() for row in snapshot.orders]
    if not original_dates:
        raise ValueError("Source orders table is empty.")

    source_columns = {
        "orders": ["id", "invoice_number", "order_date", "order_type", "subtotal", "discount", "cgst", "sgst", "round_off", "total", "payment_method", "gst_inclusive"],
        "order_items": ["id", "order_id", "product_id", "product_name", "quantity", "price", "total", "taxable_total"],
        "products": ["id", "name", "category", "price", "active"],
    }
    source_ids_seen = {
        "orders": len(source_ids["orders"]),
        "order_items": len(source_ids["items"]),
        "products": len({int(row["id"]) for row in snapshot.products}),
    }
    duplicate_ids = {
        "orders": source_ids_seen["orders"] != len(snapshot.orders),
        "order_items": source_ids_seen["order_items"] != len(snapshot.order_items),
        "products": source_ids_seen["products"] != len(snapshot.products),
    }
    if any(duplicate_ids.values()):
        raise ValueError(f"Duplicate source IDs detected: {duplicate_ids}")

    manifest = {
        "title": "Roddy Coffee local Power BI staging export",
        "created_at_utc": now.isoformat(),
        "source": {
            "path": str(source),
            "format": "SQLite",
            "sha256_before": source_hash_before,
            "sha256_after": source_hash_after_extract,
            "sha256_unchanged": source_hash_before == source_hash_after_extract,
            "source_columns": source_columns,
            "counts": source_ids_seen,
            "demo_orders": sum(row["is_demo"] for row in transformed.orders),
            "genuine_orders": sum(not row["is_demo"] for row in transformed.orders),
            "date_coverage": {"start": min(original_dates).isoformat(), "end": max(original_dates).isoformat()},
            "quality_status": source_quality["overall_status"],
            "quality_checks": source_quality["checks"],
            "transformed_counts": transformed.transformed_counts,
            "reject_counts": transformed.reject_counts,
            "duplicate_source_ids": duplicate_ids,
        },
        "output": {
            "format": "UTF-8 with BOM CSV; headers match existing Power BI fixture schemas",
            "directory": str(output),
            "original_records_subdirectory": "source/",
            "synthetic_demo_subdirectory": "demo_overlay/",
            "dimension_key_rules": {
                "date_key": "YYYYMMDD",
                "product_key": "source_product_id (same key used in fact_sales)",
                "payment_key": "1-based lexical order of distinct source labels",
                "order_type_key": "1-based lexical order of distinct source labels",
                "order_key_and_sales_key": "source IDs for extracted rows; reserved high unique IDs for overlay rows",
            },
            "dimension_overlay_behavior": (
                "demo_overlay dimension CSVs are self-contained reference rows. "
                "They intentionally reuse the source dimension keys; when combining "
                "datasets, union by key and keep one row per key. The overlay date "
                "dimension is continuous from 2026-12-01 through 2026-12-11."
            ),
            "grain": {
                "fact_orders": "one row per original order",
                "fact_sales": "one row per original order item",
                "synthetic_fact_orders": "one row per synthetic DEMO order",
                "synthetic_fact_sales": "one row per synthetic DEMO order item",
            },
            "source_table_row_counts": {name: len(rows) for name, rows in base.items()},
            "overlay_table_row_counts": {name: len(rows) for name, rows in overlay.items()},
        },
        "synthetic_demo_overlay": overlay_metadata,
        "safety": {
            "source_connection": "SQLite mode=ro via existing extractor and query_only transaction",
            "source_database_modified": False,
            "supabase_or_warehouse_connected": False,
            "pos_application_connected": False,
            "synthetic_rows_are_genuine_transactions": False,
            "product_discount_allocations_invented": False,
        },
        "known_model_compatibility_note": (
            "PBIP import definitions are prepared for UTF-8, Currency.Type monetary values, "
            "UTC-normalized loaded_at timestamps, nullable datetime fields, and key-deduplicated "
            "dimensions. No Power BI Desktop refresh/import has been run, so runtime loading "
            "and rendering remain unverified."
        ),
    }

    # Refuse a second output and stage into a newly-created sibling directory.
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=f".{output.name}.tmp-", dir=output.parent))
    try:
        for table, rows in base.items():
            _write_csv(temp_dir / "source" / f"{table}.csv", table, rows)
        for table, rows in overlay.items():
            _write_csv(temp_dir / "demo_overlay" / f"{table}.csv", table, rows)

        (temp_dir / "README.md").write_text(
            "# Roddy Coffee Power BI staging export\n\n"
            "This is a local staging export only. The PBIP import definitions reference these files, but no data refresh/import has been run. It is not connected to Supabase or the POS application.\n\n"
            "- `source/` contains all validated original database records mapped to the six Power BI table schemas.\n"
            "- `demo_overlay/` contains exactly 10 additional synthetic DEMO orders (two per day, December 7–11, 2026) and 20 item rows, plus reference dimensions.\n"
            "- Synthetic invoice numbers start with `DEMO/SYNTHETIC-`; all overlay orders have `is_demo=true`. They are not genuine transactions.\n"
            "- The overlay date dimension contains every date from December 7 through December 11, 2026.\n"
            "- Overlay dimensions are self-contained reference rows and intentionally reuse source dimension keys. Combine dimensions by key and retain one row per key; do not blindly append duplicate keys.\n"
            "- Generated bills follow the POS MRP-inclusive rule in `billing.price_cart`: tax is extracted from each inclusive item amount, CGST is rounded from the order taxable subtotal, and SGST is the residual. Discounts and round-off are zero, matching current POS checkout defaults.\n"
            "- Read `manifest.json` for source hash, counts, date coverage, validation details, key rules, and the current PBIP amount-type compatibility note.\n",
            encoding="utf-8",
        )

        source_hash_final = _sha256(source)
        if source_hash_before != source_hash_final:
            raise RuntimeError("Source database SHA-256 changed before staging was finalized.")
        manifest["source"]["sha256_after"] = source_hash_final
        manifest["source"]["sha256_unchanged"] = source_hash_before == source_hash_final
        (temp_dir / "manifest.json").write_text(
            json.dumps(_json_safe(manifest), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite existing staging output: {output}")
        os.rename(temp_dir, output)
    except Exception:
        # Retain a uniquely named incomplete directory for transparent review;
        # never recursively delete a path during this workflow.
        raise

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--regenerate-overlay-only",
        action="store_true",
        help="regenerate demo_overlay/ using the staged source CSVs without reading SQLite",
    )
    args = parser.parse_args()
    if args.regenerate_overlay_only:
        result = regenerate_overlay_only(args.output)
    else:
        result = export(args.source, args.output)
    print(json.dumps(_json_safe({
        "output_directory": str(args.output.resolve()),
        "source_sha256": result["source"]["sha256_after"],
        "source_counts": result["source"]["counts"],
        "synthetic_demo_counts": {
            "orders": result["synthetic_demo_overlay"]["orders"],
            "order_items": result["synthetic_demo_overlay"]["order_items"],
        },
        "source_quality_status": result["source"]["quality_status"],
        "synthetic_validation": result["synthetic_demo_overlay"]["validation"],
    }), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
