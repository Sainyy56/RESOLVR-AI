import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest

from investigator import provider

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "axe.json"


@pytest.mark.parametrize(
    "settings, message",
    [
        ({"AI_PROVIDER": "unknown"}, "Unsupported AI_PROVIDER"),
        ({"AI_PROVIDER": "gemini"}, "AI_MODEL"),
        ({"AI_PROVIDER": "gemini", "AI_MODEL": "test-model"}, "GEMINI_API_KEY"),
    ],
)
def test_provider_errors(monkeypatch, settings, message):
    for name in ("AI_PROVIDER", "AI_MODEL", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=message):
        provider.create_analyzer()


def test_offline_provider(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "none")
    assert provider.create_analyzer() is None


@pytest.mark.parametrize("body", [
    '{"root_cause":"Missing name","suggested_fix":"Add a label"}', "", "{}",
])
def test_gemini_structured_response(body):
    pytest.importorskip("google.genai")
    from investigator.gemini_analysis import gemini_analyzer

    client = Mock()
    client.models.generate_content.return_value = SimpleNamespace(text=body)
    analyze = gemini_analyzer(model="test-model", client=client)
    if body.startswith('{"root_cause"'):
        assert analyze("{}").root_cause == "Missing name"
    else:
        with pytest.raises(ValueError):
            analyze("{}")
    assert client.models.generate_content.call_args.kwargs["config"].response_mime_type == "application/json"


@pytest.mark.parametrize("budget, expected", [(0, 0), (1, 1), (2, 2), (None, 3), (8, 4)])
def test_bridge_scan_wide_budget(monkeypatch, capsys, budget, expected):
    import io

    if budget is None:
        monkeypatch.delenv("AI_MAX_CALLS", raising=False)
    else:
        monkeypatch.setenv("AI_MAX_CALLS", str(budget))
    analyzer = Mock(side_effect=RuntimeError("simulated provider failure"))
    monkeypatch.setattr(provider, "create_analyzer", lambda: analyzer)
    scan = json.loads(FIXTURE.read_text())
    pages = [{"url": f"https://example.test/{i}", "result": scan} for i in range(4)]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"pages": pages})))

    runpy.run_path(str(ROOT / "backend" / "investigate_scan.py"), run_name="__main__")

    findings = json.loads(capsys.readouterr().out)
    assert analyzer.call_count == expected
    assert len(findings) == 4
    assert {item["provider"] for item in findings} == {"curated"}
    assert all(item["analysis"]["root_cause"] and item["remediation"] for item in findings)


def test_bridge_distinguishes_model_success_and_fallback(monkeypatch, capsys):
    import io

    monkeypatch.setenv("AI_MAX_CALLS", "2")
    analyze = Mock(side_effect=[
        {"root_cause": "Missing name", "suggested_fix": "Add a label"},
        RuntimeError("simulated failure"),
    ])
    monkeypatch.setattr(provider, "create_analyzer", lambda: analyze)
    scan = json.loads(FIXTURE.read_text())
    unsupported = json.loads(FIXTURE.read_text())
    unsupported["violations"][0]["id"] = "unknown-rule"
    pages = [
        {"url": f"https://example.test/{index}", "result": result}
        for index, result in enumerate((scan, scan, unsupported))
    ]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"pages": pages})))

    runpy.run_path(str(ROOT / "backend" / "investigate_scan.py"), run_name="__main__")

    findings = json.loads(capsys.readouterr().out)
    assert [item["provider"] for item in findings] == ["gemini", "curated", "unavailable"]
    assert "provider" not in findings[0]["remediation"]
    assert analyze.call_count == 2
