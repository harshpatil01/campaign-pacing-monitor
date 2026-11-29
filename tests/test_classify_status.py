"""Spec for classify_status: one test per rule, plus the edge cases."""

import math

from pacing.pacing import classify_status

NAN = math.nan


def test_not_started():
    assert classify_status(NAN, 0.0, days_elapsed=0, days_remaining=21) == "Not started"


def test_ended():
    assert classify_status(0.99, 0.99, days_elapsed=30, days_remaining=0) == "Ended"


def test_on_track():
    assert classify_status(1.00, 1.00, days_elapsed=10, days_remaining=10) == "On track"


def test_overpacing():
    assert classify_status(1.25, 1.25, days_elapsed=10, days_remaining=10) == "Overpacing"


def test_at_risk_when_projection_too_low():
    assert classify_status(0.80, 0.70, days_elapsed=10, days_remaining=10) == "At risk"


def test_underpacing_but_recovering():
    # Behind so far (92%), but the current run rate gets it to 97% of booked.
    assert classify_status(0.92, 0.97, days_elapsed=10, days_remaining=10) == "Underpacing"


def test_at_risk_wins_over_underpacing():
    assert classify_status(0.60, 0.60, days_elapsed=10, days_remaining=10) == "At risk"


def test_exactly_on_threshold_is_on_track():
    # 95% pacing and 90% projected are on the line, not below it.
    assert classify_status(0.95, 0.90, days_elapsed=10, days_remaining=10) == "On track"



def test_ended_wins_even_if_it_overdelivered():
    assert classify_status(1.30, 1.30, days_elapsed=30, days_remaining=0) == "Ended"
