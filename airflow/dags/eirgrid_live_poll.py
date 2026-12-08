"""Poll the Smart Grid Dashboard every 15 minutes.

Airflow does not need to be installed for the tests. This file is valid
Python and defines one DAG.
"""

from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator

REPO = Path(__file__).resolve().parents[2]

with DAG(
    dag_id="eirgrid_live_poll",
    start_date=datetime(2026, 1, 1),
    schedule=timedelta(minutes=15),
    catchup=False,
    tags=["eirgrid"],
) as dag:
    BashOperator(
        task_id="poll_dashboard",
        bash_command=f"python {REPO / 'scripts' / 'poll_dashboard.py'}",
    )
