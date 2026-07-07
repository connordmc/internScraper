"""Listing data model plus normalization and fingerprinting helpers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

# Query params that are pure tracking noise and should not affect identity.
_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gh_src", "gh_jid", "ref", "source", "src",
}

_WS = re.compile(r"\s+")


def normalize_text(value: str | None) -> str:
    """Lowercase, collapse whitespace, strip. Safe on None."""
    if not value:
        return ""
    return _WS.sub(" ", value).strip().lower()


def normalize_url(url: str | None) -> str:
    """Canonicalize a URL for identity: drop fragments and tracking params."""
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query.sort()
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((
        parts.scheme.lower(),
        parts.netloc.lower(),
        path,
        urlencode(query),
        "",  # no fragment
    ))


@dataclass
class Listing:
    """A single internship posting from some source."""

    company: str
    title: str
    apply_url: str
    source_name: str
    location: str = ""
    posted_date: str = ""
    raw_snippet: str = ""
    # Populated by the store; not part of identity.
    first_seen: str = ""
    last_seen: str = ""
    active: bool = True
    fingerprint: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.apply_url = (self.apply_url or "").strip()
        self.company = (self.company or "").strip()
        self.title = (self.title or "").strip()
        self.location = (self.location or "").strip()
        self.fingerprint = self._compute_fingerprint()

    def _compute_fingerprint(self) -> str:
        basis = "|".join((
            normalize_text(self.company),
            normalize_text(self.title),
            normalize_url(self.apply_url),
        ))
        return hashlib.sha1(basis.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {
            "fingerprint": self.fingerprint,
            "company": self.company,
            "title": self.title,
            "apply_url": self.apply_url,
            "location": self.location,
            "posted_date": self.posted_date,
            "source_name": self.source_name,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "active": self.active,
        }
