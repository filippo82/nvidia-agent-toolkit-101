from pathlib import Path

import pytest

from agent_stack.config import load


@pytest.fixture
def config():
    root = Path(__file__).resolve().parents[1]
    return load(root / "nemoclaw.yaml.example", root / "toolkit.yaml.example")
