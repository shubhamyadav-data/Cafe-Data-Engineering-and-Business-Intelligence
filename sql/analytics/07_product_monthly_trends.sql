SELECT
    date_trunc('month', calendar.date_value)::date AS month_start,
    product.source_product_id,
    product.product_name,
    product.category,
    SUM(sales.quantity) AS units_sold,
    SUM(sales.line_total) AS gross_item_line_amount,
    SUM(sales.taxable_amount) AS reported_taxable_item_amount,
    COUNT(*) FILTER (WHERE sales.taxable_amount IS NULL) AS missing_taxable_amount_rows
FROM roddy.fact_sales AS sales
JOIN roddy.fact_orders AS orders
    ON orders.source_order_id = sales.source_order_id
JOIN roddy.dim_date AS calendar
    ON calendar.date_key = orders.date_key
JOIN roddy.dim_product AS product
    ON product.product_key = sales.product_key
WHERE orders.is_demo IS FALSE
GROUP BY
    date_trunc('month', calendar.date_value)::date,
    product.source_product_id,
    product.product_name,
    product.category
ORDER BY month_start, product.source_product_id;
