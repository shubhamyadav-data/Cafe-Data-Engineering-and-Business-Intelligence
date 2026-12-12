# Roddy Coffee — Data Engineering & BI

A separate analytics repository for the existing Roddy Coffee POS and owner dashboard.

## Purpose

This project extracts the operational SQLite data, transforms it into a
PostgreSQL star schema, applies data-quality controls, and exposes it to
Power BI. The POS application is not rebuilt or modified here.

## Repository status

- Phase 1: existing SQLite source inspection complete.
- Phase 2: repository structure and configuration complete.
- Phase 3: Supabase PostgreSQL connection and warehouse setup complete.
- Phase 4: ETL implementation and dry-run validation complete; initial live warehouse load awaits approval.
- Phase 5: data-quality checks, read-only warehouse reconciliation, audit/reject monitoring and incremental-state tests implemented; the live warehouse load remains pending approval.
- Phase 6: seven SELECT-only SQL analytics scripts and guide implemented; local PostgreSQL fixture tests pass. No warehouse data was loaded.
- Power BI and portfolio finalization follow in later phases.

## Target architecture

```text
Roddy Coffee POS
       |
       v
SQLite operational database
       |
       v
Python extraction and validation
       |
       v
Supabase PostgreSQL analytics schema
       |
       v
SQL analytics
       |
       v
Power BI
```

## Security rules

- Never commit `.env`, database credentials, private backups or live customer data.
- Keep approved sample data in `data/sample/`.
- Connect Power BI to the analytical PostgreSQL database, not the POS SQLite database.
- Configure PostgreSQL credentials only in a local `.env` file.

## Initial setup

Run these commands in PowerShell from this repository:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill the PostgreSQL values in `.env` only after Supabase is configured in Phase 3.
The source SQLite path is optional for local extraction and must remain separate
from committed data.

## Phase 3 — Supabase setup

1. Sign in to Supabase yourself and create a project with an appropriate strong
   database password. Do not share your account password.
2. In the project, open **Project Settings → Database** and locate the
   connection parameters. Prefer the Session Pooler for clients that cannot
   connect over IPv6; use the connection values Supabase provides.
3. Copy only the host, port, database name, user and database password into this
   repository's local `.env`. Keep `DB_SSLMODE=require`.
4. From this repository root, run:

   ```powershell
   python -m scripts.setup_supabase
   ```

   This tests PostgreSQL connectivity and creates the `roddy` schema and
   warehouse tables. The SQL uses `IF NOT EXISTS` and does not modify existing
   rows.

Do not upload credentials or database backups to GitHub. If credentials were
ever committed or shared, rotate the database password in Supabase.

## Phase 4 — Read-only ETL

The source is the existing POS file at
`C:\Users\KING\Downloads\RoddysCoffee-Windows-v5\roddy_cafe.db`. Configure
`SQLITE_SOURCE_PATH` in the analytics repository's local `.env` if the POS
installation is elsewhere. The extractor opens SQLite in read-only mode and
does not copy the operational database.

Run a dry run from the analytics repository:

```powershell
python -m src.main
```

Dry-run is the default: it prints source, transformed, rejected and demo-order
counts, but does not connect to Supabase or write any records. It performs
order-level and item-level financial reconciliation and identifies `DEMO/`
invoices without discarding them.

The additive migration adds `fact_orders.is_demo` and
`fact_sales.source_product_name`. Warehouse inserts are keyed and use
`ON CONFLICT DO NOTHING`, so repeated runs do not duplicate or overwrite facts
or dimensions. Existing warehouse rows are intentionally immutable to this
pipeline; source corrections are not automatically applied and require explicit
manual reconciliation rather than overwriting loaded values. The ETL records
audit, reject and watermark metadata when run in load mode. Reject payloads are
not populated.

**Do not run `python -m src.main --load` until a live warehouse data load has
been explicitly approved.** No real POS records are loaded as part of setup or
dry-run. The migration itself only adds metadata columns and does not replace
existing warehouse rows.

The completed Phase 4 data validation report is in
[`docs/validation/phase4_data_validation_report.md`](docs/validation/phase4_data_validation_report.md).

## Phase 5 — Data quality and reconciliation

The Phase 5 source checks validate duplicate identifiers and invoices, required
and invalid values, references, order/item totals, taxable subtotals, GST
calculations, and demo/non-demo separation. GST uses the source POS settings and
preserves the POS residual-SGST calculation; financial reporting uses INR (₹).

Run the read-only warehouse reconciliation and refresh its report:

```powershell
python -m scripts.run_data_quality_report
```

This command extracts the POS through SQLite read-only mode and inspects
Supabase inside a PostgreSQL `READ ONLY` transaction. It reports all nine
warehouse table counts, relationships, audit/reject totals, source-to-target
differences, and watermark state. An empty fact warehouse is reported as
`NOT_LOADED`, not as a record-count failure. It does not apply schema changes or
write records. The resulting report is
[`docs/validation/phase5_data_quality_report.md`](docs/validation/phase5_data_quality_report.md).

The existing loader remains insert-only (`ON CONFLICT DO NOTHING`) and does not
overwrite or delete warehouse records. The current pipeline reads a full source
snapshot; the watermark records the high-water order ID but is not used to skip
extraction. Changed or removed source rows require manual reconciliation.

Run automated tests in the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**No POS records have been loaded into Supabase.** Do not run
`python -m src.main --load` until the initial live warehouse load has separate
explicit approval.

## Phase 6 — SQL analytics

Seven read-only analytics queries are organized in `sql/analytics/`; query
definitions, measures, grains, and Supabase SQL Editor instructions are in
[`docs/sql_analytics_guide.md`](docs/sql_analytics_guide.md). Genuine business
KPIs exclude demo orders using `fact_orders.is_demo`; the demo comparison
reports both classes. Revenue and taxable sales are labeled separately, and
GST uses the amounts saved by the POS.

Run the disposable, in-memory PostgreSQL fixture tests from the repository
root:

```powershell
npm --prefix tests/sql_analytics ci
npm --prefix tests/sql_analytics test
```

The fixture tests create their database in PGlite and do not connect to
Supabase. They verify the SQL against the existing DDL, demo filtering,
aggregation grain, empty-table behavior, GST totals, product rankings, peak
periods, and monthly growth when the previous month is absent or zero. The live
warehouse remains empty pending separate approval for the initial ETL load.

