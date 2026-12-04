"""Convert successful Scanner pages into Investigator findings."""

import json
import os
import sys

from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from investigator.provider import create_analyzer


def main():
    findings = []

    # Create the configured analyzer once for this scan.
    analyzer = create_analyzer()

    remaining = int(os.getenv("AI_MAX_CALLS", "3"))
    if not 0 <= remaining <= 100:
        raise ValueError("AI_MAX_CALLS must be between 0 and 100.")

    def analyze(evidence):
        nonlocal remaining
        remaining -= 1
        return analyzer(evidence)

    scan_data = json.load(sys.stdin)

    for page in scan_data["pages"]:
        if page["result"] is None:
            continue

        scan = AxeResult.model_validate(page["result"])

        for finding in investigate(
            scan,
            scope=page["url"],
            analyzer=analyze if analyzer is not None else None,
            max_model_calls=remaining,
            analyzer_provider="gemini",
        ):
            findings.append({
                **finding.model_dump(mode="json"),
                "page_url": page["url"],
                "remediation": remediation_payload(finding),
            })

    json.dump(findings, sys.stdout)


if __name__ == "__main__":
    main()
