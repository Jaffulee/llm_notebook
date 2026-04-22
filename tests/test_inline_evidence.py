import pytest

from audited_agent.inline_evidence import analyze_inline_evidence_markers

pytestmark = pytest.mark.controller


def test_analyze_inline_evidence_markers_finds_valid_refs() -> None:
    result = analyze_inline_evidence_markers("A supported claim {{ev:ev_123abc}} and {{ ev:ev_other-1 }}.")

    assert result.evidence_ids == ["ev_123abc", "ev_other-1"]
    assert result.malformed_tags == []


def test_analyze_inline_evidence_markers_reports_malformed_jinja_like_tags() -> None:
    result = analyze_inline_evidence_markers("Bad {{ evidence:ev_123 }} and {{ev:}} but good {{ev:ev_ok}}.")

    assert result.evidence_ids == ["ev_ok"]
    assert result.malformed_tags == ["{{ evidence:ev_123 }}", "{{ev:}}"]
