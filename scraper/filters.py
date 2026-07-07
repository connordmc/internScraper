"""Filtering + qualification scanning.

Three per-source filter modes (set via a source's "filter" option):
  - "global" (default): keep listings matching keywords_any AND target_years.
  - "internship": ignore keywords/years; keep anything that looks like an
    internship (catches atypical titles like "Analyst Summer Program").
  - "all": keep everything the source returns (no filtering).

Qualification scanning is separate: it never drops a listing, it only attaches
non-blocking *warnings* (e.g. "May require PhD") when the user's configured
qualifications don't match keywords found in the posting.
"""

from __future__ import annotations

from collections.abc import Iterable

from .models import Listing, normalize_text

# Words that mark a posting as an internship / early-career role.
INTERNSHIP_INDICATORS = [
    "intern", "internship", "co-op", "coop", "co op", "summer analyst",
    "summer associate", "summer program", "summer 20", "summer intern",
    "undergraduate", "student program", "university program", "campus",
    "early career", "new grad", "new graduate", "placement", "trainee",
    "apprentice", "working student", "summer",
]

# Built-in keyword sets for well-known qualification gates. Users can override
# per-qualification with a "keywords" list in config.
DEFAULT_QUAL_KEYWORDS = {
    "phd": ["phd", "ph.d", "ph. d", "d.phil", "doctoral", "doctorate",
            "phd candidate", "phd student", "phd-level", "pursuing a phd",
            "enrolled in a phd"],
    "masters": ["master's", "masters", "m.s.", "ms/phd", "graduate degree"],
    "clearance": ["security clearance", "ts/sci", "active clearance",
                  "secret clearance", "top secret"],
    "citizenship": ["u.s. citizen", "us citizen", "citizenship required",
                    "must be a u.s. citizen", "u.s. person", "green card"],
}

QUAL_LABELS = {
    "phd": "PhD",
    "masters": "Master's",
    "clearance": "Security clearance",
    "citizenship": "US citizenship / work authorization",
}

_FALSEY = {"no", "false", "n", "0", "none", ""}


def _haystack(listing: Listing) -> str:
    return normalize_text(
        " ".join((listing.company, listing.title, listing.location, listing.raw_snippet))
    )


def matches(listing: Listing, keywords_any: list[str], target_years: list[str]) -> bool:
    """A listing passes when it matches ANY keyword AND (if given) any year."""
    text = _haystack(listing)
    if keywords_any and not any(normalize_text(k) in text for k in keywords_any):
        return False
    if target_years and not any(normalize_text(y) in text for y in target_years):
        return False
    return True


def is_internship(listing: Listing) -> bool:
    text = _haystack(listing)
    return any(ind in text for ind in INTERNSHIP_INDICATORS)


def filter_source(
    listings: Iterable[Listing],
    options: dict,
    global_keywords: list[str],
    global_years: list[str],
) -> list[Listing]:
    """Apply the per-source filter mode. `options` is the source's config dict."""
    mode = str(options.get("filter", "global")).strip().lower()
    keywords = options.get("keywords_any", global_keywords)
    years = options.get("target_years", global_years)

    if mode in ("all", "none"):
        return list(listings)
    if mode == "internship":
        return [l for l in listings if is_internship(l)]
    # default: "global"
    return [l for l in listings if matches(l, keywords, years)]


# Backwards-compatible helper (still used by tests / callers).
def apply_filters(listings, keywords_any, target_years):
    return [l for l in listings if matches(l, keywords_any, target_years)]


# ---- qualifications -------------------------------------------------------

def normalize_qualifications(raw: dict | None) -> dict:
    """Turn the config's `qualifications` map into a normalized structure:

        { name: {"have": bool, "keywords": [str], "label": str} }

    Accepts a simple form (``"phd": "no"`` / ``false``) or a full form
    (``"phd": {"have": false, "keywords": [...]}``). "no"/"false"/empty means
    the user does NOT have that qualification, so PhD-gated roles get warned.
    """
    quals: dict = {}
    if not isinstance(raw, dict):
        return quals
    for name, val in raw.items():
        keywords = None
        if isinstance(val, bool):
            have = val
        elif isinstance(val, str):
            have = val.strip().lower() not in _FALSEY
        elif isinstance(val, dict):
            hv = val.get("have")
            have = (hv.strip().lower() not in _FALSEY) if isinstance(hv, str) else bool(hv)
            if isinstance(val.get("keywords"), list):
                keywords = [str(k) for k in val["keywords"]]
        else:
            have = bool(val)

        key = str(name).strip().lower()
        if keywords is None:
            keywords = DEFAULT_QUAL_KEYWORDS.get(key, [])
        label = QUAL_LABELS.get(key, str(name).replace("_", " ").strip().title())
        quals[key] = {"have": have, "keywords": keywords, "label": label}
    return quals


def scan_qualifications(text: str, quals: dict) -> list[str]:
    """Return warning strings for qualifications the user lacks but the text
    appears to require. Never excludes — warnings are advisory."""
    low = normalize_text(text)
    warnings: list[str] = []
    for q in quals.values():
        if q["have"] or not q["keywords"]:
            continue
        if any(normalize_text(k) in low for k in q["keywords"]):
            warnings.append(f"May require {q['label']}")
    return warnings
