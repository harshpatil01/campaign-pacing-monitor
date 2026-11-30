"""Generate realistic synthetic campaign data for the pacing monitor.

Everything here is made up: advertisers, campaigns and numbers. The random
generator is seeded, so running the script twice gives identical files.

Campaign flights are placed relative to the report date, so the same planted
problems can be generated for any date. data/ holds the fixed reference set
(2026-11-20, seed 42). pacing/simulate.py uses generate() to build a fresh set
for today's date every day (seed derived from the date).

Outputs (written to data/ by default):
    campaigns.csv       one row per booked campaign
    daily_delivery.csv  one row per campaign per day it ran
    answer_key.csv      which delivery pattern each campaign was given,
                        so we can later check the monitor flags the right ones

Run from the repo root:
    python -m pacing.generate_data
"""

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from pacing.config import AS_OF, DATA_DIR  # reference report date; data runs up to the day before

SEED = 42

# Rough industry-style numbers per ad format: cost per 1,000 impressions (CPM)
# and click-through rate (CTR). Plausible, not taken from any real company.
FORMATS = {
    "Display": {"cpm": 4.50, "ctr": 0.0012},
    "Video": {"cpm": 14.00, "ctr": 0.0030},
    "Native": {"cpm": 7.00, "ctr": 0.0025},
    "CTV": {"cpm": 22.00, "ctr": 0.0005},
}

# Each campaign gets one delivery pattern. "normal" is the healthy case; the
# others are the problems a pacing monitor exists to catch.
#   (advertiser, format, start offset from the report date, flight days, booked imps, pattern)
CAMPAIGNS = [
    ("Harbor Bikes", "Display", -20, 30, 3_000_000, "normal"),
    ("Alder & Finch Coffee", "Video", -10, 28, 800_000, "normal"),
    ("Kestrel Insurance", "Native", -25, 35, 1_500_000, "normal"),
    ("Moss Lane Furniture", "Display", -14, 21, 2_000_000, "slow_start"),
    ("Brightwater Telecom", "CTV", -18, 30, 600_000, "stalled"),
    ("Pebble Pet Food", "Display", -9, 30, 2_500_000, "under"),
    ("Vela Travel", "Video", -12, 20, 900_000, "over"),
    ("Juniper Bank", "Native", -28, 31, 1_200_000, "under"),
    ("Quarry Sportswear", "Display", -40, 30, 1_800_000, "normal"),  # already ended
    ("Lumen Energy", "CTV", 3, 21, 500_000, "normal"),  # not started yet
    ("Orchard Grocers", "Display", -5, 14, 1_000_000, "normal"),
    ("Tidewell Water", "Video", -21, 28, 700_000, "stalled"),
]

# Most campaigns serve a bit less on Sat/Sun and a bit more on weekdays.
# 5 x 1.06 + 2 x 0.85 = 7.0, so over a full week it averages out to 1.0.
WEEKDAY_FACTOR = 1.06
WEEKEND_FACTOR = 0.85


def pattern_factor(pattern: str, day_index: int, days_before_as_of: int) -> float:
    """How much of the ideal daily volume a campaign delivers on a given day.

    day_index:          0 on the campaign's first day, 1 on the second, ...
    days_before_as_of:  1 for yesterday, 2 for the day before, ...
    """
    if pattern == "normal":
        return 1.0
    if pattern == "slow_start":
        # Ramps up from 30% to 100% over the first 10 days (e.g. late creative).
        return min(1.0, 0.3 + 0.07 * day_index)
    if pattern == "stalled":
        # Delivers fine, then almost stops for the last 6 days before AS_OF
        # (think: creative rejected or targeting too narrow).
        return 0.08 if days_before_as_of <= 6 else 1.0
    if pattern == "under":
        return 0.70
    if pattern == "over":
        return 1.30
    raise ValueError(f"Unknown pattern: {pattern}")


def make_campaigns(as_of: date = AS_OF) -> pd.DataFrame:
    quarter = f"{as_of.year}Q{(as_of.month - 1) // 3 + 1}"
    rows = []
    for i, (advertiser, fmt, start_offset, days, booked, pattern) in enumerate(CAMPAIGNS, start=1):
        start = as_of + timedelta(days=start_offset)
        end = start + timedelta(days=days - 1)  # inclusive end date
        cpm = FORMATS[fmt]["cpm"]
        rows.append(
            {
                "campaign_id": f"C{i:03d}",
                "campaign_name": f"{quarter}_{advertiser.replace(' & ', '').replace(' ', '')}_{fmt}",
                "advertiser": advertiser,
                "format": fmt,
                "start_date": start,
                "end_date": end,
                "booked_impressions": booked,
                "budget_eur": round(booked / 1000 * cpm, 2),
                "pattern": pattern,
            }
        )
    return pd.DataFrame(rows)


def make_delivery(campaigns: pd.DataFrame, rng: np.random.Generator, as_of: date = AS_OF) -> pd.DataFrame:
    rows = []
    last_data_day = as_of - timedelta(days=1)

    for c in campaigns.itertuples():
        flight_days = (c.end_date - c.start_date).days + 1
        ideal_daily = c.booked_impressions / flight_days
        fmt = FORMATS[c.format]

        day = c.start_date
        while day <= min(c.end_date, last_data_day):
            day_index = (day - c.start_date).days
            factor = pattern_factor(c.pattern, day_index, (as_of - day).days)
            factor *= WEEKEND_FACTOR if day.weekday() >= 5 else WEEKDAY_FACTOR  # 5, 6 = Sat, Sun

            # Random day-to-day noise of roughly +/-10%.
            noise = rng.normal(1.0, 0.10)
            impressions = max(0, int(ideal_daily * factor * noise))
            clicks = int(rng.binomial(impressions, fmt["ctr"]))
            spend = round(impressions / 1000 * fmt["cpm"], 2)

            rows.append(
                {
                    "date": day,
                    "campaign_id": c.campaign_id,
                    "impressions": impressions,
                    "clicks": clicks,
                    "spend_eur": spend,
                }
            )
            day += timedelta(days=1)

    return pd.DataFrame(rows)


def generate(as_of: date = AS_OF, out_dir: Path = DATA_DIR, seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Write campaigns.csv, daily_delivery.csv and answer_key.csv for one report date."""
    rng = np.random.default_rng(seed)
    campaigns = make_campaigns(as_of)
    delivery = make_delivery(campaigns, rng, as_of)

    out_dir.mkdir(exist_ok=True)
    # The pattern column is the "answer", so keep it out of the input file.
    campaigns.drop(columns="pattern").to_csv(out_dir / "campaigns.csv", index=False)
    campaigns[["campaign_id", "pattern"]].to_csv(out_dir / "answer_key.csv", index=False)
    delivery.to_csv(out_dir / "daily_delivery.csv", index=False)
    return campaigns, delivery


def main() -> None:
    campaigns, delivery = generate()
    print(f"Report date (as of): {AS_OF}")
    print(f"Wrote {len(campaigns)} campaigns and {len(delivery)} delivery rows to {DATA_DIR}")


if __name__ == "__main__":
    main()
