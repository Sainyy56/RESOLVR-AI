# RESOLVR-AI implementation and verification

## Scope and ownership

RESOLVR-AI helps developers and site owners review rendered website accessibility evidence and generate proposed fixes. Paheli owns the Scanner, Sainy owns the Investigator and WCAG guidance, Aditya owns Remediation, and Arunika owns workflow orchestration, persistence, and the dashboard.

```mermaid
flowchart LR
    A["Local fixture in Chromium"] --> B["Scanner: axe-core JSON"]
    B --> C["Investigator: rule guidance and optional model analysis"]
    C --> D["Remediation: pending proposal"]
    D -. planned integration .-> E["Approved application and rescan"]
```

## Run and verify locally

See the [component API contracts](component-contracts.md) for the callable Scanner, Investigator input, and Remediation endpoints.

Follow the [Scanner setup and live test](../scanner/Readme.md#live-scanner-to-remediation-test). The local fixture requires no model key. The optional model adapter settings are in the [Investigator guide](../investigator/Readme.md). Keep credentials in the local environment and use synthetic scan data when testing.

The Scanner places each axe payload under `result`. The Investigator consumes that payload, uses the original rule ID to retrieve guidance, and builds a stable identity from scope, rule, and target. The optional analyzer receives bounded JSON evidence and returns a Pydantic-validated `Analysis`. It treats page text as untrusted. The default budget is ten analyzer invocations per run. The OpenAI adapter configures a 15-second request timeout and at most one retry. With the optional guidance tool enabled, the adapter accepts one validated guidance lookup for the current rule and makes one follow-up request. Python callers can use the separate source reader with an approved repository and file allowlist. A failed analyzer call consumes budget and the finding keeps its curated guidance.

The Remediation API accepts eligible findings at `POST /remediate` and returns proposals. The approval routes record review decisions in memory. The component test verifies a pending Save-button proposal. It ends before patch application and rescan. Shared-component grouping needs verified component identity. The six-page CampusConnect test passes live scan findings through the Investigator and confirms that a shared identity groups the matching results across pages. It also checks that a different identity stays separate and that omitting identities yields no group. Fixture owners supply identities for this test. The Investigator leaves source location unset for findings derived from rendered HTML alone.

## WCAG review notes

| Criterion | What to check |
| --- | --- |
| [1.1.1 Non-text Content](https://www.w3.org/TR/WCAG22/#non-text-content) | Check whether alternatives convey each image's purpose and whether decorative images should use empty alt text. |
| [1.4.3 Contrast (Minimum)](https://www.w3.org/TR/WCAG22/#contrast-minimum) | Check rendered text contrast at 4.5:1 for ordinary text and 3:1 for large text where the criterion applies. Review backgrounds and states that axe cannot evaluate. |
| [2.1.1 Keyboard](https://www.w3.org/TR/WCAG22/#keyboard) | Navigate and operate controls with a keyboard. Static findings cover only part of the interaction. |
| [3.3.2 Labels or Instructions](https://www.w3.org/TR/WCAG22/#labels-or-instructions) | Check whether users have the visible labels and instructions they need for input. |
| [4.1.2 Name, Role, Value](https://www.w3.org/TR/WCAG22/#name-role-value) | Check that control names, roles, and applicable values or states are exposed programmatically. |

The [WAI guide to labeling controls](https://www.w3.org/WAI/tutorials/forms/labels/) explains explicit and implicit label associations. One control can need both visible instructions and a programmatic name. Automated tests provide evidence for the rules they exercise. Manual checks are still part of evaluating conformance.

## Evaluation and handoff

The local regression suite covers Scanner integration, Investigator, and Remediation. The integration test launched Chromium, detected `button-name` on the Save control, and verified that FastAPI returned one pending proposal containing `aria-label="Save"`. The earlier local crawl also verified the page cap, fragment deduplication, and continued scanning after a page returned HTTP 404.

| Mock finding | Expected investigation |
| --- | --- |
| Icon-only Save button | Check the accessible name and recommend an action-specific label. |
| Input with no associated label | Recommend a descriptive visible label and a programmatic association. |
| Informative image with no alt text | Recommend text that conveys the image's purpose. |
| Link with no accessible name | Explain why the link purpose is unavailable and suggest meaningful text. |
| Light text on a light background | Flag the contrast evidence and recommend checking the rendered colors. |
| Form input inside an iframe | Preserve the nested target for review. The single-selector handoff cannot express the frame path. |

The [repository](https://github.com/Sainyy56/RESOLVR-AI) contains the component code. The [live test commit](https://github.com/Sainyy56/RESOLVR-AI/commit/6087a7c) contains the reproducible test. Before final submission, confirm the submission destination and reviewer access, collect each owner's demo evidence, and verify the integrated workflow on the final branch.

## Team contribution and PR conventions

Use a short branch name that identifies the component or feature. Open a PR against the agreed integration branch and request review from the affected component owner. Include tracker IDs, reproduction steps, and the checks run. Use an imperative commit subject describing the change. Record cross-component changes in the PR description and leave unrelated local changes out of the commit.
