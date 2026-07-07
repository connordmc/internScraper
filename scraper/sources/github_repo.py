"""Watch a specific repo's issues and/or releases as internship postings."""

from __future__ import annotations

from collections.abc import Iterable

from ..models import Listing
from .base import Source, http_get, github_headers

_API = "https://api.github.com"


class GithubRepoSource(Source):
    """Turns a repo's issues / releases into Listings.

    options:
      repo:  "owner/name"  (required)
      watch: ["issues", "releases"]  (default ["issues"])
      state: issue state filter (default "open")
    """

    def fetch(self) -> Iterable[Listing]:
        repo = self.opt("repo", required=True)
        watch = self.opt("watch", ["issues"])
        if isinstance(watch, str):
            watch = [watch]

        if "issues" in watch:
            yield from self._issues(repo)
        if "releases" in watch:
            yield from self._releases(repo)

    def _issues(self, repo: str) -> Iterable[Listing]:
        state = self.opt("state", "open")
        data = http_get(
            f"{_API}/repos/{repo}/issues",
            headers=github_headers(),
            params={"state": state, "per_page": 100},
        ).json()
        for item in data:
            if "pull_request" in item:  # issues endpoint also returns PRs
                continue
            title = item.get("title", "") or "Issue"
            yield Listing(
                company=repo,
                title=title,
                apply_url=item.get("html_url", ""),
                source_name=self.name,
                posted_date=(item.get("created_at") or "")[:10],
                raw_snippet=(item.get("body") or "")[:500],
            )

    def _releases(self, repo: str) -> Iterable[Listing]:
        data = http_get(
            f"{_API}/repos/{repo}/releases",
            headers=github_headers(),
            params={"per_page": 100},
        ).json()
        for item in data:
            title = item.get("name") or item.get("tag_name") or "Release"
            yield Listing(
                company=repo,
                title=title,
                apply_url=item.get("html_url", ""),
                source_name=self.name,
                posted_date=(item.get("published_at") or "")[:10],
                raw_snippet=(item.get("body") or "")[:500],
            )
