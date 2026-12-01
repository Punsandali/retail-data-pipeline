import argparse
import pandas as pd
from pathlib import Path
from google.cloud import bigquery

PROJECT_ID = "retail-data-pipeline-516009"
STAGE_TABLE = f"{PROJECT_ID}.retail_stage.stg_sales_batch"
FACT_TABLE = f"{PROJECT_ID}.retail_mart.fact_sales"

# Works both locally and inside the Airflow container
BASE_DIR = Path(__file__).resolve().parent.parent
ACCEPTED = BASE_DIR / "data" / "processed" / "accepted.parquet"

COLS = """invoice_no, stock_code, description, quantity, invoice_ts, unit_price,
  customer_id, country, is_cancelled, line_amount, missing_description,
  zero_price, source_sheet, source_row_number, row_hash, batch_date, ingested_at"""

REBUILD_SQL = f"""
CREATE OR REPLACE TABLE `{FACT_TABLE}`
CLUSTER BY invoice_ts, country, stock_code
AS
SELECT {COLS} FROM (
  SELECT {COLS} FROM `{FACT_TABLE}`
  WHERE row_hash NOT IN (SELECT row_hash FROM `{STAGE_TABLE}`)
  UNION ALL
  SELECT {COLS} FROM `{STAGE_TABLE}`
)
"""

def load_batch(start: str, end: str) -> dict:
    """Load accepted rows with start <= invoice_ts < end. Safe to rerun."""
    df = pd.read_parquet(ACCEPTED)
    batch = df[(df["invoice_ts"] >= start) & (df["invoice_ts"] < end)].copy()

    if batch.empty:
        print(f"STATUS: no_data for {start} to {end}. Nothing loaded.")
        return {"status": "no_data", "rows": 0}

    now = pd.Timestamp.now("UTC")
    batch["batch_date"] = pd.Timestamp(start).date()
    batch["ingested_at"] = now
    batch["customer_id"] = batch["customer_id"].astype("Int64")
    batch["source_sheet"] = batch["source_sheet"].astype("string")

    client = bigquery.Client(project=PROJECT_ID)

    job = client.load_table_from_dataframe(
        batch, STAGE_TABLE,
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
    )
    job.result()
    print(f"Staged {len(batch):,} rows for {start} to {end}")

    client.query(REBUILD_SQL).result()

    total = client.get_table(FACT_TABLE).num_rows
    print(f"fact_sales now has {total:,} rows")
    return {"status": "loaded", "rows": len(batch), "fact_rows": total}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", required=True, help="inclusive, YYYY-MM-DD")
    p.add_argument("--end", required=True, help="exclusive, YYYY-MM-DD")
    args = p.parse_args()
    load_batch(args.start, args.end)

if __name__ == "__main__":
    main()