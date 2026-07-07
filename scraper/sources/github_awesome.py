"""Parse a markdown-table README from a community internship-list repo."""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..models import Listing
from .base import Source, http_get, github_headers

_LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
_HTML_A = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")


def _raw_readme_url(repo: str, path: str, branch: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{branch}/{path}"


def _cell_text(cell: str) -> str:
    """Strip markdown links / HTML tags down to visible text."""
    cell = _LINK.sub(r"\1", cell)
    cell = _TAG.sub("", cell)
    return cell.strip().strip("*").strip()


def _first_link(cell: str) -> str:
    m = _LINK.search(cell)
    if m:
        return m.group(2).strip()
    m = _HTML_A.search(cell)
    if m:
        return m.group(1).strip()
    return ""


class GithubAwesomeSource(Source):
    """Reads a README markdown table: Company | Role | Location | Apply | ..."""

    def fetch(self) -> Iterable[Listing]:
        repo = self.opt("repo", required=True)
        path = self.opt("path", "README.md")
        branches = [self.opt("branch")] if self.opt("branch") else ["main", "master"]

        text = ""
        for branch in branches:
            try:
                text = http_get(
                    _raw_readme_url(repo, path, branch), headers=github_headers()
                ).text
                break
            except Exception:
                continue
        if not text:
            raise RuntimeError(f"could not fetch README for {repo}")

        yield from self._parse_tables(text)

    def _parse_tables(self, text: str) -> Iterable[Listing]:
        last_company = ""
        for row in self._table_rows(text):
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            company = _cell_text(cells[0])
            # These lists use "↳" or a blank first cell to mean "same company".
            if company in ("", "↳", "->", "same as above") or set(company) <= {"↳", " "}:
                company = last_company
            else:
                last_company = company
            title = _cell_text(cells[1]) if len(cells) > 1 else ""
            location = _cell_text(cells[2]) if len(cells) > 2 else ""
            # The apply link is usually in the last cell(s); scan from the right.
            apply_url = ""
            for cell in reversed(cells):
                apply_url = _first_link(cell)
                if apply_url:
                    break
            if not company or not apply_url:
                continue
            # Skip separator / header artifacts.
            if set(company) <= {"-", ":", " "}:
                continue
            yield Listing(
                company=company,
                title=title or "Internship",
                apply_url=apply_url,
                location=location,
                source_name=self.name,
                raw_snippet=row.strip(),
            )

    @staticmethod
    def _table_rows(text: str) -> Iterable[str]:
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            # Skip the |---|---| separator lines.
            if re.fullmatch(r"\|[\s:|-]+\|?", stripped):
                continue
            # Skip obvious header rows.
            low = stripped.lower()
            if low.startswith("| company") or low.startswith("| name"):
                continue
            yield stripped
