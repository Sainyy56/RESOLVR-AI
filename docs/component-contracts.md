# Component API contracts

This handoff records the interfaces available on the `investigator` branch.
The orchestrator can call the components in order and keep its own job state.

| Component | Entry point | Input | Output |
| --- | --- | --- | --- |
| Scanner | Node.js `scan_site(config)` or compiled CLI `scan URL --crawl --output FILE` | Approved final HTTP(S) URL, optional path prefix and crawl limits | Crawl envelope with `pages`, counts, timestamps, and `timedOut` |
| Investigator | Python `investigate(scan, scope=...)` | Validated axe payload from a successful page's `result`, with a distinct scope for each page | One `Investigation` per affected node, including stable finding ID, rule, evidence, WCAG references, and review flag |
| Remediation | `POST /remediate` | JSON object containing `findings`, with optional `target_branch` and `repo_path` | Request ID, proposed code changes, status, approval requirement, and summary |

[Scanner contract](../scanner/Readme.md#orchestrator-handoff) · [Investigator pipeline](../investigator/investigator/pipeline.py) · [Remediation models](../remediation/remediation/models.py)

## Process a scan

1. Save the Scanner's per-page failures and any timeout status, even when some pages succeeded.
2. For each page with a non-null result, call `AxeResult.model_validate(page["result"])`. An empty violations list is a successful scan.
3. Run `investigate()` with a stable scope that identifies the project and page. Retain investigations that require review, including unknown rules and nested targets.
4. Call `remediation_payload()` for each investigation. Keep null results for review and validate eligible payloads with `AccessibilityFinding`. The current proposal generators handle missing button names and input labels. Other issue types may produce no automatic change.
5. Send eligible findings in `{"findings": [...]}` to Remediation and retain the returned request ID. Keep the Investigator finding ID separate from the Remediation request ID.

The [live integration test](../tests/test_live_scanner.py) demonstrates this
flow with a rendered Save button. It verifies a pending proposal containing
`aria-label="Save"`. Its companion tests cover the six-page demo and the
public Scanner entry point.

## Remediation endpoints

FastAPI exposes its generated OpenAPI schema at `GET /openapi.json`.

| Endpoint | Request body | Response |
| --- | --- | --- |
| `POST /remediate` | `RemediationRequest` with `findings[]` | `RemediationResponse` with proposed changes tied to finding IDs |
| `POST /approve/{request_id}` | `ApprovalRequest` with optional reviewer, feedback and approved finding IDs | `ApprovalRecord` |
| `POST /reject/{request_id}` | `RejectionRequest` with optional reviewer, feedback, rejected finding IDs and rework fields | `ApprovalRecord` |
| `GET /status/{request_id}` | None | `RemediationStatus` with decision, changes and approval record |
| `GET /pending` | None | Array of pending request IDs |

Approval and rejection are recorded in process memory. The approval endpoint
records a decision. Patch application and rescanning require a separate
integration. See the [implemented FastAPI routes](../remediation/remediation/app.py).

## Orchestrator and dashboard contract pending

The checked branch contains placeholder files under `backend/` and `frontend/`.
Arunika's current branch or API schema is needed to document job creation,
persistent scan and approval records, and the dashboard-facing endpoints.
Aditya can confirm how approval should hand off to patch application and
verification on the integration branch.
