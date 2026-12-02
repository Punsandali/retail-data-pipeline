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