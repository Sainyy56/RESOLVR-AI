# RESOLVR-AI

**Detect. Investigate. Resolve. Verify.**

![Node.js 22.13+](https://img.shields.io/badge/Node.js-22.13%2B-339933)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![Playwright and axe--core](https://img.shields.io/badge/Scanner-Playwright%20%2B%20axe--core-345)
![FastAPI](https://img.shields.io/badge/Remediation-FastAPI-009688)

## Contents

- [Overview](#overview)
- [Architecture and modules](#architecture-and-modules)
- [Local setup](#local-setup)
- [Configuration](#configuration)
- [Start the services](#start-the-services)
- [Run the CampusConnect demo](#run-the-campusconnect-demo)
- [API reference](#api-reference)
- [Testing and verification](#testing-and-verification)
- [Production deployment](#production-deployment)
- [Security and limitations](#security-and-limitations)
- [Troubleshooting](#troubleshooting)
- [Roadmap and contributions](#roadmap-and-contributions)

## Overview

**Problem.** An accessibility scanner reports violations, but a developer still needs to understand the affected element, review a concrete change, and check whether the change worked.

**Solution.** RESOLVR-AI turns browser-based axe-core findings into a human-reviewed remediation workflow. It captures evidence from rendered pages, explains supported issues using curated guidance, and generates code proposals for eligible findings. The bundled CampusConnect site supports temporary previews, explicit application to local HTML, and a fresh scan of the saved changes.

**Implemented features**

- Scoped Chromium crawler and per-element axe-core findings with page and selector evidence.
- Curated WCAG guidance and optional Gemini investigation with schema validation, a scan-wide budget, fallback, and finding provenance.
- Dashboard with grouped findings, filtering, recent scans, code review, and scan comparisons.
- Explicit approval or rejection. Demo patches use exact snippet matching and create a rollback copy.

## Architecture and modules

```mermaid
flowchart LR
    UI[Static dashboard] --> API[Express API]
    API --> DB[(SQLite scan records)]
    API --> SC[TypeScript Scanner]
    SC --> CH[Playwright Chromium and axe-core]
    CH --> WEB[Approved website]
    API --> PY[Python Investigator subprocess]
    PY --> WCAG[Curated WCAG guidance]
    PY -. optional .-> GEM[Gemini structured analysis]
    API --> REM[FastAPI Remediation]
    REM --> REVIEW[In-memory proposals and review decisions]
    API --> DEMO[CampusConnect preview or source patch]
```

The Express process runs the Scanner in Node and launches Python locally. FastAPI is a separate HTTP service. The dashboard and API share an origin.

| Directory | Role and technology |
| --- | --- |
| `backend/` | Express coordinates scans and review, serves the UI, and stores evidence using Node's built-in SQLite module. |
| `scanner/` | TypeScript, Playwright and Chromium render pages and run axe-core. The compiled CLI also supports standalone audits. |
| `investigator/` | Python and Pydantic validate axe results, attach guidance, and validate optional model responses. |
| `remediation/` | FastAPI and Pydantic expose proposal and decision contracts, isolated patch checks, and a separate build/test verification API. |
| `frontend/` | Static HTML, CSS, and JavaScript implement the dashboard without a separate frontend build. |
| `demo-website/` | Six CampusConnect pages with seeded findings and an expected-findings fixture. |
| `shared-schemas/`, `docs/` | Handoff notes and component documentation. |
| `tests/` | Live browser integration tests and a Scanner-only container test. |

```mermaid
flowchart TD
    A[Scan approved site] --> B[axe-core evidence]
    B --> C[Investigate root cause]
    C --> D[Generate proposal for selected finding]
    D --> E{Human decision}
    E -->|Reject| F[Record rejection]
    E -->|Approve| G[Preview approved demo fix]
    G --> H[Apply to demo source]
    H --> I[Verify saved fix with a fresh scan]
```

The default investigation uses curated WCAG guidance. With an authorized and configured provider, Gemini can explain the existing evidence. Neither analysis path changes what axe-core detected.

## Local setup

Use Node.js **22.13 or newer**, npm, Python **3.11 or newer**, Git, and an environment where Playwright can launch Chromium. The commands below use a POSIX shell and must be run from the repository root.

```sh
git clone https://github.com/Sainyy56/RESOLVR-AI.git
cd RESOLVR-AI
python3 -m venv .venv
.venv/bin/python -m pip install -e ./investigator -e './remediation[dev]' uvicorn
npm --prefix backend ci
npm --prefix scanner ci
npm --prefix scanner run build
(cd scanner && npx playwright install chromium)
cp -n .env.example .env
```

For Linux, install the [Chromium system prerequisites](https://playwright.dev/docs/browsers#install-system-dependencies) with `(cd scanner && npx playwright install --with-deps chromium)` on a supported distribution. The install step may require elevated privileges. Keep browser installation and runtime under the same user or configure a shared browser cache.

## Configuration

Express loads the current directory's `.env` first and falls back to the repository-root file. Existing shell variables take precedence. The Investigator subprocess inherits the resulting environment. FastAPI startup does not rely on loading this file.

| Settings | Purpose |
| --- | --- |
| `RESOLVR_SCAN_ORIGIN` | Required for scanning. Exactly one allowed HTTP(S) origin. |
| `PORT`, `APP_NAME`, `APP_VERSION`, `ENVIRONMENT` | Express port and display metadata. Express binds to loopback in development. |
| `RESOLVR_PYTHON`, `INVESTIGATOR_TIMEOUT_MS` | Python interpreter and subprocess deadline. Code defaults are `python3` and 30,000 ms. |
| `REMEDIATION_SERVICE_URL`, `SERVICE_TIMEOUT_MS` | FastAPI base URL and HTTP timeout, 30,000 ms by default. Set the base URL explicitly because the legacy default uses port 8000. |
| `RESOLVR_DB_PATH` | Optional SQLite path. Defaults to in-memory; use an absolute path on persistent storage for deployments. |
| `RESOLVR_DEMO_PREVIEW` | Enables bundled static demo preview and source writing when set to `1`. |
| `AI_PROVIDER`, `AI_MODEL`, `GEMINI_API_KEY`, `AI_MAX_CALLS` | Default provider is `none`. Gemini requires an optional SDK install and authorized account configuration. The bridge defaults to three analyzer attempts per scan and accepts 0–100. |
| `RATE_LIMIT_WINDOW_MS`, `RATE_LIMIT_MAX`, `CORS_ORIGINS_ARRAY` | API rate limit and optional development CORS origins. The bundled dashboard uses same-origin requests. |

The template lists active settings. `DATABASE_URL`, `INVESTIGATOR_SERVICE_URL`, `SCANNER_SERVICE_URL`, `DEBUG` appear in legacy configuration exports. The running dashboard uses SQLite, an in-process Scanner, and a local Python subprocess. PostgreSQL and separate Scanner or Investigator services are unnecessary.

## Start the services

Run these commands in three terminals, each starting in the repository root.

```sh
# Terminal 1: CampusConnect
.venv/bin/python -m http.server 8000 --bind 127.0.0.1 --directory demo-website
```

```sh
# Terminal 2: FastAPI
PYTHONPATH=remediation .venv/bin/python -m uvicorn remediation.app:app --host 127.0.0.1 --port 8001
```

```sh
# Terminal 3: Express and dashboard, using the local demo
AI_PROVIDER=none RESOLVR_PYTHON="$PWD/.venv/bin/python" \
RESOLVR_SCAN_ORIGIN=http://127.0.0.1:8000 REMEDIATION_SERVICE_URL=http://127.0.0.1:8001 \
RESOLVR_DEMO_PREVIEW=1 PORT=8080 node backend/server.js
```

| Service | Local URL |
| --- | --- |
| Dashboard | [http://127.0.0.1:8080/dashboard/](http://127.0.0.1:8080/dashboard/) |
| Backend health | [http://127.0.0.1:8080/health](http://127.0.0.1:8080/health) |
| FastAPI Swagger | [http://127.0.0.1:8001/docs](http://127.0.0.1:8001/docs) |
| FastAPI OpenAPI | [http://127.0.0.1:8001/openapi.json](http://127.0.0.1:8001/openapi.json) |
| CampusConnect | [http://127.0.0.1:8000/index.html](http://127.0.0.1:8000/index.html) |

## Run the CampusConnect demo

Use a disposable clone when demonstrating source changes. Open the dashboard, select **Use demo URL**, and click **Start scan**. Expand affected locations under **Button missing an accessible name** and select the `#campus-search` finding on `/index.html`.

1. Read the explanation and scanner evidence. Generate a proposal and inspect **Before** and **After**.
2. Approve the proposal, then use **Rescan patched demo** to check the temporary preview.
3. Use **Apply to demo source** to write the approved change and save a rollback copy.
4. Choose **Verify saved fix** to start a new scan of the original URL. Review the targeted result and the expandable scan comparison.

Approval, preview, writing, and saved-source verification are separate actions. The dashboard source-write path targets the bundled demo. A public site's HTML cannot be written through this action. Recent scans store references locally in the browser and rely on the backend's SQLite records to reopen evidence.

## API reference

| Express endpoint | Purpose |
| --- | --- |
| `GET /`, `GET /health` | Service metadata and process health |
| `POST /api/projects` | Store a project name and approved website URL |
| `POST /api/scans`, `GET /api/scans/:scan_id` | Start a scan and poll its state |
| `GET /api/issues?scan_id=…`, `GET /api/issues/:issue_id?scan_id=…` | Read captured findings |
| `POST /api/investigate` | Retrieve existing scan analysis using `scan_id` |
| `POST /api/scans/:scan_id/proposals` | Generate a proposal using a stored `finding_id` |
| `GET /api/remediation/status/:request_id` | Fetch proposal and review status |
| `POST /api/remediation/:request_id/approve`, `…/reject` | Record the human decision |
| `POST /api/remediation/:request_id/preview-rescan`, `…/apply-demo` | Preview or save an approved demo change |

```sh
curl -fsS http://127.0.0.1:8080/api/scans \
  -H 'Content-Type: application/json' \
  -d '{"website_url":"http://127.0.0.1:8000/index.html"}'
```

Abbreviated initial response, HTTP 201:

```json
{"scanId":"<scan-id>","website_url":"http://127.0.0.1:8000/index.html","status":"pending","progress":0,"findingsCount":0}
```

After polling reports `completed` or `partial`, retrieve findings and select an eligible ID.

```sh
curl -fsS "http://127.0.0.1:8080/api/scans/$SCAN_ID"
curl -fsS "http://127.0.0.1:8080/api/issues?scan_id=$SCAN_ID"
curl -fsS "http://127.0.0.1:8080/api/scans/$SCAN_ID/proposals" \
  -H 'Content-Type: application/json' -d "{\"finding_id\":\"$FINDING_ID\"}"
```

Set the shell variables to the returned IDs. The proposal includes `request_id` and `changes`. An empty changes list requires manual review. Use the proposal request ID in review and demo-action endpoints and send an empty JSON object for the dashboard's default approval or rejection.

FastAPI separately exposes `POST /remediate`, `POST /approve/{request_id}`, `POST /reject/{request_id}`, `GET /status/{request_id}`, `GET /pending`, `POST /apply/{request_id}`, and `POST /verify/{request_id}`. The last endpoint requires a successfully applied approval and a repository path. It runs configured build/test checks separately from the dashboard browser rescan. See [Swagger](http://127.0.0.1:8001/docs) and the [component contracts](docs/component-contracts.md).

## Testing and verification

```sh
npm --prefix backend test -- --runInBand
npm --prefix scanner run build
PYTHONPATH="$PWD/investigator:$PWD/remediation" AI_PROVIDER=none \
  .venv/bin/python -B -m pytest --import-mode=importlib -q \
  investigator/tests remediation/tests tests/test_live_scanner.py
```

The [production smoke test](docs/deployment.md#docker-smoke-test) checks the containerized Scan → Investigate → Resolve → Verify workflow.

Use the explicit `PYTHONPATH` above so test collection imports the nested packages and their bundled WCAG data.

The live tests exercise Chromium, seeded CampusConnect findings, approval gates, and the dashboard preview. Tests need loopback sockets. The Scanner package declares a Vitest command, but the repository's tracked Scanner coverage is in the root live suite and the [Scanner container fixture](tests/scanner-isolation/README.md). Hosted Gemini access is outside the offline test suite. To check only detection with the CLI, start CampusConnect and run `node scanner/dist/cli.js scan http://127.0.0.1:8000/index.html --single`.

## Production deployment

The [deployment guide](docs/deployment.md) covers the Docker image, Render Blueprint, required secrets, persistent disk, hosted CampusConnect, and the production smoke test. The Render deployment uses one Docker web service with loopback-only FastAPI. Vercel Services can route the frameworks, but this workflow also needs a durable scan runner, installed Chromium, and persistent review and demo files. See the guide for the hosting assessment.

## Security and limitations

- Scan sites you own or have permission to test. The configured origin, scanner navigation and request controls, and crawl budget limit the local workflow. The hosted Scanner receives only the packaged CampusConnect assets and blocks other browser requests.
- Hosted proposals, approvals, evidence, and proposal links persist in SQLite. Approval stays explicit. Browser history can outlive backend records if the database is reset.
- Hosted application requires the original snippet to match exactly once and stores a rollback copy on the persistent disk. FastAPI also has a generic isolated apply endpoint that creates temporary fragments.
- FastAPI verification can run repository build/test commands. Keep it private and restrict it to trusted repositories with limited permissions.
- Keep `.env`, provider keys, local databases, and browser evidence out of version control. Do not send sensitive page evidence to a provider. Optional Gemini support has mocked coverage, while hosted access remains unverified.
- Automated findings and a clean rescan cover the tested pages and rules. Manual accessibility review remains necessary.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `tsc` missing or Scanner import fails | Run Scanner `npm ci` and `npm run build`. |
| Chromium fails to start | Install the lockfile-matched Playwright browser and OS libraries for the runtime user. Keep browser sandboxing enabled. |
| Python import error or scan fails | Point `RESOLVR_PYTHON` at the virtual environment, install Investigator dependencies there, and test with `AI_PROVIDER=none`. |
| Scan URL rejected | Match scheme, host and port to `RESOLVR_SCAN_ORIGIN`. `localhost` and `127.0.0.1` are distinct origins. |
| Proposal service unavailable | Open the FastAPI docs and verify `REMEDIATION_SERVICE_URL` uses port 8001 locally. |
| Patch fails to match | Rescan the actual demo source, then review a fresh proposal. Browser-rendered markup can differ from the saved HTML. |
| Saved result or approval is missing | Check the SQLite paths and persistent disk. Development defaults to in-memory stores. |

## Roadmap and contributions

Planned work includes a durable job queue and isolated patch previews for projects beyond CampusConnect.

Git history credits **Sainy Verma** with Scanner and Investigator work, the dashboard integration and demo verification. It credits **adityaghate66-sketch** with remediation work including approval/application tests and build/test verification. See the merged [Scanner and Investigator PR #13](https://github.com/Sainyy56/RESOLVR-AI/pull/13), [Remediation PR #15](https://github.com/Sainyy56/RESOLVR-AI/pull/15), and [Dashboard integration PR #16](https://github.com/Sainyy56/RESOLVR-AI/pull/16).
