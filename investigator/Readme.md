# Resolvr investigator

The investigator reads axe-core violations, looks up curated accessibility guidance,
and yields a structured root-cause assessment for each affected node. It runs
offline by default. The scanner contract is pending, so the input format is the
portion of an axe-core results object used by the investigator.

## Run locally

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

## Optional model analysis

Install with `python -m pip install -e './investigator[dev,openai]'`. Set
`OPENAI_API_KEY` in the environment and choose a model that supports Structured
Outputs. Pass `analyzer=openai_analyzer(model=your_model)` to `investigate`,
using `from investigator.openai_analysis import openai_analyzer`.

The model receives a bounded excerpt of HTML and scanner evidence along with
curated guidance. Review the scan for sensitive content before opting in. The
investigator uses one local guidance lookup per violation and no model-controlled
tools. It defaults to at most ten model analyses per scan, then uses curated
offline guidance for the remaining nodes. Each model request allows at most one
SDK retry. Model errors are raised to the caller. Run without the analyzer if you
need an offline result after a provider failure.
