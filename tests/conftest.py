import pytest

from eirgrid.spark_session import start_spark


@pytest.fixture(scope="session")
def spark():
    session = start_spark("eirgrid-tests")
    yield session
    session.stop()
