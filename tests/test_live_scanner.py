"""Verify the compiled Scanner through the Remediation proposal endpoint."""

import json
import os
import socket
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen

from fastapi.testclient import TestClient

from investigator.evidence import Evidence
from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.app import app
from remediation.models import AccessibilityFinding


SCANNER = Path(__file__).resolve().parents[1] / "scanner"


@contextmanager
def fixture_server(directory, handler=SimpleHTTPRequestHandler):
    handler = partial(handler, directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def run_scan(url, output, *args, exit_code=0):
    cli = SCANNER / "dist" / "cli.js"
    assert cli.is_file(), "Build the Scanner first with npm run build."
    process = subprocess.run(
        ["node", str(cli), "scan", url, "--waitUntil", "domcontentloaded",
         "--output", str(output), *args],
        capture_output=True, text=True, timeout=60,
    )
    assert process.returncode == exit_code, process.stdout + process.stderr
    return json.loads(output.read_text())


def test_live_save_button_remediation(tmp_path):
    with fixture_server(SCANNER / "fixtures") as url:
        page = run_scan(f"{url}/test-page.html", tmp_path / "scan.json", "--single")
    assert page["result"] is not None, page
    scan = AxeResult.model_validate(page["result"])
    finding = next(
        (
            result for result in investigate(scan, scope="live-save-button")
            if result.rule_id == "button-name" and result.node.target == ["#save"]
        ),
        None,
    )
    assert finding is not None, "axe-core did not flag the unnamed Save button."
    payload = remediation_payload(finding)
    assert payload is not None
    validated = AccessibilityFinding.model_validate(payload)

    with TestClient(app) as client:
        response = client.post(
            "/remediate", json={"findings": [validated.model_dump(mode="json")]}
        )
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["status"] == "pending"
    assert proposal["requires_approval"] is True
    change, = proposal["changes"]
    assert change["finding_id"] == validated.finding_id
    assert 'aria-label="Save"' in change["modified_code"]


def test_live_crawl_deduplicates_links_and_counts_failures_against_limit(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    fixture = (SCANNER / "fixtures" / "test-page.html").read_text()
    links = (
        '<a href="/missing.html">Missing</a>'
        '<a href="/second.html">Second</a>'
        '<a href="/second.html#duplicate">Duplicate</a>'
        '<a href="/third.html">Third</a>'
    )
    (site / "index.html").write_text(fixture.replace("</body>", links + '<a href="/fourth.html">Fourth</a></body>'))
    for name in ("second.html", "third.html", "fourth.html"):
        (site / name).write_text(fixture)

    with fixture_server(site) as url:
        crawl = run_scan(f"{url}/", tmp_path / "crawl.json", "--crawl", "--maxPages", "4")

    assert [page["url"].removeprefix(url) for page in crawl["pages"]] == [
        "/", "/missing.html", "/second.html", "/third.html",
    ]
    assert crawl["scannedPages"] == 3
    assert crawl["failedPages"] == 1
    assert crawl["pages"][1]["result"] is None
    assert "404" in crawl["pages"][1]["error"]


def test_live_campusconnect_scan_matches_seeded_findings(tmp_path):
    site = SCANNER.parent / "demo-website"
    manifest = json.loads((site / "expected-findings.json").read_text())

    with fixture_server(site) as url:
        crawl = run_scan(
            f"{url}/index.html", tmp_path / "campusconnect.json",
            "--crawl", "--maxPages", "6",
        )

    assert crawl["scannedPages"] == len(manifest) == 6
    assert crawl["failedPages"] == 0
    assert {page["url"].removeprefix(url) for page in crawl["pages"]} == set(manifest)
    shared_search = []
    for page in crawl["pages"]:
        path = page["url"].removeprefix(url)
        scan = AxeResult.model_validate(page["result"])
        observed = {
            (violation.id, node.target[0])
            for violation in scan.violations for node in violation.nodes
            if len(node.target) == 1 and isinstance(node.target[0], str)
        }
        missing = set(map(tuple, manifest[path]["expected"])) - observed
        unexpected = set(map(tuple, manifest[path]["controls"])) & observed
        assert not missing, (path, missing, observed)
        assert not unexpected, (path, unexpected)

        result = next(
            finding for finding in investigate(scan, scope=path)
            if finding.rule_id == "button-name" and finding.node.target == ["#campus-search"]
        )
        assert result.wcag_references
        assert result.analysis and "accessible name" in result.analysis.root_cause.lower()
        payload = remediation_payload(result)
        assert payload is not None
        assert payload.get("file_path") is None and payload.get("line_number") is None
        shared_search.append(result)

    assert len({finding.finding_id for finding in shared_search}) == 6
    first, *peers = shared_search
    assert Evidence(shared_search).find_related_findings(first.finding_id) == []

    # Fixture owners identify this repeated control. Scanner selectors alone
    # cannot identify the source component on a real site.
    component_ids = {finding.finding_id: "campus-header-search" for finding in shared_search}
    unrelated = peers[-1]
    component_ids[unrelated.finding_id] = "separate-search"
    evidence = Evidence(shared_search, component_ids=component_ids)
    assert evidence.find_related_findings(first.finding_id) == peers[:-1]
    assert evidence.find_related_findings(unrelated.finding_id) == []


def test_crawl_depth_stops_before_grandchild(tmp_path):
    (tmp_path / "index.html").write_text('<a href="child.html">Child</a>')
    (tmp_path / "child.html").write_text('<a href="grandchild.html">Grandchild</a>')
    (tmp_path / "grandchild.html").write_text("<p>Grandchild</p>")
    with fixture_server(tmp_path) as url:
        crawl = run_scan(f"{url}/index.html", tmp_path / "depth.json", "--crawl", "--maxDepth", "1")

    assert [page["url"].removeprefix(url) for page in crawl["pages"]] == [
        "/index.html", "/child.html",
    ]
    assert crawl["timedOut"] is False


def test_crawl_timeout_preserves_completed_pages(tmp_path):
    class SlowPageHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow.html":
                sleep(3)
                return
            super().do_GET()

    (tmp_path / "index.html").write_text('<a href="slow.html">Slow page</a>')
    with fixture_server(tmp_path, SlowPageHandler) as url:
        crawl = run_scan(
            f"{url}/index.html", tmp_path / "timeout.json",
            "--crawl", "--totalTimeout", "1500", exit_code=1,
        )

    assert crawl["timedOut"] is True
    assert crawl["scannedPages"] == 1
    assert crawl["pages"][0]["result"] is not None
    assert crawl["pages"][1]["result"] is None
    assert "exceeded" in crawl["pages"][1]["error"]


def test_scoped_crawl_blocks_redirects_before_contacting_destination(tmp_path):
    reached = []

    class DestinationHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            reached.append(self.path)
            super().do_GET()

    with fixture_server(tmp_path, DestinationHandler) as destination:
        class RedirectHandler(SimpleHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/approved/redirect.html":
                    self.send_response(302)
                    self.send_header("Location", destination + "/outside.html")
                    self.end_headers()
                    return
                super().do_GET()

        (tmp_path / "approved").mkdir()
        (tmp_path / "approved" / "index.html").write_text(
            '<a href="redirect.html">Redirect</a><a href="../outside.html">Outside path</a>'
            f'<a href="{destination}/outside.html">Outside origin</a>'
        )
        with fixture_server(tmp_path, RedirectHandler) as origin:
            crawl = run_scan(
                origin + "/approved/index.html", tmp_path / "scope.json",
                "--crawl", "--scopePath", "/approved",
            )

    assert reached == []
    assert [page["url"].removeprefix(origin) for page in crawl["pages"]] == [
        "/approved/index.html", "/approved/redirect.html",
    ]
    assert crawl["scannedPages"] == 1
    assert "HTTP redirect blocked" in crawl["pages"][1]["error"]


def test_public_scan_site_returns_the_orchestrator_envelope():
    entry = SCANNER / "dist" / "index.js"
    assert entry.is_file(), "Build the Scanner first with npm run build."
    script = """
const { scan_site } = await import(process.argv[1]);
const result = await scan_site({
    url: process.argv[2], maxPages: 1, waitUntil: "domcontentloaded",
});
console.log(JSON.stringify(result));
"""
    with fixture_server(SCANNER.parent / "demo-website") as origin:
        url = f"{origin}/index.html"
        process = subprocess.run(
            ["node", "--input-type=module", "-e", script, entry.as_uri(), url],
            capture_output=True, text=True, timeout=60,
        )

    assert process.returncode == 0, process.stdout + process.stderr
    result = json.loads(process.stdout)
    assert result["baseUrl"] == url
    assert result["scannedPages"] == result["totalPages"] == 1
    assert result["failedPages"] == 0
    assert result["timedOut"] is False
    page, = result["pages"]
    assert page["url"] == url
    scan = AxeResult.model_validate(page["result"])
    assert any(rule.id == "button-name" for rule in scan.violations)


def test_react_ready_selector_and_screenshot(tmp_path):
    from shutil import copyfile

    for package in ("react", "react-dom"):
        filename = f"{package}.production.min.js"
        copyfile(SCANNER / "node_modules" / package / "umd" / filename, tmp_path / filename)
    (tmp_path / "index.html").write_text("""<!doctype html>
<html lang="en"><head><title>Delayed React fixture</title></head><body>
<main id="root"></main>
<script src="react.production.min.js"></script>
<script src="react-dom.production.min.js"></script>
<script>
const root = ReactDOM.createRoot(document.querySelector("#root"));
window.addEventListener("DOMContentLoaded", () => {
  setTimeout(() => root.render(React.createElement("button", { id: "react-save" })), 250);
});
</script></body></html>""")
    screenshots = tmp_path / "screenshots"

    with fixture_server(tmp_path) as origin:
        url = f"{origin}/index.html"
        page = run_scan(
            url, tmp_path / "react.json", "--single", "--readySelector", "#react-save",
            "--screenshotDir", str(screenshots),
        )
        missing = run_scan(
            url, tmp_path / "missing-ready.json",
            "--single", "--readySelector", "#absent", "--timeout", "2000", exit_code=1,
        )

    assert page["pageState"] == {
        "scannedUrl": url,
        "title": "Delayed React fixture",
        "viewport": {"width": 1280, "height": 720},
        "waitUntil": "domcontentloaded",
        "readySelector": "#react-save",
    }
    assert page["url"] == url
    scan = AxeResult.model_validate(page["result"])
    assert any(
        rule.id == "button-name" and any(node.target == ["#react-save"] for node in rule.nodes)
        for rule in scan.violations
    )
    png = Path(page["screenshotPath"])
    assert png.parent == screenshots
    assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert missing["result"] is None
    assert "waiting for ready selector: #absent" in missing["error"]


def test_scanner_blocks_off_origin_resources_redirects_submissions_and_sockets(tmp_path):
    external = []
    approved = []
    submissions = []

    class ExternalHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            external.append(self.path)
            super().do_GET()

    with fixture_server(tmp_path, ExternalHandler) as destination:
        class ApprovedHandler(SimpleHTTPRequestHandler):
            def do_GET(self):
                approved.append(self.path)
                if self.path == "/asset-redirect.js":
                    self.send_response(302)
                    self.send_header("Location", destination + "/redirected.js")
                    self.end_headers()
                    return
                super().do_GET()

            def do_POST(self):
                submissions.append(self.path)
                self.send_response(204)
                self.end_headers()

        (tmp_path / "index.html").write_text(f"""<!doctype html>
<html lang="en"><head><title>Request policy</title></head><body>
<script src="/allowed.js"></script>
<script src="{destination}/direct.js"></script>
<script src="/asset-redirect.js"></script>
<main>Scanner request policy fixture</main><form action="/submit" method="post" target="submission"></form>
<iframe name="submission" title="Submission"></iframe>
<script>
fetch("/send", {{method: "POST", body: "fixture"}}).catch(() => {{}});
document.querySelector("form").submit();
const popup = window.open("{destination}/popup.html");
const socket = new WebSocket("ws://" + location.host + "/socket");
socket.addEventListener("close", () => {{
  if (popup) document.querySelector("main").dataset.requestsExercised = "true";
}});
</script>
</body></html>""")
        (tmp_path / "allowed.js").write_text(
            'document.addEventListener("DOMContentLoaded", () => {'
            'document.querySelector("main").id = "allowed"; });'
        )

        with fixture_server(tmp_path, ApprovedHandler) as origin:
            page = run_scan(
                f"{origin}/index.html", tmp_path / "requests.json",
                '--single', '--readySelector', '#allowed[data-requests-exercised="true"]',
            )

    assert page["result"] is not None
    assert "/allowed.js" in approved and "/asset-redirect.js" in approved
    assert "/socket" not in approved
    assert external == []
    assert submissions == []
    assert "screenshotPath" not in page


def test_approved_button_patch_clears_finding_on_static_preview(tmp_path):
    from shutil import rmtree

    original = '<button id="save"></button>'
    document = (
        '<!doctype html><html lang="en"><head><title>Patch preview</title></head>'
        f'<body><main><h1>Settings</h1>{original}</main></body></html>'
    )
    source = tmp_path / "source"
    source.mkdir()
    source_file = source / "index.html"
    source_file.write_text(document)
    with fixture_server(source) as origin:
        before = run_scan(origin + "/index.html", tmp_path / "before.json", "--single")

    findings = investigate(AxeResult.model_validate(before["result"]), scope="patch-preview")
    finding = next(item for item in findings if item.rule_id == "button-name")
    payload = remediation_payload(finding)
    assert payload is not None
    assert payload["html"] == original
    payload["file_path"] = "index.html"

    with TestClient(app) as client:
        response = client.post("/remediate", json={"findings": [payload]})
        assert response.status_code == 200, response.text
        proposal = response.json()
        request_id = proposal["request_id"]
        approval = client.post(f"/approve/{request_id}", json={"reviewer": "fixture reviewer"})
        assert approval.status_code == 200, approval.text
        applied = client.post(f"/apply/{request_id}", json={})
        assert applied.status_code == 200, applied.text
        assert applied.json()["applied"] is True

    change, = applied.json()["results"]
    fragment = Path(change["file_path"])
    try:
        patched = fragment.read_text()
        assert 'aria-label="Save"' in patched
    finally:
        rmtree(fragment.parent)

    preview = tmp_path / "preview"
    preview.mkdir()
    assert document.count(original) == 1
    (preview / "index.html").write_text(document.replace(original, patched, 1))
    with fixture_server(preview) as origin:
        after = run_scan(origin + "/index.html", tmp_path / "after.json", "--single")

    scan = AxeResult.model_validate(after["result"])
    assert all(
        node.target != ["#save"]
        for rule in scan.violations if rule.id == "button-name"
        for node in rule.nodes
    )
    assert source_file.read_text() == document


def test_dashboard_approved_demo_preview(tmp_path):
    root = SCANNER.parent
    demo = root / "demo-website"
    original = (demo / "index.html").read_bytes()
    port_file = tmp_path / "backend-port"
    with fixture_server(demo) as origin, ExitStack() as services:
        listener = services.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        remediation_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        env = dict(
            os.environ,
            PYTHONPATH=str(root / "remediation"),
            PYTHONDONTWRITEBYTECODE="1",
            RESOLVR_SCAN_ORIGIN=origin,
            RESOLVR_PYTHON=sys.executable,
            RESOLVR_DB_PATH=str(tmp_path / "test.sqlite"),
            RESOLVR_DEMO_PREVIEW="1",
            REMEDIATION_SERVICE_URL=remediation_url,
        )

        def start(args, **kwargs):
            process = services.enter_context(subprocess.Popen(args, cwd=root, env=env, **kwargs))
            services.callback(process.terminate)
            return process

        api = start(
            [sys.executable, "-m", "uvicorn", "remediation.app:app", "--fd", str(listener.fileno())],
            pass_fds=(listener.fileno(),),
        )
        backend = start([
            "node", "-e",
            "const server = require('./backend/server').listen(0, '127.0.0.1', () => "
            "require('node:fs').writeFileSync(process.argv[1], String(server.address().port)));",
            str(port_file),
        ])

        for _ in range(100):
            assert api.poll() is None and backend.poll() is None, "A test service exited during startup."
            if port_file.exists() and (port := port_file.read_text()):
                try:
                    with urlopen(remediation_url + "/openapi.json", timeout=0.25):
                        break
                except (URLError, TimeoutError):
                    pass
            sleep(0.1)
        else:
            raise AssertionError("Dashboard test services did not start in time.")

        subprocess.run(
            ["node", str(root / "tests" / "dashboard-preview.cjs"), origin, f"http://127.0.0.1:{port}"],
            cwd=root, check=True, timeout=200,
        )

    assert (demo / "index.html").read_bytes() == original
