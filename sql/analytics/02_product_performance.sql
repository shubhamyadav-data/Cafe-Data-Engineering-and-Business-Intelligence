WITH genuine_item_sales AS (
    SELECT
        p.source_product_id,
        p.product_name,
        p.category,
        s.quantity,
        s.line_total
    FROM roddy.fact_sales AS s
    JOIN roddy.fact_orders AS o
        ON o.source_order_id = s.source_order_id
    JOIN roddy.dim_product AS p
        ON p.product_key = s.product_key
    WHERE o.is_demo IS FALSE
),
product_totals AS (
    SELECT
        source_product_id,
        product_name,
        category,
        SUM(quantity) AS units_sold,
        SUM(line_total) AS gross_item_line_amount
    FROM genuine_item_sales
    GROUP BY source_product_id, product_name, category
),
quantity_ranked AS (
    SELECT
        'TOP_10_BY_QUANTITY'::text AS ranking_basis,
        ROW_NUMBER() OVER (
            ORDER BY units_sold DESC, gross_item_line_amount DESC, source_product_id
        ) AS rank_position,
        source_product_id,
        product_name,
        category,
        units_sold,
        gross_item_line_amount
    FROM product_totals
),
amount_ranked AS (
    SELECT
        'TOP_10_BY_SALES_AMOUNT'::text AS ranking_basis,
        ROW_NUMBER() OVER (
            ORDER BY gross_item_line_amount DESC, units_sold DESC, source_product_id
        ) AS rank_position,
        source_product_id,
        product_name,
        category,
        units_sold,
        gross_item_line_amount
    FROM product_totals
)
SELECT
    ranking_basis,
    rank_position,
    source_product_id,
    product_name,
    category,
    units_sold,
    gross_item_line_amount
FROM quantity_ranked
WHERE rank_position <= 10

UNION ALL

SELECT
    ranking_basis,
    rank_position,
    source_product_id,
    product_name,
    category,
    units_sold,
    gross_item_line_amount
FROM amount_ranked
WHERE rank_position <= 10
ORDER BY ranking_basis, rank_position;
