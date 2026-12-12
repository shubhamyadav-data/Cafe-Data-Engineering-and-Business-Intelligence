# Synthetic Power BI fixtures

**Synthetic test data only.** Every identifier, label, date, timestamp, and
amount in these CSVs is fabricated for local Power BI development. None of
the values were read from or copied from the POS database or Supabase.

These six files mirror the analytical table column names to exercise a local
model. Surrogate keys and source IDs are invented; foreign keys only refer to
rows within this fixture set. Do not use the files as ETL input or insert them
into any warehouse.

The fixture intentionally contains:

- Genuine and demo orders, with `is_demo` explicitly set.
- Multiple item rows under one order, including two products on one order.
- A zero-value genuine order in February, so March growth can exercise the
  zero-previous-month case.
- Genuine activity in January, March, and June, with no May activity, so June
  can exercise the missing-previous-month case.
- Local wall-clock timestamps and invented INR values.

Financial values are deliberately simple and internally consistent for
testing aggregation: `line_total` sums to each order's `total_amount`;
`taxable_amount` sums to its `subtotal`; and the stored tax columns reconcile
the synthetic bill total. This does not represent or assert the POS's actual
GST rounding behavior.
