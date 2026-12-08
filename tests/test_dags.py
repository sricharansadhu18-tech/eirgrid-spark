import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAGS = ROOT / "airflow" / "dags"


def test_dag_files_parse():
    paths = sorted(DAGS.glob("eirgrid_*.py"))
    assert len(paths) == 2
    for path in paths:
        source = path.read_text(encoding="utf-8")
        ast.parse(source)
        assert "DAG(" in source
        assert "schedule" in source
