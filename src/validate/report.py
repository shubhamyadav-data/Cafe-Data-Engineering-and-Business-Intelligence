from datetime import datetime
from pathlib import Path
from typing import Any

from src.validate.quality import format_inr
from src.validate.warehouse import WarehouseSnapshot


def _check_table(checks: list[dict[str, Any]]) -> list[str]:
    lines = ["| Check | Result | Count | Details |", "|---|---:|---:|---|"]
    for check in checks:
        detail = str(check["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {check['name']} | {check['status']} | {check['failures']} | {detail} |"
        )
    return lines


def render_data_quality_report(
    source_quality: dict[str, Any],
    warehouse_quality: dict[str, Any],
    warehouse: WarehouseSnapshot,
    source_path: Path,
    generated_at: datetime,
) -> str:
    lines = [
        "# Phase 5 — Data Quality & Reconciliation Report",
        "",
        f"- Generated: `{generated_at.isoformat(timespec='seconds')}`",
        f"- Source: `{source_path}` (read-only SQLite snapshot)",
        f"- Source quality status: **{source_quality['overall_status']}**",
        f"- Warehouse status: **{warehouse_quality['status']}**",
        "",
        "## Scope and safety",
        "",
        "- This report performs source extraction in SQLite read-only mode and uses a PostgreSQL `READ ONLY` transaction for warehouse inspection.",
        "- It performs no warehouse writes, does not run ETL `--load`, and does not apply schema migrations.",
        "- The original POS database was not modified by the report process.",
        "- Financial values are reported in INR (₹).",
        "",
        "## Source and transformed record counts",
        "",
        "| Entity | Source | Transformed | Rejected |",
        "|---|---:|---:|---:|",
    ]
    for entity in ("orders", "order_items", "products"):
        lines.append(
            f"| {entity} | {source_quality['source_counts'].get(entity, 0)} "
            f"| {source_quality['transformed_counts'].get(entity, 0)} "
            f"| {source_quality['reject_counts'].get(entity, 0)} |"
        )
    lines.extend(["", f"Total rejected records: **{source_quality['rejected_total']}**.", ""])

    lines.extend(
        [
            "## Demo and non-demo records",
            "",
            "Demo orders are identified by an invoice number beginning with `DEMO/` (case-insensitive). "
            "They are kept distinct and are not silently excluded from the ETL.",
            "",
            "| Record class | Orders | Items | Units | Order total | Item total | Taxable item total |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for label, title in (("demo", "Demo"), ("non_demo", "Non-demo")):
        group = source_quality["demo_groups"][label]
        financials = group["financials"]
        lines.append(
            f"| {title} | {group['orders']} | {group['order_items']} | {group['units']} "
            f"| {format_inr(financials['order_total'])} "
            f"| {format_inr(financials['item_total'])} "
            f"| {format_inr(financials['taxable_item_total'])} |"
        )
    lines.extend(["", "## Payment methods", ""])
    lines.extend(
        [
            "| Method | Orders | Demo orders / total | Non-demo orders / total | Combined total |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for method, metrics in sorted(source_quality["payments"].items()):
        lines.append(
            f"| {method} | {metrics['orders']} "
            f"| {metrics['demo_orders']} / {format_inr(metrics['demo_total'])} "
            f"| {metrics['non_demo_orders']} / {format_inr(metrics['non_demo_total'])} "
            f"| {format_inr(metrics['total'])} |"
        )

    lines.extend(
        [
            "",
            "## Financial and GST validation",
            "",
            f"Configured rates: CGST **{source_quality['gst_rates']['cgst']}%**, "
            f"SGST **{source_quality['gst_rates']['sgst']}%**.",
            "",
        ]
    )
    gst_check = next(
        (
            check for check in source_quality["checks"]
            if check["name"] == "sgst_independent_rate_rounding"
        ),
        None,
    )
    if gst_check:
        lines.extend(
            [
                f"- Independent SGST rounding: **{gst_check['status']}**; "
                f"{gst_check['failures']} order(s) differ.",
                f"- {gst_check['detail']}",
                "- The POS stores SGST as the residual after total, subtotal, discount, round-off and CGST. "
                "The report preserves that source behavior; it does not recalculate or overwrite it.",
                "",
            ]
        )
    lines.extend(_check_table(source_quality["checks"]))

    lines.extend(
        [
            "",
            "## Warehouse table counts",
            "",
            "| Warehouse table | Rows |",
            "|---|---:|",
        ]
    )
    for table, count in warehouse.table_counts.items():
        lines.append(f"| `roddy.{table}` | {count} |")
    lines.extend(
        [
            "",
            f"Warehouse/source reconciliation status: **{warehouse_quality['status']}**.",
            "",
        ]
    )
    if warehouse_quality["status"] == "NOT_LOADED":
        lines.append(
            "The warehouse fact tables are empty. This is reported as `NOT_LOADED`, "
            "not as a source-versus-warehouse mismatch."
        )
    else:
        differences = warehouse_quality["source_warehouse_differences"]
        lines.extend(
            [
                "| Comparison | Count |",
                "|---|---:|",
                f"| Source orders missing in warehouse | {differences['orders_missing_in_warehouse']} |",
                f"| Warehouse orders absent from source | {differences['orders_only_in_warehouse']} |",
                f"| Changed existing orders | {differences['orders_with_changed_values']} |",
                f"| Source items missing in warehouse | {differences['items_missing_in_warehouse']} |",
                f"| Warehouse items absent from source | {differences['items_only_in_warehouse']} |",
                f"| Changed existing items | {differences['items_with_changed_values']} |",
                "",
            ]
        )
    lines.extend(
        [
            f"Incremental/watermark status: **{warehouse_quality['incremental']['status']}**.",
            f"- Source maximum order ID: `{warehouse_quality['incremental']['source_max_order_id']}`",
            f"- Warehouse watermark order ID: `{warehouse_quality['incremental']['watermark_order_id']}`",
            "- Incremental behavior is insert-only and idempotent by source IDs. The current pipeline extracts a full source snapshot; "
            "the watermark is recorded as a high-water mark and is not used to skip extraction. "
            "Existing-row changes and source removals are flagged for manual reconciliation; no target rows are overwritten or deleted.",
            "",
            "## Audit and reject monitoring",
            "",
            f"- Existing warehouse audit rows by status: `{warehouse.audit_status_counts}`",
            f"- Existing warehouse reject rows: `{warehouse.table_counts['etl_rejects']}`",
            f"- Existing watermark rows: `{warehouse.table_counts['etl_watermark']}`",
            "",
            "## Load approval status",
            "",
            "**No POS records have been loaded into Supabase.** This report did not run `--load`; "
            "the initial live warehouse load remains pending separate approval.",
            "",
        ]
    )
    return "\n".join(lines)
