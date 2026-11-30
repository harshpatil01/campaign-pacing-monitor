"""Settings for the pacing monitor. Change thresholds here, not in the code."""

import json
import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Fixed reference dataset: used by the tests and the examples in the README.
DATA_DIR = ROOT / "data"

# Simulated live dataset: regenerated every day by .github/workflows/daily-refresh.yml
# (python -m pacing.simulate). The dashboards and alerts use it when it exists.
LIVE_DIR = ROOT / "live"

# The day the report is run for. Delivery data runs up to the day before.
# Fixed for the reference dataset so the tests and README stay reproducible.
AS_OF = date(2026, 11, 20)

# How many recent days to use for the current run rate.
RUN_RATE_DAYS = 7

# Status thresholds (1.0 = exactly on target).
UNDERPACING_BELOW = 0.95  # delivered so far < 95% of where it should be
OVERPACING_ABOVE = 1.10  # delivered so far > 110% of where it should be
AT_RISK_PROJECTED_BELOW = 0.90  # projected to finish below 90% of booked


def active_dataset() -> tuple[Path, date, bool]:
    """Return (data folder, report date, is_live) for the dashboards and alerts.

    Uses the simulated live data in live/ when it exists, otherwise the fixed
    reference data. Set PACING_DATASET=reference to force the fixed data.
    """
    meta = LIVE_DIR / "meta.json"
    if os.environ.get("PACING_DATASET") != "reference" and meta.exists():
        as_of = date.fromisoformat(json.loads(meta.read_text())["as_of"])
        return LIVE_DIR, as_of, True
    return DATA_DIR, AS_OF, False
