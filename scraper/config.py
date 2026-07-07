"""Load and validate config.json into typed objects."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

# Known source types. Kept here so config validation gives a clear error
# without importing the (heavier) source modules.
KNOWN_SOURCE_TYPES = {
    "github_awesome",
    "github_repo",
    "github_search",
    "website",
}


class ConfigError(ValueError):
    """Raised when config.json is missing required fields or malformed."""


@dataclass
class SourceConfig:
    name: str
    type: str
    options: dict = field(default_factory=dict)


@dataclass
class Config:
    interval_minutes: int
    keywords_any: list[str]
    target_years: list[str]
    notify: bool
    sms_number: str
    qualifications: dict
    sources: list[SourceConfig]

    @property
    def interval_seconds(self) -> int:
        return max(1, int(self.interval_minutes)) * 60


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"config.json is not valid JSON: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("config.json must be a JSON object")

    raw_sources = raw.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ConfigError("config.json must define a non-empty 'sources' list")

    sources: list[SourceConfig] = []
    seen_names: set[str] = set()
    for i, item in enumerate(raw_sources):
        if not isinstance(item, dict):
            raise ConfigError(f"sources[{i}] must be an object")
        name = item.get("name")
        stype = item.get("type")
        if not name:
            raise ConfigError(f"sources[{i}] is missing 'name'")
        if stype not in KNOWN_SOURCE_TYPES:
            raise ConfigError(
                f"sources[{i}] ('{name}') has unknown type {stype!r}; "
                f"expected one of {sorted(KNOWN_SOURCE_TYPES)}"
            )
        if name in seen_names:
            raise ConfigError(f"duplicate source name: {name!r}")
        seen_names.add(name)
        options = {k: v for k, v in item.items() if k not in ("name", "type")}
        sources.append(SourceConfig(name=name, type=stype, options=options))

    return Config(
        interval_minutes=int(raw.get("interval_minutes", 360)),
        keywords_any=[str(k) for k in raw.get("keywords_any", [])],
        target_years=[str(y) for y in raw.get("target_years", [])],
        notify=bool(raw.get("notify", True)),
        sms_number=str(raw.get("sms_number", "")).strip(),
        qualifications=raw.get("qualifications", {}) or {},
        sources=sources,
    )
