"""Integration tests for Investigator → Remediation handoff."""

from pathlib import Path
from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.models import AccessibilityFinding, IssueType, RemediationRequest


def test_save_button_fixture_to_remediation():
    """Test the Save button fixture flows to a valid Remediation finding."""
    # Load the axe fixture
    path = Path(__file__).parent / "fixtures" / "axe.json"
    scan = AxeResult.model_validate_json(path.read_text())

    # Run investigation
    results = list(investigate(scan, scope="settings"))
    assert len(results) == 1
    result = results[0]

    # Verify investigation result
    assert result.rule_id == "button-name"
    assert result.issue_type == "button-name-missing"
    assert result.reference == "https://www.w3.org/TR/WCAG22/#name-role-value"
    assert result.analysis is not None
    assert result.analysis.root_cause
    assert result.analysis.suggested_fix

    # Convert to remediation payload
    payload = remediation_payload(result)
    assert payload is not None

    # Validate against Remediation schema
    finding = AccessibilityFinding.model_validate(payload)

    # Verify finding fields
    assert finding.finding_id == result.finding_id
    assert finding.issue_type == IssueType.BUTTON_NAME_MISSING
    assert finding.element == "#save"
    assert finding.html == '<button id="save"><svg aria-hidden="true"></svg></button>'
    assert finding.root_cause == result.analysis.root_cause
    assert finding.suggested_fix == result.analysis.suggested_fix
    assert finding.file_path is None
    assert finding.line_number is None
    assert "axe_rule" in finding.context
    assert finding.context["axe_rule"] == "button-name"
    assert finding.context["guidance_url"] == result.reference


def test_embedded_form_nested_target():
    """Test embedded form with nested target (shadow DOM / iframe)."""
    path = Path(__file__).parent / "fixtures" / "axe-embedded-form.json"
    scan = AxeResult.model_validate_json(path.read_text())

    results = list(investigate(scan, scope="checkout"))
    assert len(results) == 1
    result = results[0]

    # Verify investigation preserves nested target
    assert result.rule_id == "label"
    assert result.issue_type == "input-label-missing"
    assert result.node.target == ["#checkout-frame", "#email"]
    assert result.analysis is not None

    # Nested targets should NOT produce remediation payload (single selector only)
    payload = remediation_payload(result)
    assert payload is None, "Nested targets should not produce remediation payload"


def test_multiple_violations_single_page():
    """Test multiple violations on one page yield separate investigations."""
    scan = AxeResult(
        violations=[
            {
                "id": "button-name",
                "impact": "critical",
                "nodes": [{
                    "target": ["#btn1"],
                    "html": "<button id='btn1'></button>",
                    "impact": "critical",
                }]
            },
            {
                "id": "image-alt",
                "impact": "serious",
                "nodes": [{
                    "target": ["#img1"],
                    "html": "<img id='img1' src='test.png'>",
                    "impact": "serious",
                }]
            },
            {
                "id": "link-name",
                "impact": "moderate",
                "nodes": [{
                    "target": ["#link1"],
                    "html": "<a id='link1' href='#'></a>",
                    "impact": "moderate",
                }]
            },
        ]
    )

    results = list(investigate(scan, scope="multi-test"))
    assert len(results) == 3

    # All should have analysis
    for result in results:
        assert result.analysis is not None
        assert result.issue_type is not None

    # Check issue types
    issue_types = {r.issue_type for r in results}
    assert issue_types == {"button-name-missing", "image-alt-missing", "link-name-missing"}

    # Check each produces valid payload
    for result in results:
        payload = remediation_payload(result)
        assert payload is not None
        finding = AccessibilityFinding.model_validate(payload)
        assert finding.issue_type.value == result.issue_type


def test_unknown_rule_no_analysis():
    """Test unknown axe rule produces investigation without analysis."""
    scan = AxeResult(
        violations=[
            {
                "id": "some-unknown-rule",
                "impact": "serious",
                "nodes": [{
                    "target": ["#elem"],
                    "html": "<div id='elem'></div>",
                    "impact": "serious",
                }]
            }
        ]
    )

    results = list(investigate(scan, scope="unknown-test"))
    assert len(results) == 1
    result = results[0]

    assert result.rule_id == "some-unknown-rule"
    assert result.analysis is None
    assert result.issue_type is None
    assert result.reference is None

    # Should not produce remediation payload
    payload = remediation_payload(result)
    assert payload is None


def test_stable_finding_id():
    """Test finding IDs are stable across runs with same scope."""
    scan = AxeResult(
        violations=[{
            "id": "button-name",
            "impact": "critical",
            "nodes": [{
                "target": ["#save"],
                "html": "<button id='save'></button>",
                "impact": "critical",
            }]
        }]
    )

    run1 = list(investigate(scan, scope="settings"))
    run2 = list(investigate(scan, scope="settings"))
    run3 = list(investigate(scan, scope="different-scope"))

    assert run1[0].finding_id == run2[0].finding_id
    assert run1[0].finding_id != run3[0].finding_id


def test_model_call_budget():
    """Test that model call budget is respected."""
    from investigator.models import Analysis

    scan = AxeResult(
        violations=[{
            "id": "button-name",
            "impact": "critical",
            "nodes": [
                {"target": ["#btn1"], "html": "<button id='btn1'></button>", "impact": "critical"},
                {"target": ["#btn2"], "html": "<button id='btn2'></button>", "impact": "critical"},
                {"target": ["#btn3"], "html": "<button id='btn3'></button>", "impact": "critical"},
            ]
        }]
    )

    calls = []
    def mock_analyzer(evidence):
        calls.append(evidence)
        return Analysis(root_cause="Model", suggested_fix="Model fix")

    # Budget of 1 - only first node gets model analysis
    results = list(investigate(scan, scope="budget-test", analyzer=mock_analyzer, max_model_calls=1))

    assert len(results) == 3
    assert len(calls) == 1
    assert results[0].analysis.root_cause == "Model"
    # Remaining nodes should have offline guidance
    assert results[1].analysis.root_cause.startswith("Axe")
    assert results[2].analysis.root_cause.startswith("Axe")


def test_zero_model_budget():
    """Test zero model budget uses only offline guidance."""
    from investigator.models import Analysis

    scan = AxeResult(
        violations=[{
            "id": "button-name",
            "impact": "critical",
            "nodes": [{"target": ["#btn1"], "html": "<button id='btn1'></button>", "impact": "critical"}]
        }]
    )

    calls = []
    def mock_analyzer(evidence):
        calls.append(evidence)
        return Analysis(root_cause="Model", suggested_fix="Model fix")

    results = list(investigate(scan, scope="zero-budget", analyzer=mock_analyzer, max_model_calls=0))

    assert len(calls) == 0
    assert results[0].analysis.root_cause.startswith("Axe")


def test_remediation_request_with_findings():
    """Test that multiple findings can be bundled into a RemediationRequest."""
    scan = AxeResult(
        violations=[
            {
                "id": "button-name",
                "impact": "critical",
                "nodes": [{
                    "target": ["#save"],
                    "html": "<button id='save'></button>",
                    "impact": "critical",
                }]
            },
            {
                "id": "image-alt",
                "impact": "serious",
                "nodes": [{
                    "target": ["#logo"],
                    "html": "<img id='logo' src='logo.png'>",
                    "impact": "serious",
                }]
            },
        ]
    )

    results = list(investigate(scan, scope="bundle-test"))
    findings = []
    for result in results:
        payload = remediation_payload(result)
        if payload:
            findings.append(AccessibilityFinding.model_validate(payload))

    assert len(findings) == 2

    request = RemediationRequest(findings=findings, target_branch="main")
    assert len(request.findings) == 2
    assert request.target_branch == "main"
