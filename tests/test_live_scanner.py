"""Verify the compiled Scanner through the Remediation proposal endpoint."""

import json
import subprocess
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from fastapi.testclient import TestClient

from investigator.models import AxeResult
from investigator.pipeline import investigate, remediation_payload
from remediation.app import app
from remediation.models import AccessibilityFinding


SCANNER = Path(__file__).resolve().parents[1] / "scanner"


def test_live_save_button_remediation(tmp_path):
    cli = SCANNER / "dist" / "cli.js"
    assert cli.is_file(), "Build the Scanner first with npm run build."
    output = tmp_path / "scan.json"
    handler = partial(SimpleHTTPRequestHandler, directory=str(SCANNER / "fixtures"))

    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/test-page.html"
            process = subprocess.run(
                [
                    "node", str(cli), "scan", url, "--single",
                    "--waitUntil", "domcontentloaded", "--output", str(output),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
        finally:
            server.shutdown()
            thread.join()

    assert process.returncode == 0, process.stdout + process.stderr
    page = json.loads(output.read_text())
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
