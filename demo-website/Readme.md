# CampusConnect Scanner demo

CampusConnect is a static, six-page local accessibility demonstration. It seeds
an unnamed search button across the site and page-specific issues for registration,
events, library, and services. Intentional defects belong in this demo only.

From the repository root, serve the demo on your Mac:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory demo-website
```

In a second terminal, use the compiled Scanner:

```bash
node scanner/dist/cli.js scan http://127.0.0.1:8000/index.html --crawl --maxPages 6 --output /tmp/campusconnect-scan.json
```

The [live Scanner test](../tests/test_live_scanner.py) serves the demo
automatically and checks all six routes against [the manifest](expected-findings.json).
It checks required detections and named controls. Additional axe findings can vary
with engine updates, and manual review remains necessary.
