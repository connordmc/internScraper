"""Run a GitHub search (repositories or code) for new intern-related hits."""

from __future__ import annotations

from collections.abc import Iterable

from ..models import Listing
from .base import Source, http_get, github_headers

_API = "https://api.github.com"


class GithubSearchSource(Source):
    """options:
      query:       GitHub search query string (required)
      search_kind: "repositories" (default) or "code"
      per_page:    max results to pull (default 30)
    """

    def fetch(self) -> Iterable[Listing]:
        query = self.opt("query", required=True)
        kind = self.opt("search_kind", "repositories")
        per_page = int(self.opt("per_page", 30))

        if kind not in ("repositories", "code"):
            raise ValueError(f"search_kind must be 'repositories' or 'code', got {kind!r}")

        data = http_get(
            f"{_API}/search/{kind}",
            headers=github_headers(),
            params={"q": query, "per_page": per_page, "sort": "updated", "order": "desc"},
        ).json()

        for item in data.get("items", []):
            if kind == "repositories":
                yield Listing(
                    company=item.get("full_name", ""),
                    title=item.get("description") or item.get("name") or "Repository",
                    apply_url=item.get("html_url", ""),
                    source_name=self.name,
                    posted_date=(item.get("updated_at") or "")[:10],
                    raw_snippet=item.get("description") or "",
                )
            else:  # code
                repo = item.get("repository", {})
                yield Listing(
                    company=repo.get("full_name", ""),
                    title=item.get("name") or item.get("path") or "Code match",
                    apply_url=item.get("html_url", ""),
                    source_name=self.name,
                    raw_snippet=item.get("path", ""),
                )
