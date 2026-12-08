"""Refresh the history tables once a month.

The download step leaves an existing bronze file untouched, so a month
where EirGrid has published a new workbook name still needs that name
added in src/eirgrid/download.py before the new file will be fetched.
"""

from datetime import datetime
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator

REPO = Path(__file__).resolve().parents[2]

with DAG(
    dag_id="eirgrid_monthly_history",
    start_date=datetime(2026, 1, 1),
    schedule="0 6 2 * *",
    catchup=False,
    tags=["eirgrid"],
) as dag:
    BashOperator(
        task_id="build_history",
        bash_command=f"python {REPO / 'scripts' / 'run_pipeline.py'}",
    )
