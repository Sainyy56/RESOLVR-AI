## Live dashboard preview test

From the repository root, using Node.js 22.13 or newer and a Python virtual
environment, install the dependencies and run the targeted test:

```sh
npm --prefix scanner ci
npm --prefix scanner run build
(cd scanner && npx playwright install chromium)
npm --prefix backend ci
python -m pip install -e ./investigator -e ./remediation pytest httpx uvicorn
python -B -m pytest -q tests/test_live_scanner.py -k dashboard_approved_demo_preview
```

The test starts its own loopback services, approves the CampusConnect search
button fix in Chromium, and verifies that the rescan covers all six pages and
clears the targeted finding. It also checks that the demo source stays intact.
