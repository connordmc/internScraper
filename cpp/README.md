# Quant Internship Scraper — C++ (lightweight, clock-scheduled)

A dependency-light C++ rewrite of the Python daemon. Instead of a resident
process that sleeps, this is a **one-shot binary** that runs, writes output, and
exits. Scheduling is driven by your Mac's clock via `launchd`: it runs at login,
on wake, and on an interval — and because the binary only scrapes when the
configured interval has actually elapsed (a "due" gate over a persisted
timestamp), **a laptop that was off simply catches up on its next wake.**

It reads the **same `config.json`** as the Python version (same schema: sources,
`keywords_any`, `target_years`, `notify`, `sms_number`) and produces the same
navigable `output/index.html`.

## Dependencies

- Apple clang (C++17) and `libcurl` — both ship with macOS Command Line Tools.
- `third_party/json.hpp` (nlohmann/json, vendored — no package manager needed).

## Build

```bash
cd cpp
make            # -> ./quantscraper  (~450 KB, single binary)
```

## Run

```bash
# Run only if due (interval elapsed since last scrape); otherwise no-op:
./quantscraper --config ../config.json --data ../data --output ../output

# Force a run now (ignores the clock):
./quantscraper --config ../config.json --data ../data --output ../output --once

# Inspect schedule state:
./quantscraper --config ../config.json --data ../data --status
```

Flags: `--config F` `--data D` `--output O` `--once`/`--force` `--status` `-v`.
Set `GITHUB_TOKEN` in the environment to raise GitHub API rate limits.

## Schedule it on your clock (launchd)

```bash
make install-launchd     # generates + loads ~/Library/LaunchAgents/com.user.quantscraper.plist
```

This creates a launchd **agent** that:
- runs the binary **at login** (`RunAtLoad`),
- runs it **every `interval_minutes`** (`StartInterval`, read from `config.json`),
- and — key point — when your laptop was asleep/off across one or more
  intervals, launchd fires once on wake and the binary's due-gate runs the
  overdue scrape. No always-on process, no missed windows.

Logs go to `data/launchd.log`. Manage it with:

```bash
launchctl list | grep quantscraper
make uninstall-launchd
```

To change cadence, edit `interval_minutes` in `config.json` and re-run
`make install-launchd` (it regenerates the plist).

## How "on my clock" works

- `data/last_run` holds the epoch time of the last successful scrape.
- On each invocation the binary compares `now - last_run` to `interval_minutes`.
  If overdue (or `--once`, or never run), it scrapes and updates `last_run`;
  otherwise it exits in milliseconds.
- launchd is only responsible for *poking* the binary often enough (login, wake,
  interval). The binary owns the actual spacing, so double-fires are harmless
  and missed intervals are caught up rather than skipped.

## Memory / storage

State lives in `data/seen.json` (a JSON object of every listing keyed by a
stable fingerprint = `company + title + normalized apply URL`, hashed with
FNV-1a). Each run diffs freshly-scraped fingerprints against it: only unseen
ones are "new" (badged in the HTML, and they trigger the desktop + SMS
notifications). Listings that vanish from a source are marked inactive, not
deleted (viewable via **Include closed**).

## Sources

Identical types and options to the Python version: `github_awesome`,
`github_repo`, `github_search`, and `website` (auto-detects
Greenhouse / Lever / Ashby / Workday JSON APIs, else scrapes generically).
Generic mode reads schema.org `JobPosting` JSON-LD first, then falls back to a
regex anchor heuristic (no full HTML parser, to stay dependency-free).

Same `qualifications` warnings and per-source `filter` modes
(`global` / `internship` / `all`) as the Python version — see the top-level
README. One difference: the generic `selector` option is Python-only (it needs
an HTML/CSS engine); the C++ generic path uses JSON-LD + the anchor heuristic.

## Relationship to the Python version

The Python daemon (`../scraper/`) is unchanged and still works — use it if you
prefer the always-running interval model or want to extend in Python. This C++
build is the lightweight, clock-scheduled option. Both share `config.json` and
write the same `output/`; pick one to own the schedule so they don't both
overwrite `output/index.html`.
