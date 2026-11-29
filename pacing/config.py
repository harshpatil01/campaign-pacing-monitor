"""Settings for the pacing monitor. Change thresholds here, not in the code."""

from datetime import date
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# The day the report is run for. Delivery data runs up to the day before.
# Fixed so the synthetic data and the results stay reproducible.
AS_OF = date(2026, 11, 20)

# How many recent days to use for the current run rate.
RUN_RATE_DAYS = 7

# Status thresholds (1.0 = exactly on target).
UNDERPACING_BELOW = 0.95  # delivered so far < 95% of where it should be
OVERPACING_ABOVE = 1.10  # delivered so far > 110% of where it should be
AT_RISK_PROJECTED_BELOW = 0.90  # projected to finish below 90% of booked
