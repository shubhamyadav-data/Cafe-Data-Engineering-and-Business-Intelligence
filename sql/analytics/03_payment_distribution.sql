SELECT
    payment.payment_method,
    COUNT(DISTINCT orders.source_order_id) AS order_count,
    SUM(orders.total_amount) AS gst_inclusive_bill_revenue,
    SUM(orders.subtotal - orders.discount_amount) AS taxable_sales_after_discounts,
    ROUND(
        SUM(orders.total_amount)
            / NULLIF(COUNT(DISTINCT orders.source_order_id), 0),
        2
    ) AS average_gst_inclusive_bill_value
FROM roddy.fact_orders AS orders
JOIN roddy.dim_payment_method AS payment
    ON payment.payment_key = orders.payment_key
WHERE orders.is_demo IS FALSE
GROUP BY payment.payment_method
ORDER BY gst_inclusive_bill_revenue DESC, payment.payment_method;
