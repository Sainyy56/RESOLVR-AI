"""Curated guidance indexed by the original axe rule ID."""

from dataclasses import dataclass

WCAG = "https://www.w3.org/TR/WCAG22/"


@dataclass(frozen=True)
class Guidance:
    issue_type: str
    reference: str
    root_cause: str
    suggested_fix: str


_GUIDANCE = {
    "button-name": Guidance(
        "button-name-missing", WCAG + "#name-role-value",
        "Axe could not determine an accessible name for the button.",
        "Give the button text that describes its action. For an icon-only button, provide an equivalent accessible name.",
    ),
    "label": Guidance(
        "input-label-missing", WCAG + "#name-role-value",
        "Axe could not determine an accessible name for the form control.",
        "Associate a descriptive visible label with the control using matching for and id attributes.",
    ),
    "image-alt": Guidance(
        "image-alt-missing", WCAG + "#non-text-content",
        "Axe could not find a suitable text alternative for the image.",
        "Describe the image's purpose with alt text. Use an empty alt attribute for a purely decorative image.",
    ),
    "link-name": Guidance(
        "link-name-missing", WCAG + "#link-purpose-in-context",
        "Axe could not determine an accessible name for the link.",
        "Give the link an accessible name that identifies its destination or purpose.",
    ),
    "heading-order": Guidance(
        "heading-improper",
        "https://dequeuniversity.com/rules/axe/4.14/heading-order",
        "Axe reported that the heading skips a level in the page hierarchy.",
        "Choose heading levels based on the document outline and use CSS for visual styling.",
    ),
    "color-contrast": Guidance(
        "color-contrast", WCAG + "#contrast-minimum",
        "Axe found insufficient contrast between text and its rendered background.",
        "Adjust the foreground or background color and verify the rendered contrast against the applicable WCAG threshold.",
    ),
}


def lookup_guidance(rule_id: str) -> Guidance | None:
    return _GUIDANCE.get(rule_id)
