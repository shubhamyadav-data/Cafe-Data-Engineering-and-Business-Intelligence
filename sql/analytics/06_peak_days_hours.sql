WITH weekday_metrics AS (
    SELECT
        'WEEKDAY'::text AS peak_period,
        calendar.weekday_name AS period_value,
        MIN(EXTRACT(ISODOW FROM calendar.date_value)::integer) AS sort_value,
        COUNT(DISTINCT orders.source_order_id) AS order_count,
        SUM(orders.total_amount) AS gst_inclusive_bill_revenue
    FROM roddy.fact_orders AS orders
    JOIN roddy.dim_date AS calendar
        ON calendar.date_key = orders.date_key
    WHERE orders.is_demo IS FALSE
    GROUP BY calendar.weekday_name
),
hour_metrics AS (
    SELECT
        'LOCAL_HOUR'::text AS peak_period,
        LPAD(EXTRACT(HOUR FROM orders.source_order_timestamp)::integer::text, 2, '0')
            || ':00' AS period_value,
        EXTRACT(HOUR FROM orders.source_order_timestamp)::integer AS sort_value,
        COUNT(DISTINCT orders.source_order_id) AS order_count,
        SUM(orders.total_amount) AS gst_inclusive_bill_revenue
    FROM roddy.fact_orders AS orders
    WHERE orders.is_demo IS FALSE
    GROUP BY EXTRACT(HOUR FROM orders.source_order_timestamp)::integer
)
SELECT
    peak_period,
    period_value,
    order_count,
    gst_inclusive_bill_revenue
FROM (
    SELECT * FROM weekday_metrics
    UNION ALL
    SELECT * FROM hour_metrics
) AS peaks
ORDER BY peak_period, order_count DESC, sort_value;
