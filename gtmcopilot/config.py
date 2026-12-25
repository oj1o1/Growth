"""Load and validate a company config from YAML."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIGS_DIR = Path(__file__).resolve().parent.parent / "configs"

KNOWN_CHANNEL_TYPES = {
    "placement_cell", "student_club", "online_community",
    "linkedin_content", "campus_ambassador",
}
KNOWN_FORMATS = {"email", "dm", "post"}
REQUIRED_COMPANY = {"name", "website", "one_liner", "offer", "audience"}

EFFORT_DEFAULTS = {
    "placement_cell": 0.3,
    "student_club": 0.5,
    "online_community": 0.8,
    "linkedin_content": 0.9,
    "campus_ambassador": 0.4,
}


class ConfigError(Exception):
    pass


def load_config(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    validate(cfg)
    cfg.setdefault("sender_role_default", "Growth team")
    cfg.setdefault("markets", ["india"])
    for ch_type, ch_cfg in cfg["channels"].items():
        ch_cfg.setdefault("effort", EFFORT_DEFAULTS.get(ch_type, 0.5))
    return cfg


def validate(cfg: dict) -> None:
    if not isinstance(cfg, dict):
        raise ConfigError("Config must be a YAML mapping")
    for field in ("company", "channels", "score_weights", "recommend"):
        if field not in cfg:
            raise ConfigError(f"Missing required field: {field}")
    company = cfg["company"]
    for field in REQUIRED_COMPANY:
        if field not in company:
            raise ConfigError(f"Missing required company field: {field}")
    channels = cfg["channels"]
    if not channels:
        raise ConfigError("At least one channel must be defined")
    for name, ch in channels.items():
        if name not in KNOWN_CHANNEL_TYPES:
            raise ConfigError(f"Unknown channel type: {name}")
        if ch.get("format") not in KNOWN_FORMATS:
            raise ConfigError(f"Channel {name}: format must be one of {KNOWN_FORMATS}")
    weights = cfg["score_weights"]
    expected = {"reach", "access", "relevance", "effort"}
    if set(weights.keys()) != expected:
        raise ConfigError(f"score_weights must have exactly: {expected}")
    total = sum(weights.values())
    if abs(total - 1.0) > 0.01:
        raise ConfigError(f"score_weights must sum to 1.0, got {total}")
    rec = cfg["recommend"]
    for key in ("min_contacted", "min_signups"):
        if key not in rec:
            raise ConfigError(f"recommend must have {key}")


def list_configs() -> list[Path]:
    if not CONFIGS_DIR.exists():
        return []
    return sorted(CONFIGS_DIR.glob("*.yaml"))
