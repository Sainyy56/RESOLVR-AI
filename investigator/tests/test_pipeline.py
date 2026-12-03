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


def test_budget_limits_model_calls_and_leaves_an_offline_result():
    from investigator.models import Analysis

    scan = scan_fixture()
    nodes = scan.violations[0].nodes
    nodes.append(nodes[0].model_copy(update={"target": ["#other"]}))
    calls = []

    def analyze(evidence):
        calls.append(evidence)
        return Analysis(root_cause="Model explanation", suggested_fix="Model suggestion")

    first, second = investigate(scan, scope="settings", analyzer=analyze, max_model_calls=1)
    assert len(calls) == 1
    assert "#name-role-value" in calls[0]
    assert first.analysis.root_cause == "Model explanation"
    assert second.analysis.root_cause.startswith("Axe")


def test_embedded_form_gets_guidance_without_flattening_the_target():
    path = Path(__file__).parent / "fixtures" / "axe-embedded-form.json"
    scan = AxeResult.model_validate_json(path.read_text())
    result, = investigate(scan, scope="checkout")
    assert result.issue_type == "input-label-missing"
    assert result.node.target == ["#checkout-frame", "#email"]
    assert remediation_payload(result) is None


def test_analyzer_failure_keeps_guidance_and_consumes_budget(caplog):
    scan = scan_fixture()
    nodes = scan.violations[0].nodes
    nodes.append(nodes[0].model_copy(update={"target": ["#another"]}))
    calls = []

    def fail(evidence):
        calls.append(evidence)
        raise TimeoutError("private provider details")

    results = list(investigate(scan, scope="settings", analyzer=fail, max_model_calls=1))

    assert len(calls) == 1
    assert len(results) == 2
    assert all(result.analysis and result.analysis.root_cause.startswith("Axe") for result in results)
    assert "TimeoutError" in caplog.text
    assert "private provider details" not in caplog.text
