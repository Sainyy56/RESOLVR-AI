from pathlib import Path

from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.models import AccessibilityFinding


def scan_fixture():
    path = Path(__file__).parent / "fixtures" / "axe.json"
    return AxeResult.model_validate_json(path.read_text())


def test_remediation_contract_and_stable_identity():
    scan = scan_fixture()
    result, = investigate(scan, scope="settings")
    finding = AccessibilityFinding.model_validate(remediation_payload(result))
    assert finding.issue_type.value == "button-name-missing"
    assert finding.element == "#save"
    assert finding.file_path is None and finding.line_number is None
    assert result.reference.endswith("#name-role-value")
    assert result.finding_id == next(investigate(scan, scope="settings")).finding_id
    assert result.finding_id != next(investigate(scan, scope="account")).finding_id


def test_unknown_rules_and_nested_targets_are_retained():
    scan = scan_fixture()
    violation = scan.violations[0]
    violation.nodes[0].target = ["iframe", ["my-widget", "button"]]
    scan.violations.append(violation.model_copy(update={"id": "unknown-rule"}))
    nested, unknown = investigate(scan, scope="settings")
    assert nested.analysis is not None
    assert remediation_payload(nested) is None
    assert unknown.rule_id == "unknown-rule"
    assert unknown.analysis is None
    assert remediation_payload(unknown) is None
