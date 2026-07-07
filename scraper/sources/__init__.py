"""Source registry: maps a config 'type' string to its Source class."""

from __future__ import annotations

from ..config import SourceConfig
from .base import Source
from .github_awesome import GithubAwesomeSource
from .github_repo import GithubRepoSource
from .github_search import GithubSearchSource
from .website import WebsiteSource

_REGISTRY: dict[str, type[Source]] = {
    "github_awesome": GithubAwesomeSource,
    "github_repo": GithubRepoSource,
    "github_search": GithubSearchSource,
    "website": WebsiteSource,
}


def build_source(cfg: SourceConfig) -> Source:
    cls = _REGISTRY.get(cfg.type)
    if cls is None:
        raise ValueError(f"unknown source type: {cfg.type!r}")
    return cls(cfg.name, cfg.options)
