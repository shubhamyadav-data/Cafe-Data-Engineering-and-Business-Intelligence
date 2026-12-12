# Roddy Coffee Power BI

The editable dashboard is [RoddyCoffeeAnalytics.pbip](RoddyCoffeeAnalytics.pbip), with its report in `RoddyCoffeeAnalytics.Report/` and semantic model in `RoddyCoffeeAnalytics.SemanticModel/`. It uses only the six local synthetic CSV fixtures in `fixtures/`.

`RoddyCoffee_Working.pbix` remains the untouched backup. A pre-implementation PBIP snapshot is stored in `RoddyCoffeeAnalytics_backup_2026-12-11/`.

## Report

The report contains three pages: Sales Overview, Product Performance, and Financial Analytics. All pages have a synchronized, single-select Genuine Orders / Demo Orders / All Orders selector with Genuine Orders as the saved default. A visible synthetic-data label is shown on each page.

The theme uses espresso brown `#4A2C20`, coffee `#9A6847`, warm ivory `#F7F2EA`, and charcoal `#33302D`. Header artwork is original vector work. Coffee photographs are embedded in the PBIR report and documented in [`assets/IMAGE_SOURCES.md`](assets/IMAGE_SOURCES.md).

## Model safeguards

- Order counts, bill revenue, taxable sales after discounts, AOV, and saved GST use order-grain `fact_orders` measures.
- Units and gross/source item-line amounts use item-grain `fact_sales` measures.
- The model keeps single-direction relationships: dimensions filter their facts, and orders filter their item lines. Product filters cannot flow back to order-level measures.
- Financial measures are numeric INR values formatted to two decimal places. GST uses saved CGST/SGST values; the report does not recalculate tax.
- Fixtures contain fabricated values and invented keys only. They are not POS extracts, warehouse IDs, or ETL inputs. Never load them into Supabase.

Use [`../docs/powerbi_implementation_design.md`](../docs/powerbi_implementation_design.md) for the implementation details and synthetic-fixture validation expectations. The model imports fixture CSVs only; it does not connect to the POS database or Supabase.
