"""The daily simulation must keep the planted problems and be repeatable for a given date."""

from datetime import date

import pandas as pd
import pytest

from pacing import config
from pacing.generate_data import generate
from pacing.pacing import compute_pacing, load_data
from pacing.simulate import seed_for

PROBLEM_STATUS = {"slow_start": "At risk", "stalled": "At risk", "under": "At risk", "over": "Overpacing"}


@pytest.mark.parametrize("day", [date(2026, 12, 1), date(2027, 2, 14), date(2027, 6, 30)])
def test_planted_problems_are_flagged_on_any_date(tmp_path, day):
    generate(day, tmp_path, seed_for(day))
    campaigns, delivery = load_data(tmp_path)
    report = compute_pacing(campaigns, delivery, day).merge(pd.read_csv(tmp_path / "answer_key.csv"))

    for row in report.itertuples():
        if row.pattern in PROBLEM_STATUS:
            assert row.status == PROBLEM_STATUS[row.pattern], (day, row.campaign_id)
    live = report[(report["days_elapsed"] > 0) & (report["days_remaining"] > 0)]
    assert len(live) >= 8  # flights move with the date, so most campaigns are always live


def test_same_date_gives_same_data(tmp_path):
    day = date(2027, 3, 3)
    _, first = generate(day, tmp_path / "a", seed_for(day))
    _, second = generate(day, tmp_path / "b", seed_for(day))
    pd.testing.assert_frame_equal(first, second)


def test_active_dataset_switch(tmp_path, monkeypatch):
    live_dir = tmp_path / "live"
    live_dir.mkdir()
    (live_dir / "meta.json").write_text('{"as_of": "2027-01-15"}')
    monkeypatch.setattr(config, "LIVE_DIR", live_dir)

    monkeypatch.delenv("PACING_DATASET")
    assert config.active_dataset() == (live_dir, date(2027, 1, 15), True)
    monkeypatch.setenv("PACING_DATASET", "reference")
    assert config.active_dataset() == (config.DATA_DIR, config.AS_OF, False)
