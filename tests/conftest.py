import pytest

from eirgrid.transform import start_spark


@pytest.fixture(scope="session")
def spark():
    session = start_spark()
    yield session
    session.stop()
