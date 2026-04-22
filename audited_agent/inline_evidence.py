import re
from dataclasses import dataclass


INLINE_EVIDENCE_RE = re.compile(r"\{\{\s*ev\s*:\s*(ev_[A-Za-z0-9_-]+)\s*\}\}")
JINJA_LIKE_RE = re.compile(r"\{\{.*?\}\}", re.DOTALL)


@dataclass(frozen=True)
class InlineEvidenceAnalysis:
    evidence_ids: list[str]
    malformed_tags: list[str]


def analyze_inline_evidence_markers(content: str) -> InlineEvidenceAnalysis:
    """Find supported inline evidence markers without evaluating Jinja."""
    evidence_ids: list[str] = []
    malformed_tags: list[str] = []
    seen: set[str] = set()

    valid_spans: set[tuple[int, int]] = set()
    for match in INLINE_EVIDENCE_RE.finditer(content):
        valid_spans.add(match.span())
        evidence_id = match.group(1)
        if evidence_id not in seen:
            evidence_ids.append(evidence_id)
            seen.add(evidence_id)

    for match in JINJA_LIKE_RE.finditer(content):
        if match.span() not in valid_spans:
            malformed_tags.append(match.group(0))

    return InlineEvidenceAnalysis(evidence_ids=evidence_ids, malformed_tags=malformed_tags)
