"""Tests always use the fixed reference data in data/, never the daily simulated data in live/."""

import pytest


@pytest.fixture(autouse=True)
def reference_dataset(monkeypatch):
    monkeypatch.setenv("PACING_DATASET", "reference")
