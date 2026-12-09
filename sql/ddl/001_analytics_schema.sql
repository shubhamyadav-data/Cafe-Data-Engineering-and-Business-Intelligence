CREATE SCHEMA IF NOT EXISTS roddy;

CREATE TABLE IF NOT EXISTS roddy.dim_date (
    date_key INTEGER PRIMARY KEY,
    date_value DATE NOT NULL UNIQUE,
    day_number SMALLINT NOT NULL,
    month_number SMALLINT NOT NULL,
    month_name TEXT NOT NULL,
    quarter_number SMALLINT NOT NULL,
    year_number SMALLINT NOT NULL,
    weekday_name TEXT NOT NULL,
    is_weekend BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS roddy.dim_product (
    product_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_product_id INTEGER NOT NULL UNIQUE,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    current_price NUMERIC(12, 2) NOT NULL,
    active BOOLEAN NOT NULL,
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS roddy.dim_payment_method (
    payment_key SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    payment_method TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS roddy.dim_order_type (
    order_type_key SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_type TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS roddy.fact_orders (
    order_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_order_id INTEGER NOT NULL UNIQUE,
    invoice_number TEXT NOT NULL UNIQUE,
    date_key INTEGER NOT NULL REFERENCES roddy.dim_date(date_key),
    payment_key SMALLINT NOT NULL REFERENCES roddy.dim_payment_method(payment_key),
    order_type_key SMALLINT NOT NULL REFERENCES roddy.dim_order_type(order_type_key),
    subtotal NUMERIC(12, 2) NOT NULL,
    discount_amount NUMERIC(12, 2) NOT NULL,
    cgst_amount NUMERIC(12, 2) NOT NULL,
    sgst_amount NUMERIC(12, 2) NOT NULL,
    round_off NUMERIC(12, 2) NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    gst_inclusive BOOLEAN NOT NULL,
    source_order_timestamp TIMESTAMP NOT NULL,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS roddy.fact_sales (
    sales_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_item_id INTEGER NOT NULL UNIQUE,
    source_order_id INTEGER NOT NULL REFERENCES roddy.fact_orders(source_order_id),
    product_key BIGINT NOT NULL REFERENCES roddy.dim_product(product_key),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL,
    line_total NUMERIC(12, 2) NOT NULL,
    taxable_amount NUMERIC(12, 2),
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS roddy.etl_audit_log (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL,
    phase TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED', 'PARTIAL')),
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    extracted_count INTEGER NOT NULL DEFAULT 0,
    loaded_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    message TEXT
);

CREATE TABLE IF NOT EXISTS roddy.etl_rejects (
    reject_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id UUID NOT NULL,
    source_table TEXT NOT NULL,
    source_id TEXT,
    reason TEXT NOT NULL,
    payload JSONB,
    rejected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS roddy.etl_watermark (
    source_name TEXT PRIMARY KEY,
    last_order_id INTEGER NOT NULL DEFAULT 0,
    last_order_timestamp TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
