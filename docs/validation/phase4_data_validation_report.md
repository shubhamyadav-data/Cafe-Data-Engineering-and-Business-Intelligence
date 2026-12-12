# Phase 4 — Data Validation Report

- **Project:** Roddy Coffee Data Engineering & BI
- **Status:** ETL implementation and dry-run validation complete
- **Warehouse load:** Pending explicit approval; no POS records have been loaded
- **Source database:** `C:\Users\KING\Downloads\RoddysCoffee-Windows-v5\roddy_cafe.db`
- **Currency:** INR (₹), verified from the POS order display and receipt formatting

All source inspection and validation used SQLite read-only access. The ETL
default dry-run does not connect to Supabase. The source SQLite file's SHA-256
checksum was unchanged before and after the dry-run.

## 1. Source and transformation counts

| Record type | Source rows | Transformed rows | Rejected rows |
|---|---:|---:|---:|
| Orders | 3,005 | 3,005 | 0 |
| Order items | 5,840 | 5,840 | 0 |
| Products | 32 | 32 | 0 |

The source contains 305 distinct order dates. All 32 products are currently
active. All orders have GST-inclusive pricing. Current payment methods are
Card, Cash and UPI; current order types are Delivery and Takeaway.

## 2. Demo and non-demo records

An order is classified as demo when its invoice number starts with `DEMO/`.
The source contains 3,000 demo orders and 5 non-demo orders.

| Record group | Orders | Order-item rows | Units sold |
|---|---:|---:|---:|
| Demo | 3,000 | 5,832 | 6,000 |
| Non-demo | 5 | 8 | 8 |
| **Total** | **3,005** | **5,840** | **6,008** |

Demo rows are retained and explicitly flagged; they are not silently discarded.

## 3. Order and item financial reconciliation

All **3,005 of 3,005** orders pass each reconciliation below:

- Order total equals the sum of its order-item `total` values.
- Order subtotal equals the sum of its items' `taxable_total` values.
- Order total equals subtotal minus discount plus CGST, SGST and round-off.

| Group | Order total | Sum of item totals | Subtotal | Sum of taxable item values |
|---|---:|---:|---:|---:|
| Demo | ₹848,287.00 | ₹848,287.00 | ₹807,902.56 | ₹807,902.56 |
| Non-demo | ₹876.00 | ₹876.00 | ₹834.31 | ₹834.31 |
| **Total** | **₹849,163.00** | **₹849,163.00** | **₹808,736.87** | **₹808,736.87** |

Discounts and round-off are zero for all current source orders. The source line
totals and order totals therefore reconcile without a discount allocation.

## 4. GST reconciliation

The POS settings specify CGST 2.5% and SGST 2.5%. All orders reconcile to their
saved GST-inclusive totals.

| Group | CGST | SGST | Total GST |
|---|---:|---:|---:|
| Demo | ₹20,196.34 | ₹20,188.10 | ₹40,384.44 |
| Non-demo | ₹20.85 | ₹20.84 | ₹41.69 |
| **Total** | **₹20,217.19** | **₹20,208.94** | **₹40,426.13** |

CGST matches the configured 2.5% calculation rounded per order for all 3,005
orders. The POS calculates SGST as the residual needed to reconcile the
GST-inclusive item totals after taxable subtotal and CGST. That residual
reconciles for all 3,005 orders.

### SGST rounding difference

Independently rounding SGST to 2.5% of each order's subtotal produces a
different result for 1,583 orders: the saved residual differs by exactly ₹0.01
per order. The sum of independently rounded SGST would be ₹20,217.19; the saved
residual SGST is ₹20,208.94, a difference of **₹8.25**. The saved CGST and SGST
still sum to the GST amount that reconciles to the GST-inclusive bill total.
This is the POS's existing rounding behavior and is documented here, not
silently changed by the ETL.

## 5. Payment method counts and totals

| Payment method | Orders | Demo orders | Demo total | Non-demo orders | Non-demo total | Total |
|---|---:|---:|---:|---:|---:|---:|
| Card | 292 | 292 | ₹82,644.00 | 0 | ₹0.00 | ₹82,644.00 |
| Cash | 871 | 869 | ₹246,491.00 | 2 | ₹328.00 | ₹246,819.00 |
| UPI | 1,842 | 1,839 | ₹519,152.00 | 3 | ₹548.00 | ₹519,700.00 |
| **Total** | **3,005** | **3,000** | **₹848,287.00** | **5** | **₹876.00** | **₹849,163.00** |

## 6. Referential and basic data-quality checks

| Check | Result |
|---|---:|
| Duplicate invoice numbers | 0 |
| Duplicate order-item identifiers | 0 |
| Items without a parent order | 0 |
| Items without a referenced product | 0 |
| Orders without any items | 0 |
| Items whose product-name snapshot differs from the current product name | 0 |
| Missing `taxable_total` values | 0 |
| Non-positive quantities | 0 |
| Negative item prices or totals | 0 |
| Foreign-key violations | 0 |

The 5,840 item rows map through `order_id` to their parent orders and through
`product_id` to the product table. Each current item name snapshot also matches
the referenced product's current name.

## 7. Demo identification and Power BI filtering

The additive warehouse migration provides `fact_orders.is_demo`. The ETL sets it
from the `DEMO/` invoice prefix, so demo and non-demo orders remain
distinguishable in the warehouse.

Power BI can exclude demo orders by filtering `fact_orders[is_demo]` to `FALSE`.
For product measures, create a one-to-many relationship from
`fact_orders[source_order_id]` to `fact_sales[source_order_id]` and apply the
same filter so it propagates to order items. This filter has not yet been
implemented in a Power BI report.

## 8. Expected inserts into the nine warehouse tables

The current warehouse contains zero rows in all nine tables. Assuming the
validated source remains unchanged and no other process writes to the
warehouse, a first approved `--load` would attempt the following:

| Warehouse table | Expected inserts | Contents |
|---|---:|---|
| `dim_date` | 305 | One row per distinct order date |
| `dim_product` | 32 | Source product IDs and current product attributes |
| `dim_payment_method` | 3 | Card, Cash and UPI |
| `dim_order_type` | 2 | Delivery and Takeaway |
| `fact_orders` | 3,005 | Order-grain sales, including `is_demo` |
| `fact_sales` | 5,840 | Item-grain sales, including product-name snapshots |
| `etl_audit_log` | 1 | Run ID, status and source/loaded/rejected counts |
| `etl_rejects` | 0 | No source rows were rejected in this dry-run |
| `etl_watermark` | 1 | Source marker with maximum order ID 3,005 |

The loader uses `ON CONFLICT DO NOTHING` for dimension and fact rows; it does
not overwrite existing warehouse facts or dimensions. Audit and watermark
metadata are separate operational records. The migration only adds
`fact_orders.is_demo` and nullable `fact_sales.source_product_name`.

## 9. Supabase load status

**No POS records have been loaded into Supabase.** The nine warehouse tables
remain empty. The schema migration has been applied and verified, but the
`--load` command has not been run. A separate approval is required before the
initial live warehouse data load.
