"""Main daemon: schedule, orchestrate sources, diff, notify, render HTML."""

from __future__ import annotations

import argparse
import logging
import signal
import time
from pathlib import Path

from . import notify, render
from .config import Config, load_config
from .filters import filter_source, normalize_qualifications
from .sources import build_source
from .store import Store

log = logging.getLogger("scraper")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.json"
DEFAULT_DB = ROOT / "data" / "seen.db"
DEFAULT_OUTPUT = ROOT / "output"

# Set by the signal handler to break out of the sleep between cycles.
_stop = False


def _handle_signal(signum, _frame) -> None:
    global _stop
    _stop = True
    log.info("received signal %s, will stop after current cycle", signum)


def run_cycle(config: Config, store: Store, output_dir: Path) -> int:
    """Run every source once. Returns the number of new listings found."""
    new_fingerprints: set[str] = set()
    source_status: list[dict] = []
    quals = normalize_qualifications(config.qualifications)

    for src_cfg in config.sources:
        error = ""
        n_seen = 0
        n_new = 0
        try:
            source = build_source(src_cfg)
            raw = list(source.fetch())
            listings = filter_source(
                raw, src_cfg.options, config.keywords_any, config.target_years
            )
            n_seen = len(listings)
            new = store.upsert(listings)
            n_new = len(new)
            store.mark_missing(src_cfg.name, [l.fingerprint for l in listings])
            new_fingerprints.update(l.fingerprint for l in new)
            log.info("source %-28s seen=%d new=%d", src_cfg.name, n_seen, n_new)
        except Exception as exc:  # isolate per-source failures
            error = f"{type(exc).__name__}: {exc}"
            log.warning("source %s failed: %s", src_cfg.name, error)

        store.record_run(src_cfg.name, n_seen, n_new, error)
        source_status.append(
            {"source_name": src_cfg.name, "n_seen": n_seen, "n_new": n_new, "error": error}
        )
        time.sleep(1)  # politeness between sources

    index = render.write(
        output_dir,
        active_rows=store.all_active(),
        all_rows=store.all_listings(),
        new_fingerprints=new_fingerprints,
        source_status=source_status,
        qualifications=quals,
    )
    log.info("wrote %s (%d new)", index, len(new_fingerprints))

    if new_fingerprints and config.notify:
        n = len(new_fingerprints)
        message = f"{n} new quant intern listing{'s' if n != 1 else ''} found"
        notify.desktop(message)
        if config.sms_number:
            sent = notify.text(config.sms_number, f"Quant scraper: {message}")
            if not sent:
                log.warning("SMS to %s failed (Messages signed in? permission granted?)",
                            config.sms_number)

    return len(new_fingerprints)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Quant internship scraper daemon")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--once", action="store_true", help="run a single cycle and exit")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    config = load_config(args.config)
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    with Store(args.db) as store:
        if args.once:
            run_cycle(config, store, Path(args.output))
            return 0

        log.info("daemon started; interval=%d min, %d sources",
                 config.interval_minutes, len(config.sources))
        while not _stop:
            run_cycle(config, store, Path(args.output))
            # Sleep in short slices so signals interrupt promptly.
            waited = 0
            while waited < config.interval_seconds and not _stop:
                time.sleep(min(2, config.interval_seconds - waited))
                waited += 2
        log.info("daemon stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
