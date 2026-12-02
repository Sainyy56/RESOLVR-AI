"""Curated guidance indexed by the original axe rule ID."""

from dataclasses import dataclass

WCAG = "https://www.w3.org/TR/WCAG22/"
WCAG21 = "https://www.w3.org/TR/WCAG21/"
DEQUE = "https://dequeuniversity.com/rules/axe/"


@dataclass(frozen=True)
class Guidance:
    issue_type: str
    reference: str
    root_cause: str
    suggested_fix: str


_GUIDANCE = {
    "button-name": Guidance(
        "button-name-missing",
        WCAG + "#name-role-value",
        "Axe could not determine an accessible name for the button.",
        "Give the button text that describes its action. For an icon-only button, provide an equivalent accessible name via aria-label or aria-labelledby.",
    ),
    "label": Guidance(
        "input-label-missing",
        WCAG + "#name-role-value",
        "Axe could not determine an accessible name for the form control.",
        "Associate a descriptive visible label with the control using matching for and id attributes, or wrap the input in a label element.",
    ),
    "image-alt": Guidance(
        "image-alt-missing",
        WCAG + "#non-text-content",
        "Axe could not find a suitable text alternative for the image.",
        "Describe the image's purpose with alt text. Use an empty alt attribute (alt=\"\") for a purely decorative image.",
    ),
    "link-name": Guidance(
        "link-name-missing",
        WCAG + "#link-purpose-in-context",
        "Axe could not determine an accessible name for the link.",
        "Give the link an accessible name that identifies its destination or purpose. Use text content, aria-label, or aria-labelledby.",
    ),
    "heading-order": Guidance(
        "heading-improper",
        DEQUE + "4.14/heading-order",
        "Axe reported that the heading skips a level in the page hierarchy.",
        "Choose heading levels based on the document outline (h1-h6 in sequence). Use CSS for visual styling, not heading level.",
    ),
    "color-contrast": Guidance(
        "color-contrast",
        WCAG + "#contrast-minimum",
        "Axe found insufficient contrast between text and its rendered background.",
        "Adjust the foreground or background color to meet the 4.5:1 ratio for normal text (3:1 for large text). Verify rendered contrast.",
    ),
    "empty-heading": Guidance(
        "heading-improper",
        WCAG + "#headings-and-labels",
        "Axe found a heading element with no text content.",
        "Provide descriptive text content for the heading. If the heading is purely decorative, consider removing it or using a different element.",
    ),
    "document-title": Guidance(
        "heading-improper",
        WCAG21 + "#page-titled",
        "Axe found that the page lacks a descriptive title element.",
        "Add a <title> element to the document head that describes the page's purpose or content.",
    ),
    "html-has-lang": Guidance(
        "heading-improper",
        WCAG + "#language-of-page",
        "Axe found that the html element lacks a lang attribute.",
        "Add a lang attribute to the <html> element (e.g., lang=\"en\") to declare the primary language of the page.",
    ),
    "page-has-heading-one": Guidance(
        "heading-improper",
        WCAG + "#headings-and-labels",
        "Axe found that the page lacks an h1 element.",
        "Ensure the page has exactly one h1 element that describes the main content. Use subsequent heading levels (h2-h6) for subsections.",
    ),
    "aria-required-attr": Guidance(
        "heading-improper",
        WCAG + "#name-role-value",
        "Axe found an ARIA role that is missing a required attribute.",
        "Add the required ARIA attribute for the given role. Refer to the WAI-ARIA specification for the role's required attributes.",
    ),
    "aria-valid-attr-value": Guidance(
        "heading-improper",
        WCAG + "#name-role-value",
        "Axe found an ARIA attribute with an invalid value.",
        "Correct the ARIA attribute value to match the allowed values for that attribute per the WAI-ARIA specification.",
    ),
    "label-title-only": Guidance(
        "input-label-missing",
        WCAG + "#name-role-value",
        "Axe found a form control with only a title attribute for its accessible name.",
        "Provide a visible label associated with the control using for/id or wrapping label. Title attributes alone are not sufficient for accessible names.",
    ),
    "input-image-alt": Guidance(
        "image-alt-missing",
        WCAG + "#non-text-content",
        "Axe found an <input type=\"image\"> missing alt text.",
        "Add an alt attribute to the image input that describes the action or purpose of the button.",
    ),
    "frame-title": Guidance(
        "heading-improper",
        WCAG + "#page-titled",
        "Axe found an <iframe> or <frame> missing a title attribute.",
        "Add a title attribute to the frame that describes its content or purpose.",
    ),
    "area-alt": Guidance(
        "image-alt-missing",
        WCAG + "#non-text-content",
        "Axe found an <area> element in an image map missing alt text.",
        "Add an alt attribute to each area element that describes the link destination.",
    ),
}


def lookup_guidance(rule_id: str) -> Guidance | None:
    return _GUIDANCE.get(rule_id)


def list_supported_rules() -> list[str]:
    """Return all axe rule IDs that have curated guidance."""
    return sorted(_GUIDANCE.keys())
