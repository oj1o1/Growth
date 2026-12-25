"""Channel records: types, dataclass, CSV import with loose column matching."""
from __future__ import annotations

import csv
import uuid
from dataclasses import dataclass, field

CHANNEL_TYPES = {
    "placement_cell", "student_club", "online_community",
    "linkedin_content", "campus_ambassador",
}

CHANNEL_DISPLAY = {
    "placement_cell": "placement cells",
    "student_club": "student clubs",
    "online_community": "online communities",
    "linkedin_content": "LinkedIn posts",
    "campus_ambassador": "campus ambassadors",
}


def channel_label(channel_type: str) -> str:
    return CHANNEL_DISPLAY.get(channel_type, channel_type.replace("_", " "))

DATA_LABELS = ("verified", "user_entered", "simulated")

ALIASES = {
    "name": ["name", "college", "college name", "institution", "institute name",
             "channel", "channel name"],
    "city": ["city", "district", "town"],
    "state": ["state", "state name", "region"],
    "channel_type": ["channel_type", "type", "kind", "stream", "college type",
                     "specialisation", "specialization"],
    "url": ["url", "website", "web", "site"],
    "audience_size": ["audience_size", "students", "enrolment", "enrollment",
                      "total students", "intake", "members", "followers"],
    "contact_name": ["contact_name", "contact person", "officer", "tpo"],
    "contact": ["contact", "email", "handle", "contact_email"],
    "source_url": ["source_url", "source"],
    "data_label": ["data_label", "label", "sample"],
    "notes": ["notes", "note", "remarks"],
}


@dataclass
class ChannelRecord:
    id: str = ""
    channel_type: str = ""
    name: str = ""
    city: str = ""
    state: str = ""
    url: str = ""
    audience_size: int = 0
    contact_name: str = ""
    contact: str = ""
    source_url: str = ""
    data_label: str = "user_entered"
    notes: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = str(uuid.uuid4())[:8]

    @property
    def key(self) -> str:
        return f"{self.name}|{self.city}".lower()


def _pick(row: dict, field_name: str) -> str:
    lowered = {k.strip().lower(): v for k, v in row.items() if k}
    for alias in ALIASES.get(field_name, [field_name]):
        if alias in lowered and lowered[alias] is not None:
            return str(lowered[alias]).strip()
    return ""


def _to_int(text: str) -> int:
    digits = "".join(ch for ch in text if ch.isdigit())
    return int(digits) if digits else 0


def _to_label(text: str) -> str:
    text = text.strip().lower()
    if text in ("1", "true", "yes", "simulated"):
        return "simulated"
    if text in DATA_LABELS:
        return text
    return "user_entered"


def load_channels(path: str, default_type: str = "placement_cell") -> list[ChannelRecord]:
    records: list[ChannelRecord] = []
    seen: set[str] = set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = _pick(row, "name")
            if not name:
                continue
            raw_type = _pick(row, "channel_type")
            notes = _pick(row, "notes")
            if raw_type and raw_type.lower().replace(" ", "_") in CHANNEL_TYPES:
                channel_type = raw_type.lower().replace(" ", "_")
            else:
                channel_type = default_type
                if raw_type:
                    notes = f"{raw_type}; {notes}" if notes else raw_type
            rec = ChannelRecord(
                channel_type=channel_type,
                name=name,
                city=_pick(row, "city"),
                state=_pick(row, "state"),
                url=_pick(row, "url"),
                audience_size=_to_int(_pick(row, "audience_size")),
                contact_name=_pick(row, "contact_name"),
                contact=_pick(row, "contact"),
                source_url=_pick(row, "source_url"),
                data_label=_to_label(_pick(row, "data_label")),
                notes=notes,
            )
            if rec.key in seen:
                continue
            seen.add(rec.key)
            records.append(rec)
    return records
