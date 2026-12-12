# Roddy Coffee — Data Engineering & Business Intelligence

A Data Engineering and Business Intelligence portfolio project built around the existing Roddy Coffee POS system.

This project develops a separate analytics layer for extracting, transforming, validating, and analyzing operational sales data, with PostgreSQL warehouse design, SQL analytics, and Power BI reporting.

The original POS application is not rebuilt or modified.

## About Roddy Coffee

Roddy Coffee is the real-world café business used as the business context for this project.

The existing Roddy Coffee POS system manages operational activities such as orders, products, payments, and sales records.

This project builds a separate Data Engineering and Business Intelligence solution around that existing system to help understand business performance through data.

### Business Use Cases

- **Sales Monitoring:** Track sales, order volumes, and business performance.
- **Product Analysis:** Identify popular products and understand product-level sales.
- **Financial Analysis:** Review revenue, taxable sales, and GST-related metrics.
- **Order Analysis:** Compare genuine business orders with demonstration data.
- **Business Insights:** Turn operational sales records into meaningful reports for business decision-making.

The objective is to transform operational data into useful business insights without rebuilding or modifying the existing POS application.

---

## Project Overview
The project demonstrates a data engineering and analytics workflow:

- Extract operational data from SQLite.
- Transform and validate data using Python.
- Design a PostgreSQL analytical warehouse using a star schema.
- Implement data-quality checks and reconciliation.
- Develop read-only SQL analytics.
- Build an interactive Power BI dashboard.

## Target Architecture

```text
Existing Roddy Coffee POS
          |
          v
SQLite Operational Database
          |
          v
Python Extraction & Validation
          |
          v
Supabase PostgreSQL Warehouse
          |
          v
SQL Analytics
          |
          v
Power BI Dashboard
```

**Implementation note:** The ETL pipeline, warehouse schema, validation, and analytics have been developed. The initial live POS data load into Supabase has not been performed. The current Power BI dashboard uses prepared CSV data.

---

## Power BI Dashboard

The dashboard contains three report pages designed to provide an overview of business performance.

### 1. Sales Overview

Provides an overview of sales performance, order activity, and key business metrics.

![Sales Overview](powerbi/screenshots/sales-overview.png)

<sub>PNG file: `sales-overview.png`</sub>

### 2. Product Performance

Analyzes product-level sales and performance to help understand which products contribute to business performance.

![Product Performance](powerbi/screenshots/Product%20Performance.png)

<sub>PNG file: `Product Performance.png`</sub>

### 3. Financial Analytics

Provides financial reporting, revenue analysis, and business-level financial insights.

![Financial Analytics](powerbi/screenshots/Financial%20Analytics.png)

<sub>PNG file: `Financial Analytics.png`</sub>

### Dashboard Features

- Three interactive report pages.
- Demo and genuine order filtering.
- Sales and order KPIs.
- Product performance analysis.
- Financial analytics.
- INR currency reporting.
- Roddy Coffee branding and visual identity.
- Separate order-level and product-level analysis.

The refreshed Power BI `.pbix` file is maintained locally and excluded from Git.

---

## Technology Stack

| Category | Technology |
|---|---|
| Programming | Python |
| Source Database | SQLite |
| Data Warehouse | PostgreSQL / Supabase |
| Data Transformation | Python ETL |
| Analytics | SQL |
| Business Intelligence | Microsoft Power BI |
| Testing | Pytest, PGlite |
| Version Control | Git and GitHub |

---

## Data and Business Rules

- Currency: Indian Rupees (INR).
- Total GST: 5%.
- CGST: 2.5%.
- SGST: 2.5%.
- Service charge: 0%.
- Demo orders are identified separately from genuine orders.
- Genuine business KPIs exclude demo orders where appropriate.
- Demo-versus-genuine comparisons retain both order classes.

---

## Repository Structure

```text
Roddy-Coffee-Data-Engineering-BI/
│
├── data/
│   ├── raw/                  # Raw source data extracted from the POS
│   ├── processed/            # Cleaned and transformed datasets
│   ├── rejects/              # Records rejected during data validation
│   └── sample/               # Sample datasets for development and testing
│
├── docs/
│   ├── validation/           # Data quality and validation documentation
│   ├── architecture.md       # Project architecture and data flow
│   ├── data_dictionary.md    # Table definitions and column descriptions
│   ├── project_workflow.md   # Project phases and implementation workflow
│   ├── sql_analytics_guide.md # SQL analytics queries and explanations
│   └── powerbi_implementation_design.md # Power BI design and implementation
│
├── powerbi/
│   ├── assets/               # Dashboard assets, branding and visual resources
│   ├── fixtures/             # CSV datasets used by Power BI
│   ├── screenshots/          # Dashboard screenshots for documentation
│   │   ├── sales-overview.png
│   │   ├── Product Performance.png
│   │   └── Financial Analytics.png
│   ├── RoddyCoffeeAnalytics.Report/       # Power BI report definition
│   ├── RoddyCoffeeAnalytics.SemanticModel/ # Power BI semantic model
│   └── RoddyCoffeeAnalytics.pbip          # Power BI Project entry point
│
├── scripts/                  # Utility and project execution scripts
│
├── sql/
│   ├── analytics/            # Business intelligence and analytical SQL queries
│   └── migrations/           # Database schema migration scripts
│
├── src/
│   ├── extract/               # Extract data from the POS database
│   ├── transform/             # Clean and transform extracted data
│   ├── load/                  # Load data into the analytics warehouse
│   └── validate/              # Data quality checks and validation logic
│
├── tests/
│   └── sql_analytics/         # Tests for SQL analytics
│
├── .env.example              # Example environment configuration
├── .gitignore                # Files and folders excluded from Git
├── requirements.txt          # Python project dependencies
└── README.md                 # Project overview and documentation
```
```

---

## Phase 1–3: Source Inspection and Warehouse Setup

The project uses the existing Roddy Coffee POS SQLite database as its operational source.

The Supabase PostgreSQL project contains the `roddy` analytical schema and warehouse tables.

The connection is configured through a local `.env` file.

To initialize the Python environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure the PostgreSQL connection values in `.env` after setting up Supabase.

To initialize the warehouse:

```powershell
python -m scripts.setup_supabase
```

The setup creates the schema and tables using `IF NOT EXISTS`.

---

## Phase 4: Python ETL Pipeline

The source database is the existing POS SQLite database.

The extractor:

### Scheduled POS Data Synchronization

The existing Roddy Coffee Windows POS is the operational source for the analytics pipeline.

The planned automated synchronization is designed to:

- Check the POS SQLite database for newly created orders.
- Run on a scheduled 15-minute interval.
- Extract newly available order and sales records.
- Validate and transform incoming data.
- Load approved records into the Supabase PostgreSQL warehouse.
- Make updated data available for SQL analytics and Power BI.

**Current status:** The ETL pipeline supports dry-run execution. The initial live warehouse load and automated 15-minute synchronization are pending implementation and approval.

- Opens SQLite in read-only mode.
- Extracts orders and sales records.
- Transforms and validates the extracted data.
- Identifies demo invoices using the `DEMO/` prefix.
- Performs order-level and item-level financial reconciliation.
- Tracks rejected records and validation results.

Run the default dry-run:

```powershell
python -m src.main
```

Dry-run does not connect to Supabase or write warehouse records.

The warehouse migrations introduce:

- `fact_orders.is_demo`
- `fact_sales.source_product_name`

Warehouse inserts use `ON CONFLICT DO NOTHING` to prevent duplicate inserts. Existing records are not automatically overwritten or deleted.

**Important:** Do not run `python -m src.main --load` until the initial live warehouse data load has been explicitly approved.

Documentation:

[Phase 4 Data Validation Report](docs/validation/phase4_data_validation_report.md)

---

## Phase 5: Data Quality and Reconciliation

Data-quality checks cover:

- Duplicate identifiers and invoices.
- Required and invalid values.
- Reference integrity.
- Order and item totals.
- Taxable subtotals.
- GST calculations.
- Demo and genuine order separation.

Run the read-only warehouse reconciliation:

```powershell
python -m scripts.run_data_quality_report
```

The reconciliation checks all nine warehouse tables, relationships, audit and reject totals, source-to-target differences, and watermark state.

An empty warehouse is reported as `NOT_LOADED`, not as a record-count failure.

The command does not apply schema changes or write records.

Documentation:

[Phase 5 Data Quality Report](docs/validation/phase5_data_quality_report.md)

Run Python tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

---

## Phase 6: SQL Analytics

Seven read-only SQL analytics queries are organized in:

```text
sql/analytics/
```

The analytics cover:

- Genuine business KPIs.
- Demo-versus-genuine comparisons.
- Revenue and taxable sales.
- GST reporting.
- Product rankings.
- Peak business periods.
- Monthly growth.

Genuine business KPIs exclude demo orders using `fact_orders.is_demo`.

Documentation:

[SQL Analytics Guide](docs/sql_analytics_guide.md)

### SQL Analytics Testing

Run the SQL fixture tests:

```powershell
npm --prefix tests/sql_analytics ci
npm --prefix tests/sql_analytics test
```

The tests use PGlite with a disposable in-memory PostgreSQL database. They do not connect to Supabase.

They verify SQL compatibility, demo filtering, aggregation grain, empty-table behavior, GST totals, product rankings, peak periods, and monthly growth.

---

## Phase 7: Power BI Implementation

The Power BI report contains three pages:

1. Sales Overview.
2. Product Performance.
3. Financial Analytics.

The report uses prepared CSV data for the current dashboard refresh.

It includes demo-versus-genuine filtering and separates order-level metrics from product-level metrics to avoid incorrect aggregation.

The editable Power BI project source is maintained under:

```text
powerbi/
```

The `.pbix` binary is excluded from Git. The PBIP report and semantic model source files are maintained in the repository.

---

## Security and Data Protection

- Never commit `.env` files or database credentials.
- Never commit private database backups or live customer data.
- Keep approved sample data separate from operational data.
- Keep the original POS database unchanged.
- Use the analytical warehouse for future Power BI live connections after the initial warehouse load is approved.
- Store PostgreSQL credentials only in a local `.env` file.

---

## Project Documentation

Additional documentation:

- [Architecture](docs/architecture.md)
- [Data Dictionary](docs/data_dictionary.md)
- [Project Workflow](docs/project_workflow.md)
- [SQL Analytics Guide](docs/sql_analytics_guide.md)
- [Power BI Implementation Design](docs/powerbi_implementation_design.md)

---

## Final Note

This project demonstrates practical skills in Python ETL development, relational data modeling, PostgreSQL warehouse design, data-quality validation, SQL analytics, and Power BI dashboard development.

The existing Roddy Coffee POS remains separate and unchanged.

The initial live Supabase warehouse data load is intentionally pending approval.

---

**Roddy Coffee — Data Engineering & Business Intelligence Portfolio Project**
