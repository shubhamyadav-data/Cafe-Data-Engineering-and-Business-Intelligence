ALTER TABLE roddy.fact_orders
    ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE roddy.fact_sales
    ADD COLUMN IF NOT EXISTS source_product_name TEXT;
