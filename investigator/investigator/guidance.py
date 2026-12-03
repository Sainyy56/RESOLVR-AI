"""Curated guidance indexed by the original axe rule ID."""

import json
from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True)
class Guidance:
    issue_type: str
    reference: str
    root_cause: str
    suggested_fix: str
    wcag_references: tuple[str, ...]


_catalog = json.loads(files(__package__).joinpath("wcag_rules.json").read_text(encoding="utf-8"))
_GUIDANCE = {
    rule_id: Guidance(**(entry | {"wcag_references": tuple(entry["wcag_references"])}))
    for rule_id, entry in _catalog.items()
}


def lookup_guidance(rule_id: str) -> Guidance | None:
    return _GUIDANCE.get(rule_id)


def list_supported_rules() -> list[str]:
    """Return all axe rule IDs that have curated guidance."""
    return sorted(_GUIDANCE)
