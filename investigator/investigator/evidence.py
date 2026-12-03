"""Read-only evidence available to one investigation run."""

from collections.abc import Iterable, Mapping
from pathlib import Path

from .guidance import lookup_guidance
from .pipeline import Investigation


class Evidence:
    def __init__(
        self,
        findings: Iterable[Investigation],
        *,
        root: Path | None = None,
        source_paths: Iterable[str] = (),
        component_ids: Mapping[str, str] | None = None,
    ):
        self._findings = {finding.finding_id: finding for finding in findings}
        self._root = root.resolve() if root is not None else None
        self._source_paths = frozenset(source_paths)
        self._component_ids = dict(component_ids or {})
        self.manual_review: dict[str, str] = {}

    def get_finding(self, finding_id: str) -> Investigation:
        return self._findings[finding_id]

    def retrieve_guidance(self, rule_id: str):
        return lookup_guidance(rule_id)

    def inspect_dom(self, evidence_id: str):
        return self.get_finding(evidence_id).node

    def find_related_findings(self, finding_id: str) -> list[Investigation]:
        finding = self.get_finding(finding_id)
        component = self._component_ids.get(finding_id)
        if not component:
            return []
        return [
            other for other in self._findings.values()
            if other.finding_id != finding_id and other.rule_id == finding.rule_id
            and self._component_ids.get(other.finding_id) == component
        ]

    def inspect_source(self, allowlisted_path: str) -> str:
        if self._root is None or allowlisted_path not in self._source_paths:
            raise PermissionError("Source path is outside the approved evidence set.")
        relative = Path(allowlisted_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise PermissionError("Source paths must be relative to the approved repository.")
        path = (self._root / relative).resolve()
        if not path.is_relative_to(self._root) or not path.is_file():
            raise PermissionError("Source path is outside the approved evidence set.")
        with path.open(encoding="utf-8") as source:
            return source.read(4_000)

    def flag_manual_review(self, finding_id: str, reason: str) -> None:
        self.get_finding(finding_id)
        reason = reason.strip()
        if not reason or len(reason) > 500:
            raise ValueError("Provide a review reason of 1–500 characters.")
        self.manual_review[finding_id] = reason
