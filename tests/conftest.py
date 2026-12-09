import pytest

from tourniquet.sim.scenarios import load_scenarios


@pytest.fixture
def scenario():
    def _get(sid: str):
        found = load_scenarios(ids=[sid])
        assert found, f"scenario {sid} missing"
        return found[0]

    return _get
