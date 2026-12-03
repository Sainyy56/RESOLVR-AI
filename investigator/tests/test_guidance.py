"""Tests for the extended WCAG guidance."""

from investigator.guidance import lookup_guidance, list_supported_rules
from investigator.pipeline import investigate, remediation_payload
from investigator.models import AxeResult, AxeViolation, AxeNode, Analysis
from remediation.models import AccessibilityFinding, IssueType


def test_all_guidance_rules_have_valid_issue_types():
    """Every guidance rule maps to a valid Remediation IssueType."""
    valid_issue_types = {it.value for it in IssueType}

    for rule_id in list_supported_rules():
        guidance = lookup_guidance(rule_id)
        assert guidance is not None, f"Missing guidance for {rule_id}"
        assert guidance.issue_type in valid_issue_types, \
            f"Rule {rule_id} maps to unknown issue_type: {guidance.issue_type}"
        assert guidance.reference.startswith("https://"), f"Invalid reference for {rule_id}"
        assert guidance.root_cause, f"Empty root_cause for {rule_id}"
        assert guidance.suggested_fix, f"Empty suggested_fix for {rule_id}"


def test_button_name_guidance():
    guidance = lookup_guidance("button-name")
    assert guidance is not None
    assert guidance.issue_type == "button-name-missing"
    assert guidance.reference == "https://www.w3.org/TR/WCAG22/#name-role-value"
    assert "accessible name" in guidance.root_cause.lower()


def test_label_guidance():
    guidance = lookup_guidance("label")
    assert guidance is not None
    assert guidance.issue_type == "input-label-missing"
    assert "for and id" in guidance.suggested_fix.lower()


def test_image_alt_guidance():
    guidance = lookup_guidance("image-alt")
    assert guidance is not None
    assert guidance.issue_type == "image-alt-missing"
    assert "alt" in guidance.suggested_fix.lower()
    assert "empty alt" in guidance.suggested_fix.lower()


def test_link_name_guidance():
    guidance = lookup_guidance("link-name")
    assert guidance is not None
    assert guidance.issue_type == "link-name-missing"


def test_heading_order_guidance():
    guidance = lookup_guidance("heading-order")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"
    assert "document outline" in guidance.suggested_fix.lower()


def test_color_contrast_guidance():
    guidance = lookup_guidance("color-contrast")
    assert guidance is not None
    assert guidance.issue_type == "color-contrast"
    assert "4.5:1" in guidance.suggested_fix


def test_empty_heading_guidance():
    guidance = lookup_guidance("empty-heading")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"


def test_document_title_guidance():
    guidance = lookup_guidance("document-title")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"
    assert "title" in guidance.suggested_fix.lower()


def test_html_has_lang_guidance():
    guidance = lookup_guidance("html-has-lang")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"
    assert "lang" in guidance.suggested_fix.lower()


def test_page_has_heading_one_guidance():
    guidance = lookup_guidance("page-has-heading-one")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"
    assert "h1" in guidance.suggested_fix.lower()


def test_aria_required_attr_guidance():
    guidance = lookup_guidance("aria-required-attr")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"
    assert "required attribute" in guidance.root_cause.lower()


def test_aria_valid_attr_value_guidance():
    guidance = lookup_guidance("aria-valid-attr-value")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"


def test_label_title_only_guidance():
    guidance = lookup_guidance("label-title-only")
    assert guidance is not None
    assert guidance.issue_type == "input-label-missing"
    assert "title attribute" in guidance.root_cause.lower()


def test_input_image_alt_guidance():
    guidance = lookup_guidance("input-image-alt")
    assert guidance is not None
    assert guidance.issue_type == "image-alt-missing"


def test_frame_title_guidance():
    guidance = lookup_guidance("frame-title")
    assert guidance is not None
    assert guidance.issue_type == "heading-improper"


def test_area_alt_guidance():
    guidance = lookup_guidance("area-alt")
    assert guidance is not None
    assert guidance.issue_type == "image-alt-missing"


def test_unknown_rule_returns_none():
    assert lookup_guidance("completely-unknown-rule") is None


def test_list_supported_rules_returns_sorted():
    rules = list_supported_rules()
    assert rules == sorted(rules)
    assert len(rules) >= 14  # At least the rules we've added


def test_investigation_for_each_supported_rule():
    """Test that each supported rule produces an investigation with analysis."""
    for rule_id in list_supported_rules():
        # Create a minimal scan with this rule
        scan = AxeResult(
            violations=[
                AxeViolation(
                    id=rule_id,
                    impact="serious",
                    nodes=[
                        AxeNode(
                            target=[f"#{rule_id.replace('-', '-')}"],
                            html=f"<div id='{rule_id}'></div>",
                            impact="serious",
                        )
                    ],
                )
            ]
        )

        results = list(investigate(scan, scope="test"))
        assert len(results) == 1
        result = results[0]

        assert result.rule_id == rule_id
        assert result.analysis is not None, f"Rule {rule_id} should have guidance"
        assert result.issue_type is not None, f"Rule {rule_id} should have issue_type"
        assert result.reference is not None, f"Rule {rule_id} should have reference"


def test_catalog_preserves_overlapping_wcag_references():
    label = lookup_guidance("label")
    button = lookup_guidance("button-name")
    image_button = lookup_guidance("input-image-alt")
    assert label.reference == button.reference
    assert label.wcag_references == (
        button.reference,
        "https://www.w3.org/TR/WCAG22/#labels-or-instructions",
    )
    assert image_button.wcag_references == (
        "https://www.w3.org/TR/WCAG22/#non-text-content",
        button.reference,
    )
    assert lookup_guidance("heading-order").wcag_references == ()
