SELECT
    date_trunc('month', calendar.date_value)::date AS month_start,
    COUNT(DISTINCT orders.source_order_id) AS order_count,
    SUM(orders.cgst_amount) AS saved_cgst_amount,
    SUM(orders.sgst_amount) AS saved_sgst_amount,
    SUM(orders.cgst_amount + orders.sgst_amount) AS saved_total_gst_amount
FROM roddy.fact_orders AS orders
JOIN roddy.dim_date AS calendar
    ON calendar.date_key = orders.date_key
WHERE orders.is_demo IS FALSE
GROUP BY date_trunc('month', calendar.date_value)::date
ORDER BY month_start;
