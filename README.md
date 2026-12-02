# Retail Sales Analytics Pipeline

An Airflow-orchestrated batch pipeline that cleans a real historical retail dataset, loads it into Google BigQuery, and serves a Looker Studio dashboard for sales, returns and product performance.

**Author:** Punsandali Nimsara ([GitHub](https://github.com/Punsandali))
**Dashboard:** https://datastudio.google.com/reporting/980d6be8-787a-409c-9b93-876ea60a21fa

> **Data reality:** the source is the UCI *Online Retail II* dataset, real transactions from a UK online retailer between December 2009 and December 2011. It is not live data, and it is not Sri Lankan retail data. The source has no stock-on-hand or replenishment records, so this project reports sales, returns and product trends only. No inventory KPI is shown.

![Dashboard overview](docs/images/dashboard_overview.png)

## What this project demonstrates

- Profiling a messy source and documenting every cleaning decision
- Quarantining invalid rows with a reason, instead of silently dropping them
- Exact-duplicate removal using a stable row hash
- Date-batched, rerun-safe loading orchestrated by Apache Airflow (replaying historical data by invoice date)
- A BigQuery warehouse with raw, staging and mart datasets, and a reporting view
- A dashboard whose numbers reconcile with the SQL metric definitions

## Business questions

1. How do gross sales, returns and net sales change by day, month and country?
2. Which products contribute most to net sales and units sold?
3. How large are returns and cancellations, month by month?
4. Which countries contribute most to sales?
5. Which products show the largest month-over-month declines?

## Architecture

```
UCI workbook (xlsx)
      |
      v
extract_batch.py  -> raw_combined.parquet (lineage: sheet, row number)
      |
      v
clean_transform.py -> accepted (Parquet/Feather) + quarantine + quality summary
      |
      v
Airflow DAG (one run per invoice date, Docker, local)
  load_batch -> rebuild_marts -> write_run_metrics
      |
      v
BigQuery
  retail_raw.raw_transactions
  retail_stage.stg_sales_batch
  retail_mart.fact_sales, dim_product, dim_country, agg_daily_sales
  retail_mart.v_sales_report, v_product_trend   (reporting views)
      |
      v
Looker Studio dashboard
```

![Airflow runs](docs/images/airflow_grid.png)

| Layer | Tool |
|---|---|
| Cleaning | Python, pandas, pyarrow |
| Orchestration | Apache Airflow 2.10 (single container, `airflow standalone`, local only) |
| Warehouse | Google BigQuery (Sandbox) |
| Dashboard | Looker Studio |
| Runtime | Docker Desktop on Windows |

## Data dictionary

Table `retail_mart.fact_sales`: one row per deduplicated transaction line.

| Column | Type | Meaning |
|---|---|---|
| invoice_no | STRING | Invoice number. A leading `C` marks a cancellation. |
| stock_code | STRING | Product code. Non-product codes exist (POST, M, BANK CHARGES and others). |
| description | STRING | Product description as observed. May be missing. |
| quantity | INT64 | Units on the line. Negative for returns and cancellations. |
| invoice_ts | TIMESTAMP | Invoice date and time. |
| unit_price | FLOAT64 | Price per unit. The source has no currency field. |
| customer_id | INT64 | Customer identifier, often missing. Kept null, never invented. Not exposed in any reporting view. |
| country | STRING | Customer country. |
| is_cancelled | BOOL | True if the invoice starts with C or quantity is negative. |
| line_amount | FLOAT64 | quantity x unit_price. |
| missing_description | BOOL | Flag for a missing description. |
| zero_price | BOOL | Flag for a zero unit price (kept, not removed). |
| source_sheet, source_row_number | STRING, INT64 | Lineage back to the original workbook row. |
| row_hash | STRING | SHA-256 of the business columns. Deduplication key. |
| batch_date, ingested_at | DATE, TIMESTAMP | Load metadata. |

### Metric definitions

These are analytical conventions, not an accounting ledger.

- **Gross sales** = sum of `line_amount` where the line is not cancelled and the amount is positive
- **Returns** = sum of the absolute `line_amount` where `is_cancelled` is true
- **Net sales** = gross sales minus returns
- **Units sold** = sum of `quantity` on non-cancelled positive lines
- **Return share** = returns / gross sales
- **Product rankings** exclude non-product codes (postage, fees, manual entries) using `is_product`, defined as a stock code starting with 5 digits


## Pipeline design

**Replay, not live ingestion.** The source is a historical workbook. To demonstrate daily batches, each Airflow run processes one invoice date and replays those records from the cleaned data. This is a reproducible backfill simulation.

**Airflow DAG `retail_sales_pipeline`** (one run per day, `max_active_runs=1`, 2 retries with a 2 minute delay):

1. `load_batch`: stages the day's rows in `retail_stage.stg_sales_batch`, then rebuilds `fact_sales` as existing rows not in the batch plus the batch, matched on `row_hash`
2. `rebuild_marts`: rebuilds `dim_product`, `dim_country` and `agg_daily_sales`
3. `write_run_metrics`: logs interval, status and row count

Days with no records finish as `no_data` instead of passing silently. For example, 2010-12-04 (a Saturday) had no sales.

**Rerun-safe loading without MERGE.** BigQuery Sandbox blocks DML (INSERT, UPDATE, DELETE, MERGE), so the fact table is rebuilt with `CREATE OR REPLACE TABLE ... AS SELECT` using a `row_hash` anti-join. Rerunning a batch gives the same final rows. Check: after loading 2010-12-01 to 2010-12-05 twice, `fact_sales` still held 1,033,031 rows and 1,033,031 distinct hashes.

## Data quality results

Source: 1,067,371 rows across two sheets.

| Outcome | Rows |
|---|---|
| Accepted | 1,033,031 |
| Quarantined | 5 |
| Exact duplicates removed | 34,335 |

Reconciliation: accepted + quarantined + duplicates = source rows.

- **Quarantined:** 5 "Adjust bad debt" accounting entries with negative unit prices (stock code `B`). They are write-offs, not sales.
- **Kept and flagged:** 6,014 zero-price lines, 4,275 missing descriptions, 235,146 lines with no customer ID (kept null).
- **Cancellations:** 22,497 accepted lines flagged `is_cancelled`. Some negative quantities are on invoices without a `C` prefix, so the flag uses both rules.
- Full detail: [docs/data_profile.md](docs/data_profile.md) and [docs/quality_summary.md](docs/quality_summary.md).

## Dashboard

Three pages: Overview (KPIs, daily trend, country chart, top products), Returns (monthly returns and return share) and Product trend (largest month-over-month declines).

![Returns](docs/images/dashboard_returns.png)
![Product trend](docs/images/dashboard_product_trend.png)

Dashboard figures were checked against BigQuery. For November 2010: net sales 1,416,697.20, gross 1,464,293.14, returns 47,595.94, 730,417 units and 3,669 invoices. The top product in that month, 22086, matched the SQL result (7,235 units).

## Findings

- **Net sales over the full period:** about 19.0M against 20.5M gross and 1.46M returns (currency units, see limitations).
- **The United Kingdom dominates.** In November 2010 it was about 1.25M of 1.42M net sales.
- **Trading pattern:** sales drop to zero every Saturday.
- **Returns:** return share was 9.1% in Dec 2010 and 19.0% in Jan 2011. January cancellations plausibly include December orders, because cancellations are dated when processed. The data cannot prove that.
- **Dec 2011 is a partial month** (data ends 9 December). Its 32.2% return share is not comparable with full months.
- **Declining products** (Nov 2011 vs previous month with sales) are mostly small items. The table shows size of change only, not cause.

## Known limitations

- Historical data, not live. Airflow replays it by date.
- No inventory data in the source. No stock-on-hand KPI is shown.
- **No currency field** in the source. Amounts are shown as currency units.
- Returns are not matched to original sales, so return share is an analytical convention.
- Product trend compares with the previous month *with sales*, which may not be the previous calendar month.
- Some product descriptions are junk (for example "check" for stock code 22149).
- BigQuery Sandbox: no DML, and tables expire after 60 days. Clustering is used because partitioning by 2009 to 2011 dates is unusable with that expiry.
- Airflow runs as a single local container (`airflow standalone`, SQLite), for learning only. The DAG window is bounded to 2010-12-01 to 2010-12-05.
- The Airflow container reads a Feather copy of the data, because the container's pyarrow could not read Parquet written by a newer pyarrow.

## Run it yourself

1. Install Docker Desktop, Python 3.12+, Git and the Google Cloud CLI.
2. Download Online Retail II from the [UCI repository](https://archive.ics.uci.edu/dataset/502/online+retail+ii) to `data/raw/online_retail_II.xlsx`.
3. `python -m venv .venv`, activate it, `pip install -r requirements.txt`.
4. `python src/extract_batch.py`, then `python src/clean_transform.py`.
5. Create the datasets `retail_raw`, `retail_stage`, `retail_mart` (location US) in a BigQuery project, and set `PROJECT_ID` in `src/load_bigquery.py`.
6. `gcloud auth application-default login`.
7. `docker build -t retail-airflow .` then `docker compose up -d`. Read the admin password with `docker compose exec airflow cat /opt/airflow/standalone_admin_password.txt`.
8. Open http://localhost:8080 and unpause `retail_sales_pipeline`.
9. Run `sql/build_sales_mart.sql` and `sql/dashboard_views.sql` in BigQuery.

## Privacy, cost and security

- No raw data, credentials or customer IDs are committed. `.gitignore` excludes data and keys.
- `customer_id` is not present in any reporting view or dashboard.
- Authentication uses Application Default Credentials. The key file lives outside the repo and is mounted read-only into the container.
- Cost: BigQuery Sandbox and local Docker, no billing enabled.

## Attribution

Data: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D. Licensed CC BY 4.0. See docs/dataset_attribution.txt.