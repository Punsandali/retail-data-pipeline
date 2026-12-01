from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator

from src.load_bigquery import load_batch, PROJECT_ID

SQL_FILE = Path("/opt/airflow/sql/build_sales_mart.sql")


def run_load(data_interval_start, data_interval_end, **_):
    start = data_interval_start.strftime("%Y-%m-%d")
    end = data_interval_end.strftime("%Y-%m-%d")
    result = load_batch(start, end)
    return result  # stored in XCom for the metrics task


def rebuild_marts(**_):
    from google.cloud import bigquery
    sql = SQL_FILE.read_text(encoding="utf-8")
    client = bigquery.Client(project=PROJECT_ID)
    client.query(sql).result()  # multi-statement script
    print("Marts rebuilt")


def write_metrics(ti, data_interval_start, **_):
    result = ti.xcom_pull(task_ids="load_batch")
    print(
        f"RUN METRICS | interval={data_interval_start:%Y-%m-%d} "
        f"| status={result['status']} | rows={result['rows']}"
    )


with DAG(
    dag_id="retail_sales_pipeline",
    start_date=datetime(2010, 12, 1),
    end_date=datetime(2010, 12, 5),
    schedule="@daily",
    catchup=True,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["retail", "bigquery", "portfolio"],
) as dag:
    load = PythonOperator(task_id="load_batch", python_callable=run_load)
    marts = PythonOperator(task_id="rebuild_marts", python_callable=rebuild_marts)
    metrics = PythonOperator(task_id="write_run_metrics", python_callable=write_metrics)

    load >> marts >> metrics