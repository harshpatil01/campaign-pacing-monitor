"""Simulated live data: regenerate the synthetic campaigns for today's date.

Run from the repo root (the daily GitHub Action does this every morning):
    python -m pacing.simulate                   # for today (UTC)
    python -m pacing.simulate --date 2027-01-15

It writes:
    live/                     campaigns, daily delivery and answer key for that date, plus meta.json
    web_data/pacing.json      what the Lovable dashboard reads
    docs/sample-alert/        the latest alert email and Teams/Slack previews (nothing is sent)

Flights are placed relative to the date, so there are always live campaigns,
and the same planted problems (a slow start, two stalls, under- and over-
delivery) appear every day. The random seed comes from the date, so a given
day always produces the same numbers, while the day-to-day noise changes.

Everything is synthetic. The fixed reference data in data/ is not touched,
and the tests keep using it.
"""

import argparse
import json
from datetime import date, datetime, timezone

from pacing import alerts, config, export
from pacing.generate_data import generate


def seed_for(day: date) -> int:
    """Same date, same numbers: e.g. 2026-12-01 -> 20261201."""
    return int(day.strftime("%Y%m%d"))


def refresh(day: date) -> None:
    generate(day, config.LIVE_DIR, seed_for(day))
    (config.LIVE_DIR / "meta.json").write_text(json.dumps({
        "as_of": day.isoformat(),
        "seed": seed_for(day),
        "note": "Simulated live data: fully synthetic, regenerated daily by pacing/simulate.py.",
    }, indent=2) + "\n")
    print(f"Simulated live data for {day} written to live/")

    export.main()
    alerts.main(["--out", str(config.ROOT / "docs" / "sample-alert")])  # dry run: previews only


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Regenerate the simulated live data for a date.")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(timezone.utc).date(),
                        help="report date, YYYY-MM-DD (default: today, UTC)")
    refresh(parser.parse_args(argv).date)


if __name__ == "__main__":
    main()
