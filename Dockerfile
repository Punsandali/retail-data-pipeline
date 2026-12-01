FROM apache/airflow:2.10.5

RUN pip install --no-cache-dir "pyarrow==19.0.0" google-cloud-bigquery pandas