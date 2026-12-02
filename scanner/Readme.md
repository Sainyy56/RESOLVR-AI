# Resolvr Scanner

The Scanner uses **Playwright** and **axe-core** to crawl web pages and detect accessibility violations. It produces JSON output compatible with the Investigator's `AxeResult` schema.

## Installation

```bash
cd scanner
npm install
npx playwright install chromium
```

## Usage

### Single Page Scan

```bash
# Build first
npm run build

# Scan a single page
npm run scan -- scan https://example.com --single

# Or with tsx directly (no build needed)
npx tsx src/cli.ts scan https://example.com --single

# With output file
npx tsx src/cli.ts scan https://example.com --single -o results.json
```

### Multi-Page Crawl

```bash
# Crawl up to 8 page attempts (default), same-origin only
npx tsx src/cli.ts scan https://example.com --crawl

# Custom page limit
npx tsx src/cli.ts scan https://example.com --crawl --maxPages 8

# With include/exclude patterns
npx tsx src/cli.ts scan https://example.com --crawl --include "/blog/" --exclude "/admin/"

# Output to file
npx tsx src/cli.ts scan https://example.com --crawl -o crawl-results.json
```

### Options

| Option | Alias | Description | Default |
|--------|-------|-------------|---------|
| `--url` | | URL to scan (required) | - |
| `--output` | `-o` | Output JSON file path | No JSON file |
| `--timeout` | `-t` | Per-page scan timeout (ms) | 30000 |
| `--waitUntil` | `-w` | Wait condition: `load`, `domcontentloaded`, `networkidle`, `commit` | `networkidle` |
| `--maxPages` | `-m` | Max page attempts in crawl mode (1–8) | 8 |
| `--maxDepth` | | Maximum link depth from the start page (0–8) | 2 |
| `--totalTimeout` | | Crawl budget in milliseconds | 120000 |
| `--scopePath` | | Approved path prefix within the supplied URL’s origin | `/` |
| `--readySelector` | | Visible element required before the scan, within the page deadline | Optional |
| `--screenshotDir` | | Directory for opt-in viewport PNG screenshots | Optional |
| `--include` | `-i` | URL patterns to include (substring/regex) | [] |
| `--exclude` | `-e` | URL patterns to exclude (substring/regex) | [] |
| `--crawl` | `-c` | Enable multi-page crawl mode | `false` |
| `--single` | | Force single-page scan | `false` |
| `--verbose` | `-v` | Verbose output | `false` |

## Orchestrator handoff

For Node.js callers, build the Scanner and import `scan_site(config)` from
`scanner/dist/index.js`. It always returns a crawl envelope. Set `maxPages: 1`
for one page with the same output shape.

```js
import { scan_site } from "./scanner/dist/index.js";

const scan = await scan_site({
  url: "http://127.0.0.1:8000/index.html",
  maxPages: 6,
  maxDepth: 2,
  timeout: 30_000,
  totalTimeout: 120_000,
});
```

On success, `pageState` records the scanned URL, title, viewport, load condition, and optional ready selector. The envelope’s `url` remains the requested URL. If requested, `screenshotPath` is an absolute path to a uniquely named PNG. A screenshot write failure is reported as a page error. Keep screenshots local unless approved for sharing.

The orchestrator supplies the final approved HTTP(S) URL and can narrow the
document scope with `scopePath`. The Scanner blocks document redirects. For
each successful page, pass `page.result` to the Investigator's `AxeResult`
validator and use a distinct scope for that page. If `result` is null, record
the page error. An empty `violations` array is a successful scan. A timeout
sets `timedOut` and keeps completed results. Before any page result exists,
startup or invalid configuration can reject the call. Job state and retry
policy belong to the orchestrator.

A Python process can use the compiled CLI instead. Start it with an argument
list and `--output`, then read the same crawl envelope from the JSON file.
Dates are ISO strings when serialized. See the [six-page demo and expected
findings](../demo-website/Readme.md) for reproducible evidence.

## Output Format

A single-page scan writes an envelope with `url`, `scanDurationMs`, and `result`. On failure, `result` is null and `error` describes the failure. On success, `result` contains the axe-core payload the Investigator accepts:

```json
{
  "testEngine": { "name": "axe-core", "version": "4.10.3" },
  "url": "https://example.com",
  "violations": [
    {
      "id": "button-name",
      "impact": "critical",
      "nodes": [
        {
          "target": ["#save"],
          "html": "<button id=\"save\"><svg></svg></button>",
          "impact": "critical",
          "failureSummary": "Element does not have inner text..."
        }
      ]
    }
  ],
  "passes": [],
  "incomplete": [],
  "inapplicable": []
}
```

### Crawl Output

```json
{
  "baseUrl": "https://example.com",
  "pages": [
    { "url": "...", "result": { ... }, "scanDurationMs": 1234 },
    { "url": "...", "result": null, "error": "Navigation failed", "scanDurationMs": 0 }
  ],
  "totalPages": 2,
  "scannedPages": 1,
  "failedPages": 1,
  "timedOut": false,
  "startTime": "2024-01-15T10:00:00.000Z",
  "endTime": "2024-01-15T10:02:30.000Z"
}
```

A timed-out crawl preserves completed page results, sets `timedOut` to true, and exits with status 1.

## Architecture

```
src/
├── types.ts      # TypeScript interfaces matching Investigator schema
├── scanner.ts    # Single-page scan logic (Playwright + axe-core)
├── crawler.ts    # Multi-page crawl with deduplication
└── cli.ts        # Command-line interface
```

### Key Features

1. **Bounded Crawl**: Configurable max pages, same-origin restriction, URL deduplication
2. **Error Resilience**: Failed pages don't stop the crawl; errors are recorded separately
3. **axe-core Integration**: Runs axe-core in-browser after page load
4. **Schema Compatibility**: The Investigator reads the axe payload inside each successful scan's `result`
5. **Frame/Shadow DOM**: Preserves nested target arrays (e.g., `["#iframe", "#element"]`)

## Integration with Investigator

```python
import json

from investigator.models import AxeResult
from investigator.pipeline import investigate

# Load scanner output
with open("scan-results.json") as f:
    page = json.load(f)
if page["result"] is None:
    raise RuntimeError(page["error"])
scan = AxeResult.model_validate(page["result"])

# Investigate
for result in investigate(scan, scope="my-project/page"):
    # ... process findings
```

For a crawl, iterate over `pages` and parse each non-null `result` separately. Use a distinct scope for each page.

## Local Testing

A test fixture is available at `scanner/fixtures/test-page.html`. Serve it locally:

```bash
# From scanner directory
npx serve fixtures/
# Then scan http://localhost:3000/test-page.html
```

### Live Scanner-to-Remediation test

Run this from the repository root with Node.js and Python 3.11+ installed.
The test starts its own local HTTP server and stops at a pending fix proposal.

```bash
(cd scanner && npm ci && npx playwright install chromium --only-shell && npm run build)
python3 -m venv .venv
.venv/bin/python -m pip install pytest fastapi httpx pydantic python-multipart
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=investigator:remediation .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_live_scanner.py
```

## Decisions Made

- **Scoped document navigation**: The supplied URL approves its origin. Use
  `--scopePath /approved` to restrict documents further. HTTP redirects are
  blocked before the browser follows them. Supply the final approved URL for
  sites that redirect. Document navigation allows GET only and service workers
  are disabled. HTTP(S) requests routed in the scan context, including the first request from a popup, must use GET, match the approved origin, and avoid redirects. The Scanner blocks WebSocket connections in that context. The path prefix applies to document navigation. These checks cover routed HTTP(S) traffic. Use network isolation for browser traffic outside these hooks and for untrusted origins.
- **Local axe-core dependency**: The installed script is injected into the browser
- **Networkidle wait**: Default wait condition ensures dynamic content loads
- **No auth support**: Scanner assumes public URLs; authenticated scans need manual setup
- **Chromium only**: Uses Playwright's bundled Chromium for consistency

## Future Work

- [ ] Authentication support (cookies, headers, login flows)
- [ ] Parallel page scanning for faster crawls
- [ ] Custom axe-core rule configuration
- [ ] HTML report generation
- [ ] CI/CD integration examples
