WITH genuine_orders AS (
    SELECT
        d.date_value,
        o.source_order_id,
        o.total_amount AS gst_inclusive_bill_revenue,
        o.subtotal - o.discount_amount AS taxable_sales_after_discounts
    FROM roddy.fact_orders AS o
    JOIN roddy.dim_date AS d
        ON d.date_key = o.date_key
    WHERE o.is_demo IS FALSE
),
daily_summary AS (
    SELECT
        'DAILY'::text AS period_grain,
        date_value AS period_start,
        COUNT(DISTINCT source_order_id) AS order_count,
        SUM(gst_inclusive_bill_revenue) AS gst_inclusive_bill_revenue,
        SUM(taxable_sales_after_discounts) AS taxable_sales_after_discounts
    FROM genuine_orders
    GROUP BY date_value
),
weekly_summary AS (
    SELECT
        'WEEKLY'::text AS period_grain,
        date_trunc('week', date_value)::date AS period_start,
        COUNT(DISTINCT source_order_id) AS order_count,
        SUM(gst_inclusive_bill_revenue) AS gst_inclusive_bill_revenue,
        SUM(taxable_sales_after_discounts) AS taxable_sales_after_discounts
    FROM genuine_orders
    GROUP BY date_trunc('week', date_value)::date
),
monthly_summary AS (
    SELECT
        'MONTHLY'::text AS period_grain,
        date_trunc('month', date_value)::date AS period_start,
        COUNT(DISTINCT source_order_id) AS order_count,
        SUM(gst_inclusive_bill_revenue) AS gst_inclusive_bill_revenue,
        SUM(taxable_sales_after_discounts) AS taxable_sales_after_discounts
    FROM genuine_orders
    GROUP BY date_trunc('month', date_value)::date
),
period_summary AS (
    SELECT * FROM daily_summary
    UNION ALL
    SELECT * FROM weekly_summary
    UNION ALL
    SELECT * FROM monthly_summary
)
SELECT
    p.period_grain,
    p.period_start,
    p.order_count,
    p.gst_inclusive_bill_revenue,
    p.taxable_sales_after_discounts,
    ROUND(
        p.gst_inclusive_bill_revenue / NULLIF(p.order_count, 0),
        2
    ) AS average_gst_inclusive_bill_value,
    prior_month.gst_inclusive_bill_revenue AS previous_month_bill_revenue,
    CASE
        WHEN p.period_grain <> 'MONTHLY'
            OR prior_month.period_start IS NULL
            OR prior_month.gst_inclusive_bill_revenue = 0
        THEN NULL
        ELSE ROUND(
            100.0 * (
                p.gst_inclusive_bill_revenue
                - prior_month.gst_inclusive_bill_revenue
            ) / NULLIF(prior_month.gst_inclusive_bill_revenue, 0),
            2
        )
    END AS month_over_month_revenue_growth_percent,
    CASE
        WHEN p.period_grain <> 'MONTHLY' THEN 'NOT_APPLICABLE'
        WHEN prior_month.period_start IS NULL THEN 'NO_PRIOR_MONTH'
        WHEN prior_month.gst_inclusive_bill_revenue = 0 THEN 'ZERO_PRIOR_MONTH'
        ELSE 'CALCULATED'
    END AS month_over_month_growth_status
FROM period_summary AS p
LEFT JOIN monthly_summary AS prior_month
    ON p.period_grain = 'MONTHLY'
    AND prior_month.period_start = (p.period_start - INTERVAL '1 month')::date
ORDER BY
    CASE p.period_grain
        WHEN 'DAILY' THEN 1
        WHEN 'WEEKLY' THEN 2
        WHEN 'MONTHLY' THEN 3
    END,
    p.period_start;
