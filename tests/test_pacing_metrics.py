"""Tests for the pacing maths, using tiny hand-made campaigns so the
expected answers can be worked out with a calculator."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from pacing.pacing import flight_progress, pacing_metrics, safe_divide

AS_OF = date(2026, 11, 11)  # data runs up to 2026-11-10


def ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s)


def one_campaign(start: str, end: str, booked: int) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "campaign_id": "T1",
                "campaign_name": "Test",
                "advertiser": "Test Co",
                "format": "Display",
                "start_date": ts(start),
                "end_date": ts(end),
                "booked_impressions": booked,
            }
        ]
    )


def daily(start: str, end: str, impressions_per_day: int) -> pd.DataFrame:
    days = pd.date_range(start, end)
    return pd.DataFrame({"date": days, "campaign_id": "T1", "impressions": impressions_per_day})


# --- flight_progress -------------------------------------------------------

def test_mid_flight():
    # 1-20 Nov is 20 days; as of 11 Nov, days 1-10 are done.
    assert flight_progress(ts("2026-11-01"), ts("2026-11-20"), AS_OF) == (20, 10, 10)


def test_not_started_yet():
    assert flight_progress(ts("2026-11-15"), ts("2026-11-30"), AS_OF) == (16, 0, 16)


def test_starts_today_counts_as_zero_elapsed():
    assert flight_progress(ts("2026-11-11"), ts("2026-11-20"), AS_OF) == (10, 0, 10)


def test_already_ended():
    assert flight_progress(ts("2026-10-01"), ts("2026-10-31"), AS_OF) == (31, 31, 0)


# --- safe_divide -----------------------------------------------------------

def test_safe_divide_by_zero_is_nan():
    assert np.isnan(safe_divide(100, 0))


# --- pacing_metrics --------------------------------------------------------

def test_even_delivery_is_exactly_on_pace():
    # 20-day flight, 2,000,000 booked = 100,000/day. Delivered 100,000/day for 10 days.
    report = pacing_metrics(one_campaign("2026-11-01", "2026-11-20", 2_000_000),
                            daily("2026-11-01", "2026-11-10", 100_000), AS_OF)
    row = report.iloc[0]
    assert row.delivered == 1_000_000
    assert row.expected_to_date == 1_000_000
    assert row.pacing_pct == pytest.approx(1.0)
    assert row.run_rate == 100_000
    assert row.projected_total == 2_000_000
    assert row.projected_pct == pytest.approx(1.0)


def test_half_speed_projects_to_half():
    report = pacing_metrics(one_campaign("2026-11-01", "2026-11-20", 2_000_000),
                            daily("2026-11-01", "2026-11-10", 50_000), AS_OF)
    row = report.iloc[0]
    assert row.pacing_pct == pytest.approx(0.5)
    assert row.projected_pct == pytest.approx(0.5)


def test_run_rate_uses_only_last_7_days():
    # Full speed for 3 days, then nothing for 7 days (a stall).
    delivery = pd.concat([daily("2026-11-01", "2026-11-03", 100_000),
                          daily("2026-11-04", "2026-11-10", 0)])
    row = pacing_metrics(one_campaign("2026-11-01", "2026-11-20", 2_000_000), delivery, AS_OF).iloc[0]
    assert row.run_rate == 0
    assert row.projected_total == 300_000  # nothing more is coming at the current rate


def test_delivery_on_or_after_report_date_is_ignored():
    delivery = daily("2026-11-01", "2026-11-15", 100_000)  # includes "future" rows
    row = pacing_metrics(one_campaign("2026-11-01", "2026-11-20", 2_000_000), delivery, AS_OF).iloc[0]
    assert row.delivered == 1_000_000


def test_not_started_campaign_has_no_pacing_and_no_crash():
    row = pacing_metrics(one_campaign("2026-11-15", "2026-11-30", 1_000_000),
                         daily("2026-11-01", "2026-11-01", 0).iloc[0:0], AS_OF).iloc[0]
    assert row.delivered == 0
    assert np.isnan(row.pacing_pct)
    assert row.projected_pct == 0


def test_zero_booked_gives_nan_instead_of_crash():
    row = pacing_metrics(one_campaign("2026-11-01", "2026-11-20", 0),
                         daily("2026-11-01", "2026-11-10", 100), AS_OF).iloc[0]
    assert np.isnan(row.pacing_pct)
    assert np.isnan(row.projected_pct)
