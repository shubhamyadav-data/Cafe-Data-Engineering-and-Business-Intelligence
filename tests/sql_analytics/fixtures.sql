INSERT INTO roddy.dim_date (
    date_key, date_value, day_number, month_number, month_name,
    quarter_number, year_number, weekday_name, is_weekend
)
VALUES
    (20260131, '2026-01-31', 31, 1, 'January', 1, 2026, 'Saturday', TRUE),
    (20260202, '2026-02-02', 2, 2, 'February', 1, 2026, 'Monday', FALSE),
    (20260302, '2026-03-02', 2, 3, 'March', 1, 2026, 'Monday', FALSE),
    (20260303, '2026-03-03', 3, 3, 'March', 1, 2026, 'Tuesday', FALSE),
    (20260504, '2026-05-04', 4, 5, 'May', 2, 2026, 'Monday', FALSE);

INSERT INTO roddy.dim_product (source_product_id, product_name, category, current_price, active)
VALUES
    (1, 'Coffee', 'Brew', 105.00, TRUE),
    (2, 'Tea', 'Tea', 209.98, TRUE),
    (3, 'Snacks', 'Food', 47.49, TRUE);

INSERT INTO roddy.dim_payment_method (payment_method)
VALUES ('Cash'), ('UPI'), ('Card');

INSERT INTO roddy.dim_order_type (order_type)
VALUES ('Takeaway'), ('Delivery');

INSERT INTO roddy.fact_orders (
    source_order_id, invoice_number, date_key, payment_key, order_type_key,
    subtotal, discount_amount, cgst_amount, sgst_amount, round_off,
    total_amount, gst_inclusive, source_order_timestamp, is_demo
)
VALUES
    (1, 'RC/TEST-001', 20260131,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'Cash'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Takeaway'),
     100.00, 0.00, 2.50, 2.49, 0.00, 104.99, TRUE, '2026-01-31 10:00:00', FALSE),
    (2, 'RC/TEST-002', 20260202,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'UPI'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Delivery'),
     0.00, 0.00, 0.00, 0.00, 0.00, 0.00, TRUE, '2026-02-02 12:00:00', FALSE),
    (3, 'RC/TEST-003', 20260302,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'Card'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Takeaway'),
     200.00, 0.00, 5.00, 4.98, 0.00, 209.98, TRUE, '2026-03-02 14:00:00', FALSE),
    (4, 'RC/TEST-004', 20260303,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'Cash'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Delivery'),
     50.00, 5.00, 1.25, 1.24, 0.00, 47.49, TRUE, '2026-03-03 16:00:00', FALSE),
    (5, 'DEMO/TEST-005', 20260303,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'Cash'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Takeaway'),
     952.38, 0.00, 23.81, 23.80, 0.00, 999.99, TRUE, '2026-03-03 15:00:00', TRUE),
    (6, 'RC/TEST-006', 20260504,
     (SELECT payment_key FROM roddy.dim_payment_method WHERE payment_method = 'UPI'),
     (SELECT order_type_key FROM roddy.dim_order_type WHERE order_type = 'Delivery'),
     47.62, 0.00, 1.19, 1.19, 0.00, 50.00, TRUE, '2026-05-04 09:00:00', FALSE);

INSERT INTO roddy.fact_sales (
    source_item_id, source_order_id, product_key, quantity,
    unit_price, line_total, taxable_amount, source_product_name
)
VALUES
    (1, 1, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 1),
     1, 52.50, 52.50, 50.00, 'Coffee'),
    (2, 1, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 1),
     1, 52.49, 52.49, 50.00, 'Coffee'),
    (3, 2, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 1),
     1, 0.00, 0.00, 0.00, 'Coffee'),
    (4, 3, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 2),
     3, 209.98, 209.98, 200.00, 'Tea'),
    (5, 4, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 3),
     1, 47.49, 47.49, 50.00, 'Snacks'),
    (6, 5, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 1),
     100, 999.99, 999.99, 952.38, 'Coffee'),
    (7, 6, (SELECT product_key FROM roddy.dim_product WHERE source_product_id = 1),
     1, 50.00, 50.00, 47.62, 'Coffee');
