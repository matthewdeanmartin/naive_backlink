"""Deterministic scoring and per-record contributions."""

from collections.abc import Iterator

from naive_backlink.models import EvidenceRecord, ScoreLabel

# Points per record and maximum number of credited records of each class.
WEIGHTS = {"strong": (85, 1), "weak": (25, 2), "indirect": (2, 5)}


def contributions(
    evidence: list[EvidenceRecord],
) -> Iterator[tuple[EvidenceRecord, int]]:
    """Attribute points in discovery order, applying category and total caps."""
    remaining = 100
    counts: dict[str, int] = {}
    for record in evidence:
        category = record.classification or ""
        points, cap = WEIGHTS.get(category, (0, 0))
        counts[category] = counts.get(category, 0) + 1
        credit = min(remaining, points) if counts[category] <= cap else 0
        remaining -= credit
        yield record, credit


def calculate_score(evidence: list[EvidenceRecord]) -> tuple[int, ScoreLabel]:
    """Score up to 100. Trusted-domain annotations have no effect on points."""
    score = sum(points for _, points in contributions(evidence))
    if score >= 80:
        return score, "high"
    if score >= 50:
        return score, "medium"
    return score, "low"
