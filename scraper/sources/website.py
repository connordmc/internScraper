"""Generic website source with structured parsers for common ATS boards.

Strategy for engine="auto":
  1. If the URL host matches a known ATS (Greenhouse / Lever / Ashby), hit its
     public JSON API for clean, structured listings.
  2. Otherwise fall back to generic HTML anchor scraping.
engine="html" forces the generic path; engine="<ats>" forces that parser.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..models import Listing
from .base import Source, http_get, http_post_json

_LOCALE = re.compile(r"[a-z]{2}-[A-Z]{2}")

# token in a board URL path, e.g. boards.greenhouse.io/<token>
_SLUG = re.compile(r"/([A-Za-z0-9_-]+)")

_LDJSON = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def _board_token(url: str) -> str:
    m = _SLUG.search(urlsplit(url).path)
    return m.group(1) if m else ""


def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", s or "").strip()


def _iter_jobpostings(data) -> Iterable[dict]:
    """Yield every schema.org JobPosting object nested anywhere in `data`."""
    stack = [data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, list):
            stack.extend(cur)
        elif isinstance(cur, dict):
            t = cur.get("@type")
            types = t if isinstance(t, list) else [t]
            if any(str(x).lower() == "jobposting" for x in types):
                yield cur
            for v in cur.values():
                if isinstance(v, (list, dict)):
                    stack.append(v)


def _jsonld_location(obj: dict) -> str:
    jl = obj.get("jobLocation")
    if isinstance(jl, list):
        jl = jl[0] if jl else None
    if isinstance(jl, dict):
        addr = jl.get("address")
        if isinstance(addr, dict):
            parts = [addr.get("addressLocality"), addr.get("addressRegion"),
                     addr.get("addressCountry")]
            return ", ".join(p for p in parts if isinstance(p, str) and p)
    return ""


def _jsonld_org(obj: dict) -> str:
    org = obj.get("hiringOrganization")
    if isinstance(org, dict) and isinstance(org.get("name"), str):
        return org["name"]
    return ""


class WebsiteSource(Source):
    def fetch(self) -> Iterable[Listing]:
        url = self.opt("url", required=True)
        engine = (self.opt("engine", "auto") or "auto").lower()
        host = urlsplit(url).netloc.lower()

        if engine == "greenhouse" or (engine == "auto" and "greenhouse.io" in host):
            return self._greenhouse(url)
        if engine == "lever" or (engine == "auto" and "lever.co" in host):
            return self._lever(url)
        if engine == "ashby" or (engine == "auto" and "ashbyhq.com" in host):
            return self._ashby(url)
        if engine == "workday" or (engine == "auto" and "myworkdayjobs.com" in host):
            return self._workday(url)
        return self._generic_html(url)

    # ---- structured ATS parsers ------------------------------------------

    def _greenhouse(self, url: str) -> Iterable[Listing]:
        token = _board_token(url)
        api = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
        data = http_get(api, params={"content": "false"}).json()
        for job in data.get("jobs", []):
            loc = (job.get("location") or {}).get("name", "")
            yield Listing(
                company=token,
                title=job.get("title", ""),
                apply_url=job.get("absolute_url", ""),
                location=loc,
                source_name=self.name,
                posted_date=(job.get("updated_at") or "")[:10],
            )

    def _lever(self, url: str) -> Iterable[Listing]:
        token = _board_token(url)
        api = f"https://api.lever.co/v0/postings/{token}"
        data = http_get(api, params={"mode": "json"}).json()
        for job in data:
            cats = job.get("categories", {}) or {}
            yield Listing(
                company=token,
                title=job.get("text", ""),
                apply_url=job.get("hostedUrl", "") or job.get("applyUrl", ""),
                location=cats.get("location", ""),
                source_name=self.name,
                raw_snippet=(job.get("descriptionPlain") or "")[:800],
            )

    def _ashby(self, url: str) -> Iterable[Listing]:
        token = _board_token(url)
        api = "https://api.ashbyhq.com/posting-api/job-board/" + token
        data = http_get(api, params={"includeCompensation": "false"}).json()
        for job in data.get("jobs", []):
            yield Listing(
                company=token,
                title=job.get("title", ""),
                apply_url=job.get("jobUrl", "") or job.get("applyUrl", ""),
                location=job.get("location", ""),
                source_name=self.name,
                raw_snippet=(job.get("descriptionPlain") or "")[:800],
            )

    def _workday(self, url: str) -> Iterable[Listing]:
        """Workday boards render via JS, but expose a JSON 'CXS' API.

        A board URL like https://<tenant>.wd3.myworkdayjobs.com/en-US/<site>
        maps to POST https://<host>/wday/cxs/<tenant>/<site>/jobs.
        """
        parts = urlsplit(url)
        host = parts.netloc
        tenant = host.split(".")[0]

        locale = "en-US"
        site = ""
        for seg in (s for s in parts.path.split("/") if s):
            if _LOCALE.fullmatch(seg):
                locale = seg
            elif not site:
                site = seg
        if not site:
            raise RuntimeError(f"could not determine Workday site from URL: {url}")

        api = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        limit = 20
        offset = 0
        for _ in range(50):  # hard page cap
            body = {"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": ""}
            data = http_post_json(api, body).json()
            postings = data.get("jobPostings", []) or []
            if not postings:
                break
            for job in postings:
                ext = job.get("externalPath", "")
                apply_url = f"https://{host}/{locale}/{site}{ext}" if ext else url
                yield Listing(
                    company=tenant,
                    title=job.get("title", ""),
                    apply_url=apply_url,
                    location=job.get("locationsText", ""),
                    source_name=self.name,
                    posted_date=job.get("postedOn", ""),
                )
            offset += limit
            if offset >= int(data.get("total", 0)):
                break

    # ---- generic HTML fallback -------------------------------------------

    def _generic_html(self, url: str) -> Iterable[Listing]:
        """Best-effort generic scrape for arbitrary career pages.

        1. schema.org JobPosting JSON-LD (many sites embed this for SEO — the
           most reliable generic signal, and it carries a description we can
           scan for qualification keywords).
        2. Anchor scraping. With a configured `selector` we trust every match;
           otherwise a job-ish heuristic is applied.
        """
        html = http_get(url).text
        base_host = urlsplit(url).netloc.lower()
        default_company = self.opt("company", base_host)
        results: list[Listing] = []
        seen: set[str] = set()

        # (1) JSON-LD JobPosting.
        for block in _LDJSON.findall(html):
            try:
                data = json.loads(block.strip())
            except (json.JSONDecodeError, ValueError):
                continue
            for obj in _iter_jobpostings(data):
                title = obj.get("title") if isinstance(obj.get("title"), str) else ""
                apply_url = obj.get("url") if isinstance(obj.get("url"), str) else url
                if not title:
                    continue
                if apply_url in seen:
                    continue
                seen.add(apply_url)
                results.append(Listing(
                    company=_jsonld_org(obj) or default_company,
                    title=title,
                    apply_url=apply_url,
                    location=_jsonld_location(obj),
                    source_name=self.name,
                    raw_snippet=_strip_tags(obj.get("description", ""))[:800],
                ))

        # (2) Anchors.
        soup = BeautifulSoup(html, "html.parser")
        selector = self.opt("selector")
        anchors = soup.select(selector) if selector else soup.find_all("a")
        for a in anchors:
            href = a.get("href")
            text = a.get_text(strip=True)
            if not href or not text or len(text) < 3:
                continue
            full = urljoin(url, href)
            if full in seen:
                continue
            # With an explicit selector, trust it; otherwise apply the heuristic.
            if not selector and not self._looks_like_job(text, full, base_host):
                continue
            seen.add(full)
            results.append(Listing(
                company=default_company,
                title=text,
                apply_url=full,
                source_name=self.name,
                raw_snippet=text,
            ))
        return results

    @staticmethod
    def _looks_like_job(text: str, url: str, base_host: str) -> bool:
        low = (text + " " + url).lower()
        job_words = ("intern", "job", "career", "position", "role", "apply",
                     "quant", "trad", "research", "engineer", "analyst")
        if any(w in low for w in job_words):
            return True
        # Same-host deep links are candidates too; the keyword filter runs later.
        return urlsplit(url).netloc.lower() == base_host and "/job" in url.lower()
