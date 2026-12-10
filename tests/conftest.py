import json
from copy import deepcopy
from pathlib import Path
import pytest
from app.session import SessionState

@pytest.fixture
def night0():
    return json.loads(Path("nights/night0.json").read_text(encoding="utf-8"))

@pytest.fixture
def start(night0):
    event = deepcopy(night0["deliveries"][0]["event"])
    event["config"]["rules"]["rules"] = []
    return event

@pytest.fixture
def transfer(night0):
    return deepcopy(night0["deliveries"][5]["event"])

@pytest.fixture
def session(start):
    return SessionState.from_start(start)
