"""Convert successful Scanner pages into Investigator findings."""

import json
import sys

from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload


def main():
    findings = []
    for page in json.load(sys.stdin)["pages"]:
        if page["result"] is None:
            continue
        scan = AxeResult.model_validate(page["result"])
        for finding in investigate(scan, scope=page["url"]):
            findings.append({
                **finding.model_dump(mode="json"),
                "page_url": page["url"],
                "remediation": remediation_payload(finding),
            })
    json.dump(findings, sys.stdout)


if __name__ == "__main__":
    main()
