FROM apache/airflow:2.10.5

RUN pip install --no-cache-dir pyarrow google-cloud-bigquery pandas