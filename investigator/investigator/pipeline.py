"""Investigate axe results with a fixed, read-only evidence lookup."""

import json
import logging
from collections.abc import Callable, Iterator
from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel

from .guidance import lookup_guidance
from .models import Analysis, AxeNode, AxeResult

logger = logging.getLogger(__name__)

Analyzer = Callable[[str], Analysis]


class Investigation(BaseModel):
    finding_id: str
    rule_id: str
    issue_type: str | None
    reference: str | None
    node: AxeNode
    analysis: Analysis | None
    provider: Literal["gemini", "model", "curated", "unavailable"] = "unavailable"
    needs_review: bool = False
    wcag_references: tuple[str, ...] = ()


def investigate(
    scan: AxeResult,
    *,
    scope: str,
    analyzer: Analyzer | None = None,
    max_model_calls: int = 10,
    analyzer_provider: Literal["gemini", "model"] = "model",
) -> Iterator[Investigation]:
    """Yield one result per node. Scope identifies the page within a project."""
    if not scope.strip() or not 0 <= max_model_calls <= 100:
        raise ValueError("Provide a page scope and a model budget between 0 and 100.")

    remaining = max_model_calls
    for violation in scan.violations:
        guidance = lookup_guidance(violation.id)
        for node in violation.nodes:
            identity = json.dumps([scope, violation.id, node.target], separators=(",", ":"))
            analysis = None
            provider = "unavailable"
            if guidance:
                provider = "curated"
                analysis = Analysis(root_cause=guidance.root_cause, suggested_fix=guidance.suggested_fix)
                if analyzer is not None and remaining:
                    remaining -= 1
                    evidence = json.dumps({
                        "rule_id": violation.id,
                        "html": node.html[:4_000],
                        "failure_summary": (node.failureSummary or "")[:2_000],
                        "reference": guidance.reference,
                        "wcag_references": guidance.wcag_references,
                        "baseline_analysis": analysis.model_dump(),
                    })
                    try:
                        analysis = Analysis.model_validate(analyzer(evidence))
                        provider = analyzer_provider
                    except Exception as error:
                        logger.warning(
                            "Analyzer failed for rule %s (%s). Using curated guidance.",
                            violation.id,
                            type(error).__name__,
                        )
            yield Investigation(
                finding_id=sha256(identity.encode()).hexdigest(),
                rule_id=violation.id,
                issue_type=guidance.issue_type if guidance else None,
                reference=guidance.reference if guidance else None,
                node=node,
                analysis=analysis,
                provider=provider,
                wcag_references=guidance.wcag_references if guidance else (),
                needs_review=(guidance is None or len(node.target) != 1
                              or not isinstance(node.target[0], str)),
            )


def remediation_payload(result: Investigation) -> dict[str, Any] | None:
    """Translate a supported finding with a single CSS selector."""
    node = result.node
    if result.analysis is None or len(node.target) != 1 or not isinstance(node.target[0], str):
        return None

    return {
        "finding_id": result.finding_id,
        "issue_type": result.issue_type,
        "element": node.target[0],
        "html": node.html,
        **result.analysis.model_dump(),
        "context": {
            "axe_rule": result.rule_id,
            "impact": node.impact,
            "failure_summary": node.failureSummary,
            "guidance_url": result.reference,
        },
    }
