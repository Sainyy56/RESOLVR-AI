from pathlib import Path

import pytest
from pydantic import ValidationError

from investigator.models import AxeNode, AxeResult

FIXTURE = Path(__file__).parent / "fixtures" / "axe.json"


def test_load_axe_result():
    result = AxeResult.model_validate_json(FIXTURE.read_text())
    assert result.violations[0].nodes[0].target == ["#save"]


def test_reject_missing_selector():
    with pytest.raises(ValidationError):
        AxeNode(target=[], html="<button></button>")
