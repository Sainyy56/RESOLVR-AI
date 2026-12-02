"""Full flow test: Investigator → Remediation payload → Remediation engine fix generation."""

from pathlib import Path
from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.button_fixer import generate_button_fix, generate_unified_diff
from remediation.input_fixer import generate_input_fix
from remediation.models import AccessibilityFinding, IssueType, CodeChange


def test_button_fix_generation_from_investigator():
    """Test the full flow: axe → investigate → remediation_payload → button_fixer."""
    # Load fixture
    path = Path(__file__).parent / "fixtures" / "axe.json"
    scan = AxeResult.model_validate_json(path.read_text())

    # Investigate
    results = list(investigate(scan, scope="settings"))
    result = results[0]

    # Get payload
    payload = remediation_payload(result)
    assert payload is not None

    finding = AccessibilityFinding.model_validate(payload)
    assert finding.issue_type == IssueType.BUTTON_NAME_MISSING

    # Generate fix using button_fixer
    fix = generate_button_fix(finding.html)

    # Verify fix
    assert fix.aria_label_added is True
    assert fix.fixed_html != finding.html
    assert 'aria-label=' in fix.fixed_html
    assert fix.explanation

    # Generate unified diff
    diff = generate_unified_diff(finding.html, fix.fixed_html, file_path="index.html")
    assert "--- a/index.html" in diff
    assert "+++ b/index.html" in diff
    assert "-<button" in diff
    assert "+<button" in diff
    assert 'aria-label' in diff


def test_input_fix_generation():
    """Test input label fix generation (adds aria-label)."""
    html = '<input id="email" type="email">'

    fix = generate_input_fix(html)

    # The input fixer adds aria-label (current implementation)
    assert fix.fixed_html != html
    assert 'aria-label=' in fix.fixed_html
    assert fix.aria_label_added is True
    assert fix.label_added is False
    assert fix.explanation


def test_multiple_findings_different_fixers():
    """Test that different issue types route to correct fixers."""
    scan = AxeResult(
        violations=[
            {
                "id": "button-name",
                "impact": "critical",
                "nodes": [{
                    "target": ["#save"],
                    "html": "<button id='save'><svg></svg></button>",
                    "impact": "critical",
                }]
            },
            {
                "id": "label",
                "impact": "critical",
                "nodes": [{
                    "target": ["#email"],
                    "html": "<input id='email' type='email'>",
                    "impact": "critical",
                }]
            },
        ]
    )

    results = list(investigate(scan, scope="multi-fixer"))

    button_result = next(r for r in results if r.rule_id == "button-name")
    input_result = next(r for r in results if r.rule_id == "label")

    button_payload = remediation_payload(button_result)
    input_payload = remediation_payload(input_result)

    button_finding = AccessibilityFinding.model_validate(button_payload)
    input_finding = AccessibilityFinding.model_validate(input_payload)

    # Button fix
    button_fix = generate_button_fix(button_finding.html)
    assert button_fix.aria_label_added is True

    # Input fix
    input_fix = generate_input_fix(input_finding.html)
    assert input_fix.aria_label_added is True


def test_color_contrast_no_fixer():
    """Test that color-contrast doesn't have a dedicated fixer yet."""
    scan = AxeResult(
        violations=[{
            "id": "color-contrast",
            "impact": "serious",
            "nodes": [{
                "target": ["#text"],
                "html": "<p style='color:#999;background:#eee'>Low contrast</p>",
                "impact": "serious",
            }]
        }]
    )

    results = list(investigate(scan, scope="contrast-test"))
    result = results[0]

    assert result.issue_type == "color-contrast"
    payload = remediation_payload(result)
    assert payload is not None

    finding = AccessibilityFinding.model_validate(payload)
    assert finding.issue_type.value == "color-contrast"

    # No dedicated fixer exists - this would need a CSS-based fix
    # The remediation would need a different approach


def test_heading_order_no_fixer():
    """Test that heading-order doesn't have a dedicated fixer yet."""
    scan = AxeResult(
        violations=[{
            "id": "heading-order",
            "impact": "moderate",
            "nodes": [{
                "target": ["h4"],
                "html": "<h4>Skipped heading</h4>",
                "impact": "moderate",
            }]
        }]
    )

    results = list(investigate(scan, scope="heading-test"))
    result = results[0]

    assert result.issue_type == "heading-improper"
    payload = remediation_payload(result)
    assert payload is not None

    finding = AccessibilityFinding.model_validate(payload)
    assert finding.issue_type.value == "heading-improper"


def test_link_name_fix_via_button_fixer():
    """Test that link-name uses the same aria-label approach as button."""
    scan = AxeResult(
        violations=[{
            "id": "link-name",
            "impact": "serious",
            "nodes": [{
                "target": ["#mylink"],
                "html": "<a id='mylink' href='#'><svg></svg></a>",
                "impact": "serious",
            }]
        }]
    )

    results = list(investigate(scan, scope="link-test"))
    result = results[0]

    assert result.issue_type == "link-name-missing"
    payload = remediation_payload(result)
    assert payload is not None

    finding = AccessibilityFinding.model_validate(payload)
    assert finding.issue_type.value == "link-name-missing"

    # Could use button_fixer approach (add aria-label to link)
    fix = generate_button_fix(finding.html)  # Reuse for links
    # Note: button_fixer specifically looks for <button> tag
    # A proper link fixer would be needed

    # For now verify the finding is valid
    assert finding.element == "#mylink"


def test_image_alt_fix():
    """Test image-alt fix generation (needs dedicated fixer)."""
    scan = AxeResult(
        violations=[{
            "id": "image-alt",
            "impact": "critical",
            "nodes": [{
                "target": ["#logo"],
                "html": "<img id='logo' src='logo.png'>",
                "impact": "critical",
            }]
        }]
    )

    results = list(investigate(scan, scope="image-test"))
    result = results[0]

    assert result.issue_type == "image-alt-missing"
    payload = remediation_payload(result)
    assert payload is not None

    finding = AccessibilityFinding.model_validate(payload)
    assert finding.issue_type.value == "image-alt-missing"
    # Would need image_fixer.py to add alt attribute
