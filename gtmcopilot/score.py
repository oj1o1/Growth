"""Explainable channel scoring with configurable weights."""
from __future__ import annotations

import math
from .channels import ChannelRecord

CHANNEL_IMPLICIT_KEYWORDS = {
    "placement_cell": "students graduates college campus placement university batch",
    "student_club": "students college campus university club",
    "online_community": "community members online discussion career",
    "linkedin_content": "professional career graduates early-career job",
    "campus_ambassador": "students campus college university ambassador",
}

EFFORT_LABELS = [
    (0.85, "very low effort"),
    (0.65, "low effort"),
    (0.45, "medium effort"),
    (0.25, "high effort"),
    (0.0, "very high effort"),
]

STOPWORDS = {"and", "the", "a", "an", "in", "for", "of", "or", "to", "is", "are", "that", "with"}


def _extract_keywords(text: str) -> set[str]:
    words = set(text.lower().replace("-", " ").split())
    return words - STOPWORDS


def _effort_label(value: float) -> str:
    for threshold, label in EFFORT_LABELS:
        if value >= threshold:
            return label
    return "very high effort"


def score_record(record: ChannelRecord, config: dict) -> dict:
    weights = config["score_weights"]
    audience = config["company"]["audience"]
    channels_cfg = config["channels"]

    factors: dict[str, float] = {}
    reasons: dict[str, str] = {}
    missing: list[str] = []

    # Reach
    if record.audience_size > 0:
        raw = math.log10(record.audience_size / 30) / 2
        factors["reach"] = max(0.0, min(1.0, raw))
        reasons["reach"] = f"about {record.audience_size:,} in audience"
    else:
        factors["reach"] = 0.3
        reasons["reach"] = "size unknown"
        missing.append("audience_size")

    # Access
    if record.contact and record.data_label == "verified":
        factors["access"] = 1.0
        reasons["access"] = "verified contact"
    elif record.contact:
        factors["access"] = 0.6
        reasons["access"] = "user-entered contact"
    else:
        factors["access"] = 0.2
        reasons["access"] = "no contact yet"
        missing.append("contact")

    # Relevance
    audience_kw = _extract_keywords(audience)
    implicit = CHANNEL_IMPLICIT_KEYWORDS.get(record.channel_type, "")
    record_text = f"{record.channel_type} {record.notes} {record.name} {implicit}"
    record_kw = _extract_keywords(record_text)
    overlap = audience_kw & record_kw
    if len(overlap) >= 3:
        factors["relevance"] = 1.0
        reasons["relevance"] = f"strong match ({', '.join(sorted(overlap)[:3])})"
    elif len(overlap) >= 2:
        factors["relevance"] = 0.7
        reasons["relevance"] = f"good match ({', '.join(sorted(overlap)[:2])})"
    elif len(overlap) >= 1:
        factors["relevance"] = 0.5
        reasons["relevance"] = f"partial match ({', '.join(sorted(overlap)[:1])})"
    else:
        factors["relevance"] = 0.3
        reasons["relevance"] = "low keyword match with target audience"

    # Effort
    ch_cfg = channels_cfg.get(record.channel_type, {})
    factors["effort"] = ch_cfg.get("effort", 0.5)
    reasons["effort"] = _effort_label(factors["effort"])

    total = round(100 * sum(weights[k] * factors[k] for k in weights), 1)

    return {
        "score": total,
        "factors": factors,
        "reasons": reasons,
        "missing": missing,
    }


def rank_records(
    records: list[ChannelRecord],
    config: dict,
    top: int | None = None,
) -> list[tuple[ChannelRecord, dict]]:
    rows = [(r, score_record(r, config)) for r in records]
    rows.sort(key=lambda x: x[1]["score"], reverse=True)
    return rows[:top] if top else rows
