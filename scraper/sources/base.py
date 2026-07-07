"""Base class and shared HTTP helper for all sources."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Iterable

import requests

from ..models import Listing

USER_AGENT = "quant-intern-scraper/1.0 (+https://github.com/)"
DEFAULT_TIMEOUT = 20


def http_get(url: str, *, headers: dict | None = None, params: dict | None = None) -> requests.Response:
    """Single shared GET with sane defaults and a descriptive User-Agent."""
    merged = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        merged.update(headers)
    resp = requests.get(url, headers=merged, params=params, timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    return resp


def http_post_json(url: str, payload: dict, *, headers: dict | None = None) -> requests.Response:
    """Shared JSON POST (used by Workday's CXS API)."""
    merged = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if headers:
        merged.update(headers)
    resp = requests.post(url, json=payload, headers=merged, timeout=DEFAULT_TIMEOUT)
    resp.raise_for_status()
    return resp


def github_headers() -> dict:
    """Auth + API-version headers; uses GITHUB_TOKEN if present."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


class Source(ABC):
    """A configured source that yields raw (unfiltered, un-deduped) listings."""

    def __init__(self, name: str, options: dict):
        self.name = name
        self.options = options

    def opt(self, key: str, default=None, required: bool = False):
        if required and key not in self.options:
            raise ValueError(f"source {self.name!r} is missing required option {key!r}")
        return self.options.get(key, default)

    @abstractmethod
    def fetch(self) -> Iterable[Listing]:
        """Produce listings. May raise; the daemon isolates failures per source."""
        raise NotImplementedError
