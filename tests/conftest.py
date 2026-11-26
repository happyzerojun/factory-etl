import pytest

from factory_etl import db, simulator


@pytest.fixture
def raw(tmp_path):
    d = tmp_path / "raw"
    simulator.generate(d, days=3, n_equipment=2, seed=7)
    return d


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")
