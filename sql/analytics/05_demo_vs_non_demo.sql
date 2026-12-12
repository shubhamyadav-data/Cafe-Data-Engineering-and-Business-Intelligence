WITH order_metrics AS (
    SELECT
        is_demo,
        COUNT(DISTINCT source_order_id) AS order_count,
        SUM(total_amount) AS gst_inclusive_bill_revenue,
        SUM(subtotal - discount_amount) AS taxable_sales_after_discounts,
        SUM(cgst_amount) AS saved_cgst_amount,
        SUM(sgst_amount) AS saved_sgst_amount,
        SUM(cgst_amount + sgst_amount) AS saved_total_gst_amount
    FROM roddy.fact_orders
    GROUP BY is_demo
),
item_metrics AS (
    SELECT
        orders.is_demo,
        COUNT(sales.source_item_id) AS item_row_count,
        COALESCE(SUM(sales.quantity), 0) AS units_sold,
        SUM(sales.line_total) AS gross_item_line_amount,
        SUM(sales.taxable_amount) AS reported_taxable_item_amount,
        COUNT(*) FILTER (WHERE sales.taxable_amount IS NULL) AS missing_taxable_amount_rows
    FROM roddy.fact_orders AS orders
    JOIN roddy.fact_sales AS sales
        ON sales.source_order_id = orders.source_order_id
    GROUP BY orders.is_demo
)
SELECT
    CASE WHEN orders.is_demo THEN 'DEMO' ELSE 'NON_DEMO' END AS record_class,
    orders.order_count,
    orders.gst_inclusive_bill_revenue,
    orders.taxable_sales_after_discounts,
    orders.saved_cgst_amount,
    orders.saved_sgst_amount,
    orders.saved_total_gst_amount,
    COALESCE(items.item_row_count, 0) AS item_row_count,
    COALESCE(items.units_sold, 0) AS units_sold,
    items.gross_item_line_amount,
    items.reported_taxable_item_amount,
    COALESCE(items.missing_taxable_amount_rows, 0) AS missing_taxable_amount_rows
FROM order_metrics AS orders
LEFT JOIN item_metrics AS items
    ON items.is_demo = orders.is_demo
ORDER BY orders.is_demo;
