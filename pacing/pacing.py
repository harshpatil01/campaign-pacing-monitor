"""Core pacing calculations.

For every campaign, as of the report date, work out:
    delivered          impressions delivered so far
    expected_to_date   what should have been delivered by now if delivery were even
    pacing_pct         delivered / expected_to_date (1.0 = exactly on pace)
    run_rate           average daily impressions over the last few days
    projected_total    delivered + run_rate x days remaining
    projected_pct      projected_total / booked_impressions
    status             On track / Underpacing / At risk / Overpacing / Not started / Ended
"""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from pacing import config


def load_data(data_dir: Path = config.DATA_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the two input CSVs with proper date types."""
    campaigns = pd.read_csv(data_dir / "campaigns.csv", parse_dates=["start_date", "end_date"])
    delivery = pd.read_csv(data_dir / "daily_delivery.csv", parse_dates=["date"])
    return campaigns, delivery


def flight_progress(start: pd.Timestamp, end: pd.Timestamp, as_of: date) -> tuple[int, int, int]:
    """Return (flight_days, days_elapsed, days_remaining) for one campaign.

    Days are whole days and the end date is inclusive. "Elapsed" counts days
    before as_of, because the report only has data up to yesterday.
    """
    as_of = pd.Timestamp(as_of)
    flight_days = (end - start).days + 1
    days_elapsed = min(max((as_of - start).days, 0), flight_days)
    days_remaining = flight_days - days_elapsed
    return flight_days, days_elapsed, days_remaining


def safe_divide(numerator: float, denominator: float) -> float:
    """Divide, but return NaN instead of crashing on zero (e.g. not started yet)."""
    return numerator / denominator if denominator else np.nan


def classify_status(pacing_pct: float, projected_pct: float, days_elapsed: int, days_remaining: int) -> str:
    """Give a campaign one status label.

    Rules, checked in this order (thresholds are in pacing/config.py):
      1. Nothing elapsed yet (days_elapsed == 0)            -> "Not started"
      2. Nothing remaining (days_remaining == 0)            -> "Ended"
      3. pacing_pct above config.OVERPACING_ABOVE           -> "Overpacing"
      4. projected_pct below config.AT_RISK_PROJECTED_BELOW -> "At risk"
      5. pacing_pct below config.UNDERPACING_BELOW          -> "Underpacing"
      6. Anything else                                      -> "On track"

    Why this order: "At risk" comes before "Underpacing" because a campaign
    that will miss its booking needs action now, while one that is a bit
    behind but recovering only needs watching.

    The tests in tests/test_classify_status.py describe exactly what is
    expected. Run them with:  pytest tests/test_classify_status.py
    """
    # Lifecycle checks first: pacing has no meaning before a campaign starts
    # (pacing_pct is NaN) or after it ends (nothing left to fix).
    if days_elapsed == 0:
        return "Not started"
    if days_remaining == 0:
        return "Ended"

    # Strict > and < so a value exactly on a threshold counts as fine.
    if pacing_pct > config.OVERPACING_ABOVE:
        return "Overpacing"
    if projected_pct < config.AT_RISK_PROJECTED_BELOW:
        return "At risk"
    if pacing_pct < config.UNDERPACING_BELOW:
        return "Underpacing"
    return "On track"


def pacing_metrics(
    campaigns: pd.DataFrame,
    delivery: pd.DataFrame,
    as_of: date = config.AS_OF,
    run_rate_days: int = config.RUN_RATE_DAYS,
) -> pd.DataFrame:
    """Return one row per campaign with all the pacing numbers (no status yet)."""
    as_of_ts = pd.Timestamp(as_of)
    # Only count delivery before the report date (ignore anything dated today or later).
    delivery = delivery[delivery["date"] < as_of_ts]
    window_start = as_of_ts - pd.Timedelta(days=run_rate_days)

    rows = []
    for c in campaigns.itertuples():
        flight_days, days_elapsed, days_remaining = flight_progress(c.start_date, c.end_date, as_of)

        own = delivery[delivery["campaign_id"] == c.campaign_id]
        delivered = int(own["impressions"].sum())
        expected_to_date = c.booked_impressions * days_elapsed / flight_days

        # Run rate: average per day over the last N days the campaign was live.
        recent = own[own["date"] >= window_start]
        live_days_in_window = min(run_rate_days, days_elapsed)
        run_rate = safe_divide(recent["impressions"].sum(), live_days_in_window)
        if np.isnan(run_rate):
            run_rate = 0.0

        projected_total = delivered + run_rate * days_remaining
        pacing_pct = safe_divide(delivered, expected_to_date)
        projected_pct = safe_divide(projected_total, c.booked_impressions)

        rows.append(
            {
                "campaign_id": c.campaign_id,
                "campaign_name": c.campaign_name,
                "advertiser": c.advertiser,
                "format": c.format,
                "start_date": c.start_date.date(),
                "end_date": c.end_date.date(),
                "booked_impressions": c.booked_impressions,
                "flight_days": flight_days,
                "days_elapsed": days_elapsed,
                "days_remaining": days_remaining,
                "delivered": delivered,
                "expected_to_date": round(expected_to_date),
                "pacing_pct": pacing_pct,
                "run_rate": round(run_rate),
                "projected_total": round(projected_total),
                "projected_pct": projected_pct,
            }
        )
    return pd.DataFrame(rows)


def compute_pacing(campaigns: pd.DataFrame, delivery: pd.DataFrame, as_of: date = config.AS_OF) -> pd.DataFrame:
    """Pacing numbers plus a status label for every campaign."""
    report = pacing_metrics(campaigns, delivery, as_of)
    report["status"] = [
        classify_status(r.pacing_pct, r.projected_pct, r.days_elapsed, r.days_remaining)
        for r in report.itertuples()
    ]
    return report
