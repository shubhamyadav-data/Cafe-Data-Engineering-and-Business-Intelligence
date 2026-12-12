import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test, { after, before } from "node:test";
import { fileURLToPath } from "node:url";

import { PGlite } from "@electric-sql/pglite";

const testDirectory = path.dirname(fileURLToPath(import.meta.url));
const repositoryRoot = path.resolve(testDirectory, "../..");
const analyticsDirectory = path.join(repositoryRoot, "sql", "analytics");
const sqlFiles = [
  "01_time_series_kpis.sql",
  "02_product_performance.sql",
  "03_payment_distribution.sql",
  "04_gst_analysis.sql",
  "05_demo_vs_non_demo.sql",
  "06_peak_days_hours.sql",
  "07_product_monthly_trends.sql",
];

let fixtureDatabase;

async function createDatabase(includeFixtureRows) {
  const database = new PGlite();
  for (const ddlFile of [
    "001_analytics_schema.sql",
    "002_etl_fact_metadata.sql",
  ]) {
    const ddl = await readFile(
      path.join(repositoryRoot, "sql", "ddl", ddlFile),
      "utf8",
    );
    await database.exec(ddl);
  }
  if (includeFixtureRows) {
    const fixtureSql = await readFile(
      path.join(testDirectory, "fixtures.sql"),
      "utf8",
    );
    await database.exec(fixtureSql);
  }
  return database;
}

async function runReadOnly(database, sql) {
  await database.exec("BEGIN READ ONLY");
  try {
    return await database.query(sql);
  } finally {
    await database.exec("ROLLBACK");
  }
}

async function runAnalyticsFile(database, fileName) {
  const sql = await readFile(path.join(analyticsDirectory, fileName), "utf8");
  const statements = sql.trim().split(";").filter((statement) => statement.trim());
  assert.equal(statements.length, 1, `${fileName} must contain one query`);
  assert.match(statements[0].trim(), /^(WITH|SELECT)\b/i, `${fileName} must be SELECT-only`);
  return runReadOnly(database, sql);
}

function amount(value) {
  return value === null ? null : Number(value);
}

function dateValue(value) {
  return value instanceof Date ? value.toISOString().slice(0, 10) : String(value);
}

before(async () => {
  fixtureDatabase = await createDatabase(true);
});

after(async () => {
  await fixtureDatabase.close();
});

test("all seven analytics files execute read-only against the existing DDL", async () => {
  assert.equal(sqlFiles.length, 7);
  for (const fileName of sqlFiles) {
    const result = await runAnalyticsFile(fixtureDatabase, fileName);
    assert.ok(Array.isArray(result.rows), `${fileName} returns rows`);
  }
});

test("time series covers daily, weekly, monthly, and safe month-over-month growth", async () => {
  const { rows } = await runAnalyticsFile(fixtureDatabase, sqlFiles[0]);
  const monthly = rows.filter((row) => row.period_grain === "MONTHLY");
  const byMonth = new Map(monthly.map((row) => [dateValue(row.period_start), row]));

  assert.equal(rows.filter((row) => row.period_grain === "DAILY").length, 5);
  const marchWeek = rows.find(
    (row) => row.period_grain === "WEEKLY" && dateValue(row.period_start) === "2026-03-02",
  );
  assert.equal(Number(marchWeek.order_count), 2);

  assert.equal(amount(byMonth.get("2026-01-01").previous_month_bill_revenue), null);
  assert.equal(byMonth.get("2026-01-01").month_over_month_growth_status, "NO_PRIOR_MONTH");
  assert.equal(amount(byMonth.get("2026-02-01").gst_inclusive_bill_revenue), 0);
  assert.equal(amount(byMonth.get("2026-02-01").month_over_month_revenue_growth_percent), -100);
  assert.equal(byMonth.get("2026-03-01").month_over_month_growth_status, "ZERO_PRIOR_MONTH");
  assert.equal(amount(byMonth.get("2026-03-01").month_over_month_revenue_growth_percent), null);
  assert.equal(byMonth.get("2026-05-01").month_over_month_growth_status, "NO_PRIOR_MONTH");
  assert.equal(amount(byMonth.get("2026-05-01").month_over_month_revenue_growth_percent), null);
  assert.equal(amount(byMonth.get("2026-01-01").gst_inclusive_bill_revenue), 104.99);
  assert.equal(amount(byMonth.get("2026-01-01").taxable_sales_after_discounts), 100);
});

test("top ten product rankings use item grain and exclude demo sales", async () => {
  const { rows } = await runAnalyticsFile(fixtureDatabase, sqlFiles[1]);
  const quantityRows = rows.filter((row) => row.ranking_basis === "TOP_10_BY_QUANTITY");
  const amountRows = rows.filter((row) => row.ranking_basis === "TOP_10_BY_SALES_AMOUNT");

  assert.equal(quantityRows.length, 3);
  assert.equal(amountRows.length, 3);
  assert.equal(quantityRows[0].source_product_id, 1);
  assert.equal(Number(quantityRows[0].units_sold), 4);
  assert.equal(amountRows[0].source_product_id, 2);
  assert.equal(amount(amountRows[0].gross_item_line_amount), 209.98);
  const coffeeAmount = amountRows.find((row) => row.source_product_id === 1);
  assert.equal(amount(coffeeAmount.gross_item_line_amount), 154.99);
});

test("payment, GST, and demo summaries use their intended aggregation grains", async () => {
  const paymentResult = await runAnalyticsFile(fixtureDatabase, sqlFiles[2]);
  const gstResult = await runAnalyticsFile(fixtureDatabase, sqlFiles[3]);
  const demoResult = await runAnalyticsFile(fixtureDatabase, sqlFiles[4]);

  const cash = paymentResult.rows.find((row) => row.payment_method === "Cash");
  assert.equal(Number(cash.order_count), 2);
  assert.equal(amount(cash.gst_inclusive_bill_revenue), 152.48);
  assert.equal(amount(cash.taxable_sales_after_discounts), 145);

  const januaryTax = gstResult.rows.find(
    (row) => dateValue(row.month_start) === "2026-01-01",
  );
  assert.equal(amount(januaryTax.saved_cgst_amount), 2.5);
  assert.equal(amount(januaryTax.saved_sgst_amount), 2.49);
  assert.equal(amount(januaryTax.saved_total_gst_amount), 4.99);

  const genuine = demoResult.rows.find((row) => row.record_class === "NON_DEMO");
  const demo = demoResult.rows.find((row) => row.record_class === "DEMO");
  assert.equal(Number(genuine.order_count), 5);
  assert.equal(Number(genuine.item_row_count), 6);
  assert.equal(Number(genuine.units_sold), 8);
  assert.equal(amount(genuine.gst_inclusive_bill_revenue), 412.46);
  assert.equal(Number(demo.order_count), 1);
  assert.equal(Number(demo.units_sold), 100);
  assert.equal(amount(demo.gst_inclusive_bill_revenue), 999.99);
});

test("peak periods and monthly product trends exclude demo orders", async () => {
  const peakResult = await runAnalyticsFile(fixtureDatabase, sqlFiles[5]);
  const trendResult = await runAnalyticsFile(fixtureDatabase, sqlFiles[6]);
  const monday = peakResult.rows.find(
    (row) => row.peak_period === "WEEKDAY" && row.period_value === "Monday",
  );

  assert.equal(Number(monday.order_count), 3);
  assert.ok(
    !peakResult.rows.some(
      (row) => row.peak_period === "LOCAL_HOUR" && row.period_value === "15:00",
    ),
  );
  assert.ok(
    !trendResult.rows.some(
      (row) => row.source_product_id === 1 && dateValue(row.month_start) === "2026-03-01",
    ),
  );
  assert.ok(
    trendResult.rows.some(
      (row) => row.source_product_id === 1 && dateValue(row.month_start) === "2026-05-01",
    ),
  );
});

test("all queries return safely on empty warehouse tables", async () => {
  const emptyDatabase = await createDatabase(false);
  try {
    for (const fileName of sqlFiles) {
      const { rows } = await runAnalyticsFile(emptyDatabase, fileName);
      assert.deepEqual(rows, [], `${fileName} should return no fabricated rows`);
    }
  } finally {
    await emptyDatabase.close();
  }
});
