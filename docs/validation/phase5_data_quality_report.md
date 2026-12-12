# Phase 5 — Data Quality & Reconciliation Report

- Generated: `2026-12-09T18:16:08`
- Source: `C:\Users\KING\Downloads\RoddysCoffee-Windows-v5\roddy_cafe.db` (read-only SQLite snapshot)
- Source quality status: **WARN**
- Warehouse status: **NOT_LOADED**

## Scope and safety

- This report performs source extraction in SQLite read-only mode and uses a PostgreSQL `READ ONLY` transaction for warehouse inspection.
- It performs no warehouse writes, does not run ETL `--load`, and does not apply schema migrations.
- The original POS database was not modified by the report process.
- Financial values are reported in INR (₹).

## Source and transformed record counts

| Entity | Source | Transformed | Rejected |
|---|---:|---:|---:|
| orders | 3005 | 3005 | 0 |
| order_items | 5840 | 5840 | 0 |
| products | 32 | 32 | 0 |

Total rejected records: **0**.

## Demo and non-demo records

Demo orders are identified by an invoice number beginning with `DEMO/` (case-insensitive). They are kept distinct and are not silently excluded from the ETL.

| Record class | Orders | Items | Units | Order total | Item total | Taxable item total |
|---|---:|---:|---:|---:|---:|---:|
| Demo | 3000 | 5832 | 6000 | ₹848,287.00 | ₹848,287.00 | ₹807,902.56 |
| Non-demo | 5 | 8 | 8 | ₹876.00 | ₹876.00 | ₹834.31 |

## Payment methods

| Method | Orders | Demo orders / total | Non-demo orders / total | Combined total |
|---|---:|---:|---:|---:|
| Card | 292 | 292 / ₹82,644.00 | 0 / ₹0.00 | ₹82,644.00 |
| Cash | 871 | 869 / ₹246,491.00 | 2 / ₹328.00 | ₹246,819.00 |
| UPI | 1842 | 1839 / ₹519,152.00 | 3 / ₹548.00 | ₹519,700.00 |

## Financial and GST validation

Configured rates: CGST **2.5%**, SGST **2.5%**.

- Independent SGST rounding: **WARN**; 1583 order(s) differ.
- 1583 per-order values differ from independent rounding; independently rounded minus saved SGST is ₹8.25.
- The POS stores SGST as the residual after total, subtotal, discount, round-off and CGST. The report preserves that source behavior; it does not recalculate or overwrite it.

| Check | Result | Count | Details |
|---|---:|---:|---|
| duplicate_order_ids | PASS | 0 | Source orders must have unique IDs. |
| duplicate_invoice_numbers | PASS | 0 | Invoice numbers must be unique. |
| duplicate_item_ids | PASS | 0 | Order-item IDs must be unique. |
| duplicate_product_ids | PASS | 0 | Product IDs must be unique. |
| missing_required_order_fields | PASS | 0 | Required order identifiers and labels must be present. |
| missing_required_item_fields | PASS | 0 | Required item and reference fields must be present. |
| missing_required_product_fields | PASS | 0 | Required product fields must be present. |
| invalid_order_timestamps | PASS | 0 | POS timestamps must parse and remain local wall time. |
| invalid_quantities | PASS | 0 | Order-item quantities must be positive integers. |
| invalid_financial_values | PASS | 0 | Amounts must be finite and non-negative, except signed round-off. |
| invalid_product_prices | PASS | 0 | Current product prices must be finite and non-negative. |
| invalid_product_active_flags | PASS | 0 | Product active flags must be boolean. |
| invalid_gst_inclusive_flags | PASS | 0 | Order GST-inclusive flags must be boolean. |
| missing_taxable_totals | PASS | 0 | Legacy nulls use line total as the documented fallback. |
| items_without_parent_order | PASS | 0 | Every item must reference an order. |
| items_without_product | PASS | 0 | Every item must reference a product. |
| orders_without_items | PASS | 0 | Every order must have at least one item. |
| item_product_name_snapshot_differences | INFO | 0 | Differences may represent historical product-name snapshots. |
| transformation_rejections | PASS | 0 | Records rejected by the ETL transformer. |
| gst_rate_settings_present | PASS | 0 | CGST_RATE and SGST_RATE must be finite numeric percentages from 0 to 100. |
| order_total_matches_item_totals | PASS | 0 | 3005 of 3005 orders matched. |
| subtotal_matches_taxable_item_totals | PASS | 0 | 3005 of 3005 orders matched. |
| order_total_matches_financial_formula | PASS | 0 | 3005 of 3005 orders matched. |
| cgst_matches_configured_rate | PASS | 0 | 3005 of 3005 orders matched the configured rate. |
| sgst_matches_pos_residual | PASS | 0 | 3005 of 3005 orders matched the POS residual calculation. |
| sgst_independent_rate_rounding | WARN | 1583 | 1583 per-order values differ from independent rounding; independently rounded minus saved SGST is ₹8.25. |

## Warehouse table counts

| Warehouse table | Rows |
|---|---:|
| `roddy.dim_date` | 0 |
| `roddy.dim_product` | 0 |
| `roddy.dim_payment_method` | 0 |
| `roddy.dim_order_type` | 0 |
| `roddy.fact_orders` | 0 |
| `roddy.fact_sales` | 0 |
| `roddy.etl_audit_log` | 0 |
| `roddy.etl_rejects` | 0 |
| `roddy.etl_watermark` | 0 |

Warehouse/source reconciliation status: **NOT_LOADED**.

The warehouse fact tables are empty. This is reported as `NOT_LOADED`, not as a source-versus-warehouse mismatch.
Incremental/watermark status: **NOT_LOADED**.
- Source maximum order ID: `3005`
- Warehouse watermark order ID: `None`
- Incremental behavior is insert-only and idempotent by source IDs. The current pipeline extracts a full source snapshot; the watermark is recorded as a high-water mark and is not used to skip extraction. Existing-row changes and source removals are flagged for manual reconciliation; no target rows are overwritten or deleted.

## Audit and reject monitoring

- Existing warehouse audit rows by status: `{}`
- Existing warehouse reject rows: `0`
- Existing watermark rows: `0`

## Load approval status

**No POS records have been loaded into Supabase.** This report did not run `--load`; the initial live warehouse load remains pending separate approval.
