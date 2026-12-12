# Phase 7 — Power BI implementation design

**Scope:** implementation notes for the editable PBIP dashboard and its local
synthetic-data model. The project uses no live warehouse connection and makes
no database connection.

## Model and grain safeguards

### Tables

Use the six analytical tables represented by the local CSV fixtures:

- Order fact: `fact_orders`
- Item fact: `fact_sales`
- Dimensions: `dim_product`, `dim_payment_method`, `dim_order_type`, and
  `dim_date`

The ETL operational tables (`etl_audit_log`, `etl_rejects`, and
`etl_watermark`) are not business-report inputs.

### Relationships

Create one-to-many, single-direction relationships:

| One side | Many side | Filter direction |
|---|---|---|
| `dim_product[product_key]` | `fact_sales[product_key]` | Dimension to item fact |
| `dim_payment_method[payment_key]` | `fact_orders[payment_key]` | Dimension to order fact |
| `dim_order_type[order_type_key]` | `fact_orders[order_type_key]` | Dimension to order fact |
| `fact_orders[source_order_id]` | `fact_sales[source_order_id]` | Order fact to item fact |
| Calendar date key | `fact_orders[date_key]` | Calendar to order fact |

Do not enable bidirectional relationships. A product filter reaches
`fact_sales` but cannot travel backward through the order-to-sales relationship
to `fact_orders`. Therefore product slicers must not change order revenue,
order count, or AOV. Do not use DAX `TREATAS` or another filter bridge to make
product selections filter order-grain measures.

`dim_date` in the fixture contains only observed order dates. For continuous
time-intelligence behavior, create a **model-only** Calendar spanning the
fixture's minimum and maximum dates and relate its `date_key` to
`fact_orders[date_key]`. Do not keep a second active date relationship. Derive
the Calendar attributes within the Power BI model; no warehouse table or
schema change is required.

### Measure groups

Keep measures visibly separated by grain, for example in display folders
`Order measures`, `Item measures`, and `Tax measures`.

Order-grain measures read only `fact_orders`:

```DAX
Genuine Orders :=
CALCULATE(
    DISTINCTCOUNT(fact_orders[source_order_id]),
    fact_orders[is_demo] = FALSE()
)

Genuine GST-inclusive Bill Revenue :=
CALCULATE(
    SUM(fact_orders[total_amount]),
    fact_orders[is_demo] = FALSE()
)

Genuine Taxable Sales After Discounts :=
CALCULATE(
    SUMX(
        fact_orders,
        fact_orders[subtotal] - fact_orders[discount_amount]
    ),
    fact_orders[is_demo] = FALSE()
)

Genuine AOV :=
DIVIDE(
    [Genuine GST-inclusive Bill Revenue],
    [Genuine Orders]
)
```

Item-grain measures read `fact_sales`; the parent order filter excludes demo
items through the single-direction relationship:

```DAX
Genuine Units :=
CALCULATE(
    SUM(fact_sales[quantity]),
    fact_orders[is_demo] = FALSE()
)

Genuine Gross Item-Line Amount :=
CALCULATE(
    SUM(fact_sales[line_total]),
    fact_orders[is_demo] = FALSE()
)
```

Do not use `fact_sales` to calculate order revenue, order count, or AOV.
Conversely, do not use order totals as product-level revenue. Product visuals
use item units and `line_total`; order-level discounts are not allocated to
items, so item-line amount is not net of discounts.

Tax measures sum the saved order fields under the genuine-order filter:
saved CGST is `SUM(fact_orders[cgst_amount])`, saved SGST is
`SUM(fact_orders[sgst_amount])`, and saved total GST is their sum. Do not
recompute either component from a rate. The synthetic fixture's simple tax
values validate aggregation only; they do not represent the POS's residual
rounding.

### Order-view selector

`'Order View'[View]` is a disconnected, single-select table with **Genuine
Orders**, **Demo Orders**, and **All Orders** values. A synchronized slicer is
present on all three pages and saves Genuine Orders as the opening selection.
Selected-view order measures switch among genuine measures, demo measures, and
all-order totals. Selected-view item measures apply the same class through the
one-way `fact_orders` → `fact_sales` relationship. The selector is not related
to either fact table and does not use a product filter bridge. The separately
labeled class-comparison visuals retain both Genuine Orders and Demo Orders.

Month-over-month bill growth uses a contiguous Calendar and
`DIVIDE(current - previous, previous)`. Return blank growth and a separate
status when the previous calendar month is missing or has zero revenue. Never
interpret an absent month as zero growth. The synthetic fixture includes both
a zero-revenue February and no May activity to exercise these cases.

## Page 1 — Sales Overview

**Purpose:** show sales and order activity for the selected order view over
time, plus payment and peak-period patterns.

**KPI cards**

- Selected Orders
- Selected GST-inclusive Bill Revenue
- Selected Taxable Sales After Discounts
- Selected AOV
- Selected month-over-month bill-revenue growth and status

All order cards use order-grain measures and follow the synchronized selector.
The opening view is Genuine Orders; the page retains its synthetic-data label.

**Visuals**

- Daily/monthly bill revenue and taxable-sales trend, with clear labels for
  both measures.
- Monthly bill-revenue growth and growth status; blank/zero prior-month cases
  must not show a fabricated percentage.
- Order count by payment method and by order type.
- Genuine order count by weekday and local POS hour. The timestamp is local
  wall time; do not apply timezone conversion.

**Slicers and interactions**

- Synchronized order view, Calendar/date, payment method, and order type.
- The order-view selector controls measures and detail tables. Date, payment,
  and order-type filters apply to order measures and flow from orders to item
  rows.
- No product slicer on this page. If a synchronized product slicer is later
  added elsewhere, the one-way relationships still prevent it filtering these
  order-grain KPI measures.

## Page 2 — Product Performance

**Purpose:** compare product sales using item-grain quantities and source line
amounts.

**Visuals**

- Top 10 products by units sold (horizontal bar).
- Top 10 products by gross item-line amount (separate horizontal bar).
- Monthly product trend for units and gross item-line amount.
- Product/category detail table with stable `source_product_id`, current
  product name/category, units, and gross item-line amount.

Rank products using stable source product IDs as tie-breakers. Product names
and categories are current attributes, not historical snapshots. Label
`line_total` as gross/source item-line amount; order-level discounts are not
allocated by product.

**Slicers and interactions**

- Calendar/date and product/category.
- Product selections filter only item-grain visuals and measures.
- Do not display order revenue, order count, or AOV on this page as
  product-filtered metrics.

## Page 3 — Financial Analytics

**Purpose:** present saved fixture tax amounts for the selected view and keep
genuine/demo comparisons distinct.

**Selected-view KPI cards**

- GST-inclusive bill revenue (`fact_orders.total_amount`)
- Taxable sales after discounts (`subtotal - discount_amount`)
- Saved CGST
- Saved SGST
- Saved total GST (saved CGST plus saved SGST)

**Visuals**

- Monthly saved CGST and SGST comparison.
- Detail table for bill total, taxable sales after discounts, saved CGST,
  saved SGST, and saved total GST.
- A visibly separate genuine/demo comparison for order counts and order
  totals. It intentionally retains both classes regardless of selector state.
  Keep any item counts or item amounts in a separate item-grain visual
  or measure group; do not combine them with order totals in a single
  aggregation.
- GST note: preserve the [Phase 4 source result](validation/phase4_data_validation_report.md)
  that the POS saves SGST as a residual. Independent per-order rounding
  differs on 1,583 source orders by a net ₹8.25; the report must show saved
  values rather than recalculate them.

**Slicers and interactions**

- Synchronized order view, Calendar/date, payment method, and order type.
- The KPI cards follow the selector; the comparison visual intentionally
  includes both classes and labels them explicitly.

## Branding and image assets

Use the consistent espresso brown `#4A2C20`, coffee `#9A6847`, warm ivory
`#F7F2EA`, and charcoal `#33302D` theme across all pages. The header carries
the original Roddy Coffee wordmark and cup/bean mark, plus “Sales & Business
Intelligence.” Coffee photographs are placed in the header and documented
with source and license information in
[`powerbi/assets/IMAGE_SOURCES.md`](../powerbi/assets/IMAGE_SOURCES.md).

## Formatting and empty-data behavior

- Keep all amounts numeric in the model; format financial visuals in INR (₹)
  with two decimal places. No currency conversion.
- Display counts and quantities as whole numbers.
- Distinguish GST-inclusive bill revenue from taxable sales after discounts in
  titles, axes, tooltips, and exported summaries.
- Guard ratios with `DIVIDE`. With an empty or zero-denominator fixture,
  show blank or a clearly labeled unavailable state rather than infinity,
  errors, or success-shaped zero growth.
- Keep synthetic fixture values visibly marked as synthetic; do not present
  them as actual sales.

## Validation checklist

1. Confirm all six fixture CSVs load and their keys resolve across dimensions
   and facts.
2. Confirm one order with multiple item rows is counted once in bill revenue,
   order count, and AOV.
3. Select one product and verify order revenue, order count, and AOV do not
   change, while item units/line amount do.
4. Verify all three selector states on all pages, Genuine Orders is the opening
   state, and the comparison visual continues to show both classes.
5. Verify March growth handles zero February revenue and June growth handles
   the missing May month without displaying a misleading percentage.
6. Verify saved CGST/SGST totals, labels for bill revenue versus taxable
   sales, and INR formatting.
7. Reconcile only against synthetic fixture expectations during initial
   development. Do not connect to Supabase or read the POS database.

## Scope boundary

This implementation preserves the existing warehouse schema, previous
phases, and source POS. Development is local and synthetic-only. Supabase
connections, live ETL loads, report publishing, changes to the PBIX backup,
commits, and pushes remain out of scope.
