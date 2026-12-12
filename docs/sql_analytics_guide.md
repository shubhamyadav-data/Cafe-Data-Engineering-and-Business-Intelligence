# Roddy Coffee SQL Analytics Guide

This guide describes the read-only PostgreSQL queries in `sql/analytics/`.
They use only the existing `roddy` warehouse schema. The source POS remains
separate, and these queries do not load or change data.

## Rules shared by the queries

- Monetary values remain numeric INR. No currency conversion or display-symbol
  formatting is performed in SQL.
- Genuine-business KPIs filter `fact_orders.is_demo IS FALSE`. The
  demo-comparison query intentionally includes both classes.
- `fact_orders` is order grain; `fact_sales` is item grain. Never sum order
  amounts after joining orders to item rows.
- **GST-inclusive bill revenue** means `fact_orders.total_amount`, the final
  order total in the POS. **Taxable sales after discounts** means
  `subtotal - discount_amount`. They are different measures.
- Item queries use `fact_sales.line_total` as the source gross item-line amount.
  Order-level discounts are not allocated to product lines, so that measure is
  not net-of-discount product revenue. `taxable_amount` is reported separately
  at item grain and may be null.
- GST analysis sums the saved per-order `cgst_amount` and `sgst_amount`. It does
  not independently recompute SGST; this preserves the POS residual rounding.
- Product reporting groups by stable `source_product_id`. Product name and
  category come from current `dim_product` attributes, not historical
  slowly-changing dimensions.
- Dates use `dim_date.date_value`. Hour-of-day uses
  `fact_orders.source_order_timestamp`, a local POS timestamp with no timezone.
- An empty fact table produces no fabricated groups. AOV uses `NULLIF` to
  guard its denominator, and month-over-month growth is null when the
  immediately preceding calendar month is missing or has zero revenue.

## Query catalog

### `01_time_series_kpis.sql`

**Purpose:** Daily, weekly, and monthly genuine-order sales and order KPIs,
including monthly revenue growth.

**Tables and grain:** `fact_orders` joined to `dim_date`, grouped by one
calendar day, Monday-start week, or calendar month. It does not join `fact_sales`.

**Calculations:**

- `gst_inclusive_bill_revenue`: sum of order `total_amount`.
- `taxable_sales_after_discounts`: sum of `subtotal - discount_amount`.
- `order_count`: distinct `source_order_id`.
- `average_gst_inclusive_bill_value`: bill revenue divided by order count.
- `month_over_month_revenue_growth_percent`: percentage change against the
  immediately prior calendar month. A self-join on `period_start - 1 month`
  prevents a gap in observed months from being mistaken for the prior month.
  Growth is null with status `NO_PRIOR_MONTH` or `ZERO_PRIOR_MONTH` when it
  cannot be calculated; other grains report `NOT_APPLICABLE`.

**Expected output:** `period_grain`, `period_start`, order count, the two
separately labeled sales values, average bill value, previous-month bill
revenue, growth percentage, and growth status.

### `02_product_performance.sql`

**Purpose:** Return up to ten products ranked by quantity and up to ten ranked
by sales amount.

**Tables and grain:** `fact_sales` joined to its parent `fact_orders` and
`dim_product`; aggregate once per product ID, then rank the product results.

**Calculations:** `SUM(quantity)` and `SUM(line_total)`. The latter is labeled
`gross_item_line_amount`; it is not adjusted for order-level discounts.
`ROW_NUMBER` with stable tie-breakers returns no more than ten rows per ranking
basis.

**Expected output:** ranking basis, rank, source product ID, current name and
category, units sold, and gross item-line amount. Inactive products are not
filtered out because historical sales remain relevant.

### `03_payment_distribution.sql`

**Purpose:** Compare genuine order volume and sales values by payment method.

**Tables and grain:** `fact_orders` joined to `dim_payment_method`, grouped by
payment method at order grain.

**Expected output:** payment method, order count, GST-inclusive bill revenue,
taxable sales after discounts, and average GST-inclusive bill value. It does not
claim to represent separately recorded settlement amounts; the warehouse has
no payment-transaction fact.

### `04_gst_analysis.sql`

**Purpose:** Show the genuine-order GST components by calendar month.

**Tables and grain:** `fact_orders` joined to `dim_date`, grouped by month.

**Calculations:** Sum saved CGST, saved SGST, and their sum. SGST is not
recalculated from the configured percentage.

**Expected output:** month start, order count, saved CGST, saved SGST, and saved
total GST.

### `05_demo_vs_non_demo.sql`

**Purpose:** Compare demo and genuine activity without mixing order and item
grains.

**Tables and grain:** One CTE aggregates `fact_orders` by `is_demo`; a separate
CTE aggregates item rows after joining each item to its parent order. The two
class-level summaries are then joined.

**Calculations:** Order count, bill revenue, taxable sales after discounts,
saved taxes, item-row count, units, gross item-line amount, reported taxable
item amount, and count of null item taxable amounts.

**Expected output:** one row per class when present, with `DEMO` or `NON_DEMO`
label. Separate aggregation ensures each order amount is counted once even
when an order has multiple items.

### `06_peak_days_hours.sql`

**Purpose:** Identify busy weekdays and local POS order hours for genuine
orders.

**Tables and grain:** Weekday counts use `fact_orders` joined to `dim_date`;
hour counts use `fact_orders` alone. These aggregates are unioned only after
each is independently grouped.

**Expected output:** period type (`WEEKDAY` or `LOCAL_HOUR`), label, order
count, and GST-inclusive bill revenue. Hour labels represent the source local
wall clock, not a converted timezone.

### `07_product_monthly_trends.sql`

**Purpose:** Follow genuine item sales by product over calendar months.

**Tables and grain:** `fact_sales` joined to its parent order, `dim_date`, and
`dim_product`; grouped by month and stable source product ID.

**Expected output:** month, source product ID, current product name/category,
units sold, gross item-line amount, reported taxable item amount, and count of
null taxable item rows. The query does not sum order-level revenue.

## Supabase SQL Editor

1. Sign in to Supabase yourself and select the Roddy Coffee project.
2. Open **SQL Editor** and create a new query.
3. Copy one complete `.sql` file from `sql/analytics/` into the editor and run
   it as a `SELECT`. Repeat for other analyses as needed.
4. These files contain no DDL or DML. Do not add business-data writes or run the
   ETL loader as part of analytics.
5. The warehouse was empty at the time these scripts were developed, so an
   empty result is expected until the initial load receives separate approval.

## Validation and baseline

The local SQL tests use PGlite, an in-memory PostgreSQL engine. The test runner
creates a disposable database from the existing DDL, inserts tiny test-only
fixtures, and executes each analytics query inside a read-only transaction.
It does not use Supabase credentials or write to the live warehouse.

Run the isolated tests from the repository root:

```powershell
npm --prefix tests/sql_analytics ci
npm --prefix tests/sql_analytics test
```

The Phase 4 source baseline is 3,005 orders, 5,840 item rows, 3,000 demo and 5
non-demo orders, ₹849,163.00 total GST-inclusive bill value, ₹876.00
non-demo bill value, saved CGST ₹20,217.19, saved SGST ₹20,208.94, and 305
distinct order dates. These are source-report values; the empty warehouse
cannot produce them until an approved load. The Phase 4 report does not include
complete product rankings or every time-bucket result, so those are not claimed
as reconciled to that baseline.
