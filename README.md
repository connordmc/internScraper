# Quant Internship Scraper Daemon (Summer 2027)

A self-hosted daemon that watches GitHub repos/searches and job-listing
websites for **new** Summer 2027 quant trading internships, remembers what it
has already seen, sends a macOS desktop notification on new finds, and
regenerates a simple navigable HTML page of every open listing.

> **Two implementations, one `config.json`:**
> - **Python** (this directory, `scraper/`) — always-running interval daemon.
> - **C++** (`cpp/`) — lightweight one-shot binary scheduled on your Mac's clock
>   via `launchd`: runs at login/wake/interval and **catches up if the laptop was
>   off**. See [`cpp/README.md`](cpp/README.md). Pick one to own the schedule.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

Optional but recommended (raises GitHub API rate limits):

```bash
export GITHUB_TOKEN=ghp_xxx
```

## Usage

Run one cycle (great for testing):

```bash
./.venv/bin/python -m scraper.daemon --once -v
```

Run as a long-lived daemon (sleeps `interval_minutes` between cycles, Ctrl-C to stop):

```bash
./run.sh            # creates the venv on first run, then loops
# or
./.venv/bin/python -m scraper.daemon
```

Open `output/index.html` in a browser to browse listings. Use the search box,
the **New only** toggle, and **Include closed** to navigate.

## Configuration (`config.json`)

| field | meaning |
|-------|---------|
| `interval_minutes` | how long to sleep between cycles |
| `keywords_any` | a listing must match at least one of these |
| `target_years` | a listing must also match one of these (e.g. `"2027"`) |
| `notify` | send macOS desktop notifications on new finds |
| `sms_number` | phone number to text on new finds (empty = off) |
| `qualifications` | map of qualifications you have/lack → drives warnings (below) |
| `sources` | list of sources (see below) |

### Text (SMS/iMessage) notifications

Set `"sms_number": "+15551234567"`. On each cycle with new listings the daemon
sends that number a text through the macOS **Messages** app (via `osascript`),
so no external service or API keys are needed — just the number.

Requirements: Messages must be signed in, and the **first** send triggers a
one-time macOS prompt to allow automation of Messages (System Settings →
Privacy & Security → Automation). Texting yourself works best since your own
number is registered with iMessage. If a send fails the cycle continues and a
warning is logged.

### Qualification warnings

Listings are never excluded for qualifications — instead they're **flagged** in a
warning section of the HTML (and with a ⚠ chip), because a "PhD" posting often
still accepts strong undergrads. Configure what you *don't* have:

```json
"qualifications": {
  "phd": "no",
  "citizenship": { "have": false, "keywords": ["us citizen", "green card"] }
}
```

- Simple form: `"phd": "no"` (also `false`) means you don't have it → PhD-gated
  roles get "May require PhD". `"yes"`/`true` = you have it → no warning.
- Full form: `{ "have": false, "keywords": [...] }` to override the trigger words.
- Built-in keyword sets exist for `phd`, `masters`, `clearance`, `citizenship`;
  any other name works if you supply `keywords`.
- Detection scans the title + location + any description the source provides
  (Greenhouse/Lever/Ashby/JSON-LD carry descriptions; markdown-list rows carry
  only the row text). Warnings recompute each run, so editing `qualifications`
  and re-running updates them without re-scraping semantics changing.

### Per-source filtering (`filter`)

Any source may set `"filter"` to control how the global `keywords_any` /
`target_years` apply — useful for a specific company that uses atypical titles
(e.g. "Analyst Summer Program" instead of "Quant Trader"):

| `filter` | behavior |
|----------|----------|
| `"global"` (default) | keep listings matching `keywords_any` AND `target_years` |
| `"internship"` | ignore keywords/years; keep anything internship-like (intern, summer, co-op, new grad, campus, …) — "pull all internships" |
| `"all"` | keep everything the source returns (no filtering) |

A source can also override the lists locally with its own `keywords_any` /
`target_years` (used only in `"global"` mode).

### Source types

- **`github_awesome`** — parses a README markdown table.
  `{ "type":"github_awesome", "repo":"owner/name", "path":"README.md" }`
- **`github_repo`** — watches a repo's issues/releases.
  `{ "type":"github_repo", "repo":"owner/name", "watch":["issues","releases"] }`
- **`github_search`** — runs a GitHub search.
  `{ "type":"github_search", "query":"quant intern 2027 in:readme", "search_kind":"repositories" }`
- **`website`** — a job board. Auto-detects Greenhouse/Lever/Ashby/Workday JSON
  APIs, else scrapes anchors.
  `{ "type":"website", "url":"https://boards.greenhouse.io/optiver", "engine":"auto" }`
  - `engine`: `auto` (default) | `html` | `greenhouse` | `lever` | `ashby` | `workday`
  - `selector` (optional, Python only): CSS selector for job links in generic mode.
  - **Workday** boards render via JS but expose a JSON API, so no browser is
    needed. Use the public board URL, e.g.
    `https://<tenant>.wd5.myworkdayjobs.com/en-US/<Site>` and `engine:"auto"`
    (or force `engine:"workday"`).

#### Generic sites (e.g. `spacex.com`)

For a plain company careers page (`engine:"html"` or auto with no known ATS),
the scraper first reads **schema.org `JobPosting` JSON-LD** — many career pages
embed this for SEO, and it yields clean title/company/location/description
(the description also feeds qualification warnings). It then falls back to a
job-ish anchor heuristic. Pair with `"filter":"internship"` to pull every
internship regardless of exact wording.

Caveat: fully JS-rendered single-page career apps that expose neither JSON-LD
nor real anchors (some SPAs) may return nothing over plain HTTP. In that case
point the source at the company's underlying ATS board (Greenhouse/Lever/Ashby/
Workday URL) — those are handled natively — or use the site's JSON-LD page.
Rendering such SPAs would require the deferred headless-browser engine.

## How "new since last run" works

Every listing gets a stable fingerprint from its company + title + normalized
apply URL. Fingerprints are stored in `data/seen.db` (SQLite). Each cycle diffs
freshly-scraped fingerprints against the DB — only unseen ones are reported as
new and trigger a notification. Listings that disappear from a source are marked
closed (still viewable via **Include closed**) rather than deleted.

## Files

- `data/seen.db` — the memory (gitignored).
- `output/index.html` — the navigable page (gitignored).
- `output/listings.json` — machine-readable snapshot.
```
