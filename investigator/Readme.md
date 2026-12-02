# Resolvr Investigator

The Investigator reads axe-core violations, looks up curated WCAG/WAI guidance, and yields a structured root-cause assessment for each affected node. It runs offline by default. The Scanner contract is implemented, so the input format is the portion of an axe-core results object used by the Investigator.

## Run Locally

From the repository root with Python 3.11 or later:

```sh
python -m pip install -e './investigator[dev]'
PYTHONPATH=remediation python -m pytest investigator/tests
```

```python
from pathlib import Path

from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload

scan = AxeResult.model_validate_json(
    Path("investigator/tests/fixtures/axe.json").read_text()
)
for result in investigate(scan, scope="my-project/settings"):
    payload = remediation_payload(result)
    if payload is not None:
        print(payload)
```

Use a stable project/page scope to keep finding IDs consistent across runs.
Unsupported rules and nested selectors remain visible in investigation results.
The adapter emits a remediation payload only for supported single-selector
findings. Source paths and line numbers are left unset because rendered HTML does
not establish source locations. Add verified locations before invoking any
remediation operation that requires them. Guidance links point to WCAG criteria
or to axe's heading-order best practice.

## Supported Axe Rules (Curated Guidance)

| Axe Rule ID | Issue Type | WCAG Reference | Status |
|-------------|------------|----------------|--------|
| `button-name` | button-name-missing | [WCAG 4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value) | ✅ Fixable |
| `label` | input-label-missing | [WCAG 4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value) | ✅ Fixable |
| `image-alt` | image-alt-missing | [WCAG 1.1.1](https://www.w3.org/TR/WCAG22/#non-text-content) | ✅ Payload only |
| `link-name` | link-name-missing | [WCAG 2.4.4](https://www.w3.org/TR/WCAG22/#link-purpose-in-context) | ✅ Payload only |
| `heading-order` | heading-improper | [Deque Heading Order](https://dequeuniversity.com/rules/axe/4.14/heading-order) | ✅ Payload only |
| `color-contrast` | color-contrast | [WCAG 1.4.3](https://www.w3.org/TR/WCAG22/#contrast-minimum) | ✅ Payload only |
| `empty-heading` | heading-improper | [WCAG 2.4.6](https://www.w3.org/TR/WCAG22/#headings-and-labels) | ✅ Payload only |
| `document-title` | heading-improper | [WCAG 2.4.2](https://www.w3.org/TR/WCAG21/#page-titled) | ✅ Payload only |
| `html-has-lang` | heading-improper | [WCAG 3.1.1](https://www.w3.org/TR/WCAG22/#language-of-page) | ✅ Payload only |
| `page-has-heading-one` | heading-improper | [WCAG 2.4.6](https://www.w3.org/TR/WCAG22/#headings-and-labels) | ✅ Payload only |
| `aria-required-attr` | heading-improper | [WCAG 4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value) | ✅ Payload only |
| `aria-valid-attr-value` | heading-improper | [WCAG 4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value) | ✅ Payload only |
| `label-title-only` | input-label-missing | [WCAG 4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value) | ✅ Payload only |
| `input-image-alt` | image-alt-missing | [WCAG 1.1.1](https://www.w3.org/TR/WCAG22/#non-text-content) | ✅ Payload only |
| `frame-title` | heading-improper | [WCAG 2.4.2](https://www.w3.org/TR/WCAG21/#page-titled) | ✅ Payload only |
| `area-alt` | image-alt-missing | [WCAG 1.1.1](https://www.w3.org/TR/WCAG22/#non-text-content) | ✅ Payload only |

*Fixable* = Remediation engine has a dedicated fixer (button_fixer, input_fixer).
*Payload only* = Investigator produces finding but no dedicated fixer exists yet.

## Optional Model Analysis

Install with `python -m pip install -e './investigator[dev,openai]'`. Set
`OPENAI_API_KEY` in the environment and choose a model that supports Structured
Outputs. Pass `analyzer=openai_analyzer(model=your_model)` to `investigate`,
using `from investigator.openai_analysis import openai_analyzer`.

The model receives a bounded excerpt of HTML and scanner evidence along with
curated guidance. Review the scan for sensitive content before opting in. The
Investigator uses one local guidance lookup per violation. It defaults to ten
model analyses per scan and uses offline guidance for the remaining nodes or
when the analyzer fails. Each request permits one SDK retry. Enable the optional
guidance tool for one validated tool call and one follow-up per analysis.

## Input Schema

The Investigator accepts `AxeResult` (defined in `investigator/models.py`):

```python
class AxeResult(BaseModel):
    violations: list[AxeViolation] = Field(max_length=1_000)
    testEngine: TestEngine | None = None
    url: str | None = None
    passes: list[Any] = Field(default_factory=list)
    incomplete: list[Any] = Field(default_factory=list)
    inapplicable: list[Any] = Field(default_factory=list)
```

Only `violations` is required; other fields are optional but preserved.

## Output Schema

Each investigation yields an `Investigation` object:

```python
class Investigation(BaseModel):
    finding_id: str        # sha256(scope + rule_id + target)
    rule_id: str           # Original axe rule ID
    issue_type: str | None # Mapped IssueType (e.g., "button-name-missing")
    reference: str | None  # WCAG/WAI reference URL
    node: AxeNode          # Original node with target, html, impact
    analysis: Analysis | None  # Root cause + suggested fix
```

## Remediation Handoff

`remediation_payload(Investigation)` returns a dict compatible with
`remediation.models.AccessibilityFinding` **only when**:
- The rule has curated guidance (`analysis` is not None)
- The target is a single CSS selector (not nested frame/shadow DOM)

```python
from investigator.pipeline import investigate, remediation_payload
from remediation.models import AccessibilityFinding

for result in investigate(scan, scope="my-page"):
    payload = remediation_payload(result)
    if payload:
        finding = AccessibilityFinding.model_validate(payload)
        # Send to remediation API
```

## Full Flow Example

```python
# 1. Scanner produces axe.json (or load fixture)
from pathlib import Path
from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.button_fixer import generate_button_fix, generate_unified_diff
from remediation.models import AccessibilityFinding, IssueType

scan = AxeResult.model_validate_json(Path("axe.json").read_text())

# 2. Investigate
for result in investigate(scan, scope="project/page"):
    print(f"Rule: {result.rule_id}, Issue: {result.issue_type}")
    print(f"Root cause: {result.analysis.root_cause}")
    print(f"Fix: {result.analysis.suggested_fix}")
    print(f"Reference: {result.reference}")

    # 3. Get remediation payload
    payload = remediation_payload(result)
    if payload:
        finding = AccessibilityFinding.model_validate(payload)

        # 4. Generate fix (for supported types)
        if finding.issue_type == IssueType.BUTTON_NAME_MISSING:
            fix = generate_button_fix(finding.html)
            diff = generate_unified_diff(finding.html, fix.fixed_html)
            print(f"Diff:\n{diff}")
```

## Key Behaviors

- **Stable finding IDs**: `sha256(scope + rule_id + target)` — same page/scope = same ID
- **Model budget**: `max_model_calls` (default 10) limits LLM usage; rest get offline guidance
- **Offline-first**: Works without any API keys; add analyzer for enhanced analysis
- **Nested targets preserved**: Frame/shadow DOM targets (`["#frame", "#elem"]`) keep guidance but don't produce remediation payload
- **Unknown rules visible**: Unrecognized axe rules yield investigations with `analysis=None`, `issue_type=None`

## Running Tests

```sh
# From repo root
PYTHONPATH=investigator:remediation python -m pytest investigator/tests -v
```

Tests cover:
- Guidance completeness and WCAG reference validity
- Investigation → Remediation contract
- Stable finding IDs across runs
- Model call budget enforcement
- Nested target preservation
- Unknown rule handling

### Read-only evidence tools

`investigator.evidence.Evidence` accepts investigations from one or more page
scopes. Use finding IDs to look up a result or its DOM evidence, and axe rule IDs
to retrieve guidance. To find related issues, supply a trusted mapping from
finding ID to verified component identity. Matching rule IDs alone produce no
groups. The source reader requires an approved repository and explicit relative
file allowlist. Only pass source excerpts to a model with appropriate permission.
Manual-review notes stay with the evidence instance. Unknown rules and nested
targets are marked `needs_review` in the Investigator result.

Python callers can use the full read-only evidence interface. Pass
`use_guidance_tool=True` to `openai_analyzer` to let the model request curated
guidance for its current finding. The adapter accepts at most one call with
empty arguments and makes one follow-up request for structured analysis. Source
inspection, grouping, and review notes remain available to Python callers only.
The pipeline falls back to curated guidance if the adapter rejects a request.

### WCAG catalog

`investigator/wcag_rules.json` is the packaged guidance catalog. Each entry
keeps a primary reference for existing consumers and a list of applicable WCAG
references for investigation. Rules can share references, and one rule can
point to several criteria. Related criteria support manual review and are not
proof that the axe finding independently establishes a failure of each one.

### Check a live guidance tool call locally

With Ollama running locally and `llama3.2:3b` installed, use the Investigator's
optional OpenAI SDK dependency to run this from the repository root. The request
uses synthetic evidence and stays on the Mac.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=investigator python - <<'PY'
import json
from openai import OpenAI
from investigator.openai_analysis import openai_analyzer

with OpenAI(base_url="http://127.0.0.1:11434/v1", api_key="local-test") as client:
    analyze = openai_analyzer(
        model="llama3.2:3b", client=client, require_guidance_tool=True,
    )
    result = analyze(json.dumps({
        "rule_id": "button-name",
        "html": "<button></button>",
        "failure_summary": "No accessible name.",
    }))
    print(result.model_dump_json())
PY
```

Strict mode requires one validated tool call before accepting a structured
`Analysis`. It raises if a model skips the tool. Regular pipeline runs continue
to use curated guidance if model analysis fails.
