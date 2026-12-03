
## Local Scanner and Investigator workflow

Use Node.js 22.13 or newer and Python with the Investigator installed. Build
the Scanner first and install its Playwright Chromium browser. Serve the demo
at an approved local origin and set `RESOLVR_SCAN_ORIGIN` before starting the
backend. The service listens on loopback. Use only a site you are authorized to scan.

```sh
# From the repository root, in one terminal
python3 -m http.server 8000 --bind 127.0.0.1 --directory demo-website

# In a second terminal, after the Scanner build and setup
cd backend
npm install
RESOLVR_SCAN_ORIGIN=http://127.0.0.1:8000 RESOLVR_DB_PATH=./resolvr.sqlite npm start
```

Use `RESOLVR_PYTHON` to select a Python environment with Pydantic installed.
SQLite stores projects and scan runs when `RESOLVR_DB_PATH` is set. Its default
is in-memory for development and tests. Statuses are `pending`, `running`,
`completed`, `partial`, and `failed`. Use the returned scan ID when requesting
`GET /api/scans/:scan_id` or `GET /api/issues?scan_id=...`.

The local dashboard is at `http://127.0.0.1:8080/dashboard/`. This workflow
covers scan submission, investigation, and findings. The Remediation FastAPI
service owns proposal, approval, patch application, and build/test verification.
