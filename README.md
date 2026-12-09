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
- Phase 4: read-only, dry-run-first ETL implemented; live data load awaits approval.
- SQL analytics, Power BI and portfolio finalization follow in later phases.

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

