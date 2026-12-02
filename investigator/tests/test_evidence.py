from pathlib import Path

import pytest

from investigator.evidence import Evidence
from investigator.models import AxeResult
from investigator.pipeline import investigate


@pytest.fixture
def findings():
    scan = AxeResult.model_validate_json(
        (Path(__file__).parent / "fixtures" / "axe.json").read_text()
    )
    return [next(investigate(scan, scope=scope)) for scope in ("one", "two", "three")]


def test_get_finding(findings):
    first = findings[0]
    evidence = Evidence(findings)
    assert evidence.get_finding(first.finding_id) == first
    with pytest.raises(KeyError):
        evidence.get_finding("missing")


def test_retrieve_guidance(findings):
    evidence = Evidence(findings)
    assert evidence.retrieve_guidance("button-name") is not None
    assert evidence.retrieve_guidance("unknown-rule") is None


def test_inspect_dom(findings):
    evidence = Evidence(findings)
    assert evidence.inspect_dom(findings[0].finding_id).target == ["#save"]
    with pytest.raises(KeyError):
        evidence.inspect_dom("missing")


def test_find_related_findings(findings):
    first, second, third = findings
    evidence = Evidence(
        findings,
        component_ids={first.finding_id: "save", second.finding_id: "save", third.finding_id: "other"},
    )
    assert evidence.find_related_findings(first.finding_id) == [second]
    assert Evidence(findings).find_related_findings(first.finding_id) == []


def test_inspect_source_respects_repository_and_allowlist(tmp_path, findings):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "button.html").write_text("<button>Save</button>")
    outside = tmp_path / "outside.html"
    outside.write_text("outside")
    (repo / "escape.html").symlink_to(outside)
    evidence = Evidence(
        findings, root=repo,
        source_paths=("button.html", "escape.html", "../outside.html"),
    )
    assert evidence.inspect_source("button.html") == "<button>Save</button>"
    for rejected in ("escape.html", "../outside.html", "unapproved.html"):
        with pytest.raises(PermissionError):
            evidence.inspect_source(rejected)
    with pytest.raises(PermissionError):
        Evidence(findings).inspect_source("button.html")


def test_flag_manual_review_validates_reason(findings):
    first = findings[0]
    evidence = Evidence(findings)
    evidence.flag_manual_review(first.finding_id, "Verify the component.")
    assert evidence.manual_review[first.finding_id] == "Verify the component."
    with pytest.raises(ValueError):
        evidence.flag_manual_review(first.finding_id, "")
